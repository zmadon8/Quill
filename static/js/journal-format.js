// Journal editor: the extra formats (alignment, indent, colour, size, highlight, checklists, tables, footnotes). Loaded by journal-editor.js
// when an editor opens for writing, so read-only pages never download it. It adds its buttons to the editor's `actions` and its key and click handlers.
(function () {
  "use strict";
  window.JournalFormat = function (api) {
    var bodyEl = api.bodyEl, root = api.root, actions = api.actions, changed = api.changed, closest = api.closest, currentRange = api.currentRange;
    var ensureBlock = api.ensureBlock, ensureSel = api.ensureSel, exec = api.exec, selBlocks = api.selBlocks, topOf = api.topOf;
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
      api.setRange(r.cloneRange());
    }
    function caretIn(node, atEnd) {
      var r = document.createRange(), sel = window.getSelection();
      r.selectNodeContents(node); r.collapse(!atEnd);
      sel.removeAllRanges(); sel.addRange(r);
      api.setRange(r.cloneRange());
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
        if (api.conflict()) { return; }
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
      if (api.conflict()) { return; }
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
      if (api.conflict()) { return; }
      ensureSel();
      selBlocks().forEach(function (b) { if (value === "left") { b.removeAttribute("data-align"); } else { b.setAttribute("data-align", value); } });
      changed();
    }
    function stepIndent(by) {
      if (api.conflict()) { return; }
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
      if (api.conflict()) { return; }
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
      if (api.conflict()) { return; }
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
        if (api.conflict()) { return; }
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
      if (api.conflict()) { return; }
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
    // Ticking a check box (a click left of the item), Ctrl+Enter in an item, and Tab between table cells.
    bodyEl.addEventListener("click", function (e) {
      var li = e.target.closest && e.target.closest("li[data-check]");
      if (li && !api.conflict() && e.clientX < li.getBoundingClientRect().left) { e.preventDefault(); toggleTick(li); }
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

  };
})();
