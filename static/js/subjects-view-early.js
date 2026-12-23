// Loaded straight after the Subjects page's opening <div>, before its list is drawn: the saved List view never flashes as Cards.
(function () {
  "use strict";
  try {
    var page = document.querySelector("[data-subjects-page]");
    if (page && localStorage.getItem("quill.subjects.view") === "list") { page.classList.remove("subjects-cards"); }
  } catch (e) { /* storage blocked: Cards stay */ }
})();
