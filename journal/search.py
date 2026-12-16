"""Journal search. The owner's rows (date and tag filters run in SQL first) are matched here in the application, with ``fold`` (lower case, no
accents), so "cafe" finds "Caf\u00e9" on SQLite and PostgreSQL alike. SQL ``icontains`` is not used: it ignores case but not accents, and an
accent-free match in SQL needs the PostgreSQL ``unaccent`` extension, which this project does not install. Nothing is decrypted any more, so the
cost is only reading the rows; a single owner's journal (some thousands of entries) is searched in well under a second.
Matching ignores case, accents and punctuation: every word typed must appear in the title, body or a tag name.
"""
import re
from dataclasses import dataclass, field

from .models import Entry, LibraryItem
from .textutil import fold, plain

_WORD = re.compile(r"\w+", re.UNICODE)
SNIPPET = 160


@dataclass
class Hit:
    entry: Entry
    line: str = ""
    tag_names: list = field(default_factory=list)


def words(query):
    """The words of a query, folded (lower case, no accents)."""
    return _WORD.findall(fold(query))


def _matched_line(entry, query_words):
    """The first line of the title or body holding any query word, trimmed to a short stretch around the match."""
    lines = [entry.title, *plain(entry.body).splitlines()]
    for line in lines:
        text = " ".join(line.split())
        folded = fold(text)
        if len(folded) != len(text):
            folded = text.lower()
        hits = [folded.find(w) for w in query_words if folded.find(w) >= 0]
        if hits:
            start = min(hits)
            if len(text) <= SNIPPET:
                return text
            a = max(0, start - SNIPPET // 3)
            piece = text[a:a + SNIPPET].strip()
            return ("\u2026" if a else "") + piece + ("\u2026" if a + SNIPPET < len(text) else "")
    return ""


def run(user, query="", tag=None, location="", date_from=None, date_to=None, limit=200):
    """Matching entries (not in the Bin), newest first, as ``Hit`` objects. With no words, the filters alone choose the entries."""
    qs = Entry.objects.filter(owner=user, in_bin=False).prefetch_related("tags")
    if tag is not None:
        qs = qs.filter(entrytag__tag=tag)
    if date_from:
        qs = qs.filter(entry_date__gte=date_from)
    if date_to:
        qs = qs.filter(entry_date__lte=date_to)
    query_words = words(query)
    place = fold(" ".join((location or "").split()))
    out = []
    for entry in qs.order_by("-entry_date", "sequence"):
        if place and place not in fold(entry.location):
            continue
        names = sorted((t.name for t in entry.tags.all()), key=fold)
        if query_words:
            haystack = fold(" ".join([entry.title, plain(entry.body), *names]))
            if not all(w in haystack for w in query_words):
                continue
        out.append(Hit(entry=entry, line=_matched_line(entry, query_words) if query_words else "", tag_names=names))
        if len(out) >= limit:
            break
    return out


def locations(user, prefix="", limit=12, library=False):
    """Earlier locations, most used first, for the location box's suggestions. ``library=True`` adds the Library items' locations (shared list)."""
    counts = {}
    places = list(Entry.objects.filter(owner=user).exclude(in_bin=True).values_list("location", flat=True))
    if library:
        places += list(LibraryItem.objects.filter(owner=user, in_bin=False).values_list("location", flat=True))
    for loc in places:
        loc = (loc or "").strip()
        if loc:
            counts[loc] = counts.get(loc, 0) + 1
    p = fold(prefix)
    names = [n for n in counts if not p or p in fold(n)]
    return sorted(names, key=lambda n: (-counts[n], fold(n)))[:limit]
