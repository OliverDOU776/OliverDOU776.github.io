#!/usr/bin/env python3
"""Render English CVs from the Jekyll build. See README.md for usage."""

import argparse
import json
import os
import re
from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from lxml import html
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read_data(name):
    return yaml.safe_load((ROOT / "_data" / f"{name}.yml").read_text(encoding="utf-8"))


def content(node):
    return " ".join(node.text_content().split())


def bibliography(document):
    """Let jekyll-scholar handle BibTeX formatting, name order and equal contributions."""
    papers = {}
    for ref in document.xpath('//*[@id="publications"]//*[@data-key]'):
        key = ref.get("data-key")
        author = ref.find('div[@class="a"]')
        venue = ref.find('div[@class="v"]')
        links = {content(a): a.get("href") for a in venue.findall("a")}
        citation = " ".join(venue.xpath("./text() | ./i/text()"))
        papers[key] = {
            "key": key,
            "accepted": "Accepted, to appear" in citation,
            "kind": ref.get("data-kind"),
            "venue": ref.get("data-venue"),
            "year": ref.get("data-year"),
            "title": content(ref.find('div[@class="t"]')),
            "authors": html.tostring(author, encoding="unicode", with_tail=False)
            if author is not None
            else "",
            "citation": " ".join(citation.split()).replace(" ,", ","),
            "links": links,
            "url": links.get("DOI") or links.get("arXiv") or links.get("Project page"),
        }
    if not papers:
        raise ValueError("Build the current site with Jekyll before generating PDFs.")
    return papers


def context(build):
    cv = read_data("cv")
    page = html.fromstring((build / "cv/index.html").read_text(encoding="utf-8"))
    papers = bibliography(page)
    # Both short editions use the feature, original post and guide in that order.
    (synced,) = page.xpath('//*[@data-role="synced"]//li')
    synced.tag = "span"
    articles = [(content(a), a.get("href")) for a in synced.xpath(".//a[@href]")]
    if len(articles) < 3 or not articles[1][1].startswith("https://mp.weixin.qq.com/"):
        raise ValueError("Rebuild the site with the linked Synced articles before rendering PDFs.")
    ui = read_data("ui")["en"]
    site = yaml.safe_load((ROOT / "_config.yml").read_text(encoding="utf-8"))
    people = read_data("socials")
    # Respect the same selection as the homepage, regardless of order on the page.
    home = html.fromstring((build / "index.html").read_text(encoding="utf-8"))
    chosen = {el.get("id") for el in home.xpath("//*[@id]")} & papers.keys()
    industry_order = [
        "wang2027majority",
        "wang2027priorlocking",
        "zhang2027evosteer",
        "liao2027audio",
        "yang2027influencefield",
        "wang2027etiology",
        "wang2026reliance",
        "wang2026aegis",
        "wang2024stylemamba",
    ]
    if set(industry_order) != chosen:
        raise ValueError(
            f"Expected 9 selected papers, found {sorted(chosen)}. Review the two-page layouts."
        )
    selected = [p for k, p in papers.items() if k in chosen]
    projects = read_data("eu_projects")
    files = {edition["id"]: edition["file"] for edition in cv["downloads"]}
    if set(files) != {"academic", "industry", "full"} or len(set(files.values())) != 3:
        raise ValueError("Expected three distinct PDF editions in _data/cv.yml.")
    if not all(Path(name).name == name and name.endswith(".pdf") for name in files.values()):
        raise ValueError("Use plain PDF filenames for downloads.")
    return {
        "copy": read_data("copy"),
        "synced": html.tostring(synced, encoding="unicode", with_tail=False),
        "synced_articles": articles,
        "code_items": [
            html.tostring(el, encoding="unicode", with_tail=False)
            for el in page.xpath('//*[@id="code"]//li')
        ],
        "industry_papers": [papers[k] for k in industry_order],
        "pages": {edition["id"]: edition["pages"] for edition in cv["downloads"]},
        "roles": {r["id"]: r for r in ui["roles"]},
        "ui": ui,
        "projects": projects,
        "eu": {p["name"]: p["url"] for p in projects},
        "patents": cv["patents"],
        "papers": papers,
        "selected": selected,
        "paper_numbers": {p["key"]: i for i, p in enumerate(selected, start=1)},
        "earlier": [p for k, p in papers.items() if k not in chosen and p["kind"] == "conference"],
        "review": [p for p in papers.values() if p["kind"] == "review"],
        "workshops": [p for p in papers.values() if p["kind"] == "workshop"],
        "preprints": [p for p in papers.values() if p["kind"] == "preprint"],
        "email": people["email"],
        "host": site["url"].removeprefix("https://"),
        "url": site["url"],
        "files": files,
    }


def check_document(pdf, data, edition, phone):
    """Verify the final text layer and the contact links embedded in the PDF."""
    reader = PdfReader(BytesIO(pdf))
    text = " ".join(" ".join(p.extract_text() for p in reader.pages).split())
    uris = {
        str(a.get_object().get("/A", {}).get("/URI", ""))
        for p in reader.pages
        for a in p.get("/Annots", [])
    }
    if {u for u in uris if u.startswith("mailto:")} != {"mailto:" + data["email"]}:
        raise ValueError(f"{edition} has unexpected email links.")
    expected = {"tel:" + phone.replace(" ", "")} if phone else set()
    if {u for u in uris if u.startswith("tel:")} != expected or (phone and phone not in text):
        raise ValueError(f"{edition} has an unexpected telephone contact.")
    if not all(url in uris for _, url in data["synced_articles"]):
        raise ValueError(f"{edition} is missing a Synced article link.")
    if edition != "full" and any("arxiv.org/" in uri.lower() for uri in uris):
        raise ValueError(f"Remove arXiv links from the {edition} CV.")
    if edition != "industry" and any(p["url"] not in uris for p in data["projects"]):
        raise ValueError(f"Check the Horizon project links in the {edition} CV.")
    extra = data["extra_education"]
    if extra and text.count(extra["school"]) != 1:
        raise ValueError(f"Check the additional education entry in {edition}.")

    def normalized(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())

    body = normalized(text)
    found = {k for k, p in data["papers"].items() if normalized(p["title"]) in body}
    wanted = (
        set(data["papers"])
        if edition == "full"
        else {p["key"] for p in data["selected"]} | {"pom2026empirical"}
    )
    if found != wanted:
        raise ValueError(f"Check the {edition} bibliography: {sorted(wanted ^ found)}.")
    if edition != "full":
        publications = text.rpartition("Selected Publications")[2]
        decisions = Counter(
            f"({p['venue']} {p['year']}, accepted)" for p in data["selected"] if p["accepted"]
        )
        for label, count in decisions.items():
            if publications.count(label) != count:
                raise ValueError(f"{edition} needs {count} citations marked {label}.")
        manuscript = publications.partition("Manuscript under Minor Revision")[2]
        if (
            "Minor revision" not in manuscript
            or "Production and Operations Management" not in manuscript
        ):
            raise ValueError(f"Check the revision status in {edition}.")
    return len(reader.pages)


def render(page, tpl, data, edition, phone, debug):
    style = "print.css" if edition == "full" else "short.css"
    css = (HERE / style).read_text(encoding="utf-8")
    doc = tpl.render(**data, edition=edition, phone=phone, css=css)
    if debug:
        (debug / f"{edition}.html").write_text(doc, encoding="utf-8")
    page.set_content(doc, wait_until="load")
    page.evaluate("document.fonts.ready")
    metrics = page.locator("article.sheet").evaluate_all(
        """sheets => sheets.map(s => {
          const box = s.querySelector('main').getBoundingClientRect();
          const last = s.querySelector('main > :last-child').getBoundingClientRect();
          return {
            remaining_mm: Math.round((box.bottom - last.bottom) * 25.4 / 9.6) / 10,
            over_x: s.scrollWidth - s.clientWidth,
            over_y: s.scrollHeight - s.clientHeight,
          };
        })"""
    )
    print(edition, json.dumps(metrics), flush=True)
    pdf = page.pdf(
        format="A4", print_background=True, prefer_css_page_size=True, tagged=True, outline=True
    )
    if debug:
        (debug / f"{edition}.pdf").write_bytes(pdf)
    total = check_document(pdf, data, edition, phone)
    if total != len(metrics) or total != data["pages"][edition]:
        raise ValueError(f"{edition} generated {total} pages. Review page breaks.")
    if any(m["remaining_mm"] < 0 or m["over_x"] or m["over_y"] for m in metrics):
        raise ValueError(f"{edition} has overflowing content.")
    return pdf


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("build", type=Path, help="Directory produced by Jekyll")
    cli.add_argument("--output", type=Path, default=ROOT / "assets/pdf")
    cli.add_argument("--debug", type=Path, help="Save local HTML and PDF proofs outside the repo")
    cli.add_argument(
        "--application",
        action="store_true",
        help="Use CV_PHONE on short CVs in a separate, private output directory",
    )
    cli.add_argument(
        "--extra-education",
        type=Path,
        help="Include a local education record in private copies, including the full CV",
    )
    cli.add_argument(
        "--short",
        action="store_true",
        help="Rebuild the two short editions and leave the full CV untouched",
    )
    args = cli.parse_args()
    phone = os.getenv("CV_PHONE", "").strip() if args.application else ""
    if args.extra_education and not args.application:
        cli.error("--extra-education is only available with --application.")
    for dest in [args.debug, args.output if args.application else None, args.extra_education]:
        if dest and any(dest.resolve().is_relative_to(p.resolve()) for p in (ROOT, args.build)):
            cli.error(
                "Choose a location outside the site source and built website for private files."
            )
    if args.application:
        if not re.fullmatch(r"\+?[0-9]+(?: [0-9]+)*", phone):
            cli.error("Set CV_PHONE using digits, spaces and an optional leading plus.")
        os.umask(0o077)
    if args.debug:
        args.debug.mkdir(parents=True, exist_ok=True)
    data = context(args.build)
    data["extra_education"] = None
    if args.extra_education:
        record = yaml.safe_load(args.extra_education.read_text(encoding="utf-8"))
        required = ("school", "degree", "dates", "summary", "details")
        if not isinstance(record, dict) or not all(
            isinstance(record.get(k), str) and record[k].strip() for k in required
        ):
            cli.error("The education file requires " + ", ".join(required) + ".")
        data["extra_education"] = record
    env = Environment(
        loader=FileSystemLoader(HERE),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    result, errors = {}, []
    shorts_only = args.short or (args.application and not args.extra_education)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("ZW_CHROME") or None)
        page = browser.new_page(offline=True)
        page.emulate_media(media="print")
        for edition, name in data["files"].items():
            if edition == "full" and shorts_only:
                continue
            template = env.get_template("cv.html.j2" if edition == "full" else "short.html.j2")
            try:
                contact = "" if edition == "full" else phone
                result[name] = render(page, template, data, edition, contact, args.debug)
            except ValueError as exc:
                errors.append(str(exc))
        browser.close()
    if errors:
        raise SystemExit("\n".join(errors))
    args.output.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.output) as staging:
        for name, pdf in result.items():
            draft = Path(staging) / name
            draft.write_bytes(pdf)
            if args.application:
                draft.chmod(0o600)
            draft.replace(args.output / name)


if __name__ == "__main__":
    main()
