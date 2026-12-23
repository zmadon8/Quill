// "Word" or "PDF" on the memo form saves and lands here; start the download once. The link above is the fallback.
  (function () {
    var box = document.querySelector("[data-word-download]");
    if (box && window.history && history.replaceState) { history.replaceState(null, "", window.location.pathname); }
    if (box) { window.location.href = box.getAttribute("data-word-download"); }
  })();
