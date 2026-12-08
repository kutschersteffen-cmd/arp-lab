// Runs in <head> before first paint, so a light user never sees a dark flash. A file, not an inline
// script, because the nginx CSP allows script-src 'self' only. Keep the key in step with src/lib/theme.ts.
(function () {
  var theme = "dark";
  try {
    if (localStorage.getItem("arp.theme") === "light") theme = "light";
  } catch {
    /* storage blocked: stay dark */
  }
  document.documentElement.dataset.theme = theme;
})();
