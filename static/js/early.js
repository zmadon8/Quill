// Runs in <head>, before the page is drawn, so the saved choice never flashes: Hyperlinks on citations off (D87).
// Loaded synchronously by base_suite.html (an external file, for the Content-Security-Policy).
(function () {
  "use strict";
  try {
    if (localStorage.getItem("quill.links") === "off") { document.documentElement.classList.add("links-off"); }
  } catch (e) { /* storage blocked: links stay on */ }
})();
