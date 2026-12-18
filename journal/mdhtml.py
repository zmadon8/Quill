"""HTML to Markdown for the journal editor: the reference for what the editor may keep (the same rules are in static/js/journal-md.js).

The editor is a rich text box (contenteditable) but the journal stores Markdown, so pasted or typed HTML is cleaned down to the subset that
``journal/markdown.py`` renders and written out as Markdown. Nothing else survives.

Kept: paragraphs and line breaks, headings (levels 1 to 3; deeper ones become 3), bullet and numbered lists (nested lists are flattened),
checklist items (``data-check`` 0 or 1 on an item), block quotes, divider lines, tables (the first row is the header), footnote references
(``<sup data-fnref="1">``) and definitions (``<p data-fndef="1">``), bold, italic, underline (``<u>`` is stored literally), strikethrough (``<s>``,
``<strike>``, ``<del>``), highlight (``<mark>``), superscript, subscript, a colour from a fixed list and a size (small or large) from ``<span data-color>``
and ``<span data-size>``, and links (http, https and mailto only). A block may also carry an alignment (center, right, justify) from ``data-align``,
``align`` or ``text-align`` and an indent (1 to 3) from ``data-indent``; they are stored on a marker line above the block.
Bold, italic, underline, strikethrough, superscript and subscript are also read from ``font-weight``, ``font-style``, ``text-decoration`` and
``vertical-align`` on spans (Word and Google Docs write them that way).
Dropped with their content: scripts, styles, images, frames, forms and the like. Unknown tags keep their words. Classes, ids, other colours, fonts, sizes
and every other attribute are discarded. Text is escaped (``\\ * [ ] ~ <`` and a line start that would read as a mark) so plain text comes back as typed.
"""
import re
from html.parser import HTMLParser

from .markdown import ALIGNS, COLORS, MAX_INDENT, SIZES, safe_url

_VOID = {"br", "hr", "img", "meta", "link", "input", "area", "base", "col", "embed", "source", "track", "wbr", "param"}
_DROP = {"script", "style", "head", "title", "template", "meta", "link", "noscript", "img", "svg", "iframe", "object", "embed", "video", "audio",
         "canvas", "button", "input", "select", "textarea", "map", "math", "picture", "frame", "frameset", "applet", "base", "param", "source", "track"}
_BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "table", "tr", "td", "th", "section", "article",
          "header", "footer", "main", "aside", "nav", "figure", "figcaption", "dl", "dt", "dd", "address", "hgroup", "caption", "thead", "tbody", "tfoot", "center"}
_SPACE = re.compile(r"[ \t\r\n\f\v\u00a0]+")
# Outermost first, so nesting always reads the same way: the colour/size span (x), superscript or subscript (v), highlight (m), strikethrough (s), underline, bold, italic.
_LEVELS = ("x", "v", "m", "s", "u", "b", "i")
_OPEN, _CLOSE = "\x01", "\x02"  # stand-ins for an opening and a closing ``*`` while a line is built
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ue100\ue101]")
_REF_OPEN, _REF_CLOSE = "\ue100", "\ue101"  # stand-ins for "[^" and "]" around a footnote number while a line is built
_DIGITS = re.compile(r"\d{1,3}")


class _Node:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag=None, attrs=None, text=None):
        self.tag, self.attrs, self.children, self.text = tag, attrs or {}, [], text


class _Tree(HTMLParser):
    """A forgiving tree of the markup. Scripts, styles and other dropped elements never get into it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack = [self.root]
        self.skip_tag = None  # inside a dropped element (its name): its text and children are ignored
        self.skip = 0  # how many of that element are open

    def handle_starttag(self, tag, attrs):
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip += 1
            return
        if tag in _DROP:
            if tag not in _VOID:
                self.skip_tag, self.skip = tag, 1
            return
        node = _Node(tag, {k: (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        if self.skip_tag or tag in _DROP:
            return
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip -= 1
                if not self.skip:
                    self.skip_tag = None
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not self.skip_tag:
            self.stack[-1].children.append(_Node(text=data))


def _merge(marks, changes):
    """``marks`` (a frozenset of (kind, value) pairs) with ``changes`` applied; a value of None removes the kind."""
    d = dict(marks)
    for key, val in changes:
        if val is None:
            d.pop(key, None)
        else:
            d[key] = val
    return frozenset(d.items())


def _marks_of(node):
    """The marks an element stands for, by tag, by data attribute and by style, as (kind, value) pairs (value None removes an outer mark).
    Kinds: b, i, u, s (strikethrough), m (highlight), v ("sup" or "sub"), c (colour name), z (size name)."""
    tag, out = node.tag, []
    if tag in ("b", "strong"):
        out.append(("b", 1))
    elif tag in ("i", "em"):
        out.append(("i", 1))
    elif tag == "u":
        out.append(("u", 1))
    elif tag in ("s", "strike", "del"):
        out.append(("s", 1))
    elif tag == "mark":
        out.append(("m", 1))
    elif tag in ("sup", "sub"):
        out.append(("v", tag))
    elif tag == "span":
        if "data-color" in node.attrs:
            color = node.attrs["data-color"].strip().lower()
            out.append(("c", color if color in COLORS else None))
        if "data-size" in node.attrs:
            size = node.attrs["data-size"].strip().lower()
            out.append(("z", size if size in SIZES else None))
    style = node.attrs.get("style", "")
    if style and not re.fullmatch(r"h[1-6]", tag):
        if re.search(r"font-weight\s*:\s*(bold|bolder|[6-9]00)", style, re.I):
            out.append(("b", 1))
        if re.search(r"font-style\s*:\s*(italic|oblique)", style, re.I):
            out.append(("i", 1))
        if re.search(r"text-decoration[a-z-]*\s*:[^;]*underline", style, re.I):
            out.append(("u", 1))
        if re.search(r"text-decoration[a-z-]*\s*:[^;]*line-through", style, re.I):
            out.append(("s", 1))
        if re.search(r"vertical-align\s*:\s*super", style, re.I):
            out.append(("v", "sup"))
        elif re.search(r"vertical-align\s*:\s*sub", style, re.I):
            out.append(("v", "sub"))
    return out


def _align_of(node):
    """"left", "center", "right" or "justify" from data-align, align or text-align; None when the element says nothing."""
    value = node.attrs.get("data-align") or node.attrs.get("align") or ""
    if not value:
        m = re.search(r"text-align\s*:\s*([a-z]+)", node.attrs.get("style", ""), re.I)
        value = m.group(1) if m else ""
    value = value.strip().lower()
    if value in ALIGNS:
        return value
    if value in ("left", "start"):
        return "left"
    return "center" if node.tag == "center" and not value else None


def _indent_of(node):
    value = node.attrs.get("data-indent", "").strip()
    return int(value) if value in [str(n) for n in range(MAX_INDENT + 1)] else None


def _check_of(node):
    """None for an ordinary item, False for an open check box and True for a ticked one."""
    value = node.attrs.get("data-check")
    return None if value not in ("0", "1") else value == "1"


class _Convert:
    def __init__(self):
        self.blocks = []  # dicts: {"k": "p"|"h"|"list"|"quote"|"hr"|"table"|"fn", ...}; p, h, list and quote carry "a" = (align or None, indent)
        self.lines = [[]]  # the open block's lines; a line is a list of runs (text, marks, href)
        self.kind = "p"  # what the open block becomes: p, h (heading) or li (list item)
        self.level = 0
        self.list = None  # (id, "ul" or "ol") of the list being read
        self.quote = None  # id of the block quote being read
        self.seq = 0
        self.align = None  # alignment and indent in force for blocks being read
        self.indent = 0
        self.check = None  # the open list item's check box (None, False or True)
        self.fndef = None  # footnote number when the open paragraph is a footnote definition

    # -- reading
    def add_text(self, text, marks, href):
        text = _SPACE.sub(" ", _CONTROL.sub("", text))
        line = self.lines[-1]
        if (not line or line[-1][0].endswith(" ")) and text.startswith(" "):
            text = text[1:]
        if text:
            line.append((text, frozenset(marks), href))

    def flush(self):
        lines = []
        for line in self.lines:
            line = [r for r in line if r[0]]
            if line:  # no leading or trailing space on a line
                line[0] = (line[0][0].lstrip(" "), line[0][1], line[0][2])
                line[-1] = (line[-1][0].rstrip(" "), line[-1][1], line[-1][2])
                line = [r for r in line if r[0]]
            lines.append(line)
        self.lines = [[]]
        if not any(lines):
            return
        attrs = (self.align, self.indent)
        if self.quote is not None:
            groups, cur = [], []
            for line in lines:  # an empty line ends the quote's paragraph
                if line:
                    cur.append(line)
                elif cur:
                    groups.append(cur)
                    cur = []
            if cur:
                groups.append(cur)
            for k, g in enumerate(groups):
                last = self.blocks[-1] if self.blocks else None
                if k == 0 and last and last["k"] == "quote" and last["id"] == self.quote:
                    last["lines"].extend(g)
                else:
                    self.blocks.append({"k": "quote", "id": self.quote, "lines": g, "a": attrs})
        elif self.kind == "h":
            self.blocks.append({"k": "h", "level": self.level, "runs": _join([l for l in lines if l]), "a": attrs})
        elif self.kind == "li":
            last = self.blocks[-1] if self.blocks else None
            item = (self.check, _join([l for l in lines if l]))
            if last and last["k"] == "list" and last["id"] == self.list[0] and last["a"] == attrs:
                last["items"].append(item)
            else:
                self.blocks.append({"k": "list", "id": self.list[0], "type": self.list[1], "items": [item], "a": attrs})
        elif self.fndef:
            self.blocks.append({"k": "fn", "n": self.fndef, "runs": _join([l for l in lines if l])})
        else:
            cur = []
            for line in lines:  # an empty line (two breaks in a row) starts a new paragraph
                if line:
                    cur.append(line)
                elif cur:
                    self.blocks.append({"k": "p", "lines": cur, "a": attrs})
                    cur = []
            if cur:
                self.blocks.append({"k": "p", "lines": cur, "a": attrs})

    def walk(self, node, marks=frozenset(), href=None):
        if node.text is not None:
            self.add_text(node.text, marks, href)
            return
        tag = node.tag
        if tag == "br":
            self.lines.append([])
            return
        if tag == "hr":
            self.flush()
            self.blocks.append({"k": "hr"})
            return
        if tag == "table":
            self.table(node, marks, href)
            return
        if tag == "sup" and _DIGITS.fullmatch(node.attrs.get("data-fnref", "")):
            self.lines[-1].append((_REF_OPEN + node.attrs["data-fnref"] + _REF_CLOSE, frozenset(), None))
            return
        inner_marks = _merge(marks, _marks_of(node))
        if tag == "a":
            good = safe_url(node.attrs.get("href", ""))
            if good and not href:
                href = good
        if tag in _BLOCK:
            self.block(node, inner_marks, href)
            return
        for child in node.children:
            self.walk(child, inner_marks, href)

    def block(self, node, marks, href):
        """A block element, with its alignment, indent and footnote-definition number in force while its children are read."""
        saved = (self.align, self.indent, self.fndef)
        if self.quote is None:
            align, indent = _align_of(node), _indent_of(node)
            fn = node.attrs.get("data-fndef", "") if node.tag in ("p", "div") else ""
            fn = fn if _DIGITS.fullmatch(fn) else None
            if align is not None or indent is not None or fn:
                self.flush()
            if align is not None:
                self.align = None if align == "left" else align
            if indent is not None:
                self.indent = indent
            if fn:
                self.fndef = fn
        self._block(node, marks, href)
        self.align, self.indent, self.fndef = saved

    def _block(self, node, marks, href):
        tag = node.tag
        if tag in ("ul", "ol", "blockquote") or (self.quote is None and (tag == "li" or re.fullmatch(r"h[1-6]", tag))):
            self.flush()
            saved = (self.kind, self.level, self.list, self.quote, self.check)
            self.seq += 1
            if tag in ("ul", "ol"):
                self.list = self.list or (self.seq, tag)  # a list inside a list item is flattened into the same list
            elif tag == "blockquote":
                self.quote = self.seq
            elif tag == "li":
                # an item outside a list (bad markup) is a bullet
                self.list = self.list or (self.seq, "ul")
                self.kind = "li"
                self.check = _check_of(node)
            else:
                self.kind, self.level = "h", min(int(tag[1]), 3)
            for child in node.children:
                self.walk(child, marks, href)
            self.flush()
            self.kind, self.level, self.list, self.quote, self.check = saved
            return
        # other blocks (paragraph, div, table cell): a break; inside a heading, item or quote it only starts a new line
        if self.kind == "p" and self.quote is None:
            self.flush()
        elif self.lines[-1]:
            self.lines.append([])
        for child in node.children:
            self.walk(child, marks, href)
        if self.kind == "p" and self.quote is None:
            self.flush()
        elif self.lines[-1]:
            self.lines.append([])

    def table(self, node, marks, href):
        """A table as one block: the first row is the header; every row is padded to the widest. Cells are read as one line each."""
        self.flush()
        rows = []

        def collect(parent):
            for child in parent.children:
                if child.text is not None:
                    continue
                if child.tag == "tr":
                    rows.append([self.cell(c, marks, href) for c in child.children if c.text is None and c.tag in ("td", "th")])
                elif child.tag in ("thead", "tbody", "tfoot"):
                    collect(child)

        collect(node)
        rows = [r for r in rows if r]
        width = max([len(r) for r in rows] or [0])
        if not width or not any(cell for r in rows for cell in r):
            return
        self.blocks.append({"k": "table", "rows": [r + [[] for _ in range(width - len(r))] for r in rows]})

    def cell(self, node, marks, href):
        sub = _Convert()
        inner = _merge(marks, _marks_of(node))
        for child in node.children:
            sub.walk(child, inner, href)
        sub.flush()
        return _join([r for r in (_block_runs(b) for b in sub.blocks) if r])


def _block_runs(block):
    """The runs of any block as one line (used for table cells, which hold one line)."""
    kind = block["k"]
    if kind == "p":
        return _join([l for l in block["lines"] if l])
    if kind == "quote":
        return _join([l for l in block["lines"] if l])
    if kind == "list":
        return _join([runs for _, runs in block["items"] if runs])
    if kind == "table":
        return _join([cell for row in block["rows"] for cell in row if cell])
    if kind in ("h", "fn"):
        return block["runs"]
    return []


def _join(lines):
    """Several lines of one block (a heading or item) as one line, joined with a space."""
    out = []
    for line in lines:
        if out:
            out.append((" ", frozenset(), None))
        out.extend(line)
    return out


# -- writing
def _esc(text, cell=False):
    text = text.replace("\\", "\\\\").replace("*", "\\*").replace("[", "\\[").replace("]", "\\]").replace("~", "\\~")
    if cell:
        text = text.replace("|", "\\|")
    return re.sub(r"<(?=/?(?:u|mark|sup|sub|span)[\s>]|!--)", r"\\<", text)


def _encode_url(url):
    return url.replace("\\", "%5C").replace("*", "%2A").replace("(", "%28").replace(")", "%29").replace("|", "%7C")


def _wrap(key, val, inner):
    """``inner`` inside the mark, with its edge spaces left outside."""
    m = re.fullmatch(r"(\s*)(.*?)(\s*)", inner, re.S)
    if not m.group(2):
        return inner
    if key == "x":
        color, size = val
        left, right = "<span%s%s>" % (' data-color="%s"' % color if color else "", ' data-size="%s"' % size if size else ""), "</span>"
    elif key == "v":
        left, right = "<%s>" % val, "</%s>" % val
    else:
        left, right = {"m": ("<mark>", "</mark>"), "s": ("~~", "~~"), "u": ("<u>", "</u>"), "b": (_OPEN * 2, _CLOSE * 2), "i": (_OPEN, _CLOSE)}[key]
    return m.group(1) + left + m.group(2) + right + m.group(3)


def _val(run, key):
    d = dict(run[1])
    if key == "x":
        return (d.get("c"), d.get("z")) if d.get("c") or d.get("z") else None
    return d.get(key)


def _marked(runs, level=0, cell=False):
    if level == len(_LEVELS):
        return "".join(_esc(r[0], cell) for r in runs)
    key, out, i = _LEVELS[level], [], 0
    while i < len(runs):
        val = _val(runs[i], key)
        j = i
        while j < len(runs) and _val(runs[j], key) == val:
            j += 1
        inner = _marked(runs[i:j], level + 1, cell)
        out.append(_wrap(key, val, inner) if val else inner)
        i = j
    return "".join(out)


def _line(runs, cell=False):
    """One line as Markdown. A closing ``*`` straight into an opening ``*`` (bold then italic with no space) would read wrongly,
    so a zero-width space is put between them."""
    text = _line_marks(runs, cell)
    text = text.replace(_CLOSE + _OPEN, _CLOSE + "\u200b" + _OPEN).replace(_OPEN, "*").replace(_CLOSE, "*")
    return re.sub("%s(\\d{1,3})%s" % (_REF_OPEN, _REF_CLOSE), r"[^\1]", text)


def _line_marks(runs, cell=False):
    out, i = [], 0
    while i < len(runs):
        href = runs[i][2]
        j = i
        while j < len(runs) and runs[j][2] == href:
            j += 1
        inner = _marked(runs[i:j], 0, cell)
        out.append("[%s](%s)" % (inner, _encode_url(href)) if href and inner.strip() else inner)
        i = j
    return "".join(out)


def _paragraph_line(text):
    """A paragraph line must not read as a heading, bullet, number, quote, divider or table row."""
    if re.match(r"-{3,}\s*$", text) or re.match(r"[-+]\s", text) or re.match(r"#{1,6}\s", text) or text.startswith((">", "|")):
        return "\\" + text
    return re.sub(r"^(\d+)([.)])(\s)", r"\1\\\2\3", text)


def _marker(attrs):
    """The line above a block that holds its alignment and indent, or "" when it has neither."""
    align, indent = attrs
    parts = (["align:%s" % align] if align else []) + (["indent:%d" % indent] if indent else [])
    return "<!-- %s -->\n" % " ".join(parts) if parts else ""


def _write(block):
    kind = block["k"]
    if kind == "hr":
        return "---"
    if kind == "h":
        return "%s%s %s" % (_marker(block["a"]), "#" * block["level"], _line(block["runs"]))
    if kind == "fn":
        return "[^%s]: %s" % (block["n"], _line(block["runs"]))
    if kind == "table":
        rows = [[_line(c, True) for c in row] for row in block["rows"]]
        out = ["| " + " | ".join(row) + " |" for row in rows]
        out.insert(1, "| " + " | ".join(["---"] * len(rows[0])) + " |")
        return "\n".join(out)
    if kind == "list":
        items = [(check, _line(runs)) for check, runs in block["items"]]
        items = [(check, x) for check, x in items if x.strip()]
        if not items:
            return ""
        if block["type"] == "ol":
            body = "\n".join("%d. %s" % (n, x) for n, (_, x) in enumerate(items, 1))
        else:
            body = "\n".join("- %s%s" % ("" if check is None else "[x] " if check else "[ ] ", x) for check, x in items)
        return _marker(block["a"]) + body
    if kind == "quote":
        return _marker(block["a"]) + "\n".join("> " + _line(line) for line in block["lines"])
    return _marker(block["a"]) + "\n".join(_paragraph_line(_line(line)) for line in block["lines"])


def html_to_markdown(html):
    """Markdown (the journal's subset) for ``html``. Safe for any input: only the subset can come out."""
    tree = _Tree()
    tree.feed(html or "")
    tree.close()
    conv = _Convert()
    for node in tree.root.children:
        conv.walk(node)
    conv.flush()
    parts = [_write(b) for b in conv.blocks]
    return "\n\n".join(p for p in parts if p.strip())


def text_to_markdown(text):
    """Plain text as Markdown that shows it as typed (marks escaped; blank lines make paragraphs, single new lines stay line breaks)."""
    paras = re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n").replace("\r", "\n"))
    out = []
    for para in paras:
        lines = [_SPACE.sub(" ", l).strip() for l in para.split("\n")]
        lines = [_paragraph_line(_esc(l)) for l in lines if l]
        if lines:
            out.append("\n".join(lines))
    return "\n\n".join(out)
