"""Small text helpers: folding for search and tag matching, first line, word count."""
import re
import unicodedata


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def strip_controls(text):
    """``text`` without NUL and the other control characters (tab, new line and carriage return stay). PostgreSQL refuses NUL in text."""
    return _CONTROL.sub("", text or "")


def fold(text):
    """Lower-case and accent-free form used to compare text (search and tag names): 'Café' and 'cafe' match."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


# A backslash before one of these characters makes it plain text (the editor writes "\\*" for a literal asterisk). The characters are swapped for
# private-use stand-ins while marks are read, then swapped back, so an escaped mark is never treated as a mark.
_ESCAPABLE = re.compile(r"\\([\\*\[\]<#>+\-.)])")
_STANDIN = re.compile("[\ue000-\ue07f]")


def protect_escapes(text):
    """``text`` with each backslash escape replaced by a private-use stand-in (stand-ins already in the text are dropped)."""
    return _ESCAPABLE.sub(lambda m: chr(0xE000 + ord(m.group(1))), _STANDIN.sub("", text or ""))


def restore_escapes(text, convert=None):
    """Swap the stand-ins back to the characters they stand for (``convert`` may change each character, e.g. to HTML-escape it)."""
    return _STANDIN.sub(lambda m: (convert or str)(chr(ord(m.group(0)) - 0xE000)), text or "")


_MARKS = re.compile(r"(^|\n)\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+|-{3,}\s*$)")
_INLINE = re.compile(r"(\*\*|__|\*|<u>|</u>|`)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def plain(markdown):
    """The body as plain text (marks removed), for first lines, matched lines and word counts."""
    text = _LINK.sub(r"\1", protect_escapes(markdown))
    text = _MARKS.sub(r"\1", text)
    return restore_escapes(_INLINE.sub("", text))


def first_line(markdown, limit=140):
    for line in plain(markdown).splitlines():
        line = line.strip()
        if line:
            return line if len(line) <= limit else line[: limit - 1].rstrip() + "\u2026"
    return ""


def word_count(markdown):
    return len(plain(markdown).split())
