"""HTML to Markdown for the journal editor: the reference for what the editor may keep (the same rules are in static/js/journal-md.js).

The editor is a rich text box (contenteditable) but the journal stores Markdown, so pasted or typed HTML is cleaned down to the subset that
``journal/markdown.py`` renders and written out as Markdown. Nothing else survives.

Kept: paragraphs and line breaks, headings (levels 1 to 3; deeper ones become 3), bullet and numbered lists (nested lists are flattened),
block quotes, divider lines, bold, italic, underline (``<u>`` is stored literally) and links (http, https and mailto only).
Bold, italic and underline are also read from ``font-weight``, ``font-style`` and ``text-decoration`` on spans (Word and Google Docs write them that way).
Dropped with their content: scripts, styles, images, frames, forms and the like. Unknown tags keep their words. Classes, ids, colours, fonts, sizes and
every other attribute are discarded. Text is escaped (``\\ * [ ] <`` and a line start that would read as a mark) so plain text comes back as typed.
"""
import re
from html.parser import HTMLParser

from .markdown import safe_url

_VOID = {"br", "hr", "img", "meta", "link", "input", "area", "base", "col", "embed", "source", "track", "wbr", "param"}
_DROP = {"script", "style", "head", "title", "template", "meta", "link", "noscript", "img", "svg", "iframe", "object", "embed", "video", "audio",
         "canvas", "button", "input", "select", "textarea", "map", "math", "picture", "frame", "frameset", "applet", "base", "param", "source", "track"}
_BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "table", "tr", "td", "th", "section", "article",
          "header", "footer", "main", "aside", "nav", "figure", "figcaption", "dl", "dt", "dd", "address", "hgroup", "caption", "thead", "tbody", "tfoot", "center"}
_SPACE = re.compile(r"[ \t\r\n\f\v\u00a0]+")
_MARK_ORDER = ("u", "b", "i")  # outermost first, so nesting always reads the same way
_OPEN, _CLOSE = "\x01", "\x02"  # stand-ins for an opening and a closing ``*`` while a line is built
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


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


def _marks_of(node):
    """The marks ('b', 'i', 'u') an element stands for, by tag and by style."""
    tag, marks = node.tag, set()
    if tag in ("b", "strong"):
        marks.add("b")
    elif tag in ("i", "em"):
        marks.add("i")
    elif tag == "u":
        marks.add("u")
    style = node.attrs.get("style", "")
    if style and not re.fullmatch(r"h[1-6]", tag):
        if re.search(r"font-weight\s*:\s*(bold|bolder|[6-9]00)", style, re.I):
            marks.add("b")
        if re.search(r"font-style\s*:\s*(italic|oblique)", style, re.I):
            marks.add("i")
        if re.search(r"text-decoration[a-z-]*\s*:[^;]*underline", style, re.I):
            marks.add("u")
    return marks


class _Convert:
    def __init__(self):
        self.blocks = []
        self.lines = [[]]  # the open block's lines; a line is a list of runs (text, marks, href)
        self.kind = "p"  # what the open block becomes: p, h (heading) or li (list item)
        self.level = 0
        self.list = None  # (id, "ul" or "ol") of the list being read
        self.quote = None  # id of the block quote being read
        self.seq = 0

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
                if k == 0 and last and last[0] == "quote" and last[1] == self.quote:
                    last[2].extend(g)
                else:
                    self.blocks.append(["quote", self.quote, g])
        elif self.kind == "h":
            self.blocks.append(["h", self.level, _join([l for l in lines if l])])
        elif self.kind == "li":
            last = self.blocks[-1] if self.blocks else None
            item = _join([l for l in lines if l])
            if last and last[0] == "list" and last[1] == self.list[0]:
                last[3].append(item)
            else:
                self.blocks.append(["list", self.list[0], self.list[1], [item]])
        else:
            cur = []
            for line in lines:  # an empty line (two breaks in a row) starts a new paragraph
                if line:
                    cur.append(line)
                elif cur:
                    self.blocks.append(["p", cur])
                    cur = []
            if cur:
                self.blocks.append(["p", cur])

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
            self.blocks.append(["hr"])
            return
        inner_marks = marks | _marks_of(node)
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
        tag = node.tag
        if tag in ("ul", "ol", "blockquote") or (self.quote is None and (tag == "li" or re.fullmatch(r"h[1-6]", tag))):
            self.flush()
            saved = (self.kind, self.level, self.list, self.quote)
            self.seq += 1
            if tag in ("ul", "ol"):
                self.list = self.list or (self.seq, tag)  # a list inside a list item is flattened into the same list
            elif tag == "blockquote":
                self.quote = self.seq
            elif tag == "li":
                # an item outside a list (bad markup) is a bullet
                self.list = self.list or (self.seq, "ul")
                self.kind = "li"
            else:
                self.kind, self.level = "h", min(int(tag[1]), 3)
            for child in node.children:
                self.walk(child, marks, href)
            self.flush()
            self.kind, self.level, self.list, self.quote = saved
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


def _join(lines):
    """Several lines of one block (a heading or item) as one line, joined with a space."""
    out = []
    for line in lines:
        if out:
            out.append((" ", frozenset(), None))
        out.extend(line)
    return out


# -- writing
def _esc(text):
    text = text.replace("\\", "\\\\").replace("*", "\\*").replace("[", "\\[").replace("]", "\\]")
    return re.sub(r"<(?=/?u>)", r"\\<", text)


def _encode_url(url):
    return url.replace("\\", "%5C").replace("*", "%2A").replace("(", "%28").replace(")", "%29")


def _wrap(mark, inner):
    """``inner`` inside the mark, with its edge spaces left outside."""
    m = re.fullmatch(r"(\s*)(.*?)(\s*)", inner, re.S)
    if not m.group(2):
        return inner
    left, right = {"u": ("<u>", "</u>"), "b": (_OPEN * 2, _CLOSE * 2), "i": (_OPEN, _CLOSE)}[mark]
    return m.group(1) + left + m.group(2) + right + m.group(3)


def _marked(runs, level=0):
    if level == len(_MARK_ORDER):
        return "".join(_esc(r[0]) for r in runs)
    mark, out, i = _MARK_ORDER[level], [], 0
    while i < len(runs):
        has = mark in runs[i][1]
        j = i
        while j < len(runs) and (mark in runs[j][1]) == has:
            j += 1
        inner = _marked(runs[i:j], level + 1)
        out.append(_wrap(mark, inner) if has else inner)
        i = j
    return "".join(out)


def _line(runs):
    """One line as Markdown. A closing ``*`` straight into an opening ``*`` (bold then italic with no space) would read wrongly,
    so a zero-width space is put between them."""
    text = _line_marks(runs)
    return text.replace(_CLOSE + _OPEN, _CLOSE + "\u200b" + _OPEN).replace(_OPEN, "*").replace(_CLOSE, "*")


def _line_marks(runs):
    out, i = [], 0
    while i < len(runs):
        href = runs[i][2]
        j = i
        while j < len(runs) and runs[j][2] == href:
            j += 1
        inner = _marked(runs[i:j])
        out.append("[%s](%s)" % (inner, _encode_url(href)) if href and inner.strip() else inner)
        i = j
    return "".join(out)


def _paragraph_line(text):
    """A paragraph line must not read as a heading, bullet, number, quote or divider."""
    if re.match(r"-{3,}\s*$", text) or re.match(r"[-+]\s", text) or re.match(r"#{1,6}\s", text) or text.startswith(">"):
        return "\\" + text
    return re.sub(r"^(\d+)([.)])(\s)", r"\1\\\2\3", text)


def _write(block):
    kind = block[0]
    if kind == "hr":
        return "---"
    if kind == "h":
        return "%s %s" % ("#" * block[1], _line(block[2]))
    if kind == "list":
        items = [_line(item) for item in block[3]]
        items = [x for x in items if x.strip()]
        if not items:
            return ""
        if block[2] == "ol":
            return "\n".join("%d. %s" % (n, x) for n, x in enumerate(items, 1))
        return "\n".join("- " + x for x in items)
    if kind == "quote":
        return "\n".join("> " + _line(line) for line in block[2])
    return "\n".join(_paragraph_line(_line(line)) for line in block[1])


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
