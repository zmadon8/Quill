"""Entry rules: saving, versions, Bin, and the queries behind Today, Timeline, Calendar and On this day.

Every function takes the owner (a user) and filters on it, so a caller cannot reach another person's rows by passing an id.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Max
from django.db.models.functions import ExtractMonth, ExtractYear
from django.http import Http404
from django.utils import timezone

from . import tags as tag_service
from .textutil import strip_controls
from .models import Entry, EntryVersion, LibraryItem

#: Typing within this long of the last saved version changes that version instead of making a new one (one version per sitting).
VERSION_GAP = timedelta(minutes=5)
#: The most versions kept for one entry (the spec asks for at least 30; older ones beyond this are pruned).
MAX_VERSIONS = 100
BIN_DAYS = 30
MAX_TITLE = 300
MAX_BODY = 200_000
MAX_LOCATION = 200


class Conflict(Exception):
    """A save was based on an older copy than the one stored (another device or tab saved since). Nothing was overwritten.

    ``entry`` is the stored row (an Entry or a Library item). The sender's text was kept as a frozen version of it, so it is not lost.
    """

    def __init__(self, entry):
        super().__init__("stale save")
        self.entry = entry


def changed_ms(obj):
    """The row's last-changed time in milliseconds: the revision a save is based on."""
    return int(obj.changed_at.timestamp() * 1000)


def keep_copy(obj, fields, now):
    """Keep the text of a refused stale save as a frozen version (never merged into another version), unless the row already has exactly it."""
    latest = obj.versions.order_by("-saved_at", "-id").first()
    same_as_row = fields["title"] == obj.title and fields["body"] == obj.body
    same_as_latest = latest is not None and latest.title == fields["title"] and latest.body == fields["body"]
    if same_as_row or same_as_latest or not (fields["title"] or fields["body"]):
        return
    EntryVersion.objects.create(saved_at=now, title=fields["title"], body=fields["body"], frozen=True, **_link(obj))
    old = list(obj.versions.order_by("-saved_at", "-id").values_list("pk", flat=True)[MAX_VERSIONS:])
    if old:
        EntryVersion.objects.filter(pk__in=old).delete()


def check_base(obj, base_ms, fields=None):
    """Refuse a save whose ``base_ms`` (the revision the sender last saw, 0 for a page that opened empty) is older than the stored row.

    ``base_ms`` None means the sender did not say (scripts and old pages): the save goes ahead as before.
    ``fields`` (the cleaned title, body and location being sent): when they equal the stored ones nothing can be overwritten, so the save is
    not a conflict. That is the retry of a save that committed while its reply was lost: it carries the old revision but the same text.
    The caller keeps the sender's text with ``keep_copy`` AFTER the failed transaction (a rollback would undo it).
    """
    if base_ms is None or changed_ms(obj) <= base_ms:
        return
    if fields is not None and all(getattr(obj, name) == fields[name] for name in ("title", "body", "location")):
        return
    raise Conflict(obj)


def lock_row(obj):
    """The row read again under a lock (inside a transaction), so two saves on the same revision cannot both pass ``check_base``."""
    return type(obj).objects.select_for_update().get(pk=obj.pk)


def today():
    return timezone.localdate()


def get_entry(user, pk, include_bin=False):
    """The owner's entry or 404 (also for someone else's, an Admin's included)."""
    qs = Entry.objects.filter(owner=user, pk=pk)
    if not include_bin:
        qs = qs.filter(in_bin=False)
    try:
        return qs.get()
    except Entry.DoesNotExist:
        raise Http404("No such entry") from None


def entries_on(user, day):
    return list(Entry.objects.filter(owner=user, entry_date=day, in_bin=False).order_by("sequence", "id"))


def _next_sequence(user, day):
    top = Entry.objects.filter(owner=user, entry_date=day).aggregate(m=Max("sequence"))["m"]
    return (top or 0) + 1


def clean(data):
    return {
        "title": strip_controls(data.get("title"))[:MAX_TITLE],
        "body": strip_controls(data.get("body"))[:MAX_BODY],
        "location": " ".join(strip_controls(data.get("location")).split())[:MAX_LOCATION],
    }


def save(user, data, entry=None, day=None, new=False, now=None, base_ms=None):
    """``_save`` plus conflict handling: a stale save keeps the sender's text as a frozen version and raises ``Conflict``."""
    try:
        return _save(user, data, entry, day, new, now, base_ms)
    except Conflict as conflict:
        keep_copy(conflict.entry, clean(data), now or timezone.now())
        raise


@transaction.atomic
def _save(user, data, entry=None, day=None, new=False, now=None, base_ms=None):
    """Create or update an entry from autosave data (``title``, ``body``, ``location``, ``tags`` list or None). Returns ``(entry, created)``.

    No entry and no ``new``: the day's existing entry is used (one entry per day by default); only when there is none is a row created.
    ``new=True`` always adds a further entry for ``day`` (the second entry of the day). A changed ``day`` on an existing entry moves it.
    ``base_ms`` is the revision the editor last saw (see ``check_base``). A stored row newer than that raises ``Conflict`` and is not changed.
    """
    now = now or timezone.now()
    fields = clean(data)
    created = False
    if entry is None:
        day = day or today()
        if not new:
            found = entries_on(user, day)
            entry = found[0] if found else None
        if entry is None:
            entry = Entry(owner=user, entry_date=day, sequence=_next_sequence(user, day), created_at=now, changed_at=now, **fields)
            entry.save()
            created = True
            _record_version(entry, now)
    if not created:
        entry = lock_row(entry)
        check_base(entry, base_ms, fields)
        changed = False
        if day and day != entry.entry_date:
            entry.entry_date = day
            entry.sequence = _next_sequence(user, day)
            changed = True
        text_changed = fields["title"] != entry.title or fields["body"] != entry.body
        for name, value in fields.items():
            if getattr(entry, name) != value:
                setattr(entry, name, value)
                changed = True
        if changed:
            entry.changed_at = now
            entry.save()
        if text_changed:
            _record_version(entry, now)
    if data.get("tags") is not None:
        tag_service.set_for_entry(entry, data["tags"])
    return entry, created


def _link(obj):
    """The EntryVersion field that points at ``obj``: an Entry or a Library item (both keep versions the same way)."""
    return {"item": obj} if isinstance(obj, LibraryItem) else {"entry": obj}


def _record_version(entry, now):
    latest = entry.versions.order_by("-saved_at", "-id").first()
    if latest is not None and latest.title == entry.title and latest.body == entry.body:
        return latest
    if latest is not None and not latest.frozen and now - latest.saved_at < VERSION_GAP:
        latest.title, latest.body, latest.saved_at = entry.title, entry.body, now
        latest.save(update_fields=["title", "body", "saved_at"])
        return latest
    version = EntryVersion.objects.create(saved_at=now, title=entry.title, body=entry.body, **_link(entry))
    old = list(entry.versions.order_by("-saved_at", "-id").values_list("pk", flat=True)[MAX_VERSIONS:])
    if old:
        EntryVersion.objects.filter(pk__in=old).delete()
    return version


def versions(entry):
    return list(entry.versions.order_by("-saved_at", "-id"))


@transaction.atomic
def restore_version(entry, version, now=None):
    """Put an old version's title and body back as a NEW version. Later versions are kept. Works for entries and Library items."""
    if (version.item_id if isinstance(entry, LibraryItem) else version.entry_id) != entry.pk:
        raise Http404("No such version")
    now = now or timezone.now()
    entry.title, entry.body, entry.changed_at = version.title, version.body, now
    entry.save()
    new = EntryVersion.objects.create(saved_at=now, title=version.title, body=version.body, frozen=True, **_link(entry))
    old = list(entry.versions.order_by("-saved_at", "-id").values_list("pk", flat=True)[MAX_VERSIONS:])
    if old:
        EntryVersion.objects.filter(pk__in=old).delete()
    return new


def move_to_bin(entry, now=None):
    entry.in_bin = True
    entry.binned_at = now or timezone.now()
    entry.save(update_fields=["in_bin", "binned_at"])


def restore_from_bin(entry):
    entry.in_bin = False
    entry.binned_at = None
    entry.save(update_fields=["in_bin", "binned_at"])


def binned(user):
    return list(Entry.objects.filter(owner=user, in_bin=True).order_by("-binned_at"))


def days_left(entry, now=None):
    now = now or timezone.now()
    return max(0, (entry.binned_at + timedelta(days=BIN_DAYS) - now).days)


def purge_bin(now=None, user=None):
    """Delete entries and Library items that have been in the Bin for 30 days or more. Returns the number removed. ``user`` limits it to one owner."""
    now = now or timezone.now()
    qs = Entry.objects.filter(in_bin=True, binned_at__lte=now - timedelta(days=BIN_DAYS))
    if user is not None:
        qs = qs.filter(owner=user)
    ids = list(qs.values_list("pk", flat=True))
    if ids:
        # Delete by id with the text columns left unloaded, so the job needs no key to remove rows it never reads.
        Entry.objects.filter(pk__in=ids).defer("title", "body", "location").delete()
    items = LibraryItem.objects.filter(in_bin=True, binned_at__lte=now - timedelta(days=BIN_DAYS))
    if user is not None:
        items = items.filter(owner=user)
    item_ids = list(items.values_list("pk", flat=True))
    if item_ids:
        LibraryItem.objects.filter(pk__in=item_ids).defer("title", "body", "location").delete()
    return len(ids) + len(item_ids)


def on_this_day(user, day):
    """Entries from the same month and day in earlier years, newest first."""
    return list(
        Entry.objects.filter(owner=user, in_bin=False, entry_date__month=day.month, entry_date__day=day.day, entry_date__year__lt=day.year)
        .order_by("-entry_date", "sequence")
    )


def month_counts(user, tag=None, year=None):
    qs = Entry.objects.filter(owner=user, in_bin=False)
    if tag is not None:
        qs = qs.filter(entrytag__tag=tag)
    if year:
        qs = qs.filter(entry_date__year=year)
    rows = qs.order_by().annotate(y=ExtractYear("entry_date"), m=ExtractMonth("entry_date")).values("y", "m").annotate(n=Count("id", distinct=True))
    return {(r["y"], r["m"]): r["n"] for r in rows}


def years(user):
    return sorted({d.year for d in Entry.objects.filter(owner=user, in_bin=False).dates("entry_date", "year")}, reverse=True)
