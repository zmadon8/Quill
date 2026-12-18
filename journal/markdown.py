"""A small Markdown renderer for journal text. It allows only what the editor can make and escapes everything else.

Blocks: paragraphs, headings (``#`` to ``###``; deeper levels render as ``###``), bullet lists (``-``), numbered lists (``1.``), block quotes (``>``),
dividers (``---``), checklist items (``- [ ]`` and ``- [x]``), GFM pipe tables, footnote definitions (``[^1]: text``) and a block marker line
(``<!-- align:center indent:2 -->``) that sets the alignment (center, right, justify) and indent (1 to 3) of the block under it.
Inline: ``**bold**``, ``*italic*``, ``~~strikethrough~~``, ``[^1]`` (footnote reference), ``[text](address)`` and a few HTML-like marks matched literally
and exactly: ``<u>``, ``<mark>`` (highlight), ``<sup>``, ``<sub>``, ``<span data-color="red">`` and ``<span data-size="large">`` (the two attributes may be
together, colour first). Only the colours and sizes listed below are read; any other tag, attribute or value stays visible text.
Links are kept only for http, https and mailto (any other address is dropped and only the link's words are shown); they open in a new tab with ``rel="noopener noreferrer"``. No images, no raw HTML, nothing fetched.
A backslash before ``\\ * [ ] < # > + - . ) ~ |`` makes that character plain text (the editor writes these so typed text is never read as a mark).
Every piece of text is HTML-escaped before any mark is turned into a tag, so a script or an attribute in the text can never become markup.

``highlight`` (a list of words) wraps matches in ``<mark>``, ignoring case and accents, in text only (never inside a tag or an address).
"""
import html
import re
from urllib.parse import urlsplit

from .textutil import fold, protect_escapes, restore_escapes

_SAFE_SCHEMES = ("http", "https", "mailto")
COLORS = ("red", "amber", "green", "blue", "grey")  # the text colours; each is a suite colour token in journal.css
SIZES = ("small", "large")  # the text sizes besides normal
ALIGNS = ("center", "right", "justify")  # besides left, which is the default and is never written
MAX_INDENT = 3
# Fixed values for the Copy button's HTML (pasted into Word or an email, where the page's stylesheet does not apply). Never built from user text.
_COPY_COLOR = {"red": "#B42318", "amber": "#A15C07", "green": "#15803D", "blue": "#2B5FAA", "grey": "#5F6673"}
_COPY_SIZE = {"small": ".85em", "large": "1.3em"}
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^\s{0,3}[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^\s{0,3}\d+[.)]\s+(.*)$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_RULE = re.compile(r"^\s{0,3}-{3,}\s*$")
_MARKER = re.compile(r"^\s{0,3}<!--\s*((?:(?:align:(?:left|center|right|justify)|indent:[1-3])\s*){1,2})-->\s*$")
_FN_DEF = re.compile(r"^\[\^(\d{1,3})\]:[ \t]*(.*)$")
_TASK_ITEM = re.compile(r"^\[([ xX])\](?:\s+(.*))?$")
_DELIM = re.compile(r"^:?-+:?$")
# Bold, italic, strikethrough, underline, highlight, superscript, subscript and the colour/size span may nest (the content is read again). A closing ``*``
# run is not ended early by a following ``*``, so ``***x***`` is bold around italic and ``**a *b***`` is bold with italic at its end.
# The text is HTML-escaped before this runs, so a ``<`` is ``&lt;`` and a ``"`` is ``&quot;``.
_COLOR_ALT = "|".join(COLORS)
_SIZE_ALT = "|".join(SIZES)
_TOKEN = re.compile(
    r"\[\^(?P<fn>\d{1,3})\]"
    r"|\[(?P<label>[^\]\n]*)\]\((?P<url>(?:[^()\s]|\([^()\s]*\))*)\)"
    r"|\*\*(?P<b>.+?)\*\*(?!\*)"
    r"|\*(?P<i>.+?)\*(?!\*)"
    r"|~~(?P<s>.+?)~~"
    r"|&lt;u&gt;(?P<u>.+?)&lt;/u&gt;"
    r"|&lt;mark&gt;(?P<m>.+?)&lt;/mark&gt;"
    r"|&lt;sup&gt;(?P<sup>.+?)&lt;/sup&gt;"
    r"|&lt;sub&gt;(?P<sub>.+?)&lt;/sub&gt;"
    r"|&lt;span(?= data-)(?: data-color=&quot;(?P<color>" + _COLOR_ALT + r")&quot;)?(?: data-size=&quot;(?P<size>" + _SIZE_ALT + r")&quot;)?&gt;(?P<span>.+?)&lt;/span&gt;",
    re.S)


def safe_url(url):
    """The address when it is http, https or mailto, else ``""``. Whitespace and control characters make it unsafe."""
    url = (url or "").strip()
    if not url or re.search(r"[\x00-\x20\x7f]", url):
        return ""
    scheme = urlsplit(url).scheme.lower()
    return url if scheme in _SAFE_SCHEMES else ""


def _mark(text, words):
    """Wrap each match of any word in ``<mark>``. ``text`` is already escaped and holds no tags."""
    if not words:
        return text
    folded = fold(text)
    if len(folded) != len(text):  # folding changed the length (e.g. a ligature): skip highlighting rather than misplace it
        return text
    spans = []
    for word in words:
        w = fold(word)
        if not w:
            continue
        start = 0
        while True:
            i = folded.find(w, start)
            if i < 0:
                break
            spans.append((i, i + len(w)))
            start = i + len(w)
    if not spans:
        return text
    spans.sort()
    merged = [list(spans[0])]
    for a, b in spans[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out, pos = [], 0
    for a, b in merged:
        # never cut an entity such as &amp; in half
        if "&" in text[pos:a] and text.rfind("&", pos, a) > text.rfind(";", pos, a):
            continue
        out.append(text[pos:a])
        out.append("<mark>" + text[a:b] + "</mark>")
        pos = b
    out.append(text[pos:])
    return "".join(out)


def _leaf(text, words):
    """Plain text between marks: backslash escapes are turned back into their characters, then search words are marked."""
    return _mark(restore_escapes(text, html.escape), words)


def _inline_escaped(text, words, copy=False):
    """``text`` is HTML-escaped and has its backslash escapes swapped for stand-ins."""
    out, pos = [], 0

    def sub(g):
        return _inline_escaped(m.group(g), words, copy)

    for m in _TOKEN.finditer(text):
        out.append(_leaf(text[pos:m.start()], words))
        pos = m.end()
        if m.group("fn") is not None:
            out.append("<sup>%s</sup>" % m.group("fn") if copy else '<sup data-fnref="%s">%s</sup>' % (m.group("fn"), m.group("fn")))
        elif m.group("url") is not None:
            url = restore_escapes(html.unescape(m.group("url")))
            good = safe_url(url)
            if good:
                out.append('<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (html.escape(good, quote=True), sub("label")))
            else:
                out.append(sub("label"))  # an unsafe address is dropped: only the words are shown, never a link or the address
        elif m.group("b") is not None:
            out.append("<strong>%s</strong>" % sub("b"))
        elif m.group("i") is not None:
            out.append("<em>%s</em>" % sub("i"))
        elif m.group("s") is not None:
            out.append("<s>%s</s>" % sub("s"))
        elif m.group("u") is not None:
            out.append("<u>%s</u>" % sub("u"))
        elif m.group("m") is not None:
            out.append('<mark style="background:#FFF1B8">%s</mark>' % sub("m") if copy else '<mark class="j-hl">%s</mark>' % sub("m"))
        elif m.group("sup") is not None:
            out.append("<sup>%s</sup>" % sub("sup"))
        elif m.group("sub") is not None:
            out.append("<sub>%s</sub>" % sub("sub"))
        else:
            color, size = m.group("color"), m.group("size")
            if copy:
                css = ("color:%s;" % _COPY_COLOR[color] if color else "") + ("font-size:%s;" % _COPY_SIZE[size] if size else "")
                out.append('<span style="%s">%s</span>' % (css, sub("span")))
            else:
                attrs = (' data-color="%s"' % color if color else "") + (' data-size="%s"' % size if size else "")
                out.append("<span%s>%s</span>" % (attrs, sub("span")))
    out.append(_leaf(text[pos:], words))
    return "".join(out)


def _inline(raw, words, copy=False):
    return _inline_escaped(html.escape(protect_escapes(raw), quote=True), words, copy)


def _cells(protected):
    """The cells of a table row (a line already passed through ``protect_escapes``), or None when the line is not a row."""
    s = protected.strip()
    if len(s) < 2 or not s.startswith("|") or not s.endswith("|"):
        return None
    return [c.strip() for c in s[1:-1].split("|")]


def _block_attrs(attrs, copy):
    """The alignment and indent of a block as attributes (or, for Copy, inline styles). ``attrs`` is (align or None, indent)."""
    align, indent = attrs
    if copy:
        css = ("text-align:%s;" % ("justify" if align == "justify" else align) if align else "") + ("margin-left:%dem;" % (2 * indent) if indent else "")
        return ' style="%s"' % css if css else ""
    return (' data-align="%s"' % align if align else "") + (' data-indent="%d"' % indent if indent else "")


def render(markdown, highlight=None, copy=False):
    """Safe HTML for ``markdown``. ``highlight`` is a list of search words to mark. ``copy=True`` writes the HTML for the clipboard: fixed inline
    styles (from the tables above, never from the text) instead of data attributes, so colours, sizes, alignment, highlight and tables survive
    pasting into Word or an email, and a checklist item starts with a box character."""
    # A word with a character that HTML escapes (& < > " ') is not marked: it could match inside an entity such as &amp;.
    words = [w for w in (highlight or []) if w and not re.search(r"[&<>\"';]", w)]
    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks, para, kind, items, quote = [], [], None, [], []
    pending = (None, 0)  # alignment and indent from a block marker line, for the next paragraph, heading, list or quote
    para_attrs = list_attrs = quote_attrs = (None, 0)

    def take_pending():
        nonlocal pending
        got, pending = pending, (None, 0)
        return got

    def flush_para():
        if para:
            blocks.append("<p%s>%s</p>" % (_block_attrs(para_attrs, copy), "<br>".join(_inline(x, words, copy) for x in para)))
            para.clear()

    def flush_list():
        nonlocal kind, items
        if kind:
            lis = []
            for check, text in items:
                body = _inline(text, words, copy)
                if check is None:
                    lis.append("<li>%s</li>" % body)
                elif copy:
                    lis.append("<li style=\"list-style:none\">%s %s</li>" % ("\u2611" if check else "\u2610", body))
                else:
                    lis.append('<li data-check="%d">%s</li>' % (1 if check else 0, body))
            blocks.append("<%s%s>%s</%s>" % (kind, _block_attrs(list_attrs, copy), "".join(lis), kind))
        kind, items = None, []

    def flush_quote():
        if quote:
            blocks.append("<blockquote%s>%s</blockquote>" % (_block_attrs(quote_attrs, copy), "<br>".join(_inline(x, words, copy) for x in quote)))
            quote.clear()

    def flush_all():
        flush_para(); flush_list(); flush_quote()

    n, i = len(lines), 0
    while i < n:
        line = lines[i]
        i += 1
        if not line.strip():
            flush_all()
            continue
        if _MARKER.match(line):
            flush_all()
            spec = _MARKER.match(line).group(1)
            a, d = re.search(r"align:(\w+)", spec), re.search(r"indent:(\d)", spec)
            pending = ((a.group(1) if a and a.group(1) in ALIGNS else None), int(d.group(1)) if d else 0)
            continue
        if _RULE.match(line):
            flush_all(); take_pending()
            blocks.append("<hr>")
            continue
        m = _FN_DEF.match(line)
        if m:
            flush_all(); take_pending()
            body = _inline(m.group(2), words, copy)
            blocks.append('<p style="font-size:.9em"><sup>%s</sup> %s</p>' % (m.group(1), body) if copy else '<p data-fndef="%s">%s</p>' % (m.group(1), body))
            continue
        head = _cells(protect_escapes(line))
        if head is not None and i < n:
            rule = _cells(protect_escapes(lines[i]))
            if rule is not None and len(rule) == len(head) and all(_DELIM.match(c) for c in rule):
                flush_all(); take_pending()
                rows = []
                i += 1
                while i < n:
                    row = _cells(protect_escapes(lines[i]))
                    if row is None:
                        break
                    rows.append((row + [""] * len(head))[:len(head)])
                    i += 1
                blocks.append(_table(head, rows, words, copy))
                continue
        m = _HEADING.match(line)
        if m:
            flush_all()
            level = min(len(m.group(1)), 3)
            blocks.append("<h%d%s>%s</h%d>" % (level, _block_attrs(take_pending(), copy), _inline(m.group(2), words, copy), level))
            continue
        m = _QUOTE.match(line)
        if m:
            flush_para(); flush_list()
            if not quote:
                quote_attrs = take_pending()
            quote.append(m.group(1))
            continue
        m = _BULLET.match(line)
        if m:
            flush_para(); flush_quote()
            if kind != "ul":
                flush_list(); kind = "ul"; list_attrs = take_pending()
            t = _TASK_ITEM.match(m.group(1))
            items.append((t.group(1) != " ", t.group(2) or "") if t else (None, m.group(1)))
            continue
        m = _NUMBER.match(line)
        if m:
            flush_para(); flush_quote()
            if kind != "ol":
                flush_list(); kind = "ol"; list_attrs = take_pending()
            items.append((None, m.group(1)))
            continue
        flush_list(); flush_quote()
        if not para:
            para_attrs = take_pending()
        para.append(line.rstrip())
    flush_all()
    return "\n".join(blocks)


def _table(head, rows, words, copy):
    """A table from its header cells and body rows (all cells already passed through ``protect_escapes``)."""
    def cell(tag, text):
        style = ' style="border:1px solid #999;padding:4px 8px;text-align:left"' if copy else ""
        return "<%s%s>%s</%s>" % (tag, style, _inline_escaped(html.escape(text, quote=True), words, copy), tag)

    out = ['<table style="border-collapse:collapse">' if copy else "<table>", "<thead><tr>%s</tr></thead>" % "".join(cell("th", c) for c in head)]
    if rows:
        out.append("<tbody>%s</tbody>" % "".join("<tr>%s</tr>" % "".join(cell("td", c) for c in row) for row in rows))
    out.append("</table>")
    return "".join(out)


def mark_text(text, highlight=None):
    """Plain ``text`` as safe HTML with the search words marked (used for the matched line in Search results)."""
    words = [w for w in (highlight or []) if w and not re.search(r"[&<>\"';]", w)]
    return _mark(html.escape(text or "", quote=True), words)
