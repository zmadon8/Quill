"""The edit history (plan 6 and 16.4), capped at the newest ``MAX_ROWS`` changes per profile (D246).

``record`` writes one ``InvestmentHistory`` row holding a full JSON snapshot of the record at that version, then ``prune`` removes
the rows older than the newest ``MAX_ROWS`` of that profile. Rows are never changed. A deleted entry can be restored from its
``delete`` row (``restore``) while that row is still kept: the row is re-created with the same id and the whole history is
re-checked first, so a restore that would break a selling limit is refused. A delete row pruned away cannot be restored.
"""
import datetime
import uuid
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Q

from accounts.models import Profile
from investments.errors import InvestmentsError, not_found
from investments.models import (
    STATUS_FINAL, STATUS_TENTATIVE, AltValue, CorporateActionResponse, Dividend, Folio, InvestmentHistory, Switch, Transaction, Transfer, new_group,
)

#: record_type -> model. Only these are logged (plan 6: transactions, dividends, corporate action confirmations, folio
#: numbers, alternative investment values; the later phases add dividends and confirmations here).
RECORD_MODELS = {
    "transaction": Transaction,
    "transfer": Transfer,
    "switch": Switch,
    "folio": Folio,
    "altvalue": AltValue,
    "dividend": Dividend,
    "ca_response": CorporateActionResponse,
}
TYPE_LABELS = {"transaction": "Transaction", "transfer": "Transfer", "switch": "Switch", "folio": "Folio number",
               "altvalue": "Alternative value",
               "dividend": "Dividend", "ca_response": "Corporate action confirmation"}


def record_type_of(obj):
    for name, model in RECORD_MODELS.items():
        if isinstance(obj, model):
            return name
    raise ValueError(f"{type(obj).__name__} is not a logged record")


def _plain(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def snapshot_of(obj):
    """All the record's columns as JSON-safe values (foreign keys as ids, Decimals as text)."""
    return {f.attname: _plain(getattr(obj, f.attname)) for f in obj._meta.concrete_fields}


def _instrument_id(obj, snap):
    if "instrument_id" in snap:
        return snap.get("instrument_id")
    action = getattr(obj, "action", None)
    return getattr(action, "instrument_id", None)


#: How many rows of history a profile keeps (the newest ones).
MAX_ROWS = 100


def _prunable(profile):
    """The profile's history rows that ``prune`` would delete (none when it holds ``MAX_ROWS`` or fewer)."""
    rows = InvestmentHistory.objects.filter(profile=profile)
    boundary = list(rows.order_by("-changed_at", "-id").values_list("changed_at", "pk")[MAX_ROWS - 1:MAX_ROWS])
    if not boundary:
        return rows.none()
    when, pk = boundary[0]
    kept_switch_groups = rows.filter(record_type="switch", group__isnull=False).filter(
        Q(changed_at__gt=when) | Q(changed_at=when, pk__gte=pk)).values("group")
    keep = rows.filter(record_type="transaction", group__in=kept_switch_groups).values("pk")
    return rows.filter(Q(changed_at__lt=when) | Q(changed_at=when, pk__lt=pk)).exclude(pk__in=keep)


def prune(profile):
    """Delete the profile's history rows older than its newest ``MAX_ROWS`` (ordered ``-changed_at, -id`` like ``rows_for``).
    One exception: the ``transaction`` rows logged in the same group as a kept ``switch`` row stay, because
    ``attach_portfolio_names`` reads them to name the switch's portfolios. Returns the number of rows deleted."""
    return _prunable(profile).delete()[0]


def oversized_profile_ids():
    """Ids of the profiles with rows ``prune`` would delete (for the nightly catch-up). A profile above ``MAX_ROWS`` only
    because of kept switch transaction rows is not listed."""
    from django.db.models import Count

    counted = InvestmentHistory.objects.order_by().values("profile").annotate(n=Count("id")).filter(n__gt=MAX_ROWS).values_list("profile", flat=True)
    return [pid for pid in counted if _prunable(Profile(pk=pid)).exists()]


def record(profile, user, obj, kind, group=None, summary=""):
    """Log ``obj`` (its current values, or its last values for a delete) as a new version, then trim the profile's history."""
    rtype = record_type_of(obj)
    last = InvestmentHistory.objects.filter(profile=profile, record_type=rtype, record_id=obj.pk).aggregate(m=Max("version"))["m"] or 0
    snap = snapshot_of(obj)
    row = InvestmentHistory.objects.create(
        profile=profile, record_type=rtype, record_id=obj.pk, version=last + 1, snapshot=snap, change_kind=kind,
        changed_by=user if getattr(user, "pk", None) else None, group=group, summary=summary[:300],
        instrument_id_ref=_instrument_id(obj, snap),
    )
    prune(profile)
    return row


def previous_snapshot(profile, obj):
    """The snapshot before the newest version of ``obj`` (used to show old and new values), or None."""
    rtype = record_type_of(obj)
    rows = list(InvestmentHistory.objects.filter(profile=profile, record_type=rtype, record_id=obj.pk).order_by("-version")[:2])
    return rows[1].snapshot if len(rows) == 2 else None


def diff(old, new):
    """``[(field, old, new)]`` for the fields that differ between two snapshots."""
    out = []
    for key in sorted(set(old or {}) | set(new or {})):
        if (old or {}).get(key) != (new or {}).get(key):
            out.append((key, (old or {}).get(key), (new or {}).get(key)))
    return out


#: How many rows the History page shows.
LIMIT = 100


def rows_for(profile, instrument_id=None, record_type=None, limit=500):
    qs = InvestmentHistory.objects.filter(profile=profile).select_related("changed_by")
    if instrument_id:
        qs = qs.filter(instrument_id_ref=instrument_id)
    if record_type:
        qs = qs.filter(record_type=record_type)
    return qs.order_by("-changed_at", "-id")[:limit]


def can_restore(profile, row):
    """True for a ``delete`` or ``cancel`` row whose record has not already been brought back."""
    if row.change_kind not in ("delete", "cancel") or row.profile_id != profile.pk:
        return False
    model = RECORD_MODELS[row.record_type]
    if model.objects.filter(pk=row.record_id).exists():
        return False
    newest = InvestmentHistory.objects.filter(profile=profile, record_type=row.record_type, record_id=row.record_id).order_by("-version").first()
    return newest.pk == row.pk


@transaction.atomic
def restore(profile, user, history_id):
    """Bring a deleted record back with its old id. Refused if the history would no longer hold together."""
    from investments.services import transactions as txn_service

    row = InvestmentHistory.objects.filter(pk=history_id, profile=profile).first()
    if row is None:
        raise not_found("history entry")
    if not can_restore(profile, row):
        raise InvestmentsError("CANNOT_RESTORE", "This entry cannot be restored (it was not deleted, or it is already back).", 409)
    model = RECORD_MODELS[row.record_type]
    values = {}
    for f in model._meta.concrete_fields:
        raw = row.snapshot.get(f.attname)
        values[f.attname] = f.to_python(raw) if raw is not None else None
    if model is Transaction and values.get("status") == "awaiting":
        values["status"] = STATUS_TENTATIVE          # an entry logged before "awaiting" became "tentative"
    obj = model(**values)
    if isinstance(obj, (Transaction, Transfer)):
        txn_service.verify_restored(profile, obj)
    obj.save(force_insert=True)
    record(profile, user, obj, "restore", group=new_group(), summary=f"Restored from history entry {row.pk}")
    from investments.services.core import touch

    if isinstance(obj, Transaction):
        txn_service._pin(profile, obj)
        if obj.status == STATUS_FINAL:
            from investments.services import trade_prices

            trade_prices.sync_trade_prices(profile, user, obj.instrument, [obj.date])
    touch(profile)
    return obj


def _portfolio_ids(snapshot):
    """The portfolio(s) a logged record belongs to, from its snapshot: a transaction, dividend or folio has one; a transfer has a
    from and a to; an alternative value or a corporate action confirmation has none."""
    snapshot = snapshot or {}
    if snapshot.get("portfolio_id"):
        return [snapshot["portfolio_id"]]
    return [p for p in (snapshot.get("from_portfolio_id"), snapshot.get("to_portfolio_id")) if p]


def attach_portfolio_names(profile, rows):
    """Set ``row.portfolio_name`` on each history row (owner round 2026-11: History names the portfolio, not the person). A switch takes
    the portfolio of the purchase and sale logged with it (same group); a transfer reads "From > To"."""
    from investments.models import Portfolio

    group_ids = {}
    switch_groups = [r.group for r in rows if r.record_type == "switch" and r.group]
    if switch_groups:
        for g, snap in InvestmentHistory.objects.filter(profile=profile, group__in=switch_groups, record_type="transaction").values_list("group", "snapshot"):
            group_ids.setdefault(g, [])
            for pid in _portfolio_ids(snap):
                if pid not in group_ids[g]:
                    group_ids[g].append(pid)
    wanted = {pid for r in rows for pid in _portfolio_ids(r.snapshot)} | {pid for ids in group_ids.values() for pid in ids}
    names = dict(Portfolio.objects.filter(profile=profile, pk__in=wanted).values_list("pk", "name"))
    for r in rows:
        ids = group_ids.get(r.group, []) if r.record_type == "switch" else _portfolio_ids(r.snapshot)
        r.portfolio_name = " > ".join(dict.fromkeys(names[i] for i in ids if i in names))
    return rows
