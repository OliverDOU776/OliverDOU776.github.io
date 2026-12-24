# CV PDFs

The English and Chinese pages share three English files in `assets/pdf/`. The full CV keeps its existing URL. The industry and academic CVs each have two A4 pages. GitHub Pages serves the committed PDFs, so rebuild them after changing the CV, publications or project data.

## Build the public files

From the site root, use the site's Ruby bundle and Python 3.10 or later with Chromium. Install Liberation Serif for the short CVs and Lato and Noto Serif Display for the full CV. You can set `ZW_CHROME` to an existing Chromium executable instead of downloading the Playwright browser.

```sh
python3 -m venv ../cv-env
source ../cv-env/bin/activate
python3 -m pip install jinja2 lxml playwright pypdf pyyaml
python3 -m playwright install chromium
JEKYLL_ENV=production bundle exec jekyll build
python3 bin/cv/build.py _site
```

Use `python3 bin/cv/build.py _site --short` to update just the two short CVs. Their content and layout are in `short.html.j2` and `short.css`. The full CV uses `cv.html.j2` and `print.css`.

The renderer reads the English homepage selection and formatted citations from `_site/cv/index.html`. It also reads the shared roles, projects, patents and contact information from the Jekyll data. The industry publication order is in `build.py`. Keep download filenames and page counts in `_data/cv.yml`.

The academic CV numbers authorship references from its selected publication list. Both short CVs omit arXiv links. The academic and full CVs link each Horizon project to CORDIS.

The renderer checks the selection, extracted paper titles, page counts, content bounds and PDF links before replacing the files. Inspect the rendered PDFs for line breaks, type and spacing. Add `--debug ../cv-proofs` to save HTML and PDF proofs outside the repository. Run Jekyll again to preview the updated copies in `_site`.

## Make private application copies

Public builds ignore `CV_PHONE`. For the two short versions with a telephone contact, set that variable privately and use a separate folder outside the repository and the generated website. In Bash you can enter the number without saving it in the command history.

```bash
read -rs -p "Telephone number " CV_PHONE
printf '\n'
CV_PHONE="$CV_PHONE" python3 bin/cv/build.py _site --application --output ../private-applications
unset CV_PHONE
```

To include another degree in the application copies, pass `--extra-education /path/to/education.yml` alongside `--application`. Keep the YAML file outside the repository and the built site. Set `school`, `degree`, `dates`, `summary` and `details` as plain text. The full CV uses the summary. Both short CVs use the details. Reserve bold type for names and headings. Keep the body text, dates and results in regular weight.

With this option the renderer writes all three application copies. Only the short versions carry the telephone number. Use `--short` to skip the full CV. Public builds reject the extra file.

Keep private files and any private proofs out of version control. The renderer uses the same filenames in both destinations.
