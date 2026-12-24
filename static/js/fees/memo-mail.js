// Email Partner / Email Contact on a memo page (fees.services.memo_mail, Settings > Email).
// A button is a plain mailto: link. With "Email draft and PDF" it has data-mail-pdf: the script first downloads the memo's PDF
// (Microsoft 365 takes a few seconds), then opens the draft, so the PDF is in the browser's Downloads ready to attach. If the PDF
// cannot be made the draft still opens and a line says so. Each use is logged to the History (data-mail-log). A memo form's
// "Email ..." button saves and lands here with ?mail=partner|contact; the page then runs that button once (data-mail-auto).
(function () {
  "use strict";
  var TIMEOUT_MS = 40000;
  var status = document.querySelector("[data-mail-status]");
  var busy = false;

  function csrf() {
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (input) { return input.value; }
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function say(text, linkUrl, linkText) {
    if (!status) { return; }
    status.textContent = text;
    if (linkUrl) {
      status.appendChild(document.createTextNode(" "));
      var a = document.createElement("a");
      a.href = linkUrl;
      a.textContent = linkText;
      status.appendChild(a);
      status.appendChild(document.createTextNode("."));
    }
  }

  function log(button, withPdf) {
    var url = button.getAttribute("data-mail-log");
    if (!url || !window.fetch) { return; }
    window.fetch(url, {
      method: "POST",
      credentials: "same-origin",
      keepalive: true,
      headers: { "Content-Type": "application/x-www-form-urlencoded", "X-CSRFToken": csrf(), "Accept": "application/json" },
      body: "kind=" + encodeURIComponent(button.getAttribute("data-mail-kind")) + "&pdf=" + (withPdf ? "1" : "0")
    }).catch(function () { /* the History line is a record only; the email is not held up by it */ });
  }

  function fileName(header) {
    var star = /filename\*=UTF-8''([^;]+)/i.exec(header || "");
    if (star) { try { return decodeURIComponent(star[1]); } catch (err) { /* fall through */ } }
    var plain = /filename="([^"]+)"/i.exec(header || "");
    return plain ? plain[1] : "memo.pdf";
  }

  function save(blob, name) {
    var url = window.URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(function () { window.URL.revokeObjectURL(url); }, 10000);
  }

  function openDraft(button) { window.location.href = button.getAttribute("href"); }

  function fetchPdf(url) {
    var controller = window.AbortController ? new window.AbortController() : null;
    var timer = controller ? window.setTimeout(function () { controller.abort(); }, TIMEOUT_MS) : null;
    return window.fetch(url, { credentials: "same-origin", signal: controller ? controller.signal : undefined }).then(function (r) {
      if (timer) { window.clearTimeout(timer); }
      // A failed PDF answers with the memo page (a redirect), not a PDF.
      if (!r.ok || (r.headers.get("Content-Type") || "").toLowerCase().indexOf("pdf") < 0) { throw new Error("no pdf"); }
      var name = fileName(r.headers.get("Content-Disposition"));
      return r.blob().then(function (blob) { return { blob: blob, name: name }; });
    });
  }

  // Runs one button. ``auto`` is true when the page was opened by the memo form's Email button (no click to keep).
  function run(button, auto) {
    var pdfUrl = button.getAttribute("data-mail-pdf");
    if (!pdfUrl || !window.fetch) {
      log(button, false);
      if (auto) { openDraft(button); }
      return;   // a click on the link itself opens the draft
    }
    if (busy) { return; }
    busy = true;
    var label = button.textContent;
    button.setAttribute("aria-disabled", "true");
    button.textContent = "Making PDF\u2026";
    say("Making the PDF, then opening the email draft\u2026");
    var done = function (withPdf) {
      busy = false;
      button.removeAttribute("aria-disabled");
      button.textContent = label;
      log(button, withPdf);
      if (withPdf) { say("The PDF is downloaded. Attach it to the email draft."); }
      else { say("The PDF could not be made, so the email draft opens without it. You can", status && status.getAttribute("data-word-url"), "download the Word memo"); }
      openDraft(button);
    };
    fetchPdf(pdfUrl).then(function (file) { save(file.blob, file.name); done(true); }).catch(function () { done(false); });
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-mail-button]"), function (button) {
    button.addEventListener("click", function (event) {
      if (button.getAttribute("aria-disabled") === "true") { event.preventDefault(); return; }
      if (button.getAttribute("data-mail-pdf")) { event.preventDefault(); }   // the PDF first, then the draft
      run(button, false);
    });
  });

  var auto = document.querySelector("[data-mail-auto]");
  if (auto) {
    var kind = auto.getAttribute("data-mail-auto");
    if (window.history && window.history.replaceState) { window.history.replaceState(null, "", window.location.pathname); }   // a reload does not run it again
    var button = document.querySelector('[data-mail-button][data-mail-kind="' + kind + '"]');
    if (button) { run(button, true); }
  }
})();
