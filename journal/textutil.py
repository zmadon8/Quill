"""Small text helpers: folding for search and tag matching, first line, word count."""
import re
import unicodedata


def fold(text):
    """Lower-case and accent-free form used to compare text (search and tag names): 'Café' and 'cafe' match."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


_MARKS = re.compile(r"(^|\n)\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+|-{3,}\s*$)")
_INLINE = re.compile(r"(\*\*|__|\*|<u>|</u>|`)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def plain(markdown):
    """The body as plain text (marks removed), for first lines, matched lines and word counts."""
    text = _LINK.sub(r"\1", markdown or "")
    text = _MARKS.sub(r"\1", text)
    return _INLINE.sub("", text)


def first_line(markdown, limit=140):
    for line in plain(markdown).splitlines():
        line = line.strip()
        if line:
            return line if len(line) <= limit else line[: limit - 1].rstrip() + "\u2026"
    return ""


def word_count(markdown):
    return len(plain(markdown).split())
