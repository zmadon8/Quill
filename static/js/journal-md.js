// Journal: converters between the rich text editor and the Markdown the journal stores. Plain JavaScript, no build step.
// The rules are the same as journal/mdhtml.py (HTML to Markdown) and journal/markdown.py (Markdown to HTML); keep the three in step.
// Kept: paragraphs and line breaks, headings 1-3, bullet and numbered lists, quotes, divider, bold, italic, underline (stored as literal <u>..</u>)
// and links (http, https, mailto only). Everything else (images, fonts, colours, classes, scripts, styles) is dropped.
// Nothing here assigns untrusted HTML to innerHTML: pasted HTML is parsed inertly (DOMParser), read into runs of text, written as Markdown, and
// the editor's nodes are built from that Markdown with createElement / textContent.
// API (window.JournalMd): htmlToMarkdown(htmlString), domToMarkdown(element), textToMarkdown(text), markdownToFragment(markdown), safeUrl(url).
(function () {
  "use strict";

  var OPEN = "\u0001", CLOSE = "\u0002";  // stand-ins for an opening and a closing "*" while a line is built
  var ORDER = ["u", "b", "i"];  // outermost first, so nesting always reads the same way
  var DROP = {};
  ("script style head title template meta link noscript img svg iframe object embed video audio canvas button input select textarea map math picture frame frameset applet base param source track")
    .split(" ").forEach(function (t) { DROP[t] = 1; });
  var BLOCK = {};
  ("p div li ul ol h1 h2 h3 h4 h5 h6 blockquote pre table tr td th section article header footer main aside nav figure figcaption dl dt dd address hgroup caption thead tbody tfoot center")
    .split(" ").forEach(function (t) { BLOCK[t] = 1; });

  function safeUrl(u) { return /^(https?|mailto):[^\x00-\x20\x7f]+$/i.test(u || "") ? u : ""; }

  // ---- DOM (or pasted HTML) to Markdown
  function marksOf(el, tag) {
    var m = {};
    if (tag === "b" || tag === "strong") { m.b = 1; } else if (tag === "i" || tag === "em") { m.i = 1; } else if (tag === "u") { m.u = 1; }
    var style = el.getAttribute("style") || "";
    if (style && !/^h[1-6]$/.test(tag)) {
      if (/font-weight\s*:\s*(bold|bolder|[6-9]00)/i.test(style)) { m.b = 1; }
      if (/font-style\s*:\s*(italic|oblique)/i.test(style)) { m.i = 1; }
      if (/text-decoration[a-z-]*\s*:[^;]*underline/i.test(style)) { m.u = 1; }
    }
    return m;
  }
  function merge(a, b) { var o = {}, k; for (k in a) { o[k] = 1; } for (k in b) { o[k] = 1; } return o; }

  function convert(root) {
    var blocks = [], lines = [[]], kind = "p", level = 0, list = null, quote = null, seq = 0;

    function addText(text, marks, href) {
      text = text.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, "").replace(/[ \t\r\n\f\v\u00a0]+/g, " ");
      var line = lines[lines.length - 1];
      if ((!line.length || line[line.length - 1].t.slice(-1) === " ") && text.charAt(0) === " ") { text = text.slice(1); }
      if (text) { line.push({ t: text, m: marks, h: href }); }
    }
    function join(ls) {
      var out = [];
      ls.forEach(function (l) { if (out.length) { out.push({ t: " ", m: {}, h: null }); } l.forEach(function (r) { out.push(r); }); });
      return out;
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
      var groups, cur, last;
      if (quote !== null) {
        groups = []; cur = [];
        ls.forEach(function (l) { if (l.length) { cur.push(l); } else if (cur.length) { groups.push(cur); cur = []; } });
        if (cur.length) { groups.push(cur); }
        groups.forEach(function (g, k) {
          last = blocks[blocks.length - 1];
          if (k === 0 && last && last.k === "quote" && last.id === quote) { g.forEach(function (l) { last.lines.push(l); }); }
          else { blocks.push({ k: "quote", id: quote, lines: g }); }
        });
      } else if (kind === "h") {
        blocks.push({ k: "h", level: level, runs: join(ls.filter(function (l) { return l.length; })) });
      } else if (kind === "li") {
        var item = join(ls.filter(function (l) { return l.length; }));
        last = blocks[blocks.length - 1];
        if (last && last.k === "list" && last.id === list[0]) { last.items.push(item); }
        else { blocks.push({ k: "list", id: list[0], type: list[1], items: [item] }); }
      } else {
        cur = [];
        ls.forEach(function (l) { if (l.length) { cur.push(l); } else if (cur.length) { blocks.push({ k: "p", lines: cur }); cur = []; } });
        if (cur.length) { blocks.push({ k: "p", lines: cur }); }
      }
    }
    function block(node, tag, marks, href) {
      var heading = /^h[1-6]$/.test(tag);
      if (tag === "ul" || tag === "ol" || tag === "blockquote" || (quote === null && (tag === "li" || heading))) {
        flush();
        var saved = [kind, level, list, quote];
        seq++;
        if (tag === "ul" || tag === "ol") { list = list || [seq, tag]; }  // a list inside a list item is flattened into the same list
        else if (tag === "blockquote") { quote = seq; }
        else if (tag === "li") { list = list || [seq, "ul"]; kind = "li"; }
        else { kind = "h"; level = Math.min(parseInt(tag.charAt(1), 10), 3); }
        Array.prototype.forEach.call(node.childNodes, function (c) { walk(c, marks, href); });
        flush();
        kind = saved[0]; level = saved[1]; list = saved[2]; quote = saved[3];
        return;
      }
      // other blocks (paragraph, div, table cell): a break; inside a heading, item or quote it only starts a new line
      var plain = kind === "p" && quote === null;
      if (plain) { flush(); } else if (lines[lines.length - 1].length) { lines.push([]); }
      Array.prototype.forEach.call(node.childNodes, function (c) { walk(c, marks, href); });
      if (plain) { flush(); } else if (lines[lines.length - 1].length) { lines.push([]); }
    }
    function walk(node, marks, href) {
      if (node.nodeType === 3) { addText(node.nodeValue, marks, href); return; }
      if (node.nodeType !== 1) { return; }
      var tag = node.tagName.toLowerCase();
      if (DROP[tag]) { return; }
      if (tag === "br") { lines.push([]); return; }
      if (tag === "hr") { flush(); blocks.push({ k: "hr" }); return; }
      var inner = merge(marks, marksOf(node, tag));
      if (tag === "a" && !href) { href = safeUrl((node.getAttribute("href") || "").trim()) || null; }
      if (BLOCK[tag]) { block(node, tag, inner, href); return; }
      Array.prototype.forEach.call(node.childNodes, function (c) { walk(c, inner, href); });
    }
    Array.prototype.forEach.call(root.childNodes, function (c) { walk(c, {}, null); });
    flush();
    return blocks.map(write).filter(function (p) { return p.trim(); }).join("\n\n");
  }

  function esc(t) {
    return t.replace(/\\/g, "\\\\").replace(/\*/g, "\\*").replace(/\[/g, "\\[").replace(/\]/g, "\\]").replace(/<(?=\/?u>)/g, "\\<");
  }
  function encodeUrl(u) { return u.replace(/\\/g, "%5C").replace(/\*/g, "%2A").replace(/\(/g, "%28").replace(/\)/g, "%29"); }
  function wrap(mark, inner) {
    var m = /^(\s*)([\s\S]*?)(\s*)$/.exec(inner);
    if (!m[2]) { return inner; }
    var pair = { u: ["<u>", "</u>"], b: [OPEN + OPEN, CLOSE + CLOSE], i: [OPEN, CLOSE] }[mark];
    return m[1] + pair[0] + m[2] + pair[1] + m[3];
  }
  function marked(runs, level) {
    if (level === ORDER.length) { return runs.map(function (r) { return esc(r.t); }).join(""); }
    var mark = ORDER[level], out = [], i = 0, j, has, inner;
    while (i < runs.length) {
      has = !!runs[i].m[mark]; j = i;
      while (j < runs.length && !!runs[j].m[mark] === has) { j++; }
      inner = marked(runs.slice(i, j), level + 1);
      out.push(has ? wrap(mark, inner) : inner);
      i = j;
    }
    return out.join("");
  }
  function line(runs) {
    var out = [], i = 0, j, href, inner;
    while (i < runs.length) {
      href = runs[i].h; j = i;
      while (j < runs.length && runs[j].h === href) { j++; }
      inner = marked(runs.slice(i, j), 0);
      out.push(href && inner.trim() ? "[" + inner + "](" + encodeUrl(href) + ")" : inner);
      i = j;
    }
    // A closing "*" straight into an opening "*" (bold then italic with no space) would read wrongly: a zero-width space goes between them.
    return out.join("").split(CLOSE + OPEN).join(CLOSE + "\u200b" + OPEN).split(OPEN).join("*").split(CLOSE).join("*");
  }
  function paragraphLine(t) {
    if (/^-{3,}\s*$/.test(t) || /^[-+]\s/.test(t) || /^#{1,6}\s/.test(t) || t.charAt(0) === ">") { return "\\" + t; }
    return t.replace(/^(\d+)([.)])(\s)/, "$1\\$2$3");
  }
  function write(b) {
    var items;
    if (b.k === "hr") { return "---"; }
    if (b.k === "h") { return new Array(b.level + 1).join("#") + " " + line(b.runs); }
    if (b.k === "list") {
      items = b.items.map(line).filter(function (x) { return x.trim(); });
      return items.map(function (x, n) { return (b.type === "ol" ? (n + 1) + ". " : "- ") + x; }).join("\n");
    }
    if (b.k === "quote") { return b.lines.map(function (l) { return "> " + line(l); }).join("\n"); }
    return b.lines.map(function (l) { return paragraphLine(line(l)); }).join("\n");
  }

  function domToMarkdown(el) { return convert(el); }
  function htmlToMarkdown(html) { return convert(new DOMParser().parseFromString(html || "", "text/html").body); }
  function textToMarkdown(text) {
    return (text || "").replace(/\r\n?/g, "\n").split(/\n\s*\n/).map(function (para) {
      return para.split("\n").map(function (l) { return l.replace(/[ \t\u00a0]+/g, " ").trim(); }).filter(Boolean).map(function (l) { return paragraphLine(esc(l)); }).join("\n");
    }).filter(Boolean).join("\n\n");
  }

  // ---- Markdown to DOM nodes (the same reading as journal/markdown.py)
  var STANDIN = /[\ue000-\ue07f]/g;
  function protect(t) { return (t || "").replace(STANDIN, "").replace(/\\([\\*\[\]<#>+\-.)])/g, function (m, c) { return String.fromCharCode(0xE000 + c.charCodeAt(0)); }); }
  function restore(t) { return t.replace(STANDIN, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xE000); }); }
  var TOKEN = "\\[([^\\]\\n]*)\\]\\(((?:[^()\\s]|\\([^()\\s]*\\))*)\\)|\\*\\*([\\s\\S]+?)\\*\\*(?!\\*)|\\*([\\s\\S]+?)\\*(?!\\*)|<u>([\\s\\S]+?)</u>";

  function inline(text, parent) {
    var re = new RegExp(TOKEN, "g"), pos = 0, m, node;
    function leaf(t) { if (t) { parent.appendChild(document.createTextNode(restore(t))); } }
    while ((m = re.exec(text))) {
      leaf(text.slice(pos, m.index));
      pos = m.index + m[0].length;
      if (m[2] !== undefined) {
        var good = safeUrl(restore(m[2]));
        if (good) {
          node = document.createElement("a");
          node.setAttribute("href", good); node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer");
          inline(m[1], node); parent.appendChild(node);
        } else { inline(m[1], parent); }  // an unsafe address is dropped: only the words stay
      } else if (m[3] !== undefined) { node = document.createElement("strong"); inline(m[3], node); parent.appendChild(node); }
      else if (m[4] !== undefined) { node = document.createElement("em"); inline(m[4], node); parent.appendChild(node); }
      else { node = document.createElement("u"); inline(m[5], node); parent.appendChild(node); }
    }
    leaf(text.slice(pos));
  }
  function inlineLines(lines, parent) {
    lines.forEach(function (l, i) { if (i) { parent.appendChild(document.createElement("br")); } inline(protect(l), parent); });
  }

  function markdownToFragment(markdown) {
    var frag = document.createDocumentFragment();
    var para = [], kind = null, items = [], quote = [], m;
    function el(name) { return document.createElement(name); }
    function flushPara() {
      if (para.length) { var p = el("p"); inlineLines(para, p); frag.appendChild(p); para = []; }
    }
    function flushList() {
      if (kind) {
        var l = el(kind);
        items.forEach(function (t) { var li = el("li"); inline(protect(t), li); l.appendChild(li); });
        frag.appendChild(l);
      }
      kind = null; items = [];
    }
    function flushQuote() {
      if (quote.length) { var q = el("blockquote"); inlineLines(quote, q); frag.appendChild(q); quote = []; }
    }
    (markdown || "").replace(/\r\n?/g, "\n").split("\n").forEach(function (ln) {
      if (!ln.trim()) { flushPara(); flushList(); flushQuote(); return; }
      if (/^\s{0,3}-{3,}\s*$/.test(ln)) { flushPara(); flushList(); flushQuote(); frag.appendChild(el("hr")); return; }
      if ((m = /^(#{1,6})\s+(.*)$/.exec(ln))) {
        flushPara(); flushList(); flushQuote();
        var h = el("h" + Math.min(m[1].length, 3)); inline(protect(m[2]), h); frag.appendChild(h); return;
      }
      if ((m = /^\s{0,3}>\s?(.*)$/.exec(ln))) { flushPara(); flushList(); quote.push(m[1]); return; }
      if ((m = /^\s{0,3}[-*+]\s+(.*)$/.exec(ln))) {
        flushPara(); flushQuote();
        if (kind !== "ul") { flushList(); kind = "ul"; }
        items.push(m[1]); return;
      }
      if ((m = /^\s{0,3}\d+[.)]\s+(.*)$/.exec(ln))) {
        flushPara(); flushQuote();
        if (kind !== "ol") { flushList(); kind = "ol"; }
        items.push(m[1]); return;
      }
      flushList(); flushQuote();
      para.push(ln.replace(/\s+$/, ""));
    });
    flushPara(); flushList(); flushQuote();
    return frag;
  }

  window.JournalMd = { htmlToMarkdown: htmlToMarkdown, domToMarkdown: domToMarkdown, textToMarkdown: textToMarkdown, markdownToFragment: markdownToFragment, safeUrl: safeUrl };
})();
