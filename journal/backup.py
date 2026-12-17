"""The emailed journal backup (weekly, and "Back up now"). docs/JOURNAL.md has the owner's warning about what this costs.

The file is the owner's rows (entries, versions, tags, Library folders and items) as one JSON file inside an ordinary zip (``zipfile``,
deflate). It has NO password and is not encrypted: anyone who can read the mailbox can read the journal. The email body holds counts and
dates only, never journal text. Only rows owned by the user are read. Nothing here raises to the nightly job: every outcome is recorded on ``JournalSettings``.
"""
import io
import json
import zipfile
from datetime import timedelta

from django.utils import timezone

from mailer import sender
from mailer import services as mail_services
from mailer.models import DEFAULT_MAX_MB

from .home import name as journal_name
from .models import Entry, EntryTag, EntryVersion, ItemTag, JournalSettings, LibraryFolder, LibraryItem, Tag

FORMAT = "quill-journal-backup"
VERSION = 1
INTERVAL_DAYS = 7
#: The attachment cap. Mail providers count the base64 form (about a third larger); this is the mailer's own default cap.
MAX_BYTES = DEFAULT_MAX_MB * 1024 * 1024
CONTENT_TYPE = "application/zip"
#: The one file inside the zip.
MEMBER = "journal-backup.json"
#: Refuse to unpack a file that claims to hold more than this (a damaged or hostile zip).
MAX_UNPACKED = 500 * 1024 * 1024


def _iso(value):
    return value.isoformat() if value else None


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
    """``(bytes, counts)``: the backup file for ``user``, an ordinary zip with no password."""
    data = snapshot(user)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MEMBER, text.encode("utf-8"))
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


def deliver(to, subject, body, attachment=None):
    """Send one email. ``attachment`` is ``(name, bytes)``. The single place that touches the mailer (tests replace it)."""
    message = sender.build_message(subject, body, [to])
    if attachment:
        message.attach(attachment[0], attachment[1], CONTENT_TYPE)
    message.send(fail_silently=False)


def _body(stamp, number, size_kb, name):
    return (
        "Your journal backup, made %s.\n\n"
        "It holds %d entries, %d earlier versions, %d Library items in %d folders and %d tags.\n"
        "Attached: %s (%d KB). It is an ordinary zip file with no password, so anyone who can open this email can read your journal.\n\n"
        "To put it back, run on the server: python manage.py journal_restore_backup %s --list\n"
        "Nothing the journal says is written in this email. Please keep the file somewhere safe and do not forward it."
    ) % (stamp, number["entries"], number["versions"], number["items"], number["folders"], number["tags"], name, size_kb, name)


def _too_large_body(stamp, size_mb):
    return (
        "Your journal backup, made %s, is too big to email (%.1f MB; the limit is %d MB).\n\n"
        "No backup file is attached. Please open Journal > Settings > Backup and export and use Export everything to keep a copy.\n"
        "This notice is sent once a week until the journal fits again." % (stamp, size_mb, MAX_BYTES // (1024 * 1024))
    )


def is_due(row, now=None):
    now = now or timezone.now()
    marks = [m for m in (row.last_backup_at, row.last_backup_notice_at) if m]
    return not marks or now - max(marks) >= timedelta(days=INTERVAL_DAYS)


def _record(row, error="", sent=False, notice=False, now=None):
    row.last_backup_error = error[:300]
    fields = ["last_backup_error"]
    if sent:
        row.last_backup_at = now
        fields.append("last_backup_at")
    if notice:
        row.last_backup_notice_at = now
        fields.append("last_backup_notice_at")
    row.save(update_fields=fields)


def send_backup(row, now=None):
    """Build and email the backup for the owner of ``row`` (a ``JournalSettings``). Returns ``(ok, message)``; never raises.

    The outcome is saved on the row: success moves ``last_backup_at``; a failure only records the error, so the next nightly run tries again.
    A file over the cap is not attached: a plain notice goes instead (and counts as this week's send, so it is not repeated nightly)."""
    now = now or timezone.now()
    to = (row.owner.email or "").strip()
    if not to:
        return False, "There is no email address on your account, so the backup cannot be sent. Add one first."
    if not mail_services.is_configured():
        return False, "Email is not set up on this server (EMAIL_HOST is missing), so the backup cannot be sent."
    stamp = timezone.localtime(now).strftime("%Y-%m-%d")
    subject = "%s %s backup %s" % (sender.site_name(), journal_name(), stamp)
    try:
        raw, number = build_file(row.owner)  # the 15 MB cap counts the zip
        if len(raw) > MAX_BYTES:
            deliver(to, subject + " (too large)", _too_large_body(stamp, len(raw) / 1048576))
            text = "The journal is too big to email (%.1f MB, limit %d MB). A notice was sent instead. Use Export everything." % (
                len(raw) / 1048576, MAX_BYTES // 1048576)
            _record(row, text, notice=True, now=now)
            return False, text
        name = file_name(now)
        deliver(to, subject, _body(stamp, number, max(1, len(raw) // 1024), name), (name, raw))
    except Exception as exc:
        detail = sender.describe_smtp_error(exc)
        _record(row, "Failed: " + detail, now=now)
        return False, "The backup could not be sent: " + detail
    _record(row, "", sent=True, now=now)
    return True, "Backup sent to %s (%d KB)." % (to, max(1, len(raw) // 1024))


def run_due(now=None):
    """The nightly run: send to each journal owner whose last backup is a week old. Returns a list of ``(username, ok, message)``."""
    now = now or timezone.now()
    results = []
    rows = JournalSettings.objects.select_related("owner").exclude(passcode_hash="").filter(owner__is_active=True, owner__journal_enabled=True).order_by("id")
    for row in rows:
        if not (row.owner.email or "").strip() or not is_due(row, now):
            continue
        try:
            ok, message = send_backup(row, now)
        except Exception as exc:  # never let one owner stop the nightly job
            ok, message = False, "Unexpected error: %s" % exc.__class__.__name__
        results.append((row.owner.get_username(), ok, message))
    return results


def status(user):
    """What the Settings card shows."""
    row = JournalSettings.objects.filter(owner=user).first()
    return {
        "last_at": row.last_backup_at if row else None,
        "error": row.last_backup_error if row else "",
        "email": (user.email or "").strip(),
        "configured": mail_services.is_configured(),
        "interval_days": INTERVAL_DAYS,
        "max_mb": MAX_BYTES // 1048576,
    }
