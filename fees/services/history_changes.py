"""Turns an edit into the ``[label, old, new]`` lines shown in the Fee Register's History (D247).

A service takes ``snapshot_of(obj, fields)`` BEFORE it changes the object and again AFTER, then passes
``diff_fields(before, after, labels)`` to ``history.record(..., changes=...)``. A snapshot holds display strings
(or None for an empty value), so the comparison is on what the reader would see, and a field that did not change
leaves no line. Nothing is stored for a field the services do not list, and secrets are never listed.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.db import models

from fees.services import history
from fees.services.money import format_currency


def format_date(value) -> str:
    """``1 Dec 2026``: the day has no leading zero."""
    if isinstance(value, datetime.datetime):
        value = value.date()
    return f"{value.day} {value.strftime('%b %Y')}"


def format_money(value) -> str:
    """Indian grouping (``12,34,567``); paise are shown only when there are some (``1,250.50``)."""
    amount = Decimal(str(value))
    if amount == amount.to_integral_value():
        return format_currency(amount)
    sign = "-" if amount < 0 else ""
    whole, _dot, paise = f"{abs(amount):.2f}".partition(".")
    return f"{sign}{format_currency(Decimal(whole))}.{paise}"


def format_value(value, field=None):
    """One value as the History shows it: None for empty, otherwise a clipped string."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (datetime.date, datetime.datetime)):
        return format_date(value)
    if isinstance(value, Decimal):
        return format_money(value)
    if isinstance(value, models.Model):
        return history.clip(getattr(value, "name", None) or str(value))
    if isinstance(value, (list, tuple)):
        return history.clip(", ".join(str(item) for item in value)) if value else None
    if isinstance(value, dict):
        return history.clip("; ".join(f"{key}: {item}" for key, item in value.items())) if value else None
    if field is not None and getattr(field, "choices", None):
        value = dict(field.flatchoices).get(value, value)
    return history.clip(value)


def label_of(name: str) -> str:
    """A field name as a label (``plaintiff_name`` -> ``Plaintiff name``) for fields without a hand-written one."""
    return name.replace("_", " ").capitalize()


def snapshot_of(instance, field_names, extra=None) -> dict:
    """``{field name: display value}`` of ``instance`` now. ``extra`` adds values that are not model fields."""
    out = {}
    for name in field_names:
        field = instance._meta.get_field(name)
        out[name] = format_value(getattr(instance, name), field)
    if extra:
        out.update({key: format_value(value) for key, value in extra.items()})
    return out


def snapshot_saved(instance, field_names, extra=None) -> dict:
    """Like ``snapshot_of`` but read back from the database, so a value a form handed over as text (a date as
    ``"2026-12-01"``, an amount as ``"500"``) is compared as the stored date or amount, not as that text."""
    saved = type(instance)._base_manager.get(pk=instance.pk)
    return snapshot_of(saved, field_names, extra)


def diff_fields(before: dict, after: dict, labels: dict) -> list:
    """``[[label, old, new], ...]`` for each key of ``labels`` whose value differs, in the order of ``labels``."""
    return [[label, before.get(key), after.get(key)] for key, label in labels.items() if before.get(key) != after.get(key)]


def values_of(instance, labels: dict, extra=None) -> list:
    """The main values of a record about to be deleted: ``[[label, value, None], ...]`` for each non-empty one.

    The new side is None, so the page reads "Memo number: 12/2026-27 -> none".
    """
    snap = snapshot_of(instance, [k for k in labels if k not in (extra or {})], extra)
    return [[label, snap[key], None] for key, label in labels.items() if snap.get(key) is not None]
