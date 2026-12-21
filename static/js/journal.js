// Journal: lock timer, tab lock, shortcuts and Copy. The entry editor is in journal-editor.js (loaded only on editor pages).
// Plain JavaScript, no build step. Text from the server is only ever put in the page with textContent / value, never innerHTML.
(function () {
  "use strict";
  var script = document.currentScript;
  var cfg = script ? script.dataset : {};
  var onLockPage = cfg.lockPage === "1";
  var timeoutMs = (parseInt(cfg.timeout, 10) || 0) * 60000;

  function csrf() {
    var el = document.querySelector("input[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }
  function post(url, body, keepalive) {
    return fetch(url, {
      method: "POST", credentials: "same-origin", keepalive: !!keepalive,
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf(), "X-Requested-With": "fetch" },
      body: body === undefined ? "{}" : JSON.stringify(body)
    });
  }
  function goLock() { window.location.href = cfg.lockUrl; }
  function lockNow() {
    var done = false;
    var finish = function () { if (!done) { done = true; goLock(); } };
    try { post(cfg.lockNow, {}, true).then(finish, finish); } catch (e) { finish(); }
    setTimeout(finish, 1500);
  }

  // ---- Tab lock: sessionStorage is empty in a new tab and after the tab was closed, so a page opened without the flag locks the journal.
  // The flag is set when the passcode form is submitted. Where sessionStorage is blocked the rule is skipped (the inactivity timer still applies).
  var FLAG = "journal.tab";
  var storageOk = true;
  try { sessionStorage.setItem("journal.probe", "1"); sessionStorage.removeItem("journal.probe"); } catch (e) { storageOk = false; }
  if (onLockPage) {
    var form = document.querySelector("[data-j-unlock]");
    if (form && storageOk) { form.addEventListener("submit", function () { sessionStorage.setItem(FLAG, "1"); }); }
    var pass = document.querySelector("[data-j-pass]");
    var dots = document.querySelector("[data-j-dots]");
    if (pass && dots) {
      var draw = function () {
        var n = Math.min(pass.value.length, 12);
        dots.textContent = "";
        for (var i = 0; i < Math.max(n, 6); i++) {
          var dot = document.createElement("i");
          if (i < n) { dot.className = "f"; }
          dots.appendChild(dot);
        }
      };
      pass.addEventListener("input", draw);
      draw();
    }
    if (form && form.dataset.jWait) {
      setTimeout(function () { window.location.reload(); }, (parseInt(form.dataset.jWait, 10) + 1) * 1000);
    }
    return;
  }
  // With the passcode switched off there is nothing to lock (the server would send the page straight back, a redirect loop).
  if (cfg.noPasscode !== "1" && storageOk && sessionStorage.getItem(FLAG) !== "1") { lockNow(); return; }

  // ---- Inactivity: lock the page when the owner has not typed or tapped for the chosen time; tell the server now and then that the owner is here.
  var lastPing = Date.now();
  var idleTimer = null;
  function resetIdle() {
    if (!timeoutMs) { return; }
    clearTimeout(idleTimer);
    idleTimer = setTimeout(lockNow, timeoutMs);
    if (Date.now() - lastPing > 30000 && cfg.ping) {
      lastPing = Date.now();
      post(cfg.ping, {}).then(function (r) { if (r.status === 401) { goLock(); } }, function () {});
    }
  }
  ["keydown", "pointerdown", "input", "scroll", "touchstart"].forEach(function (name) { document.addEventListener(name, resetIdle, { passive: true, capture: true }); });
  resetIdle();

  var printBtn = document.querySelector("[data-j-print]");
  if (printBtn) { printBtn.addEventListener("click", function () { window.print(); }); }
  var lockBtn = document.querySelector("[data-j-lock]");
  if (lockBtn) { lockBtn.addEventListener("click", lockNow); }

  // ---- Shortcuts: Command (or Ctrl) + G Search, H Today, N new entry for a chosen date, K Search too. Captured so the browser's own use is skipped.
  document.addEventListener("keydown", function (e) {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) { return; }
    var target = { KeyG: cfg.search, KeyK: cfg.search, KeyH: cfg.today, KeyN: cfg.new }[e.code];
    if (!target) { return; }
    e.preventDefault();
    e.stopImmediatePropagation();
    window.location.href = target;
  }, true);

  // ---- Copy: puts the text on the clipboard as rich text (text/html) and plain text, so it pastes into Word or an email with its formatting.
  // Preview buttons copy the rendered preview on the page; the editor button asks the server to render the text as typed (nothing is stored).
  // The HTML comes from the server's escaping renderer (journal/markdown.py). Where the Clipboard API is missing or refused, the text is
  // selected in a temporary element and copied with execCommand.
  function flashCopied(btn, ok) {
    var note = document.querySelector("[data-j-copied]");
    if (!note) { return; }
    note.textContent = ok ? "\u2713 Copied to the clipboard" : "Could not copy. Select the text and copy it by hand.";
    note.hidden = false;
    clearTimeout(flashCopied.t);
    flashCopied.t = setTimeout(function () { note.hidden = true; }, 3000);
  }
  function copyRich(html, text) {
    function fallback() {
      var holder = document.createElement("div");
      holder.setAttribute("contenteditable", "true");
      holder.style.cssText = "position:fixed;left:-9999px;top:0;white-space:pre-wrap";
      var doc = new DOMParser().parseFromString(html, "text/html");
      Array.prototype.slice.call(doc.body.childNodes).forEach(function (n) { holder.appendChild(document.importNode(n, true)); });
      document.body.appendChild(holder);
      var range = document.createRange(); range.selectNodeContents(holder);
      var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      sel.removeAllRanges(); holder.remove();
      return ok;
    }
    if (navigator.clipboard && window.ClipboardItem && navigator.clipboard.write) {
      var item = new ClipboardItem({ "text/html": new Blob([html], { type: "text/html" }), "text/plain": new Blob([text], { type: "text/plain" }) });
      return navigator.clipboard.write([item]).then(function () { return true; }, function () { return fallback(); });
    }
    return Promise.resolve(fallback());
  }
  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("[data-j-copy]");
    if (!btn) { return; }
    e.preventDefault();
    var done = function (ok) { flashCopied(btn, ok); };
    // The Library preview carries the item's rich text and plain text already made by the server (fixed inline styles, see markdown.render copy=True).
    if (btn.dataset.copyHtml !== undefined) { copyRich(btn.dataset.copyHtml, btn.dataset.copyText || "").then(done); return; }
    var from = btn.dataset.copyFrom && document.querySelector(btn.dataset.copyFrom);
    if (from) {
      var title = btn.dataset.copyTitle || "";
      copyRich(from.innerHTML, (title ? title + "\n\n" : "") + (from.innerText || from.textContent)).then(done);
      return;
    }
    var root = btn.closest("[data-j-editor]");
    if (!root) { return; }
    post(root.dataset.renderUrl, { title: root.querySelector("[data-j-title]").value, body: root.querySelector("[data-j-md]").value })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(r); })
      .then(function (j) { return copyRich(j.html, j.text); }).then(done, function () { done(false); });
  });
  // ---- Reader view: press E (or the bottom bar's Edit) to switch to the editor.
  function readerEdit() { var b = document.querySelector("[data-j-editor][data-readonly] [data-j-edit]"); if (b) { b.click(); } }
  document.addEventListener("keydown", function (e) {
    var t = e.target, tag = t && t.tagName;
    if (e.key !== "e" || e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(tag) || (t && t.isContentEditable)) { return; }
    e.preventDefault(); readerEdit();
  });
  document.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("[data-j-edit-proxy]")) { readerEdit(); } });
  window.JournalCore = { post: post, goLock: goLock };  // used by journal-editor.js
})();
