// Small behaviours set by data- attributes, so no template needs an inline on...= handler (the Content-Security-Policy
// allows scripts from this site only). Loaded on every page by base_suite.html.
//
//   data-autosubmit                      on a field: submit its form when it changes
//   data-autosubmit-clear="a b"          with data-autosubmit: empty the form's fields "a" and "b" first
//   data-submit-form="id"                on a field: submit the form with that id when it changes
//   data-confirm="Question?"             on a form: ask before it is sent; on a button or link: ask before it acts
//   data-select-on-click                 on a field: select its text when clicked
//   data-open-dialog="id"                on a button or link: open that <dialog> as a modal
//   data-close-dialog                    on a button or link: close the <dialog> it is in
(function () {
  "use strict";
  document.addEventListener("change", function (event) {
    var field = event.target;
    if (!(field instanceof Element)) { return; }
    var formId = field.getAttribute("data-submit-form");
    if (formId) {
      var target = document.getElementById(formId);
      if (target) { target.submit(); }
      return;
    }
    if (!field.hasAttribute("data-autosubmit") || !field.form) { return; }
    var clear = (field.getAttribute("data-autosubmit-clear") || "").split(/\s+/);
    for (var i = 0; i < clear.length; i++) {
      if (clear[i] && field.form.elements[clear[i]]) { field.form.elements[clear[i]].value = ""; }
    }
    field.form.submit();
  });

  document.addEventListener("click", function (event) {
    var el = event.target instanceof Element ? event.target.closest("[data-confirm], [data-select-on-click], [data-open-dialog], [data-close-dialog]") : null;
    if (!el) { return; }
    if (el.hasAttribute("data-select-on-click") && el.select) { el.select(); return; }
    if (el.tagName !== "FORM" && el.hasAttribute("data-confirm") && !window.confirm(el.getAttribute("data-confirm"))) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    var open = el.getAttribute("data-open-dialog");
    if (open) {
      var dialog = document.getElementById(open);
      if (dialog && dialog.showModal) { event.preventDefault(); dialog.showModal(); }
      return;
    }
    if (el.hasAttribute("data-close-dialog")) {
      var parent = el.closest("dialog");
      if (parent) { event.preventDefault(); parent.close(); }
    }
  }, true);

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form instanceof HTMLFormElement && form.hasAttribute("data-confirm") && !window.confirm(form.getAttribute("data-confirm"))) {
      event.preventDefault();
    }
  });
})();
