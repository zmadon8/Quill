"""A small Markdown renderer for journal text. It allows only what the editor can make and escapes everything else.

Blocks: paragraphs, headings (``#`` to ``###``; deeper levels render as ``###``), bullet lists (``-``), numbered lists (``1.``), block quotes (``>``),
dividers (``---``). Inline: ``**bold**``, ``*italic*``, ``<u>underline</u>`` (the one HTML-like mark, matched literally) and ``[text](address)``.
Links are kept only for http, https and mailto (any other address is dropped and only the link's words are shown); they open in a new tab with ``rel="noopener noreferrer"``. No images, no raw HTML, nothing fetched.
A backslash before ``\\ * [ ] < # > + - . )`` makes that character plain text (the editor writes these so typed text is never read as a mark).
Every piece of text is HTML-escaped before any mark is turned into a tag, so a script or an attribute in the text can never become markup.

``highlight`` (a list of words) wraps matches in ``<mark>``, ignoring case and accents, in text only (never inside a tag or an address).
"""
import html
import re
from urllib.parse import urlsplit

from .textutil import fold, protect_escapes, restore_escapes

_SAFE_SCHEMES = ("http", "https", "mailto")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^\s{0,3}[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^\s{0,3}\d+[.)]\s+(.*)$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_RULE = re.compile(r"^\s{0,3}-{3,}\s*$")
# Bold, italic and underline may nest (the content is read again). A closing ``*`` run is not ended early by a following ``*``,
# so ``***x***`` is bold around italic and ``**a *b***`` is bold with italic at its end.
_TOKEN = re.compile(r"\[([^\]\n]*)\]\(((?:[^()\s]|\([^()\s]*\))*)\)|\*\*(.+?)\*\*(?!\*)|\*(.+?)\*(?!\*)|&lt;u&gt;(.+?)&lt;/u&gt;", re.S)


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


def _inline_escaped(text, words):
    """``text`` is HTML-escaped and has its backslash escapes swapped for stand-ins."""
    out, pos = [], 0
    for m in _TOKEN.finditer(text):
        out.append(_leaf(text[pos:m.start()], words))
        pos = m.end()
        if m.group(2) is not None:
            label, url = m.group(1), restore_escapes(html.unescape(m.group(2)))
            good = safe_url(url)
            if good:
                out.append('<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (html.escape(good, quote=True), _inline_escaped(label, words)))
            else:
                out.append(_inline_escaped(label, words))  # an unsafe address is dropped: only the words are shown, never a link or the address
        elif m.group(3) is not None:
            out.append("<strong>%s</strong>" % _inline_escaped(m.group(3), words))
        elif m.group(4) is not None:
            out.append("<em>%s</em>" % _inline_escaped(m.group(4), words))
        else:
            out.append("<u>%s</u>" % _inline_escaped(m.group(5), words))
    out.append(_leaf(text[pos:], words))
    return "".join(out)


def _inline(raw, words):
    return _inline_escaped(html.escape(protect_escapes(raw), quote=True), words)


def render(markdown, highlight=None):
    """Safe HTML for ``markdown``. ``highlight`` is a list of search words to mark."""
    # A word with a character that HTML escapes (& < > " ') is not marked: it could match inside an entity such as &amp;.
    words = [w for w in (highlight or []) if w and not re.search(r"[&<>\"';]", w)]
    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks, para, kind, items = [], [], None, []

    def flush_para():
        if para:
            blocks.append("<p>%s</p>" % "<br>".join(_inline(x, words) for x in para))
            para.clear()

    def flush_list():
        nonlocal kind, items
        if kind:
            blocks.append("<%s>%s</%s>" % (kind, "".join("<li>%s</li>" % _inline(i, words) for i in items), kind))
        kind, items = None, []

    quote = []

    def flush_quote():
        if quote:
            blocks.append("<blockquote>%s</blockquote>" % "<br>".join(_inline(x, words) for x in quote))
            quote.clear()

    for line in lines:
        if not line.strip():
            flush_para(); flush_list(); flush_quote()
            continue
        if _RULE.match(line):
            flush_para(); flush_list(); flush_quote()
            blocks.append("<hr>")
            continue
        m = _HEADING.match(line)
        if m:
            flush_para(); flush_list(); flush_quote()
            level = min(len(m.group(1)), 3)
            blocks.append("<h%d>%s</h%d>" % (level, _inline(m.group(2), words), level))
            continue
        m = _QUOTE.match(line)
        if m:
            flush_para(); flush_list()
            quote.append(m.group(1))
            continue
        m = _BULLET.match(line)
        if m:
            flush_para(); flush_quote()
            if kind != "ul":
                flush_list(); kind = "ul"
            items.append(m.group(1))
            continue
        m = _NUMBER.match(line)
        if m:
            flush_para(); flush_quote()
            if kind != "ol":
                flush_list(); kind = "ol"
            items.append(m.group(1))
            continue
        flush_list(); flush_quote()
        para.append(line.rstrip())
    flush_para(); flush_list(); flush_quote()
    return "\n".join(blocks)


def mark_text(text, highlight=None):
    """Plain ``text`` as safe HTML with the search words marked (used for the matched line in Search results)."""
    words = [w for w in (highlight or []) if w and not re.search(r"[&<>\"';]", w)]
    return _mark(html.escape(text or "", quote=True), words)
