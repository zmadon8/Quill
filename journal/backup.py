"""The manual journal backup: the owner presses "Download backup" and the zip goes only to their own browser. Nothing is emailed.

The zip is an ordinary zip (``zipfile``, deflate). It has NO password and is not encrypted: anyone who gets the file can read the journal, so
keep it somewhere safe. It holds ``journal-backup.json`` (every entry, every earlier version, tags, the Library and the journal's settings;
the file ``journal_restore_backup`` reads) and a ``readable/`` folder with the same text as Markdown files (see ``journal/export.py``).
Only rows owned by the user are read.
"""
import io
import json
import zipfile

from django.utils import timezone

from . import export
from .models import Entry, EntryTag, EntryVersion, ItemTag, JournalSettings, LibraryFolder, LibraryItem, Tag

FORMAT = "quill-journal-backup"
VERSION = 1
#: The one file inside the zip.
MEMBER = "journal-backup.json"
#: The readable Markdown copy sits under this folder in the same zip.
READABLE = "readable/"
#: Refuse to unpack a file that claims to hold more than this (a damaged or hostile zip).
MAX_UNPACKED = 500 * 1024 * 1024


def _iso(value):
    return value.isoformat() if value else None


#: The journal's own options (never the passcode, its hash or the failed-attempt counters).
SETTING_FIELDS = ("opening_screen", "lock_timeout_minutes", "library_enabled", "passcode_enabled", "entries_enabled", "show_on_this_day", "open_older_read_only", "thin_versions",
                  "focus_width", "default_align", "library_tags_shared", "calendar_untitled_text")


def settings_data(user):
    row = JournalSettings.objects.filter(owner=user).first()
    return {f: getattr(row, f) for f in SETTING_FIELDS} if row else {}


def snapshot(user):
    """The owner's journal as plain data (a dict). Reads only rows owned by ``user``."""
    entries = list(Entry.objects.filter(owner=user).order_by("id"))
    entry_ids = {e.pk for e in entries}
    items = list(LibraryItem.objects.filter(owner=user).order_by("id"))
    item_ids = {i.pk for i in items}
    return {
        "format": FORMAT,
        "version": VERSION,
        "made_at": _iso(timezone.now()),
        "settings": settings_data(user),
        "tags": [{"id": t.pk, "scope": t.scope, "name": t.name} for t in Tag.objects.filter(owner=user).order_by("id")],
        "entries": [{
            "id": e.pk, "entry_date": e.entry_date.isoformat(), "sequence": e.sequence, "created_at": _iso(e.created_at),
            "changed_at": _iso(e.changed_at), "title": e.title, "body": e.body, "location": e.location,
            "in_bin": e.in_bin, "binned_at": _iso(e.binned_at),
        } for e in entries],
        "entry_tags": [{"entry": r.entry_id, "tag": r.tag_id} for r in EntryTag.objects.filter(entry_id__in=entry_ids).order_by("id")],
        "folders": [{"id": f.pk, "parent": f.parent_id, "name": f.name} for f in LibraryFolder.objects.filter(owner=user).order_by("id")],
        "items": [{
            "id": i.pk, "folder": i.folder_id, "had_folder": i.had_folder, "title": i.title, "body": i.body, "location": i.location,
            "pinned": i.pinned, "created_at": _iso(i.created_at), "changed_at": _iso(i.changed_at), "in_bin": i.in_bin,
            "binned_at": _iso(i.binned_at),
        } for i in items],
        "item_tags": [{"item": r.item_id, "tag": r.tag_id} for r in ItemTag.objects.filter(item_id__in=item_ids).order_by("id")],
        "versions": [{
            "entry": v.entry_id, "item": v.item_id, "saved_at": _iso(v.saved_at), "title": v.title, "body": v.body, "frozen": v.frozen,
        } for v in EntryVersion.objects.filter(entry_id__in=entry_ids).order_by("id")] + [{
            "entry": None, "item": v.item_id, "saved_at": _iso(v.saved_at), "title": v.title, "body": v.body, "frozen": v.frozen,
        } for v in EntryVersion.objects.filter(item_id__in=item_ids).order_by("id")],
    }


def counts(data):
    return {k: len(data[k]) for k in ("entries", "versions", "items", "folders", "tags")}


def build_file(user):
    """``(bytes, counts)``: the backup file for ``user``, an ordinary zip with no password (the JSON plus the readable Markdown copy)."""
    data = snapshot(user)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MEMBER, text.encode("utf-8"))
        export.write_readable(archive, user, READABLE)
    return buffer.getvalue(), counts(data)


def read_file(raw):
    """The data inside a backup zip. Raises ``ValueError`` (``zipfile.BadZipFile`` is one) when it is not a journal backup."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            info = archive.getinfo(MEMBER)
            if info.file_size > MAX_UNPACKED:
                raise ValueError("This backup is too large to read.")
            data = json.loads(archive.read(info).decode("utf-8"))
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("This is not a journal backup file.") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("This is not a journal backup file.")
    return data


def file_name(now=None):
    return "journal-backup-%s.zip" % timezone.localtime(now or timezone.now()).strftime("%Y-%m-%d")


def mark_downloaded(user, now=None):
    """Remember when the owner last downloaded a backup (shown on Settings)."""
    JournalSettings.objects.filter(owner=user).update(last_backup_at=now or timezone.now())


def last_downloaded(user):
    row = JournalSettings.objects.filter(owner=user).first()
    return row.last_backup_at if row else None
