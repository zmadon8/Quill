"""Small shared helpers for the statistics package (internal).

Keeps the ``maxFy`` semantics, a couple of constants and the one rule for which memos
the statistics count (``stat_memos``) in one place so the submodules agree. The FY string
comparison is plain lexical (FY labels sort chronologically as fixed-width ``YYYY-YY`` strings).
"""
from __future__ import annotations

__all__ = ["max_fy", "FY_RE", "is_fy_label", "today_of", "stat_memos"]

import datetime
import re

from django.db.models import Case, CharField, DateField, F, IntegerField, Value, When
from django.db.models.functions import ExtractMonth

from fees.models import Memo
from fees.services.financial_year import derive_financial_year

#: A financial-year label looks like ``2026-27``.
FY_RE = re.compile(r"^\d{4}-\d{2}$")


def is_fy_label(value) -> bool:
    """Whether ``value`` is a ``YYYY-YY`` financial-year label."""
    return bool(FY_RE.match(str(value)))


def max_fy(a, b):
    """The larger (later) of two FY strings; a falsy value is ignored (TS ``maxFy``).

    ``maxFy('', x) == x`` and ``maxFy(x, None) == x``; when both are present the
    later string wins (plain lexical compare, since FY labels are fixed width).
    """
    if not a:
        return b
    if not b:
        return a
    return a if a >= b else b


def today_of(now=None) -> datetime.date:
    """``now`` as a date (today when None); the day the statistics treat a draft memo as issued."""
    if now is None:
        return datetime.date.today()
    return now.date() if isinstance(now, datetime.datetime) else now


def stat_memos(profile, now=None):
    """The profile's memos as the statistics count them (owner round 2026-12, D251).

    Every memo counts, drafts included. A draft memo is counted as if it had been issued today: whatever date, number or
    financial year it holds (it may hold none), it takes today's date and the current financial year. The queryset is
    annotated with ``eff_date``, ``eff_fy`` and ``eff_month`` (the calendar month of ``eff_date``); a non-draft memo's are its
    own ``date``, ``financial_year`` and month. Statistics code groups and filters on these, never on ``date`` or
    ``financial_year`` directly, so a draft is neither dropped by a NULL nor counted twice. Outstanding and receivables do
    not use this (they leave drafts out).
    """
    today = today_of(now)
    return Memo.objects.filter(profile=profile).annotate(
        eff_date=Case(
            When(is_draft=True, then=Value(today)), default=F("date"), output_field=DateField()
        ),
        eff_fy=Case(
            When(is_draft=True, then=Value(derive_financial_year(today))),
            default=F("financial_year"),
            output_field=CharField(),
        ),
    ).annotate(eff_month=ExtractMonth("eff_date", output_field=IntegerField()))
