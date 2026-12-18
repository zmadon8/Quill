// Journal: lock timer, tab lock, shortcuts and the entry editor (autosave, formatting toolbar, tags, locations, focus mode).
// Plain JavaScript, no build step. Text from the server is only ever put in the page with textContent / value, never innerHTML.
// The editor is WYSIWYG: [data-j-body] is a contenteditable box that shows the real bold, italic, headings and so on, and the stored value is
// Markdown in the hidden textarea [data-j-md] (converted by journal-md.js, which must be loaded first). The extra formats (alignment, indent, colour, size,
// highlight, checklists, tables, footnotes) are set on the editor's own nodes below and stored as the Markdown subset described in journal-md.js. The editor's own HTML is never stored or sent.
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
  if (storageOk && sessionStorage.getItem(FLAG) !== "1") { lockNow(); return; }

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

  var ed = document.querySelector("[data-j-editor]");
  if (ed) { initEditor(ed); }

  function initEditor(root) {
    var $ = function (sel) { return root.querySelector(sel); };
    var titleEl = $("[data-j-title]"), bodyEl = $("[data-j-body]"), mdEl = $("[data-j-md]"), locEl = $("[data-j-location]"), dateEl = $("[data-j-date]");
    var folderEl = $("[data-j-folder]"), pinEl = $("[data-j-pinned]");  // Library items only (no date)
    var chips = $("[data-j-chips]"), tagInput = $("[data-j-tag-input]"), tagPop = $("[data-j-tag-pop]");
    var stateEl = $("[data-j-state]"), readEl = $("[data-j-read]"), readNote = $("[data-j-read-note]");
    var detailsBtn = $("[data-j-details]"), detailsPanel = $("[data-j-details-panel]"), attnEl = $("[data-j-attn]"), alertEl = $("[data-j-alert]");
    var editBtn = $("[data-j-edit]"), fmtGroup = $("[data-j-fmt-group]"), toolbar = $(".j-toolbar");
    var readOnly = root.dataset.readonly === "1";  // older entries and Library items open for reading until Edit is pressed
    var id = root.dataset.entryId || "";
    var isNew = root.dataset.new === "1";
    var draftKey = "journal.draft." + root.dataset.draftKey;
    var rev = 0, savedRev = 0, inflight = false, timer = null, retry = null;
    // base: the server revision (ms) this page last saw. Every save sends it; the server refuses a save when its copy is newer (another device or tab).
    var base = parseInt(root.dataset.changed, 10) || 0;
    var conflict = false;

    function tagList() {
      return Array.prototype.map.call(chips.querySelectorAll("[data-tag]"), function (el) { return el.getAttribute("data-tag"); });
    }
    function payload() {
      var p = { id: id || null, base: base, date: dateEl ? dateEl.value : "", new: isNew && !id, title: titleEl.value, body: mdEl.value, location: locEl.value, tags: tagList() };
      if (folderEl) { p.folder = folderEl.value; }
      if (pinEl) { p.pinned = pinEl.checked; }
      return p;
    }
    function blank(p) { return !p.title.trim() && !p.body.trim() && !p.location.trim() && !p.tags.length; }  // a folder or pin alone does not create a row
    // The save state only lives in the Details panel. A problem (offline kind: failed, or kept on this device only) puts a dot on the Details
    // button; a hard failure (hard) also shows the red band above the toolbar, with a Reload button when the page is out of date.
    function setState(kind, text, hard, reload) {
      stateEl.className = "j-state" + (kind ? " " + kind : "");
      stateEl.textContent = text;
      var attn = kind === "offline";
      detailsBtn.classList.toggle("attn", attn);
      attnEl.hidden = !attn;
      alertEl.textContent = "";
      alertEl.hidden = !hard;
      if (hard) {
        alertEl.appendChild(document.createTextNode(text + " "));
        if (reload) {
          var btn = document.createElement("button");
          btn.type = "button"; btn.className = "btn q sm"; btn.textContent = "Reload the latest";
          btn.addEventListener("click", function () { window.location.reload(); });
          alertEl.appendChild(btn);
        }
      }
    }
    function store(key, value) { try { if (value === null) { localStorage.removeItem(key); } else { localStorage.setItem(key, JSON.stringify(value)); } } catch (e) { /* storage full or blocked */ } }
    function load(key) { try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; } }

    function schedule() {
      if (conflict) { return; }  // the editor is read-only after a refused save; typing here must not store drafts or hide the message
      rev++;
      store(draftKey, { ts: Date.now(), p: payload() });
      setState("saving", "Saving\u2026");
      clearTimeout(timer);
      timer = setTimeout(flush, 1000);
      var words = mdEl.value.trim() ? mdEl.value.trim().split(/\s+/).length : 0;
      var w = $("[data-j-words]");
      if (w) { w.textContent = String(words); }
    }

    function flush() {
      clearTimeout(retry);
      if (inflight || conflict || rev === savedRev) { return; }
      var sent = rev, p = payload();
      if (!id && blank(p)) { savedRev = sent; store(draftKey, null); setState("new", "Not saved yet"); return; }
      inflight = true;
      post(root.dataset.autosave, p).then(function (r) {
        if (r.status === 401) { throw { locked: true }; }
        return r.json().then(function (j) { return { ok: r.ok, status: r.status, j: j }; });
      }).then(function (res) {
        inflight = false;
        if (res.status === 409) { onConflict(); return; }
        if (!res.ok) { setState("offline", "Not saved: " + ((res.j && res.j.error) || "try again"), true); return; }
        var oldKey = draftKey;
        var created = !id;
        id = String(res.j.id);
        isNew = false;
        root.dataset.entryId = id;
        savedRev = sent;
        if (res.j.changed_ms) { base = res.j.changed_ms; }
        draftKey = "journal.draft." + (folderEl ? "item" : "entry") + ":" + id;
        if (created) {
          store(oldKey, null);
          try { history.replaceState(null, "", res.j.url); } catch (e) { /* ignore */ }
          if (readNote) { readNote.hidden = true; }
        }
        if (rev === sent) {
          store(draftKey, null);
          setState("", "Saved");
          var ch = $("[data-j-changed]");
          if (ch) { ch.textContent = "just now"; }
        } else {
          flush();
        }
      }).catch(function (err) {
        inflight = false;
        if (err && err.locked) {
          setState("offline", "Locked. Your text is kept on this device", true);
          setTimeout(goLock, 1200);
          return;
        }
        setState("offline", "Saved on this device, will sync");
        retry = setTimeout(flush, 15000);
      });
    }
    // Another device or tab saved a newer copy. The server changed nothing and kept this text in Version history, so stop saving from this page
    // (it would only be refused again) and offer a reload to see the latest text.
    function onConflict() {
      conflict = true;
      clearTimeout(timer);
      clearTimeout(retry);
      store(draftKey, null);  // the text is in Version history; keeping the draft would be restored and refused again on every reload
      [titleEl, locEl, tagInput].forEach(function (el) { el.readOnly = true; });
      bodyEl.contentEditable = "false";
      [dateEl, folderEl, pinEl].forEach(function (el) { if (el) { el.disabled = true; } });
      setState("offline", "Changed on another device. Your text was kept in Version history.", true, true);
    }
    window.addEventListener("online", flush);
    setInterval(function () { if (rev !== savedRev && !inflight) { flush(); } }, 20000);
    window.addEventListener("pagehide", function () { if (rev !== savedRev && !inflight && !conflict && (id || !blank(payload()))) { try { post(root.dataset.autosave, payload(), true); } catch (e) { /* the draft is on the device */ } } });

    // ---- The rich text body. syncMd() writes the Markdown for what is on screen into the hidden textarea; setBody() does the reverse.
    // A footnote number is one unit: it cannot be typed into or half deleted (the server's HTML does not mark it, so the editor does).
    function lockRefs() {
      Array.prototype.forEach.call(bodyEl.querySelectorAll("sup[data-fnref]"), function (n) { n.setAttribute("contenteditable", "false"); });
    }
    function ensureBlock() {
      var last = bodyEl.lastElementChild;
      if (!last || last.nodeName === "HR") { var p = document.createElement("p"); p.appendChild(document.createElement("br")); bodyEl.appendChild(p); }
    }
    function syncMd() {
      mdEl.value = JournalMd.domToMarkdown(bodyEl);
      if (mdEl.value.trim()) { bodyEl.removeAttribute("data-empty"); } else { bodyEl.setAttribute("data-empty", "1"); }
    }
    function setBody(md) {
      while (bodyEl.firstChild) { bodyEl.removeChild(bodyEl.firstChild); }
      bodyEl.appendChild(JournalMd.markdownToFragment(md));
      lockRefs();
      ensureBlock();
      mdEl.value = md;
      if (md.trim()) { bodyEl.removeAttribute("data-empty"); } else { bodyEl.setAttribute("data-empty", "1"); }
    }
    bodyEl.contentEditable = "true";
    try { document.execCommand("defaultParagraphSeparator", false, "p"); document.execCommand("styleWithCSS", false, false); } catch (e) { /* older browsers */ }
    lockRefs();
    ensureBlock();
    if (mdEl.value.trim()) { bodyEl.removeAttribute("data-empty"); } else { bodyEl.setAttribute("data-empty", "1"); }

    // A draft kept on this device that is newer than the saved entry is put back and sent.
    var draft = load(draftKey);
    // It is sent with the revision it was written against (its own base, not the page's), so a draft older than the saved row is refused and kept
    // as a version instead of overwriting it.
    if (draft && draft.p && draft.ts > (parseInt(root.dataset.changed, 10) || 0)) {
      var p0 = payload(), d = draft.p;
      if (d.title !== p0.title || d.body !== p0.body || d.location !== p0.location || d.date !== p0.date || d.folder !== p0.folder || d.pinned !== p0.pinned || JSON.stringify(d.tags) !== JSON.stringify(p0.tags)) {
        if (typeof d.base === "number") { base = d.base; }
        titleEl.value = d.title; setBody(d.body); locEl.value = d.location; if (d.date && dateEl) { dateEl.value = d.date; }
        if (folderEl && d.folder !== undefined) { folderEl.value = d.folder; }
        if (pinEl && d.pinned !== undefined) { pinEl.checked = !!d.pinned; }
        chips.textContent = "";
        (d.tags || []).forEach(addChip);
        if (readEl) { enterEdit(false); }
        schedule();
        setState("offline", "Saved on this device, will sync");
      }
    }

    [titleEl, locEl].forEach(function (el) { el.addEventListener("input", schedule); });
    // After Enter splits a block the new half copies the old one's attributes: a new checklist item starts unticked and a new footnote
    // paragraph is an ordinary paragraph (its number belongs to the first).
    function afterSplit() {
      var li = closest(/^LI$/), p = closest(/^P$/);
      if (li && li.hasAttribute("data-check")) { li.setAttribute("data-check", "0"); }
      if (p && p.hasAttribute("data-fndef") && p.previousElementSibling && p.previousElementSibling.getAttribute("data-fndef") === p.getAttribute("data-fndef")) { p.removeAttribute("data-fndef"); }
    }
    bodyEl.addEventListener("input", function (e) { if (e.inputType === "insertParagraph") { afterSplit(); } syncMd(); schedule(); });
    function changed() { syncMd(); schedule(); }

    // The body has no inner scrollbar: it grows with its text (CSS makes it at least as tall as the window).
    // Phone: size to the part of the screen that is visible while the on-screen keyboard is open.
    var vv = window.visualViewport;
    if (vv) {
      var fit = function () { document.documentElement.style.setProperty("--j-vh", vv.height + "px"); };
      vv.addEventListener("resize", fit);
      fit();
    }
    if (dateEl) { dateEl.addEventListener("change", schedule); }
    if (folderEl) { folderEl.addEventListener("change", schedule); }
    if (pinEl) { pinEl.addEventListener("change", schedule); }

    // Reading view (older entries, Library items, search hits) switches to the editor in place: no reload, same revision for conflict checks.
    function setLocked(on) {
      [titleEl, locEl, tagInput].forEach(function (el) { el.readOnly = on; });
      [dateEl, folderEl, pinEl].forEach(function (el) { if (el) { el.disabled = on; } });
      root.classList.toggle("j-ro", on);
    }
    function enterEdit(focus) {
      readOnly = false;
      delete root.dataset.readonly;
      setLocked(false);
      if (readEl) { readEl.hidden = true; }
      if (readNote) { readNote.hidden = true; }
      bodyEl.hidden = false;
      if (fmtGroup) { fmtGroup.hidden = false; }
      if (editBtn) { editBtn.hidden = true; }
      if (toolbar) { toolbar.classList.remove("j-ro"); }
      if (focus) { focusEnd(); }
    }
    if (readOnly) { setLocked(true); }
    if (readEl) {
      if (!readOnly) {  // a search hit: click the text to edit
        readEl.addEventListener("click", function (e) { if (!e.target.closest || !e.target.closest("a")) { enterEdit(true); } });
        readEl.addEventListener("keydown", function (e) { if (e.key === "Enter") { enterEdit(true); } });
      }
    } else {
      focusEnd();
    }
    if (editBtn) { editBtn.addEventListener("click", function () { enterEdit(true); }); }

    // ---- Details menu: an overlay under the toolbar (nothing on the page moves). Closes on an outside click or Escape.
    function setDetails(open, back) {
      if (open) { setMore(false); }
      detailsPanel.hidden = !open;
      detailsBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open && back) { detailsBtn.focus(); }
    }
    detailsBtn.addEventListener("click", function () { setDetails(detailsPanel.hidden); });
    document.addEventListener("click", function (e) {
      if (detailsPanel.hidden || detailsPanel.contains(e.target) || detailsBtn.contains(e.target)) { return; }
      setDetails(false);
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !detailsPanel.hidden) { setDetails(false, true); } });
    // The caret goes to the end of the last block (never outside a paragraph or list item).
    function focusEnd() {
      bodyEl.focus();
      var n = bodyEl;
      while (n.lastChild && n.lastChild.nodeType === 1 && !/^(HR|BR)$/.test(n.lastChild.nodeName)) { n = n.lastChild; }
      var r = document.createRange(), sel = window.getSelection();
      r.selectNodeContents(n); r.collapse(false);
      sel.removeAllRanges(); sel.addRange(r);
    }

    // ---- Formatting: the browser's own editing commands, so the text looks formatted at once (no Markdown marks on screen).
    // The toolbar buttons keep the selection (mousedown is cancelled) and show which formats the caret is in (aria-pressed).
    function closest(re) {
      var sel = window.getSelection(), n = sel.rangeCount ? sel.anchorNode : null;
      while (n && n !== bodyEl) { if (n.nodeType === 1 && re.test(n.nodeName)) { return n; } n = n.parentNode; }
      return null;
    }
    // Puts the caret back where it was in the text (focus may have moved to a menu button), then focuses the text.
    function ensureSel() {
      var sel = window.getSelection();
      if (savedRange && (!sel.rangeCount || !bodyEl.contains(sel.anchorNode))) { sel.removeAllRanges(); sel.addRange(savedRange); }
      bodyEl.focus();
    }
    function currentRange() {
      var sel = window.getSelection();
      return sel.rangeCount && bodyEl.contains(sel.anchorNode) ? sel.getRangeAt(0) : null;
    }
    // The top-level block of the text that holds a boundary point of a range.
    function topOf(node, offset) {
      if (node === bodyEl) { node = bodyEl.childNodes[Math.min(offset, bodyEl.childNodes.length - 1)] || null; }
      while (node && node.parentNode !== bodyEl) { node = node.parentNode; }
      return node && node.nodeType === 1 ? node : null;
    }
    function exec(cmd, val) {
      if (conflict) { return false; }
      ensureSel();
      var ok = false;
      try { ok = document.execCommand(cmd, false, val || null); } catch (e) { ok = false; }
      changed();
      return ok;
    }
    var linkPop = $("[data-j-link-pop]"), linkUrl = $("[data-j-link-url]"), linkRange = null;
    var safeUrl = JournalMd.safeUrl;
    function closeLink() { linkPop.hidden = true; linkUrl.value = ""; linkRange = null; bodyEl.focus(); }
    function restoreRange() {
      bodyEl.focus();
      if (linkRange) { var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(linkRange); }
    }
    function applyLink(url) {
      restoreRange();
      var sel = window.getSelection();
      if (sel.rangeCount && sel.isCollapsed && !closest(/^A$/)) {
        var a = document.createElement("a");
        a.setAttribute("href", url); a.textContent = url;
        exec("insertHTML", a.outerHTML);  // built with setAttribute / textContent, so the address and text are escaped
      } else {
        exec("createLink", url);
      }
    }
    var actions = {
      bold: function () { exec("bold"); },
      italic: function () { exec("italic"); },
      underline: function () { exec("underline"); },
      heading: function () { exec("formatBlock", closest(/^H[1-3]$/) ? "<p>" : "<h3>"); },
      bullet: function () { exec("insertUnorderedList"); },
      number: function () { exec("insertOrderedList"); },
      quote: function () {
        if (closest(/^BLOCKQUOTE$/)) { exec("formatBlock", "<p>"); if (closest(/^BLOCKQUOTE$/)) { exec("outdent"); } }
        else { exec("formatBlock", "<blockquote>"); }
      },
      rule: function () { exec("insertHorizontalRule"); },
      link: function () {
        var sel = window.getSelection();
        linkRange = sel.rangeCount && bodyEl.contains(sel.anchorNode) ? sel.getRangeAt(0).cloneRange() : null;
        var a = closest(/^A$/);
        linkUrl.value = a ? (a.getAttribute("href") || "") : "";
        linkPop.hidden = false; linkUrl.focus();
      }
    };
    var savedRange = null;  // the last place the caret or selection was in the text: the menus and buttons act there even after focus moved to them
    function selBlocks() {
      var r = currentRange(), a, b, out = [], n;
      if (!r) { return out; }
      a = topOf(r.startContainer, r.startOffset); b = topOf(r.endContainer, r.endOffset);
      for (n = a; n; n = n.nextElementSibling) {
        if (/^(P|H[1-6]|UL|OL|BLOCKQUOTE|DIV)$/.test(n.nodeName)) { out.push(n); }
        if (n === b) { break; }
      }
      return out;
    }
    var pressed = {
      align: function (b) { var blk = selBlocks()[0]; return (blk && blk.getAttribute("data-align") || "left") === b.dataset.value; },
      strike: function () { return document.queryCommandState("strikeThrough"); },
      sup: function () { return document.queryCommandState("superscript"); },
      sub: function () { return document.queryCommandState("subscript"); },
      highlight: function () { return !!closest(/^MARK$/); },
      check: function () { var li = closest(/^LI$/); return !!(li && li.hasAttribute("data-check")); },
      bold: function () { return document.queryCommandState("bold"); },
      italic: function () { return document.queryCommandState("italic"); },
      underline: function () { return document.queryCommandState("underline"); },
      heading: function () { return !!closest(/^H[1-3]$/); },
      bullet: function () { return !!closest(/^UL$/); },
      number: function () { return !!closest(/^OL$/); },
      quote: function () { return !!closest(/^BLOCKQUOTE$/); },
      link: function () { return !!closest(/^A$/); }
    };
    var fmtButtons = root.querySelectorAll("[data-fmt]");
    document.addEventListener("selectionchange", function () {
      var sel = window.getSelection();
      if (!sel.rangeCount || !bodyEl.contains(sel.anchorNode)) { return; }
      savedRange = sel.getRangeAt(0).cloneRange();
      Array.prototype.forEach.call(fmtButtons, function (b) {
        var f = pressed[b.dataset.fmt];
        if (f) { b.setAttribute("aria-pressed", f(b) ? "true" : "false"); }
      });
    });
    // ---- More formatting (the "Aa" menu) and the alignment buttons. These work on the editor's own nodes: attributes on blocks (data-align, data-indent,
    // data-check), spans (data-color, data-size), <mark>, tables and footnotes. journal-md.js turns exactly those into Markdown; nothing else is kept.
    // Each is undone by its own opposite (Default, Normal, the same button again); they are not part of the browser's Undo list.
    var COLORS = JournalMd.COLORS, SIZES = JournalMd.SIZES;
    var TEXT_PARENTS_NO = /^(UL|OL|TABLE|THEAD|TBODY|TFOOT|TR)$/;
    function mk(name, attrs) {
      var n = document.createElement(name);
      Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
      return n;
    }
    function selectNodes(first, last) {
      var r = document.createRange(), sel = window.getSelection();
      r.setStartBefore(first); r.setEndAfter(last);
      sel.removeAllRanges(); sel.addRange(r);
      savedRange = r.cloneRange();
    }
    function caretIn(node, atEnd) {
      var r = document.createRange(), sel = window.getSelection();
      r.selectNodeContents(node); r.collapse(!atEnd);
      sel.removeAllRanges(); sel.addRange(r);
      savedRange = r.cloneRange();
    }
    // The pieces of text the selection covers, cut out as their own text nodes (a caret alone selects the word it is in).
    function selectedTexts() {
      var sel = window.getSelection(), r = currentRange();
      if (!r) { return []; }
      if (r.collapsed && sel.modify) {
        try { sel.modify("move", "backward", "word"); sel.modify("extend", "forward", "word"); r = sel.getRangeAt(0); } catch (e) { /* no word selection here */ }
      }
      if (r.collapsed) { return []; }
      var root = r.commonAncestorContainer.nodeType === 1 ? r.commonAncestorContainer : r.commonAncestorContainer.parentNode;
      var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), found = [], t;
      while ((t = walker.nextNode())) {
        if (!r.intersectsNode(t) || !t.nodeValue || TEXT_PARENTS_NO.test(t.parentNode.nodeName) || t.parentNode.closest("[contenteditable=false]")) { continue; }
        var from = t === r.startContainer ? r.startOffset : 0, to = t === r.endContainer ? r.endOffset : t.nodeValue.length;
        if (from < to) { found.push({ node: t, from: from, to: to }); }
      }
      // cut from the last piece backwards so earlier offsets stay right
      return found.reverse().map(function (f) {
        var mid = f.node;
        if (f.to < mid.nodeValue.length) { mid.splitText(f.to); }
        if (f.from > 0) { mid = mid.splitText(f.from); }
        return mid;
      }).reverse();
    }
    function wrapTexts(texts, make, reuse) {
      var wrappers = texts.map(function (t) {
        var p = t.parentNode;
        if (reuse && p.nodeName === "SPAN" && p.childNodes.length === 1 && p !== bodyEl) { return p; }
        var w = make(); p.insertBefore(w, t); w.appendChild(t);
        return w;
      });
      if (wrappers.length) { selectNodes(wrappers[0], wrappers[wrappers.length - 1]); }
    }
    function spanAttr(name, value) {
      return function () {
        if (conflict) { return; }
        ensureSel();
        var texts = selectedTexts();
        if (!texts.length) { return; }
        var wrappers = texts.map(function (t) {
          var p = t.parentNode, w = (p.nodeName === "SPAN" && p.childNodes.length === 1 && p !== bodyEl) ? p : null;
          if (!w) { w = mk("span"); p.insertBefore(w, t); w.appendChild(t); }
          w.setAttribute(name, value);  // "" means the default: it overrides a colour or size from outside
          return w;
        });
        selectNodes(wrappers[0], wrappers[wrappers.length - 1]);
        changed();
      };
    }
    function toggleHighlight() {
      if (conflict) { return; }
      ensureSel();
      var texts = selectedTexts();
      if (!texts.length) { return; }
      var all = texts.every(function (t) { return t.parentNode.closest("mark"); });
      if (all) {
        texts.forEach(function (t) {
          var m = t.parentNode.closest("mark");
          if (!m) { return; }
          while (m.firstChild) { m.parentNode.insertBefore(m.firstChild, m); }
          m.remove();
        });
        selectNodes(texts[0], texts[texts.length - 1]);
      } else {
        wrapTexts(texts.filter(function (t) { return !t.parentNode.closest("mark"); }), function () { return mk("mark", { "class": "j-hl" }); }, false);
      }
      changed();
    }
    function setAlign(value) {
      if (conflict) { return; }
      ensureSel();
      selBlocks().forEach(function (b) { if (value === "left") { b.removeAttribute("data-align"); } else { b.setAttribute("data-align", value); } });
      changed();
    }
    function stepIndent(by) {
      if (conflict) { return; }
      ensureSel();
      selBlocks().forEach(function (b) {
        var n = Math.max(0, Math.min(3, (parseInt(b.getAttribute("data-indent"), 10) || 0) + by));
        if (n) { b.setAttribute("data-indent", String(n)); } else { b.removeAttribute("data-indent"); }
      });
      changed();
    }
    function selectedItems() {
      var r = currentRange();
      return r ? Array.prototype.filter.call(bodyEl.querySelectorAll("li"), function (li) { return r.intersectsNode(li); }) : [];
    }
    function toggleCheck() {
      if (conflict) { return; }
      ensureSel();
      var items = selectedItems();
      if (!items.length || closest(/^OL$/)) { exec("insertUnorderedList"); items = selectedItems(); }
      var on = !items.every(function (li) { return li.hasAttribute("data-check"); });
      items.forEach(function (li) { if (on) { if (!li.hasAttribute("data-check")) { li.setAttribute("data-check", "0"); } } else { li.removeAttribute("data-check"); } });
      changed();
    }
    function toggleTick(li) { li.setAttribute("data-check", li.getAttribute("data-check") === "1" ? "0" : "1"); changed(); }

    // Tables: the first row is the header (Markdown has no table without one).
    function makeCell(tag) { var c = mk(tag); c.appendChild(mk("br")); return c; }
    function makeRow(cols, tag) { var r = mk("tr"); for (var i = 0; i < cols; i++) { r.appendChild(makeCell(tag)); } return r; }
    function cellInfo() {
      var c = closest(/^(TD|TH)$/);
      return c ? { cell: c, row: c.parentNode, table: c.closest("table") } : null;
    }
    function insertTable() {
      if (conflict) { return; }
      ensureSel();
      var r = currentRange(), at = r ? topOf(r.endContainer, r.endOffset) : null;
      var t = mk("table"), head = mk("thead"), body = mk("tbody");
      head.appendChild(makeRow(3, "th")); body.appendChild(makeRow(3, "td")); body.appendChild(makeRow(3, "td"));
      t.appendChild(head); t.appendChild(body);
      if (at && at.nodeName === "P" && !at.textContent.trim() && !at.querySelector("img")) { bodyEl.replaceChild(t, at); }
      else if (at) { bodyEl.insertBefore(t, at.nextSibling); }
      else { bodyEl.appendChild(t); }
      if (!t.nextElementSibling) { var p = mk("p"); p.appendChild(mk("br")); bodyEl.appendChild(p); }
      caretIn(head.firstChild.firstChild, false);
      changed();
    }
    function tableOp(op) {
      return function () {
        if (conflict) { return; }
        ensureSel();
        var info = cellInfo();
        if (!info) { return; }
        var t = info.table, row = info.row, idx = info.cell.cellIndex, rows = Array.prototype.slice.call(t.rows), cols = row.cells.length, next;
        if (op === "tabledel") { next = t.nextElementSibling || t.previousElementSibling; t.remove(); ensureBlock(); if (next) { caretIn(next, false); } }
        else if (op === "rowadd") {
          var nr = makeRow(cols, "td");
          if (row.parentNode.nodeName === "THEAD") {
            var tb = t.tBodies[0] || t.appendChild(mk("tbody"));
            tb.insertBefore(nr, tb.firstChild);
          } else { row.parentNode.insertBefore(nr, row.nextSibling); }
          caretIn(nr.cells[Math.min(idx, cols - 1)], false);
        } else if (op === "rowdel") {
          if (row.parentNode.nodeName === "THEAD") { return; }  // the header row stays; delete the table instead
          next = row.nextElementSibling || row.previousElementSibling || t.rows[0];
          var bodyOfRow = row.parentNode;
          row.remove();
          if (!bodyOfRow.rows.length) { bodyOfRow.remove(); }
          caretIn(next.cells[Math.min(idx, next.cells.length - 1)], false);
        } else if (op === "coladd") {
          rows.forEach(function (r) { r.insertBefore(makeCell(r.parentNode.nodeName === "THEAD" ? "th" : "td"), r.cells[idx] ? r.cells[idx].nextSibling : null); });
          caretIn(row.cells[idx + 1], false);
        } else if (op === "coldel") {
          if (cols < 2) { return; }  // the last column stays; delete the table instead
          rows.forEach(function (r) { if (r.cells[idx]) { r.cells[idx].remove(); } });
          caretIn(row.cells[Math.min(idx, row.cells.length - 1)], false);
        }
        changed();
      };
    }

    // Footnotes: a numbered mark in the text and a numbered paragraph at the end for the note. Numbers follow the order of the marks.
    function renumberNotes() {
      var map = {}, count = 0;
      Array.prototype.forEach.call(bodyEl.querySelectorAll("sup[data-fnref]"), function (n) {
        var old = n.getAttribute("data-fnref");
        if (!(old in map)) { map[old] = String(++count); }
        n.setAttribute("data-fnref", map[old]); n.textContent = map[old];
      });
      var defs = Array.prototype.slice.call(bodyEl.querySelectorAll("p[data-fndef]"));
      defs.forEach(function (p) {
        var old = p.getAttribute("data-fndef");
        if (!(old in map)) { map[old] = String(++count); }
        p.setAttribute("data-fndef", map[old]);
      });
      defs.sort(function (a, b) { return parseInt(a.getAttribute("data-fndef"), 10) - parseInt(b.getAttribute("data-fndef"), 10); })
        .forEach(function (p) { bodyEl.appendChild(p); });
    }
    function insertFootnote() {
      if (conflict) { return; }
      ensureSel();
      var r = currentRange();
      if (!r) { return; }
      var inDef = closest(/^P$/);
      if (inDef && inDef.hasAttribute("data-fndef")) { return; }  // not inside a note
      var big = 0;
      Array.prototype.forEach.call(bodyEl.querySelectorAll("sup[data-fnref], p[data-fndef]"), function (n) { big = Math.max(big, parseInt(n.getAttribute("data-fnref") || n.getAttribute("data-fndef"), 10) || 0); });
      var label = String(big + 1);
      var ref = mk("sup", { "data-fnref": label, contenteditable: "false" });
      ref.textContent = label;
      var rr = r.cloneRange(); rr.collapse(false); rr.insertNode(ref);
      var def = mk("p", { "data-fndef": label });
      def.appendChild(mk("br"));
      bodyEl.appendChild(def);
      renumberNotes();
      caretIn(def, false);
      changed();
    }

    actions.strike = function () { exec("strikeThrough"); };
    actions.sup = function () { exec("superscript"); };
    actions.sub = function () { exec("subscript"); };
    actions.highlight = toggleHighlight;
    actions.color = function (btn) { var v = btn.dataset.value; spanAttr("data-color", COLORS.indexOf(v) >= 0 ? v : "")(); };
    actions.size = function (btn) { var v = btn.dataset.value; spanAttr("data-size", SIZES.indexOf(v) >= 0 ? v : "")(); };
    actions.align = function (btn) { setAlign(btn.dataset.value); };
    actions.indent = function () { stepIndent(1); };
    actions.outdent = function () { stepIndent(-1); };
    actions.check = toggleCheck;
    actions.table = insertTable;
    actions.rowadd = tableOp("rowadd"); actions.rowdel = tableOp("rowdel"); actions.coladd = tableOp("coladd"); actions.coldel = tableOp("coldel"); actions.tabledel = tableOp("tabledel");
    actions.footnote = insertFootnote;

    // ---- The More formatting overlay: opens under the "Aa" button, closes on Escape, an outside click, or after a choice. Keyboard: the button opens it
    // and moves to its first button; Tab walks the buttons; Escape returns to the "Aa" button.
    var moreBtn = $("[data-j-more]"), morePanel = $("[data-j-more-panel]");
    function setMore(open, back) {
      if (!moreBtn || !morePanel) { return; }
      if (open && detailsPanel && !detailsPanel.hidden) { setDetails(false); }
      morePanel.hidden = !open;
      moreBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open && back) { moreBtn.focus(); }
    }
    if (moreBtn && morePanel) {
      moreBtn.addEventListener("mousedown", function (e) { e.preventDefault(); });  // the text keeps its selection while the menu opens
      moreBtn.addEventListener("click", function (e) {
        var open = morePanel.hidden;
        setMore(open);
        if (open && e.detail === 0) { var first = morePanel.querySelector("button"); if (first) { first.focus(); } }  // opened from the keyboard
      });
      document.addEventListener("click", function (e) {
        if (morePanel.hidden || morePanel.contains(e.target) || moreBtn.contains(e.target)) { return; }
        setMore(false);
      });
      document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !morePanel.hidden) { e.stopPropagation(); setMore(false, true); } }, true);
      morePanel.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("[data-fmt]")) { setMore(false); } });
      morePanel.addEventListener("focusout", function (e) { if (e.relatedTarget && !morePanel.contains(e.relatedTarget) && e.relatedTarget !== moreBtn) { setMore(false); } });
    }
    // Ticking a check box (a click left of the item), Ctrl+Enter in an item, and Tab between table cells.
    bodyEl.addEventListener("click", function (e) {
      var li = e.target.closest && e.target.closest("li[data-check]");
      if (li && !conflict && e.clientX < li.getBoundingClientRect().left) { e.preventDefault(); toggleTick(li); }
    });
    bodyEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        var li = closest(/^LI$/);
        if (li && li.hasAttribute("data-check")) { e.preventDefault(); toggleTick(li); }
        return;
      }
      if (e.key !== "Tab" || e.ctrlKey || e.metaKey || e.altKey) { return; }
      var info = cellInfo();
      if (!info) { return; }
      var cells = Array.prototype.slice.call(info.table.querySelectorAll("th, td")), at = cells.indexOf(info.cell), to = cells[at + (e.shiftKey ? -1 : 1)];
      if (to) { e.preventDefault(); caretIn(to, false); }  // at the first or last cell Tab leaves the text as usual
    });

    root.addEventListener("mousedown", function (e) { if (e.target.closest && e.target.closest("[data-fmt]")) { e.preventDefault(); } });
    root.addEventListener("click", function (e) {
      var btn = e.target.closest && e.target.closest("[data-fmt]");
      if (btn && actions[btn.dataset.fmt]) { e.preventDefault(); actions[btn.dataset.fmt](btn); }
    });
    $("[data-j-link-ok]").addEventListener("click", function () {
      var raw = linkUrl.value.trim();
      if (!raw) { restoreRange(); if (closest(/^A$/)) { exec("unlink"); } closeLink(); return; }
      var u = safeUrl(raw);
      if (!u) { linkUrl.setCustomValidity("Use a web address that starts with http:// or https://"); linkUrl.reportValidity(); linkUrl.setCustomValidity(""); return; }
      applyLink(u); closeLink();
    });
    $("[data-j-link-cancel]").addEventListener("click", closeLink);
    linkUrl.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); $("[data-j-link-ok]").click(); } if (e.key === "Escape") { e.stopPropagation(); closeLink(); } });
    bodyEl.addEventListener("keydown", function (e) {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) { return; }
      var name = { KeyB: "bold", KeyI: "italic", KeyU: "underline" }[e.code];
      if (name) { e.preventDefault(); actions[name](); }
    });

    // ---- Paste and drop: whatever comes in is read as HTML or text, cleaned to the Markdown subset (journal-md.js: no images, fonts, colours,
    // styles or scripts; links only http, https or mailto) and inserted as nodes built from that Markdown.
    function insertMarkdown(md) {
      if (!md.trim()) { return; }
      var box = document.createElement("div");
      box.appendChild(JournalMd.markdownToFragment(md));
      var one = box.children.length === 1 && box.firstChild.nodeName === "P" && !box.firstChild.attributes.length;
      exec("insertHTML", one ? box.firstChild.innerHTML : box.innerHTML);  // serialised from nodes built above, never from the pasted markup
    }
    function markdownFrom(dt) {
      var html = dt.getData("text/html") || "", text = dt.getData("text/plain") || "";
      var md = html ? JournalMd.htmlToMarkdown(html) : "";
      return md.trim() ? md : JournalMd.textToMarkdown(text);
    }
    bodyEl.addEventListener("paste", function (e) {
      var dt = e.clipboardData || window.clipboardData;
      if (!dt) { return; }
      e.preventDefault();
      if (conflict) { return; }
      var text = (dt.getData("text/plain") || "").trim(), sel = window.getSelection();
      if (sel.rangeCount && !sel.isCollapsed && safeUrl(text)) { linkRange = null; exec("createLink", text); return; }  // a web address pasted over selected words makes a link
      insertMarkdown(markdownFrom(dt));
    });
    var draggingInside = false;
    bodyEl.addEventListener("dragstart", function () { draggingInside = true; });
    bodyEl.addEventListener("dragend", function () { draggingInside = false; });
    bodyEl.addEventListener("drop", function (e) {
      if (draggingInside) { draggingInside = false; return; }  // moving text inside the box: the browser does it
      e.preventDefault();
      if (conflict || !e.dataTransfer) { return; }
      var range = null;
      if (document.caretRangeFromPoint) { range = document.caretRangeFromPoint(e.clientX, e.clientY); }
      else if (document.caretPositionFromPoint) {
        var pos = document.caretPositionFromPoint(e.clientX, e.clientY);
        if (pos) { range = document.createRange(); range.setStart(pos.offsetNode, pos.offset); range.collapse(true); }
      }
      if (range && bodyEl.contains(range.startContainer)) { var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range); }
      insertMarkdown(markdownFrom(e.dataTransfer));
    });

    // ---- Focus mode
    var focusBtn = $("[data-j-focus]");
    function setFocus(on) { document.body.classList.toggle("j-focus", on); focusBtn.setAttribute("aria-pressed", on ? "true" : "false"); if (on) { bodyEl.focus(); } }
    focusBtn.addEventListener("click", function () { setFocus(!document.body.classList.contains("j-focus")); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && document.body.classList.contains("j-focus")) { setFocus(false); } });

    // ---- Tags
    function addChip(name) {
      name = (name || "").replace(/[,\s]+/g, " ").trim().slice(0, 40);
      if (!name) { return false; }
      var key = name.toLowerCase(), have = tagList().some(function (t) { return t.toLowerCase() === key; });
      if (have) { return false; }
      var chip = document.createElement("span");
      chip.className = "j-tag"; chip.setAttribute("data-tag", name);
      chip.appendChild(document.createTextNode(name + " "));
      var x = document.createElement("button");
      x.type = "button"; x.className = "j-x"; x.setAttribute("aria-label", "Remove tag " + name); x.textContent = "\u00d7";
      chip.appendChild(x);
      chips.appendChild(chip); chips.appendChild(document.createTextNode(" "));
      return true;
    }
    function commitTag(name) { if (addChip(name)) { schedule(); } tagInput.value = ""; tagPop.hidden = true; }
    chips.addEventListener("click", function (e) {
      var x = e.target.closest && e.target.closest(".j-x");
      if (x) { x.parentNode.remove(); schedule(); }
    });
    tagInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === ",") { e.preventDefault(); commitTag(tagInput.value); }
      else if (e.key === "Backspace" && !tagInput.value) { var all = chips.querySelectorAll("[data-tag]"); if (all.length) { all[all.length - 1].remove(); schedule(); } }
      else if (e.key === "Escape") { tagPop.hidden = true; }
    });
    tagInput.addEventListener("blur", function () { setTimeout(function () { if (tagInput.value.trim()) { commitTag(tagInput.value); } tagPop.hidden = true; }, 150); });
    var tagTimer = null;
    tagInput.addEventListener("input", function () {
      clearTimeout(tagTimer);
      var q = tagInput.value.trim();
      tagTimer = setTimeout(function () {
        fetch(root.dataset.tagsUrl + "?q=" + encodeURIComponent(q), { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
          tagPop.textContent = "";
          if (!j) { tagPop.hidden = true; return; }
          var shown = 0;
          j.tags.forEach(function (name) {
            if (tagList().some(function (t) { return t.toLowerCase() === name.toLowerCase(); })) { return; }
            var b = document.createElement("button"); b.type = "button"; b.className = "opt";
            b.textContent = name; b.addEventListener("mousedown", function (ev) { ev.preventDefault(); commitTag(name); });
            tagPop.appendChild(b); shown++;
          });
          if (q && !j.tags.some(function (t) { return t.toLowerCase() === q.toLowerCase(); })) {
            var c = document.createElement("button"); c.type = "button"; c.className = "opt";
            c.textContent = "Create tag \u201c" + q + "\u201d"; c.addEventListener("mousedown", function (ev) { ev.preventDefault(); commitTag(q); });
            tagPop.appendChild(c); shown++;
          }
          tagPop.hidden = !shown;
        }, function () { tagPop.hidden = true; });
      }, 150);
    });

    // ---- Location suggestions (a datalist fed by earlier locations)
    var list = document.getElementById("j-locations"), locTimer = null;
    locEl.addEventListener("input", function () {
      clearTimeout(locTimer);
      locTimer = setTimeout(function () {
        fetch(root.dataset.locationsUrl + "?q=" + encodeURIComponent(locEl.value.trim()), { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
          if (!j || !list) { return; }
          list.textContent = "";
          j.locations.forEach(function (name) { var o = document.createElement("option"); o.value = name; list.appendChild(o); });
        }, function () {});
      }, 200);
    });
  }
})();
