"""Undo for memo and payment actions, from the History tab.

How it works
------------
A service that changes memos or payments is wrapped in ``@recorded``. While it runs, ``note`` keeps a copy of
each memo, payment and payment allocation the first time the service is about to change it, and ``note_new``
lists the memos and payments it created. When the service writes its History line, ``history.record`` asks for
``payload()``: the copies ("before"), the new rows, and a fingerprint of every touched row as it stands just
after the action ("after"). The payload is stored in ``FeesHistory.undo_data``.

``undo_line`` puts the "before" copies back, in one transaction, and removes the rows the action created. It
refuses (``UNDO_CONFLICT``) when any touched row no longer matches its "after" fingerprint, that is, when
anything has changed it since (another edit, a later payment, a deletion). So the later action has to be
undone first, and an undo can never overwrite newer work. Undoing is itself written to History (as "Undid"),
and a line is undone at most once.

The memo number counter follows: undoing an add (or a finalise) gives the number back when it is the newest of its
year, and undoing a delete raises the counter to that memo's number again. Limits: only memo and
payment lines carry undo data. Rows are copied with Django's serializer, so decimals, dates and ids come back
as they were (a time is kept to the millisecond, which is how Django writes it to JSON).
"""
from __future__ import annotations

import hashlib
import json
from contextvars import ContextVar
from functools import wraps

from django.core import serializers
from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from fees.errors import FeesError
from fees.models import Allocation, FeesHistory, Memo, Payment
from fees.services import history, memo_numbers

MEMO = "fees.memo"
PAYMENT = "fees.payment"
ALLOCATION = "fees.allocation"

#: Parents first, so a restored allocation finds its memo and payment.
_ORDER = {MEMO: 0, PAYMENT: 1, ALLOCATION: 2}
_ALLOCATIONS_OF = "payment-allocations"

#: The History kinds that carry undo data.
UNDOABLE_TYPES = ("memo", "payment")

_recorder = ContextVar("fees_undo_recorder", default=None)


def _key(label, pk):
    return f"{label}:{pk}"


def _row(obj):
    """One row as a plain dict (``{"model", "pk", "fields"}``) that survives a JSON column."""
    return json.loads(serializers.serialize("json", [obj]))[0]


def _digest(value):
    return hashlib.sha1(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def _current_digest(label, pk):
    """The fingerprint of a row now, or None when it does not exist."""
    obj = {MEMO: Memo, PAYMENT: Payment}[label].objects.filter(pk=pk).first()
    return _digest(_row(obj)) if obj is not None else None


def _allocations_digest(payment_id):
    """The fingerprint of all allocations of one payment now (the same for none)."""
    rows = [_row(a) for a in Allocation.objects.filter(payment_id=payment_id).order_by("pk")]
    return _digest(rows)


class Recorder:
    """What one service call has touched (see the module text)."""

    def __init__(self):
        self.before = {}      # key -> row, for every memo, payment and allocation about to change
        self.new = {}         # key -> (label, pk), for the memos and payments the action created
        self.payments = set()  # ids of payments whose allocations the action may change

    def note_memo(self, memo):
        key = _key(MEMO, memo.pk)
        if key not in self.before and key not in self.new:
            self.before[key] = _row(memo)

    def note_payment(self, payment):
        key = _key(PAYMENT, payment.pk)
        if key in self.new or key in self.before:
            return
        self.payments.add(payment.pk)
        self.before[key] = _row(payment)
        for alloc in Allocation.objects.filter(payment_id=payment.pk):
            self.before.setdefault(_key(ALLOCATION, alloc.pk), _row(alloc))

    def note_new(self, obj):
        if isinstance(obj, Memo):
            self.new[_key(MEMO, obj.pk)] = (MEMO, obj.pk)
        elif isinstance(obj, Payment):
            self.new[_key(PAYMENT, obj.pk)] = (PAYMENT, obj.pk)
            self.payments.add(obj.pk)

    def payload(self):
        """The dict stored in ``undo_data``, or None when nothing was touched."""
        if not self.before and not self.new:
            return None
        after = {}
        for key in list(self.before) + list(self.new):
            label, _sep, pk = key.partition(":")
            if label != ALLOCATION:
                after[key] = _current_digest(label, int(pk))
        for payment_id in self.payments:
            after[_key(_ALLOCATIONS_OF, payment_id)] = _allocations_digest(payment_id)
        return {
            "v": 1,
            "before": list(self.before.values()),
            "new": [[label, pk] for label, pk in self.new.values()],
            "payments": sorted(self.payments),
            "after": after,
        }


def _active():
    """The recorder of the service call being run, or None (outside one, and inside a bulk job that is quiet)."""
    if history.is_quiet():
        return None
    return _recorder.get()


def recorded(func):
    """Decorator for a service that changes memos or payments: collects what it touches for ``history.record``.

    A call made inside another recorded call (``save_draft`` calls ``create_memo``) shares the outer recorder.
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        if _recorder.get() is not None:
            return func(*args, **kwargs)
        token = _recorder.set(Recorder())
        try:
            return func(*args, **kwargs)
        finally:
            _recorder.reset(token)

    return wrapper


def note(*items):
    """Keep a copy of memos and payments (objects or querysets) before the service changes them. Call before the change."""
    rec = _active()
    if rec is None:
        return
    for item in items:
        for obj in [item] if isinstance(item, models.Model) else item:
            if isinstance(obj, Memo):
                rec.note_memo(obj)
            elif isinstance(obj, Payment):
                rec.note_payment(obj)


def note_new(obj):
    """List a memo or payment the service has just created."""
    rec = _active()
    if rec is not None:
        rec.note_new(obj)


def payload():
    """The undo data for the History line being written, or None."""
    rec = _active()
    return rec.payload() if rec is not None else None


# ---------------------------------------------------------------------------
# Undoing
# ---------------------------------------------------------------------------

CHANGED_AFTERWARDS = (
    "This cannot be undone because the memo or payment (or one of its payments) has been changed since. "
    "Undo the later changes first."
)


def _check_unchanged(data):
    for key, digest in (data.get("after") or {}).items():
        label, _sep, pk = key.partition(":")
        current = _allocations_digest(int(pk)) if label == _ALLOCATIONS_OF else _current_digest(label, int(pk))
        if current != digest:
            raise FeesError("UNDO_CONFLICT", CHANGED_AFTERWARDS)


def _restore(profile, data):
    rows = sorted(data.get("before") or [], key=lambda r: _ORDER[r["model"]])
    if any(r["fields"].get("profile") != profile.pk for r in rows):
        raise FeesError("UNDO_UNAVAILABLE", "This action belongs to another Fee Register and cannot be undone here.")
    payment_ids = data.get("payments") or []
    new = data.get("new") or []

    # Numbers to give back: a memo the action created, or whose number the action assigned (finalise), is going away.
    before_memos = {r["pk"]: r["fields"] for r in rows if r["model"] == MEMO}
    new_memo_ids = [pk for label, pk in new if label == MEMO]
    given_back = []
    for memo in Memo.objects.filter(profile=profile, pk__in=new_memo_ids + list(before_memos)):
        was = before_memos.get(memo.pk)
        if not memo.is_draft and memo.seq and (was is None or was.get("seq") != memo.seq):
            given_back.append((memo.financial_year, memo.seq))

    Allocation.objects.filter(profile=profile, payment_id__in=payment_ids).delete()
    Payment.objects.filter(profile=profile, pk__in=[pk for label, pk in new if label == PAYMENT]).delete()
    try:
        Memo.objects.filter(profile=profile, pk__in=[pk for label, pk in new if label == MEMO]).delete()
    except ProtectedError as exc:
        raise FeesError("UNDO_CONFLICT", CHANGED_AFTERWARDS) from exc

    restored_numbers = []
    for item in serializers.deserialize("json", json.dumps(rows)):
        obj = item.object
        for field in obj._meta.concrete_fields:
            if not field.is_relation or field.name == "profile":
                continue
            value = getattr(obj, field.attname)
            if value is not None and not field.related_model._base_manager.filter(pk=value).exists():
                if not field.null:
                    raise FeesError(
                        "UNDO_CONFLICT",
                        f"This cannot be undone because the {field.verbose_name} it belonged to no longer exists.",
                    )
                setattr(obj, field.attname, None)
        item.save()
        if item.object.__class__ is Memo and not item.object.is_draft and item.object.seq:
            restored_numbers.append((item.object.financial_year, item.object.seq))
    for financial_year, seq in given_back:
        memo_numbers.release_number(profile, financial_year, seq)
    for financial_year, seq in restored_numbers:  # a deleted memo comes back: its number counts as used again
        memo_numbers.raise_counter(profile, financial_year, seq)


def undo_line(profile, line_id):
    """Undo the action of History line ``line_id`` and return the new "Undid" line.

    ``HISTORY_NOT_FOUND`` (404) if the line is not in the profile; ``UNDO_UNAVAILABLE`` if it carries no undo data,
    is older than the History window, or was already undone; ``UNDO_CONFLICT`` if the rows were changed afterwards
    or something they need is gone. Nothing is changed in any of these cases. One transaction.
    """
    from fees.services.memos import touch

    try:
        with transaction.atomic():
            line = FeesHistory.objects.select_for_update().filter(profile=profile, pk=line_id).first()
            if line is None:
                raise FeesError("HISTORY_NOT_FOUND", "That History line was not found.")
            if line.undone_at is not None:
                raise FeesError("UNDO_UNAVAILABLE", "This action has already been undone.")
            if not line.undo_data or line.at < history.window_start():
                raise FeesError("UNDO_UNAVAILABLE", "This action cannot be undone.")
            _check_unchanged(line.undo_data)
            _restore(profile, line.undo_data)
            line.undone_at = timezone.now()
            line.save(update_fields=["undone_at"])
            undone = history.record(profile, "undo", line.object_type, line.object_id, f"Undid: {line.summary}")
            touch(profile)
    except IntegrityError as exc:
        raise FeesError("UNDO_CONFLICT", "This cannot be undone because it would clash with a record added since.") from exc
    return undone
