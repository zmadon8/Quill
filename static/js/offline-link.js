(function () {
  "use strict";
  // Copy button on Profiles > Offline link.
  var box = document.querySelector("[data-offline-url]");
  var button = document.querySelector("[data-offline-copy]");
  if (box && button) {
    button.addEventListener("click", function () {
      box.focus();
      box.select();
      var done = function () { button.textContent = "Copied"; };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(box.value).then(done, function () {
          try { document.execCommand("copy"); done(); } catch (e) { /* the text is selected: copy by hand */ }
        });
      } else {
        try { document.execCommand("copy"); done(); } catch (e) { /* the text is selected: copy by hand */ }
      }
    });
  }
  // "Make a new link" asks first through data-confirm (static/js/behaviours.js).
})();
