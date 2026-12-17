// Journal: lock timer, tab lock, shortcuts and the entry editor (autosave, formatting toolbar, tags, locations, focus mode).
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
    var from = btn.dataset.copyFrom && document.querySelector(btn.dataset.copyFrom);
    if (from) {
      var title = btn.dataset.copyTitle || "";
      copyRich(from.innerHTML, (title ? title + "\n\n" : "") + (from.innerText || from.textContent)).then(done);
      return;
    }
    var root = btn.closest("[data-j-editor]");
    if (!root) { return; }
    post(root.dataset.renderUrl, { title: root.querySelector("[data-j-title]").value, body: root.querySelector("[data-j-body]").value })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(r); })
      .then(function (j) { return copyRich(j.html, j.text); }).then(done, function () { done(false); });
  });

  var ed = document.querySelector("[data-j-editor]");
  if (ed) { initEditor(ed); }

  function initEditor(root) {
    var $ = function (sel) { return root.querySelector(sel); };
    var titleEl = $("[data-j-title]"), bodyEl = $("[data-j-body]"), locEl = $("[data-j-location]"), dateEl = $("[data-j-date]");
    var folderEl = $("[data-j-folder]"), pinEl = $("[data-j-pinned]");  // Library items only (no date)
    var chips = $("[data-j-chips]"), tagInput = $("[data-j-tag-input]"), tagPop = $("[data-j-tag-pop]");
    var stateEl = $("[data-j-state]"), readEl = $("[data-j-read]"), readNote = $("[data-j-read-note]");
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
      var p = { id: id || null, base: base, date: dateEl ? dateEl.value : "", new: isNew && !id, title: titleEl.value, body: bodyEl.value, location: locEl.value, tags: tagList() };
      if (folderEl) { p.folder = folderEl.value; }
      if (pinEl) { p.pinned = pinEl.checked; }
      return p;
    }
    function blank(p) { return !p.title.trim() && !p.body.trim() && !p.location.trim() && !p.tags.length; }  // a folder or pin alone does not create a row
    function setState(kind, text) {
      stateEl.className = "j-state" + (kind ? " " + kind : "");
      stateEl.textContent = text;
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
      var words = bodyEl.value.trim() ? bodyEl.value.trim().split(/\s+/).length : 0;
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
        if (!res.ok) { setState("offline", "Not saved: " + ((res.j && res.j.error) || "try again")); return; }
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
          setState("offline", "Locked. Your text is kept on this device");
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
      [titleEl, bodyEl, locEl, tagInput].forEach(function (el) { el.readOnly = true; });
      [dateEl, folderEl, pinEl].forEach(function (el) { if (el) { el.disabled = true; } });
      setState("offline", "Changed on another device. Your text was kept in Version history. ");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = "Reload the latest";
      btn.addEventListener("click", function () { window.location.reload(); });
      stateEl.appendChild(btn);
    }
    window.addEventListener("online", flush);
    setInterval(function () { if (rev !== savedRev && !inflight) { flush(); } }, 20000);
    window.addEventListener("pagehide", function () { if (rev !== savedRev && !inflight && !conflict && (id || !blank(payload()))) { try { post(root.dataset.autosave, payload(), true); } catch (e) { /* the draft is on the device */ } } });

    // A draft kept on this device that is newer than the saved entry is put back and sent.
    var draft = load(draftKey);
    // It is sent with the revision it was written against (its own base, not the page's), so a draft older than the saved row is refused and kept
    // as a version instead of overwriting it.
    if (draft && draft.p && draft.ts > (parseInt(root.dataset.changed, 10) || 0)) {
      var p0 = payload(), d = draft.p;
      if (d.title !== p0.title || d.body !== p0.body || d.location !== p0.location || d.date !== p0.date || d.folder !== p0.folder || d.pinned !== p0.pinned || JSON.stringify(d.tags) !== JSON.stringify(p0.tags)) {
        if (typeof d.base === "number") { base = d.base; }
        titleEl.value = d.title; bodyEl.value = d.body; locEl.value = d.location; if (d.date && dateEl) { dateEl.value = d.date; }
        if (folderEl && d.folder !== undefined) { folderEl.value = d.folder; }
        if (pinEl && d.pinned !== undefined) { pinEl.checked = !!d.pinned; }
        chips.textContent = "";
        (d.tags || []).forEach(addChip);
        if (readEl) { readEl.hidden = true; if (readNote) { readNote.hidden = true; } bodyEl.hidden = false; }
        schedule();
        setState("offline", "Saved on this device, will sync");
      }
    }

    [titleEl, bodyEl, locEl].forEach(function (el) { el.addEventListener("input", schedule); });

    // The body has no inner scrollbar: it grows with its text (CSS makes it at least as tall as the window).
    function grow() {
      if (bodyEl.hidden) { return; }
      bodyEl.style.overflow = "hidden";
      bodyEl.style.height = "auto";
      bodyEl.style.height = bodyEl.scrollHeight + "px";
    }
    bodyEl.addEventListener("input", grow);
    window.addEventListener("resize", grow);
    window.addEventListener("load", grow);
    document.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("[data-j-focus]")) { setTimeout(grow, 0); } });
    grow();
    // Phone: size to the part of the screen that is visible while the on-screen keyboard is open.
    var vv = window.visualViewport;
    if (vv) {
      var fit = function () { document.documentElement.style.setProperty("--j-vh", vv.height + "px"); grow(); };
      vv.addEventListener("resize", fit);
      fit();
    }
    if (dateEl) { dateEl.addEventListener("change", schedule); }
    if (folderEl) { folderEl.addEventListener("change", schedule); }
    if (pinEl) { pinEl.addEventListener("change", schedule); }

    if (readEl) {
      var edit = function () { readEl.hidden = true; if (readNote) { readNote.hidden = true; } bodyEl.hidden = false; grow(); bodyEl.focus(); };
      readEl.addEventListener("click", function (e) { if (!e.target.closest || !e.target.closest("a")) { edit(); } });
      readEl.addEventListener("keydown", function (e) { if (e.key === "Enter") { edit(); } });
    } else {
      bodyEl.focus();
      bodyEl.setSelectionRange(bodyEl.value.length, bodyEl.value.length);
    }

    // ---- Formatting (Markdown marks inserted around the selection)
    function change(text, start, end, select) {
      if (conflict) { return; }
      bodyEl.setRangeText(text, start, end, select || "end");
      bodyEl.dispatchEvent(new Event("input", { bubbles: true }));
      bodyEl.focus();
    }
    function wrap(before, after, placeholder) {
      var s = bodyEl.selectionStart, e = bodyEl.selectionEnd, sel = bodyEl.value.slice(s, e);
      if (sel) {
        if (sel.slice(0, before.length) === before && sel.slice(-after.length) === after && sel.length >= before.length + after.length) {
          change(sel.slice(before.length, sel.length - after.length), s, e, "select");
        } else {
          change(before + sel + after, s, e, "select");
        }
      } else {
        change(before + placeholder + after, s, e);
        bodyEl.setSelectionRange(s + before.length, s + before.length + placeholder.length);
      }
    }
    function lines(prefixFn, undoRe) {
      var v = bodyEl.value, s = bodyEl.selectionStart, e = bodyEl.selectionEnd;
      var a = v.lastIndexOf("\n", s - 1) + 1;
      var b = v.indexOf("\n", e); if (b < 0) { b = v.length; }
      var chunk = v.slice(a, b).split("\n");
      var all = chunk.every(function (l) { return undoRe.test(l); });
      var out = chunk.map(function (l, i) { return all ? l.replace(undoRe, "") : prefixFn(l, i); });
      change(out.join("\n"), a, b, "select");
    }
    var linkPop = $("[data-j-link-pop]"), linkUrl = $("[data-j-link-url]"), linkSel = null;
    function safeUrl(u) { return /^(https?:\/\/|mailto:)\S+$/i.test(u) ? u : ""; }
    function closeLink() { linkPop.hidden = true; linkUrl.value = ""; bodyEl.focus(); }
    function applyLink(url) {
      var s = linkSel ? linkSel[0] : bodyEl.selectionStart, e = linkSel ? linkSel[1] : bodyEl.selectionEnd;
      var text = bodyEl.value.slice(s, e) || url;
      change("[" + text.replace(/[\[\]]/g, "") + "](" + url + ")", s, e);
    }
    var actions = {
      bold: function () { wrap("**", "**", "bold"); },
      italic: function () { wrap("*", "*", "italic"); },
      underline: function () { wrap("<u>", "</u>", "underlined"); },
      heading: function () { lines(function (l) { return "## " + l; }, /^#{1,3}\s+/); },
      bullet: function () { lines(function (l) { return "- " + l; }, /^[-*+]\s+/); },
      number: function () { lines(function (l, i) { return (i + 1) + ". " + l; }, /^\d+[.)]\s+/); },
      quote: function () { lines(function (l) { return "> " + l; }, /^>\s?/); },
      rule: function () { var s = bodyEl.selectionStart; var v = bodyEl.value; var pre = s && v.charAt(s - 1) !== "\n" ? "\n\n" : ""; change(pre + "---\n\n", s, bodyEl.selectionEnd); },
      link: function () { linkSel = [bodyEl.selectionStart, bodyEl.selectionEnd]; linkPop.hidden = false; linkUrl.focus(); }
    };
    root.addEventListener("click", function (e) {
      var btn = e.target.closest && e.target.closest("[data-fmt]");
      if (btn && actions[btn.dataset.fmt]) { e.preventDefault(); actions[btn.dataset.fmt](); }
    });
    $("[data-j-link-ok]").addEventListener("click", function () {
      var u = safeUrl(linkUrl.value.trim());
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
    bodyEl.addEventListener("paste", function (e) {
      var text = ((e.clipboardData || window.clipboardData).getData("text") || "").trim();
      if (bodyEl.selectionStart !== bodyEl.selectionEnd && safeUrl(text)) { e.preventDefault(); linkSel = null; applyLink(text); }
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
