// Assemble obfuscated e-mail links in the browser so the HTML never contains user@host.
document.querySelectorAll("a.zw-mail").forEach(function (a) {
  var addr = a.dataset.u + "@" + a.dataset.h;
  a.textContent = addr;
  a.href = "mai" + "lto:" + addr;
});
