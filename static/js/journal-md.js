// Journal: converters between the rich text editor and the Markdown the journal stores. Plain JavaScript, no build step.
// The rules are the same as journal/mdhtml.py (HTML to Markdown) and journal/markdown.py (Markdown to HTML); keep the three in step.
// Kept: paragraphs and line breaks, headings 1-3, bullet and numbered lists, checklist items (data-check), quotes, divider, tables (first row is the
// header), footnotes (sup data-fnref and p data-fndef), bold, italic, underline (stored as literal <u>..</u>), strikethrough (~~..~~), highlight
// (<mark>), superscript, subscript, a colour from a fixed list and a size (small, large) from <span data-color> / <span data-size>, links (http,
// https, mailto only), and per block an alignment (center, right, justify) and indent (1-3) written on a marker line above it.
// Everything else (images, fonts, other colours, classes, scripts, styles) is dropped.
// Nothing here assigns untrusted HTML to innerHTML: pasted HTML is parsed inertly (DOMParser), read into runs of text, written as Markdown, and
// the editor's nodes are built from that Markdown with createElement / textContent.
// API (window.JournalMd): htmlToMarkdown(htmlString), domToMarkdown(element), textToMarkdown(text), markdownToFragment(markdown), safeUrl(url),
// COLORS, SIZES.
(function () {
  "use strict";

  var OPEN = "\u0001", CLOSE = "\u0002";  // stand-ins for an opening and a closing "*" while a line is built
  var REF_OPEN = "\ue100", REF_CLOSE = "\ue101";  // stand-ins for "[^" and "]" around a footnote number while a line is built
  var LEVELS = ["x", "v", "m", "s", "u", "b", "i"];  // outermost first: colour/size span, sup/sub, highlight, strike, underline, bold, italic
  var COLORS = ["red", "amber", "green", "blue", "grey"], SIZES = ["small", "large"], ALIGNS = ["center", "right", "justify"], MAX_INDENT = 3;
  var DROP = {};
  ("script style head title template meta link noscript img svg iframe object embed video audio canvas button input select textarea map math picture frame frameset applet base param source track")
    .split(" ").forEach(function (t) { DROP[t] = 1; });
  var BLOCK = {};
  ("p div li ul ol h1 h2 h3 h4 h5 h6 blockquote pre table tr td th section article header footer main aside nav figure figcaption dl dt dd address hgroup caption thead tbody tfoot center")
    .split(" ").forEach(function (t) { BLOCK[t] = 1; });

  function safeUrl(u) { return /^(https?|mailto):[^\x00-\x20\x7f]+$/i.test(u || "") ? u : ""; }
  function kids(node) { return Array.prototype.slice.call(node.childNodes); }
  function isDigits(v) { return /^\d{1,3}$/.test(v || ""); }

  // ---- DOM (or pasted HTML) to Markdown
  // The marks an element stands for, as [kind, value] pairs (value null removes an outer mark): b i u s (strike) m (highlight) v ("sup"/"sub") c (colour) z (size).
  function marksOf(el, tag) {
    var out = [], v;
    if (tag === "b" || tag === "strong") { out.push(["b", 1]); }
    else if (tag === "i" || tag === "em") { out.push(["i", 1]); }
    else if (tag === "u") { out.push(["u", 1]); }
    else if (tag === "s" || tag === "strike" || tag === "del") { out.push(["s", 1]); }
    else if (tag === "mark") { out.push(["m", 1]); }
    else if (tag === "sup" || tag === "sub") { out.push(["v", tag]); }
    else if (tag === "span") {
      if (el.hasAttribute("data-color")) { v = el.getAttribute("data-color").trim().toLowerCase(); out.push(["c", COLORS.indexOf(v) >= 0 ? v : null]); }
      if (el.hasAttribute("data-size")) { v = el.getAttribute("data-size").trim().toLowerCase(); out.push(["z", SIZES.indexOf(v) >= 0 ? v : null]); }
    }
    var style = el.getAttribute("style") || "";
    if (style && !/^h[1-6]$/.test(tag)) {
      if (/font-weight\s*:\s*(bold|bolder|[6-9]00)/i.test(style)) { out.push(["b", 1]); }
      if (/font-style\s*:\s*(italic|oblique)/i.test(style)) { out.push(["i", 1]); }
      if (/text-decoration[a-z-]*\s*:[^;]*underline/i.test(style)) { out.push(["u", 1]); }
      if (/text-decoration[a-z-]*\s*:[^;]*line-through/i.test(style)) { out.push(["s", 1]); }
      if (/vertical-align\s*:\s*super/i.test(style)) { out.push(["v", "sup"]); }
      else if (/vertical-align\s*:\s*sub/i.test(style)) { out.push(["v", "sub"]); }
    }
    return out;
  }
  function merge(marks, changes) {
    var o = {}, k;
    for (k in marks) { o[k] = marks[k]; }
    changes.forEach(function (c) { if (c[1] === null) { delete o[c[0]]; } else { o[c[0]] = c[1]; } });
    return o;
  }
  // "left", "center", "right" or "justify" from data-align, align or text-align; null when the element says nothing
  function alignOf(el, tag) {
    var v = el.getAttribute("data-align") || el.getAttribute("align") || "", m;
    if (!v) { m = /text-align\s*:\s*([a-z]+)/i.exec(el.getAttribute("style") || ""); v = m ? m[1] : ""; }
    v = v.trim().toLowerCase();
    if (ALIGNS.indexOf(v) >= 0) { return v; }
    if (v === "left" || v === "start") { return "left"; }
    return tag === "center" && !v ? "center" : null;
  }
  function indentOf(el) {
    var v = (el.getAttribute("data-indent") || "").trim();
    return /^[0-3]$/.test(v) ? parseInt(v, 10) : null;
  }
  function checkOf(el) { var v = el.getAttribute("data-check"); return v === "0" ? false : (v === "1" ? true : null); }

  function sameAttrs(a, b) { return a[0] === b[0] && a[1] === b[1]; }
  function joinLines(ls) {
    var out = [];
    ls.forEach(function (l) { if (out.length) { out.push({ t: " ", m: {}, h: null }); } l.forEach(function (r) { out.push(r); }); });
    return out;
  }
  function nonEmpty(ls) { return ls.filter(function (l) { return l.length; }); }
  // The runs of any block as one line (table cells hold one line)
  function blockRuns(b) {
    if (b.k === "p" || b.k === "quote") { return joinLines(nonEmpty(b.lines)); }
    if (b.k === "list") { return joinLines(b.items.map(function (it) { return it.runs; }).filter(function (r) { return r.length; })); }
    if (b.k === "table") {
      var cells = [];
      b.rows.forEach(function (row) { row.forEach(function (c) { if (c.length) { cells.push(c); } }); });
      return joinLines(cells);
    }
    if (b.k === "h" || b.k === "fn") { return b.runs; }
    return [];
  }

  function makeConv() {
    var blocks = [], lines = [[]], kind = "p", level = 0, list = null, quote = null, seq = 0;
    var align = null, indent = 0, check = null, fndef = null;

    function addText(text, marks, href) {
      text = text.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ue100\ue101]/g, "").replace(/[ \t\r\n\f\v\u00a0]+/g, " ");
      var line = lines[lines.length - 1];
      if ((!line.length || line[line.length - 1].t.slice(-1) === " ") && text.charAt(0) === " ") { text = text.slice(1); }
      if (text) { line.push({ t: text, m: marks, h: href }); }
    }
    function flush() {
      var ls = lines.map(function (line) {
        line = line.filter(function (r) { return r.t; });
        if (line.length) {
          line[0] = { t: line[0].t.replace(/^ +/, ""), m: line[0].m, h: line[0].h };
          var last = line[line.length - 1];
          line[line.length - 1] = { t: last.t.replace(/ +$/, ""), m: last.m, h: last.h };
          line = line.filter(function (r) { return r.t; });
        }
        return line;
      });
      lines = [[]];
      if (!ls.some(function (l) { return l.length; })) { return; }
      var groups, cur, last, attrs = [align, indent];
      if (quote !== null) {
        groups = []; cur = [];
        ls.forEach(function (l) { if (l.length) { cur.push(l); } else if (cur.length) { groups.push(cur); cur = []; } });
        if (cur.length) { groups.push(cur); }
        groups.forEach(function (g, k) {
          last = blocks[blocks.length - 1];
          if (k === 0 && last && last.k === "quote" && last.id === quote) { g.forEach(function (l) { last.lines.push(l); }); }
          else { blocks.push({ k: "quote", id: quote, lines: g, a: attrs }); }
        });
      } else if (kind === "h") {
        blocks.push({ k: "h", level: level, runs: joinLines(nonEmpty(ls)), a: attrs });
      } else if (kind === "li") {
        var item = { c: check, runs: joinLines(nonEmpty(ls)) };
        last = blocks[blocks.length - 1];
        if (last && last.k === "list" && last.id === list[0] && sameAttrs(last.a, attrs)) { last.items.push(item); }
        else { blocks.push({ k: "list", id: list[0], type: list[1], items: [item], a: attrs }); }
      } else if (fndef) {
        blocks.push({ k: "fn", n: fndef, runs: joinLines(nonEmpty(ls)) });
      } else {
        cur = [];
        ls.forEach(function (l) { if (l.length) { cur.push(l); } else if (cur.length) { blocks.push({ k: "p", lines: cur, a: attrs }); cur = []; } });
        if (cur.length) { blocks.push({ k: "p", lines: cur, a: attrs }); }
      }
    }
    // A block element, with its alignment, indent and footnote-definition number in force while its children are read.
    function block(node, tag, marks, href) {
      var saved = [align, indent, fndef], a, n, fn;
      if (quote === null) {
        a = alignOf(node, tag); n = indentOf(node);
        fn = (tag === "p" || tag === "div") ? (node.getAttribute("data-fndef") || "") : "";
        fn = isDigits(fn) ? fn : null;
        if (a !== null || n !== null || fn) { flush(); }
        if (a !== null) { align = a === "left" ? null : a; }
        if (n !== null) { indent = n; }
        if (fn) { fndef = fn; }
      }
      inBlock(node, tag, marks, href);
      align = saved[0]; indent = saved[1]; fndef = saved[2];
    }
    function inBlock(node, tag, marks, href) {
      var heading = /^h[1-6]$/.test(tag);
      if (tag === "ul" || tag === "ol" || tag === "blockquote" || (quote === null && (tag === "li" || heading))) {
        flush();
        var saved = [kind, level, list, quote, check];
        seq++;
        if (tag === "ul" || tag === "ol") { list = list || [seq, tag]; }  // a list inside a list item is flattened into the same list
        else if (tag === "blockquote") { quote = seq; }
        else if (tag === "li") { list = list || [seq, "ul"]; kind = "li"; check = checkOf(node); }
        else { kind = "h"; level = Math.min(parseInt(tag.charAt(1), 10), 3); }
        kids(node).forEach(function (c) { walk(c, marks, href); });
        flush();
        kind = saved[0]; level = saved[1]; list = saved[2]; quote = saved[3]; check = saved[4];
        return;
      }
      // other blocks (paragraph, div, table cell): a break; inside a heading, item or quote it only starts a new line
      var plain = kind === "p" && quote === null;
      if (plain) { flush(); } else if (lines[lines.length - 1].length) { lines.push([]); }
      kids(node).forEach(function (c) { walk(c, marks, href); });
      if (plain) { flush(); } else if (lines[lines.length - 1].length) { lines.push([]); }
    }
    // A table as one block: the first row is the header; every row is padded to the widest. Cells are read as one line each.
    function table(node, marks, href) {
      flush();
      var rows = [];
      function collect(parent) {
        kids(parent).forEach(function (c) {
          if (c.nodeType !== 1) { return; }
          var t = c.tagName.toLowerCase();
          if (t === "tr") { rows.push(kids(c).filter(function (x) { return x.nodeType === 1 && /^(td|th)$/i.test(x.tagName); }).map(function (x) { return cell(x, marks, href); })); }
          else if (t === "thead" || t === "tbody" || t === "tfoot") { collect(c); }
        });
      }
      collect(node);
      rows = rows.filter(function (r) { return r.length; });
      var width = rows.reduce(function (w, r) { return Math.max(w, r.length); }, 0);
      if (!width || !rows.some(function (r) { return r.some(function (c) { return c.length; }); })) { return; }
      rows = rows.map(function (r) { while (r.length < width) { r.push([]); } return r; });
      blocks.push({ k: "table", rows: rows });
    }
    function cell(node, marks, href) {
      var sub = makeConv(), inner = merge(marks, marksOf(node, node.tagName.toLowerCase()));
      kids(node).forEach(function (c) { sub.walk(c, inner, href); });
      sub.flush();
      return joinLines(sub.blocks.map(blockRuns).filter(function (r) { return r.length; }));
    }
    function walk(node, marks, href) {
      if (node.nodeType === 3) { addText(node.nodeValue, marks, href); return; }
      if (node.nodeType !== 1) { return; }
      var tag = node.tagName.toLowerCase();
      if (DROP[tag]) { return; }
      if (tag === "br") { lines.push([]); return; }
      if (tag === "hr") { flush(); blocks.push({ k: "hr" }); return; }
      if (tag === "table") { table(node, marks, href); return; }
      if (tag === "sup" && isDigits(node.getAttribute("data-fnref"))) {
        lines[lines.length - 1].push({ t: REF_OPEN + node.getAttribute("data-fnref") + REF_CLOSE, m: {}, h: null });
        return;
      }
      var inner = merge(marks, marksOf(node, tag));
      if (tag === "a" && !href) { href = safeUrl((node.getAttribute("href") || "").trim()) || null; }
      if (BLOCK[tag]) { block(node, tag, inner, href); return; }
      kids(node).forEach(function (c) { walk(c, inner, href); });
    }
    return { walk: walk, flush: flush, blocks: blocks };
  }
  function convert(root) {
    var conv = makeConv();
    kids(root).forEach(function (c) { conv.walk(c, {}, null); });
    conv.flush();
    return conv.blocks;
  }

  function esc(t, cell) {
    t = t.replace(/\\/g, "\\\\").replace(/\*/g, "\\*").replace(/\[/g, "\\[").replace(/\]/g, "\\]").replace(/~/g, "\\~");
    if (cell) { t = t.replace(/\|/g, "\\|"); }
    return t.replace(/<(?=\/?(?:u|mark|sup|sub|span)[\s>]|!--)/g, "\\<");
  }
  function encodeUrl(u) { return u.replace(/\\/g, "%5C").replace(/\*/g, "%2A").replace(/\(/g, "%28").replace(/\)/g, "%29").replace(/\|/g, "%7C"); }
  function wrap(key, val, inner) {
    var m = /^(\s*)([\s\S]*?)(\s*)$/.exec(inner), pair;
    if (!m[2]) { return inner; }
    if (key === "x") { pair = ["<span" + (val[0] ? ' data-color="' + val[0] + '"' : "") + (val[1] ? ' data-size="' + val[1] + '"' : "") + ">", "</span>"]; }
    else if (key === "v") { pair = ["<" + val + ">", "</" + val + ">"]; }
    else { pair = { m: ["<mark>", "</mark>"], s: ["~~", "~~"], u: ["<u>", "</u>"], b: [OPEN + OPEN, CLOSE + CLOSE], i: [OPEN, CLOSE] }[key]; }
    return m[1] + pair[0] + m[2] + pair[1] + m[3];
  }
  // The value of one mark kind on a run: a string that is equal for runs that share the mark, "" when the run does not have it.
  function val(run, key) {
    if (key === "x") { return run.m.c || run.m.z ? [run.m.c || "", run.m.z || ""].join("|") : ""; }
    return run.m[key] ? String(run.m[key]) : "";
  }
  function marked(runs, level, cell) {
    if (level === LEVELS.length) { return runs.map(function (r) { return esc(r.t, cell); }).join(""); }
    var key = LEVELS[level], out = [], i = 0, j, v, inner;
    while (i < runs.length) {
      v = val(runs[i], key); j = i;
      while (j < runs.length && val(runs[j], key) === v) { j++; }
      inner = marked(runs.slice(i, j), level + 1, cell);
      out.push(v ? wrap(key, key === "x" ? v.split("|") : v, inner) : inner);
      i = j;
    }
    return out.join("");
  }
  function line(runs, cell) {
    var out = [], i = 0, j, href, inner;
    while (i < runs.length) {
      href = runs[i].h; j = i;
      while (j < runs.length && runs[j].h === href) { j++; }
      inner = marked(runs.slice(i, j), 0, cell);
      out.push(href && inner.trim() ? "[" + inner + "](" + encodeUrl(href) + ")" : inner);
      i = j;
    }
    // A closing "*" straight into an opening "*" (bold then italic with no space) would read wrongly: a zero-width space goes between them.
    return out.join("").split(CLOSE + OPEN).join(CLOSE + "\u200b" + OPEN).split(OPEN).join("*").split(CLOSE).join("*")
      .replace(new RegExp(REF_OPEN + "(\\d{1,3})" + REF_CLOSE, "g"), "[^$1]");
  }
  function paragraphLine(t) {
    if (/^-{3,}\s*$/.test(t) || /^[-+]\s/.test(t) || /^#{1,6}\s/.test(t) || t.charAt(0) === ">" || t.charAt(0) === "|") { return "\\" + t; }
    return t.replace(/^(\d+)([.)])(\s)/, "$1\\$2$3");
  }
  // The line above a block that holds its alignment and indent, or "" when it has neither.
  function marker(a) {
    var parts = (a[0] ? ["align:" + a[0]] : []).concat(a[1] ? ["indent:" + a[1]] : []);
    return parts.length ? "<!-- " + parts.join(" ") + " -->\n" : "";
  }
  function write(b) {
    var items, rows, out;
    if (b.k === "hr") { return "---"; }
    if (b.k === "h") { return marker(b.a) + new Array(b.level + 1).join("#") + " " + line(b.runs); }
    if (b.k === "fn") { return "[^" + b.n + "]: " + line(b.runs); }
    if (b.k === "table") {
      rows = b.rows.map(function (row) { return row.map(function (c) { return line(c, true); }); });
      out = rows.map(function (row) { return "| " + row.join(" | ") + " |"; });
      out.splice(1, 0, "| " + rows[0].map(function () { return "---"; }).join(" | ") + " |");
      return out.join("\n");
    }
    if (b.k === "list") {
      items = b.items.map(function (it) { return { c: it.c, x: line(it.runs) }; }).filter(function (it) { return it.x.trim(); });
      if (!items.length) { return ""; }
      return marker(b.a) + items.map(function (it, n) {
        return b.type === "ol" ? (n + 1) + ". " + it.x : "- " + (it.c === null ? "" : it.c ? "[x] " : "[ ] ") + it.x;
      }).join("\n");
    }
    if (b.k === "quote") { return marker(b.a) + b.lines.map(function (l) { return "> " + line(l); }).join("\n"); }
    return marker(b.a) + b.lines.map(function (l) { return paragraphLine(line(l)); }).join("\n");
  }

  function domToMarkdown(el) { return convert(el).map(write).filter(function (p) { return p.trim(); }).join("\n\n"); }
  function htmlToMarkdown(html) { return domToMarkdown(new DOMParser().parseFromString(html || "", "text/html").body); }
  function textToMarkdown(text) {
    return (text || "").replace(/\r\n?/g, "\n").split(/\n\s*\n/).map(function (para) {
      return para.split("\n").map(function (l) { return l.replace(/[ \t\u00a0]+/g, " ").trim(); }).filter(Boolean).map(function (l) { return paragraphLine(esc(l)); }).join("\n");
    }).filter(Boolean).join("\n\n");
  }

  // ---- Markdown to DOM nodes (the same reading as journal/markdown.py)
  var STANDIN = /[\ue000-\ue07f]/g;
  function protect(t) { return (t || "").replace(STANDIN, "").replace(/\\([\\*\[\]<#>+\-.)~|])/g, function (m, c) { return String.fromCharCode(0xE000 + c.charCodeAt(0)); }); }
  function restore(t) { return t.replace(STANDIN, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xE000); }); }
  // groups: 1 footnote number; 2 label, 3 address; 4 bold; 5 italic; 6 strike; 7 underline; 8 highlight; 9 sup; 10 sub; 11 colour, 12 size, 13 span text
  var TOKEN = "\\[\\^(\\d{1,3})\\]"
    + "|\\[([^\\]\\n]*)\\]\\(((?:[^()\\s]|\\([^()\\s]*\\))*)\\)"
    + "|\\*\\*([\\s\\S]+?)\\*\\*(?!\\*)"
    + "|\\*([\\s\\S]+?)\\*(?!\\*)"
    + "|~~([\\s\\S]+?)~~"
    + "|<u>([\\s\\S]+?)</u>"
    + "|<mark>([\\s\\S]+?)</mark>"
    + "|<sup>([\\s\\S]+?)</sup>"
    + "|<sub>([\\s\\S]+?)</sub>"
    + "|<span(?= data-)(?: data-color=\"(" + COLORS.join("|") + ")\")?(?: data-size=\"(" + SIZES.join("|") + ")\")?>([\\s\\S]+?)</span>";

  function inline(text, parent) {
    var re = new RegExp(TOKEN, "g"), pos = 0, m, node;
    function leaf(t) { if (t) { parent.appendChild(document.createTextNode(restore(t))); } }
    function wrapIn(name, content) { node = document.createElement(name); inline(content, node); parent.appendChild(node); return node; }
    while ((m = re.exec(text))) {
      leaf(text.slice(pos, m.index));
      pos = m.index + m[0].length;
      if (m[1] !== undefined) {
        node = document.createElement("sup");
        node.setAttribute("data-fnref", m[1]); node.setAttribute("contenteditable", "false"); node.textContent = m[1];
        parent.appendChild(node);
      } else if (m[3] !== undefined) {
        var good = safeUrl(restore(m[3]));
        if (good) {
          node = document.createElement("a");
          node.setAttribute("href", good); node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer");
          inline(m[2], node); parent.appendChild(node);
        } else { inline(m[2], parent); }  // an unsafe address is dropped: only the words stay
      }
      else if (m[4] !== undefined) { wrapIn("strong", m[4]); }
      else if (m[5] !== undefined) { wrapIn("em", m[5]); }
      else if (m[6] !== undefined) { wrapIn("s", m[6]); }
      else if (m[7] !== undefined) { wrapIn("u", m[7]); }
      else if (m[8] !== undefined) { wrapIn("mark", m[8]).className = "j-hl"; }
      else if (m[9] !== undefined) { wrapIn("sup", m[9]); }
      else if (m[10] !== undefined) { wrapIn("sub", m[10]); }
      else {
        node = wrapIn("span", m[13]);
        if (m[11]) { node.setAttribute("data-color", m[11]); }
        if (m[12]) { node.setAttribute("data-size", m[12]); }
      }
    }
    leaf(text.slice(pos));
  }
  function inlineLines(lines, parent) {
    lines.forEach(function (l, i) { if (i) { parent.appendChild(document.createElement("br")); } inline(protect(l), parent); });
  }
  // The cells of a table row (a line already passed through protect), or null when the line is not a row
  function cellsOf(prot) {
    var t = prot.trim();
    if (t.length < 2 || t.charAt(0) !== "|" || t.charAt(t.length - 1) !== "|") { return null; }
    return t.slice(1, -1).split("|").map(function (c) { return c.trim(); });
  }

  function markdownToFragment(markdown) {
    var frag = document.createDocumentFragment();
    var para = [], kind = null, items = [], quote = [], m, pending = [null, 0], paraAttrs = [null, 0], listAttrs = [null, 0], quoteAttrs = [null, 0];
    function el(name) { return document.createElement(name); }
    function takePending() { var got = pending; pending = [null, 0]; return got; }
    function setAttrs(node, a) {
      if (a[0]) { node.setAttribute("data-align", a[0]); }
      if (a[1]) { node.setAttribute("data-indent", String(a[1])); }
    }
    function flushPara() {
      if (para.length) { var p = el("p"); setAttrs(p, paraAttrs); inlineLines(para, p); frag.appendChild(p); para = []; }
    }
    function flushList() {
      if (kind) {
        var l = el(kind);
        setAttrs(l, listAttrs);
        items.forEach(function (it) {
          var li = el("li");
          if (it.c !== null) { li.setAttribute("data-check", it.c ? "1" : "0"); }
          inline(protect(it.t), li); l.appendChild(li);
        });
        frag.appendChild(l);
      }
      kind = null; items = [];
    }
    function flushQuote() {
      if (quote.length) { var q = el("blockquote"); setAttrs(q, quoteAttrs); inlineLines(quote, q); frag.appendChild(q); quote = []; }
    }
    function flushAll() { flushPara(); flushList(); flushQuote(); }
    function tableFrom(head, rows) {
      var t = el("table"), thead = el("thead"), tbody = el("tbody");
      function fill(row, tag, into) {
        var r = el("tr");
        row.forEach(function (c) { var cellEl = el(tag); inline(c, cellEl); r.appendChild(cellEl); });
        into.appendChild(r);
      }
      fill(head, "th", thead); t.appendChild(thead);
      rows.forEach(function (row) { fill(row, "td", tbody); });
      if (rows.length) { t.appendChild(tbody); }
      return t;
    }
    var all = (markdown || "").replace(/\r\n?/g, "\n").split("\n"), i = 0, n = all.length, ln, rule, row, rows, spec, a, d, t;
    while (i < n) {
      ln = all[i]; i++;
      if (!ln.trim()) { flushAll(); continue; }
      if ((m = /^\s{0,3}<!--\s*((?:(?:align:(?:left|center|right|justify)|indent:[1-3])\s*){1,2})-->\s*$/.exec(ln))) {
        flushAll();
        spec = m[1]; a = /align:(\w+)/.exec(spec); d = /indent:(\d)/.exec(spec);
        pending = [a && ALIGNS.indexOf(a[1]) >= 0 ? a[1] : null, d ? parseInt(d[1], 10) : 0];
        continue;
      }
      if (/^\s{0,3}-{3,}\s*$/.test(ln)) { flushAll(); takePending(); frag.appendChild(el("hr")); continue; }
      if ((m = /^\[\^(\d{1,3})\]:[ \t]*(.*)$/.exec(ln))) {
        flushAll(); takePending();
        t = el("p"); t.setAttribute("data-fndef", m[1]); inline(protect(m[2]), t); frag.appendChild(t);
        continue;
      }
      var head = cellsOf(protect(ln));
      if (head !== null && i < n) {
        rule = cellsOf(protect(all[i]));
        if (rule !== null && rule.length === head.length && rule.every(function (c) { return /^:?-+:?$/.test(c); })) {
          flushAll(); takePending();
          rows = []; i++;
          while (i < n) {
            row = cellsOf(protect(all[i]));
            if (row === null) { break; }
            while (row.length < head.length) { row.push(""); }
            rows.push(row.slice(0, head.length)); i++;
          }
          frag.appendChild(tableFrom(head, rows));
          continue;
        }
      }
      if ((m = /^(#{1,6})\s+(.*)$/.exec(ln))) {
        flushAll();
        var h = el("h" + Math.min(m[1].length, 3)); setAttrs(h, takePending()); inline(protect(m[2]), h); frag.appendChild(h); continue;
      }
      if ((m = /^\s{0,3}>\s?(.*)$/.exec(ln))) {
        flushPara(); flushList();
        if (!quote.length) { quoteAttrs = takePending(); }
        quote.push(m[1]); continue;
      }
      if ((m = /^\s{0,3}[-*+]\s+(.*)$/.exec(ln))) {
        flushPara(); flushQuote();
        if (kind !== "ul") { flushList(); kind = "ul"; listAttrs = takePending(); }
        t = /^\[([ xX])\](?:\s+([\s\S]*))?$/.exec(m[1]);
        items.push(t ? { c: t[1] !== " ", t: t[2] || "" } : { c: null, t: m[1] });
        continue;
      }
      if ((m = /^\s{0,3}\d+[.)]\s+(.*)$/.exec(ln))) {
        flushPara(); flushQuote();
        if (kind !== "ol") { flushList(); kind = "ol"; listAttrs = takePending(); }
        items.push({ c: null, t: m[1] }); continue;
      }
      flushList(); flushQuote();
      if (!para.length) { paraAttrs = takePending(); }
      para.push(ln.replace(/\s+$/, ""));
    }
    flushAll();
    return frag;
  }

  window.JournalMd = { htmlToMarkdown: htmlToMarkdown, domToMarkdown: domToMarkdown, textToMarkdown: textToMarkdown, markdownToFragment: markdownToFragment, safeUrl: safeUrl, COLORS: COLORS, SIZES: SIZES };
})();
