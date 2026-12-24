"""Matter services for the Fee Register (R-FIRM-1, R-FIRM-3, R-FIRM-5, brief 5.12).

Ports ``matterService.ts`` to the Django ORM. Every function takes ``profile``
explicitly and never reads the request. A matter belongs to exactly one firm and
one group; its name is unique within the firm (case-insensitive). New matters
are active (``is_archived = False``). The UI says "Group"; the model is
``Group`` and the original error codes say PARTNER (``PARTNER_NOT_FOUND``) kept
verbatim.

Return shapes (consistent across this module): ``create_matter``,
``update_matter``, ``archive_matter``, ``unarchive_matter`` and ``get_matter``
return the ``Matter`` instance. ``list_matters`` returns a queryset ordered by
``Lower(group name)`` then ``Lower(matter name)`` with ``select_related`` on firm
and group so a caller reads names without an extra query.

The MOVE cascade (R-FIRM-3): when ``firm_id`` and/or ``group_id`` change,
``update_matter`` validates the target firm/group (the group must belong to the
target firm), rejects a name collision in the TARGET firm, then in one
``transaction.atomic()`` updates the matter AND every one of its memos
(``Memo.objects.filter(matter=...).update(firm=..., group=...)``) because memos
denormalise ``firm_id`` / ``group_id`` (R-DATA-5) and must stay in sync.

Case-insensitive uniqueness is checked in Python first (clean
``DUPLICATE_MATTER_NAME``, brief 15 Q2) with the DB ``UniqueConstraint`` as the
backstop. No module-level mutable state.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models.functions import Lower

from fees.errors import FeesError
from fees.models import Firm, Group, Matter, Memo
from fees.services import clients as clients_service, history, history_changes, memo_mail
from fees.services.memos import MAX_MEMO_TEXT, touch

__all__ = [
    "MAX_MATTER_NAME",
    "validate_name",
    "MEMO_DEFAULT_FIELDS",
    "CONTACT_FIELDS",
    "NO_PARTNER",
    "create_matter",
    "update_matter",
    "list_matters",
    "archive_matter",
    "unarchive_matter",
    "get_matter",
]

#: Matter names are 1 to 150 characters (R-FIRM-1).
MAX_MATTER_NAME = 150

#: The matter-level memo-default text fields (snapshotted onto a memo at create).
MEMO_DEFAULT_FIELDS = (
    "addressee_line1",
    "addressee_line2",
    "addressee_use_firm_name",
    "court_name",
    "client_position",
    "additional_details_left",
    "additional_details_right",
    "plaintiff_name",
    "plaintiff_type",
    "defendant_name",
    "defendant_type",
    "notes",
    "short_name",
)

#: The matter's contact person (Email Contact on a memo). Saved with the matter form but never copied onto a memo.
CONTACT_FIELDS = ("contact_nickname", "contact_email")


def validate_name(raw):
    """Trims and returns a matter name, or raises ``INVALID_MATTER_NAME`` (R-FIRM-1).

    A matter name is 1 to 150 characters after trimming.
    """
    trimmed = (raw or "").strip()
    if len(trimmed) < 1 or len(trimmed) > MAX_MATTER_NAME:
        raise FeesError(
            "INVALID_MATTER_NAME",
            f"Matter name must be between 1 and {MAX_MATTER_NAME} characters",
        )
    return trimmed


def auto_name(plaintiff_name, defendant_name):
    """The name of a matter saved with no name: ``Plaintiff v. Defendant`` (just the one that is filled in when only one is).
    ``""`` when both are blank. Cut to the 150-character name limit."""
    plaintiff, defendant = (plaintiff_name or "").strip(), (defendant_name or "").strip()
    name = f"{plaintiff} v. {defendant}" if plaintiff and defendant else plaintiff or defendant
    return name[:MAX_MATTER_NAME].strip()


def _name_or_auto(raw, plaintiff_name, defendant_name):
    """The trimmed ``raw`` name; when it is blank, the Plaintiff v. Defendant name. Raises ``INVALID_MATTER_NAME`` if neither exists."""
    if (raw or "").strip():
        return validate_name(raw)
    derived = auto_name(plaintiff_name, defendant_name)
    if not derived:
        raise FeesError("INVALID_MATTER_NAME", "Enter a matter name, or a plaintiff name and a defendant name to name it from")
    return derived


#: ``group_id`` meaning "no partner" (owner round 2026-11). ``update_matter`` keeps ``None`` as "unchanged", so clearing needs this.
NO_PARTNER = "none"


def _group_in_firm_or_raise(profile, firm_id, group_id):
    """Returns the group if it belongs to ``firm_id`` in this profile, else raises. No partner (``None`` / ``NO_PARTNER``) gives None."""
    if group_id in (None, NO_PARTNER):
        return None
    group = Group.objects.filter(
        profile=profile, pk=group_id, firm_id=firm_id
    ).first()
    if group is None:
        raise FeesError(
            "PARTNER_NOT_FOUND",
            f"Partner {group_id} is not part of firm {firm_id}",
        )
    return group


#: Matter fields with a hand-written label in the History (the memo defaults use ``history_changes.label_of``).
_HISTORY_LABELS = {"name": "Name", "firm": "Firm", "group": "Partner", "client": "Client", "is_archived": "Archived"}


def _history_labels(names):
    """``{field: label}`` for the Matter fields in ``names`` that an edit may list."""
    return {name: _HISTORY_LABELS.get(name) or history_changes.label_of(name) for name in names}


def _collect_memo_defaults(values):
    """Picks the memo-default fields present in ``values`` (a dict), trimming short_name."""
    out = {}
    court_name = values.get("court_name")
    if court_name is not None and len(str(court_name)) > MAX_MEMO_TEXT:
        raise FeesError(
            "INVALID_MATTER",
            f"Court name must be at most {MAX_MEMO_TEXT} characters",
        )
    for field in MEMO_DEFAULT_FIELDS:
        if field not in values:
            continue
        value = values[field]
        if field == "addressee_use_firm_name":
            out[field] = bool(value)
        elif field == "short_name":
            out[field] = (value or "").strip()
        else:
            out[field] = value if value is not None else ""
    try:
        if "contact_nickname" in values:
            out["contact_nickname"] = memo_mail.clean_nickname(values["contact_nickname"])
        if "contact_email" in values:
            out["contact_email"] = memo_mail.clean_email(values["contact_email"], "The contact's email address")
    except ValueError as err:
        raise FeesError("INVALID_MATTER", str(err)) from err
    return out


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

def create_matter(profile, firm_id, group_id, name, **memo_defaults):
    """Creates an active matter under a firm and group (R-FIRM-1, R-FIRM-5).

    Validates the name (``INVALID_MATTER_NAME``), requires the firm to exist
    (``FIRM_NOT_FOUND``) and the group to belong to that firm
    (``PARTNER_NOT_FOUND``), and rejects a case-insensitive duplicate name within
    the firm (``DUPLICATE_MATTER_NAME``). ``memo_defaults`` are the optional
    matter-level memo-default text fields. Returns the created ``Matter``.
    """
    clean = _name_or_auto(name, memo_defaults.get("plaintiff_name"), memo_defaults.get("defendant_name"))

    firm = Firm.objects.filter(profile=profile, pk=firm_id).first()
    if firm is None:
        raise FeesError("FIRM_NOT_FOUND", f"Firm {firm_id} not found")

    group = _group_in_firm_or_raise(profile, firm_id, group_id)

    if Matter.objects.filter(profile=profile, firm=firm, name__iexact=clean).exists():
        raise FeesError(
            "DUPLICATE_MATTER_NAME",
            f'A matter named "{clean}" already exists in this firm',
        )

    fields = {
        "profile": profile,
        "firm": firm,
        "group": group,
        "name": clean,
        "is_archived": False,
    }
    fields.update(_collect_memo_defaults(memo_defaults))
    with transaction.atomic():
        matter = Matter.objects.create(**fields)
        history.record(profile, "create", "matter", matter.pk, f"Added matter {matter.name}")
        touch(profile)
    return matter


# ---------------------------------------------------------------------------
# Update (rename + the firm/group MOVE that cascades to memos)
# ---------------------------------------------------------------------------

def update_matter(profile, matter_id, name=None, firm_id=None, group_id=None, **memo_defaults):
    """Renames and/or MOVES a matter, cascading a move to its memos (R-FIRM-3).

    ``name``, ``firm_id`` and ``group_id`` default to ``None`` meaning
    "unchanged". When ``firm_id`` and/or ``group_id`` change, the target firm must
    exist (``FIRM_NOT_FOUND``) and the target group must belong to the target firm
    (``PARTNER_NOT_FOUND``). A rename or a move checks the TARGET firm for a
    case-insensitive name collision (``DUPLICATE_MATTER_NAME``). A move to another firm also gives the matter that firm's client of the
    same name as its client (a client belongs to one firm; the target firm's one is reused, else made). The matter row and
    ALL its memos are updated in one ``transaction.atomic()`` so the denormalised
    ``firm_id`` / ``group_id`` on memos stay in step with the matter. The
    matter-level memo-default fields in ``memo_defaults`` are also applied.
    Returns the ``Matter``.
    """
    matter = Matter.objects.filter(profile=profile, pk=matter_id).first()
    if matter is None:
        raise FeesError("MATTER_NOT_FOUND", f"Matter {matter_id} not found")

    target_firm_id = firm_id if firm_id is not None else matter.firm_id
    if group_id == NO_PARTNER:
        target_group_id = None
    else:
        target_group_id = group_id if group_id is not None else matter.group_id
    moved = target_firm_id != matter.firm_id or target_group_id != matter.group_id

    if moved:
        target_firm = Firm.objects.filter(profile=profile, pk=target_firm_id).first()
        if target_firm is None:
            raise FeesError("FIRM_NOT_FOUND", f"Firm {target_firm_id} not found")
        _group_in_firm_or_raise(profile, target_firm_id, target_group_id)

    # A blank name is the Plaintiff v. Defendant name. A matter that has no name box (it is removed in Settings) and is still named
    # that way keeps following its parties when they change.
    plaintiff = memo_defaults.get("plaintiff_name", matter.plaintiff_name)
    defendant = memo_defaults.get("defendant_name", matter.defendant_name)
    if name is None and matter.name == auto_name(matter.plaintiff_name, matter.defendant_name):
        derived = auto_name(plaintiff, defendant)
        if derived and derived != matter.name:
            name = derived

    # Name uniqueness is always checked against the TARGET firm.
    new_name = None
    if name is not None:
        new_name = _name_or_auto(name, plaintiff, defendant)
        clash_name = new_name
    elif moved:
        clash_name = matter.name
    else:
        clash_name = None

    if clash_name is not None:
        dupe = (
            Matter.objects.filter(
                profile=profile, firm_id=target_firm_id, name__iexact=clash_name
            )
            .exclude(pk=matter.pk)
            .exists()
        )
        if dupe:
            raise FeesError(
                "DUPLICATE_MATTER_NAME",
                f'A matter named "{clash_name}" already exists in this firm',
            )

    memo_default_updates = _collect_memo_defaults(memo_defaults)

    with transaction.atomic():
        labels = _history_labels(["name", "firm", "group", "client", *memo_default_updates])
        before = history_changes.snapshot_of(matter, labels)
        update_fields = []
        if new_name is not None:
            matter.name = new_name
            update_fields.append("name")
        if moved:
            matter.firm_id = target_firm_id
            matter.group_id = target_group_id
            update_fields.extend(["firm", "group"])
        for field, value in memo_default_updates.items():
            setattr(matter, field, value)
            update_fields.append(field)
        if update_fields:
            update_fields.append("updated_at")
            matter.save(update_fields=update_fields)
        if moved:
            Memo.objects.filter(profile=profile, matter=matter).update(
                firm_id=target_firm_id, group_id=target_group_id
            )
            if matter.client_id and matter.client.firm_id != target_firm_id:
                # A client belongs to one firm: the matter takes the target firm's client of the same name (made if needed).
                clients_service.set_matter_client(profile, matter, clients_service.for_firm(profile, target_firm_id, matter.client))
        if update_fields:
            verb = "Moved" if moved else "Changed"
            changes = history_changes.diff_fields(before, history_changes.snapshot_saved(matter, labels), labels)
            history.record(profile, "move" if moved else "update", "matter", matter.pk, f"{verb} matter {matter.name}", changes=changes)
        touch(profile)

    return matter


# ---------------------------------------------------------------------------
# List / Get
# ---------------------------------------------------------------------------

def list_matters(profile, firm_id=None, status_filter="all"):
    """Matters ordered by ``Lower(group name)`` then ``Lower(matter name)`` (R-FIRM-4).

    Optionally scoped to ``firm_id``. ``status_filter`` is ``"all"`` /
    ``"active"`` / ``"archived"`` on ``is_archived``. ``select_related`` on firm
    and group avoids an N+1 when reading their names. Returns a queryset.
    """
    qs = Matter.objects.filter(profile=profile).select_related("firm", "group")
    if firm_id is not None:
        qs = qs.filter(firm_id=firm_id)
    if status_filter == "active":
        qs = qs.filter(is_archived=False)
    elif status_filter == "archived":
        qs = qs.filter(is_archived=True)
    return qs.order_by(Lower("group__name"), Lower("name"))


def get_matter(profile, matter_id):
    """Returns a matter (with firm and group preloaded) for the matter page.

    Raises ``MATTER_NOT_FOUND`` if missing or not in this profile. The returned
    instance carries all the memo-default fields.
    """
    matter = (
        Matter.objects.filter(profile=profile, pk=matter_id)
        .select_related("firm", "group", "client")
        .first()
    )
    if matter is None:
        raise FeesError("MATTER_NOT_FOUND", f"Matter {matter_id} not found")
    return matter


# ---------------------------------------------------------------------------
# Archive / Unarchive
# ---------------------------------------------------------------------------

def _set_archived(profile, matter_id, archived):
    matter = Matter.objects.filter(profile=profile, pk=matter_id).first()
    if matter is None:
        raise FeesError("MATTER_NOT_FOUND", f"Matter {matter_id} not found")
    with transaction.atomic():
        if matter.is_archived != archived:
            matter.is_archived = archived
            matter.save(update_fields=["is_archived", "updated_at"])
            history.record(
                profile, "update", "matter", matter.pk,
                f"{'Archived' if archived else 'Unarchived'} matter {matter.name}",
                changes=[["Archived", "No" if archived else "Yes", "Yes" if archived else "No"]],
            )
        touch(profile)
    return matter


def archive_matter(profile, matter_id):
    """Archives a matter (``is_archived = True``). Returns the ``Matter`` (R-FIRM-5)."""
    return _set_archived(profile, matter_id, True)


def unarchive_matter(profile, matter_id):
    """Unarchives a matter (``is_archived = False``). Returns the ``Matter``."""
    return _set_archived(profile, matter_id, False)
