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
#: Thinning tiers (``plan_thinning``): everything from the last KEEP_ALL_DAYS days is kept; up to DAILY_UNTIL_DAYS days one version per day;
#: up to WEEKLY_UNTIL_DAYS days one per week; older than that one per month. The last version of each day, week or month is the one kept.
KEEP_ALL_DAYS = 7
DAILY_UNTIL_DAYS = 30
WEEKLY_UNTIL_DAYS = 365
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
    prune_versions(obj, now)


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
    prune_versions(entry, now)
    return version


def versions(entry):
    return list(entry.versions.order_by("-saved_at", "-id"))


def plan_thinning(rows, now):
    """Which versions the thinning rule drops. ``rows`` is ``(pk, saved_at, frozen)`` for one entry or item; returns the list of pks to delete.

    Tiers by age (see KEEP_ALL_DAYS and the two constants after it): all kept; one per day; one per week; one per month. In each day, week or
    month the LAST version is kept. Frozen versions (a restore, or a refused stale save) and the newest version are always kept. A kept frozen
    version does not stand in for a day, week or month, so the last ordinary version there is kept as well.
    """
    ordered = sorted(rows, key=lambda r: (r[1], r[0]), reverse=True)
    seen = set()
    drop = []
    for index, (pk, saved_at, frozen) in enumerate(ordered):
        age = now - saved_at
        if index == 0 or frozen or age < timedelta(days=KEEP_ALL_DAYS):
            continue
        local = timezone.localtime(saved_at) if timezone.is_aware(saved_at) else saved_at
        if age < timedelta(days=DAILY_UNTIL_DAYS):
            key = ("d", local.date())
        elif age < timedelta(days=WEEKLY_UNTIL_DAYS):
            iso = local.isocalendar()
            key = ("w", iso[0], iso[1])
        else:
            key = ("m", local.year, local.month)
        if key in seen:
            drop.append(pk)
        else:
            seen.add(key)
    return drop


def thinning_on(owner_id):
    """The owner's setting 'Thin out old versions automatically' (on when they have no settings row yet)."""
    from .models import JournalSettings

    flag = JournalSettings.objects.filter(owner_id=owner_id).values_list("thin_versions", flat=True).first()
    return True if flag is None else flag


def thin_versions(obj, now=None):
    """Apply the thinning rule to one entry or Library item. Returns the number of versions removed."""
    now = now or timezone.now()
    drop = plan_thinning(list(obj.versions.values_list("pk", "saved_at", "frozen")), now)
    if drop:
        EntryVersion.objects.filter(pk__in=drop).delete()
    return len(drop)


def prune_versions(obj, now=None):
    """After a new version: thin (when the owner has it on), then enforce the MAX_VERSIONS cap."""
    if thinning_on(obj.owner_id):
        thin_versions(obj, now)
    old = list(obj.versions.order_by("-saved_at", "-id").values_list("pk", flat=True)[MAX_VERSIONS:])
    if old:
        EntryVersion.objects.filter(pk__in=old).delete()


def thin_all(now=None):
    """Thin every entry and Library item whose owner has thinning on (the nightly job). Reads no text. Returns the number of versions removed."""
    from .models import JournalSettings

    now = now or timezone.now()
    off = set(JournalSettings.objects.filter(thin_versions=False).values_list("owner_id", flat=True))
    removed = 0
    for model in (Entry, LibraryItem):
        field = "item_id" if model is LibraryItem else "entry_id"
        owners = dict(model.objects.values_list("pk", "owner_id"))
        by_obj = {}
        for vpk, obj_id, saved_at, frozen in EntryVersion.objects.filter(**{field + "__isnull": False}).values_list("pk", field, "saved_at", "frozen"):
            if owners.get(obj_id) in off:
                continue
            by_obj.setdefault(obj_id, []).append((vpk, saved_at, frozen))
        drop = []
        for rows in by_obj.values():
            drop.extend(plan_thinning(rows, now))
        for i in range(0, len(drop), 500):
            EntryVersion.objects.filter(pk__in=drop[i:i + 500]).delete()
        removed += len(drop)
    return removed


#: The choices on the "delete older versions" page: key, days (None = all but the current), label.
OLDER_CHOICES = {"30": (30, "older than 30 days"), "90": (90, "older than 90 days"), "365": (365, "older than 1 year"), "all": (None, "all but the current text")}


def older_versions(obj, choice, now=None):
    """The versions ``delete_older`` would remove for ``choice``, as a queryset. The newest version (the current text) is never in it.

    "30", "90", "365": versions saved more than that many days ago, frozen ones excepted. "all": every version except the newest, frozen or not.
    """
    if choice not in OLDER_CHOICES:
        raise Http404("No such choice")
    days = OLDER_CHOICES[choice][0]
    latest = obj.versions.order_by("-saved_at", "-id").values_list("pk", flat=True).first()
    qs = obj.versions.exclude(pk=latest)
    if days is not None:
        qs = qs.filter(saved_at__lt=(now or timezone.now()) - timedelta(days=days), frozen=False)
    return qs


def older_text(choice):
    """The sentence the confirmation page shows for ``choice`` (the frozen-version rule is stated there)."""
    if choice == "all":
        return "All versions except the current text will be deleted, including versions made by Restore."
    return "Versions %s will be deleted. The current text and versions made by Restore are kept." % OLDER_CHOICES[choice][1]


def delete_older(obj, choice, now=None):
    qs = older_versions(obj, choice, now)
    count = qs.count()
    EntryVersion.objects.filter(pk__in=list(qs.values_list("pk", flat=True))).delete()
    return count


def delete_version(obj, version):
    """Delete one version of ``obj``. The newest (the current text) is refused with a 404. A frozen version can be deleted this way."""
    latest = obj.versions.order_by("-saved_at", "-id").values_list("pk", flat=True).first()
    if version.pk == latest or (version.item_id if isinstance(obj, LibraryItem) else version.entry_id) != obj.pk:
        raise Http404("No such version")
    version.delete()


def storage_figures(user):
    """``(number of versions, characters of title and body in them)`` for the owner's entries and Library items."""
    from django.db.models import Q, Sum
    from django.db.models.functions import Length

    qs = EntryVersion.objects.filter(Q(entry__owner=user) | Q(item__owner=user))
    row = qs.aggregate(n=Count("id"), t=Sum(Length("title")), b=Sum(Length("body")))
    return row["n"] or 0, (row["t"] or 0) + (row["b"] or 0)


@transaction.atomic
def restore_version(entry, version, now=None):
    """Put an old version's title and body back as a NEW version. Later versions are kept. Works for entries and Library items."""
    if (version.item_id if isinstance(entry, LibraryItem) else version.entry_id) != entry.pk:
        raise Http404("No such version")
    now = now or timezone.now()
    entry.title, entry.body, entry.changed_at = version.title, version.body, now
    entry.save()
    new = EntryVersion.objects.create(saved_at=now, title=version.title, body=version.body, frozen=True, **_link(entry))
    prune_versions(entry, now)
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
