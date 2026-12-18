"""Journal export. Everything is built in this process from the owner's own rows; no text goes to any other service.

Why not the fees PDF route: fees PDFs are made through Microsoft 365 (docs/FEES_PDF_EXPORT.md). Journal text must never go there, so
the date range book is a Word file written here with ``zipfile`` and XML (as the repo's tests already build .docx), plus a print page
the browser turns into a PDF on the owner's own device.

Zip layout (documented in the README.txt inside the zip):
* ``entries/YYYY-MM-DD.md``; a second entry on the same day is ``YYYY-MM-DD-2.md``, a third ``-3`` and so on (the entry's sequence).
* ``Library/<folder path>/<title>.md``; items with no folder are directly in ``Library/``. Names are made safe for any system and a clash
  (ignoring case) gets `` (2)``, `` (3)``.
* Items and entries in the Bin go to ``Bin/entries/`` and ``Bin/Library/`` so nothing the owner can still restore is left out.
* The Library is included whether or not it is switched on.
"""
import io
import re
import zipfile
from xml.sax.saxutils import escape

from .models import Entry, LibraryFolder, LibraryItem
from .textutil import fold, plain

_BAD = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')
MAX_NAME = 80
README = """Your journal export
===================

This zip is plain text. You can read it with any text editor, no Journal program needed.

entries/       One Markdown file for each journal entry, named by its date (2026-12-16.md).
               A second entry on the same day is 2026-12-16-2.md, a third 2026-12-16-3.md.
Library/       Your Library items, one file each, inside folders named like the Library's folders.
Bin/           Entries and Library items that were in the Bin when you exported (you could still restore them).

Each file starts with a few lines, then a blank line, then the text:

Title: the title, if there is one
Date: the day of an entry
Tags: tag one, tag two
Location: the place, if there is one

The text after the blank line is Markdown: **bold**, *italic*, <u>underline</u>, # headings, - lists, > quotes, [links](https://example.com).
It reads fine as it is. A few other formats are written like this:

~~strikethrough~~                          <mark>highlight</mark>
x<sup>2</sup> and H<sub>2</sub>O              <span data-color="red">colour</span>, <span data-size="large">size</span>
- [ ] a task, - [x] a finished task        | Name | Role |  (a table, with a line of | --- | --- | under the first row)
Note[^1] and, further down, [^1]: the note  (a footnote)
<!-- align:center -->                        (on its own line above a paragraph, heading, list or quote: also right, justify, and indent:1 to indent:3)

In a viewer that shows Markdown the tags are not shown but the text is. In a plain text editor you will see them, and the words are all still there.
"""


def safe_name(text, fallback="Untitled"):
    """A file or folder name that is safe on Windows, macOS and Linux and cannot climb out of its folder."""
    name = _BAD.sub(" ", " ".join((text or "").split())).strip(" .")
    name = name[:MAX_NAME].strip(" .")
    if not name or name in (".", ".."):
        return fallback
    if name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "LPT1", "LPT2", "LPT3"}:
        name = "_" + name
    return name


class _Names:
    """Hands out zip paths and adds ``(2)``, ``(3)`` when a path is already used (ignoring case and accents)."""

    def __init__(self):
        self.used = set()

    def take(self, folder, stem, ext=".md"):
        n = 1
        while True:
            label = stem if n == 1 else "%s (%d)" % (stem, n)
            path = "%s/%s%s" % (folder, label, ext) if folder else label + ext
            key = fold(path)
            if key not in self.used:
                self.used.add(key)
                return path
            n += 1


def _head(lines):
    return "\n".join("%s: %s" % (k, v) for k, v in lines if v) + "\n\n"


def _tag_text(rows):
    return ", ".join(sorted({t.name for t in rows}, key=fold))


def tag_names(obj):
    return sorted({t.name for t in obj.tags.all()}, key=fold)


def entry_text(entry):
    head = _head([("Title", entry.title), ("Date", entry.entry_date.isoformat()), ("Tags", _tag_text(entry.tags.all())), ("Location", entry.location)])
    return head + (entry.body or "").rstrip() + "\n"


def item_text(item):
    head = _head([("Title", item.title), ("Tags", _tag_text(item.tags.all())), ("Location", item.location)])
    return head + (item.body or "").rstrip() + "\n"


def entry_path(entry, folder):
    name = entry.entry_date.isoformat() + ("" if entry.sequence <= 1 else "-%d" % entry.sequence)
    return "%s/%s.md" % (folder, name)


def _folder_paths(user):
    rows = {f.pk: f for f in LibraryFolder.objects.filter(owner=user)}
    paths = {}
    for pk in rows:
        parts, seen, cur = [], set(), rows[pk]
        while cur is not None and cur.pk not in seen:
            seen.add(cur.pk)
            parts.append(safe_name(cur.name, "Folder"))
            cur = rows.get(cur.parent_id)
        paths[pk] = "/".join(reversed(parts))
    return paths


def write_readable(archive, user, prefix=""):
    """Write the readable Markdown copy of ``user``'s journal into an open zip, under ``prefix`` (for example ``"readable/"``).
    Only rows owned by ``user`` are read. Includes the Library even when it is off."""
    names = _Names()
    archive.writestr(prefix + "README.txt", README)
    for entry in Entry.objects.filter(owner=user).prefetch_related("tags").order_by("entry_date", "sequence"):
        path = entry_path(entry, "Bin/entries" if entry.in_bin else "entries")
        archive.writestr(prefix + names.take("", path[:-3]), entry_text(entry))
    paths = _folder_paths(user)
    items = LibraryItem.objects.filter(owner=user).prefetch_related("tags").order_by("id")
    for item in items:
        base = "Bin/Library" if item.in_bin else "Library"
        where = paths.get(item.folder_id, "")
        folder = base + ("/" + where if where else "")
        archive.writestr(prefix + names.take(folder, safe_name(item.title)), item_text(item))


def build_zip(user):
    """The whole export of ``user`` as zip bytes (the readable copy only)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        write_readable(archive, user)
    return out.getvalue()


# ---- date range book

def range_entries(user, start, end):
    """Entries (not in the Bin) from ``start`` to ``end`` inclusive, oldest first."""
    qs = Entry.objects.filter(owner=user, in_bin=False).prefetch_related("tags")
    if start:
        qs = qs.filter(entry_date__gte=start)
    if end:
        qs = qs.filter(entry_date__lte=end)
    return list(qs.order_by("entry_date", "sequence"))


#: Characters XML 1.0 cannot hold (control characters other than tab, newline and return, and the two non-characters). Word refuses a file that has one.
_XML_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
           '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
           '<w:pPr><w:keepNext/><w:spacing w:before="360" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
           '</w:styles>')


def _w(text, style=None, bold=False):
    props = ("<w:pPr><w:pStyle w:val=\"%s\"/></w:pPr>" % style) if style else ""
    run = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return '<w:p>%s<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (props, run, escape(_XML_ILLEGAL.sub('', text)))


def build_docx(entries):
    """A Word file (document.xml written by hand inside a zip): one heading per entry, its tags, then its text as plain paragraphs."""
    body = []
    for entry in entries:
        heading = entry.entry_date.strftime("%A %d %B %Y").replace(" 0", " ")
        if entry.title:
            heading += ": " + entry.title
        body.append(_w(heading, "Heading1"))
        extra = [t for t in (("Tags: " + _tag_text(entry.tags.all())) if entry.tags.all() else "", ("Location: " + entry.location) if entry.location else "") if t]
        for line in extra:
            body.append(_w(line))
        for para in plain(entry.body).split("\n"):
            body.append(_w(para.rstrip()))
    if not body:
        body.append(_w("No entries in this date range."))
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    document = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s</w:body></w:document>' % (ns, "".join(body))
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/styles.xml", _STYLES)
        archive.writestr("word/_rels/document.xml.rels", doc_rels)
    return out.getvalue()
