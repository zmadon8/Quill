"""Period statistics engine for the Fee Register (T3.8, Req #6).

Ports ``getPeriodStatistics`` from ``statisticsService.ts``. Everything is
computed month by month first (so manual overrides, extras and pro-rating apply
in one place) and quarters / financial years are then sums of those months.

* ``granularity`` ``'month'`` / ``'quarter'`` need a ``financial_year`` (12
  months / 4 quarters of it).
* ``granularity`` ``'financialYear'`` iterates every FY present on or after the
  Initial-FY cutoff.

Per-week formula (confirmed in the brief): ``count * 5 / working_days``.

Query discipline (design line 75): the 12-month accumulators are built from a
small CONSTANT number of GROUP BY queries, independent of dataset size, so
Python only ever touches at most 12 x (number of FYs) accumulator rows. The
queries are:

0. the settings read (the Initial-FY cutoff);
1. memos (drafts too, counted as issued today) grouped by effective financial
   year + calendar month, summing the counts and the stored ``total_fees``
   column (billing basis);
2. allocations joined to their payment, grouped by the PAYMENT date's year and
   month, summing received net and received-plus-TDS (receipt basis);
3. allocations joined to NON-DRAFT memos, grouped by the MEMO's financial year
   and calendar month, summing recovered gross (billing basis);
4. all of the profile's period adjustments (one read).

That is five queries for any dataset, which the tests lock with
``assertNumQueries``.

Guard note: this module never computes a memo line fee. Per-period billed is the
stored ``Memo.total_fees`` column summed by the ORM, so the single-fee-rule grep
guard holds.
"""
from __future__ import annotations

import datetime
import math
from calendar import monthrange
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import ExtractMonth, ExtractYear

from fees.models import Allocation, FeesSettings, PeriodAdjustment
from fees.services.financial_year import derive_financial_year
from fees.services.money import round2
from fees.services.statistics._common import FY_RE, max_fy, stat_memos, today_of

__all__ = ["get_period_statistics", "working_days_completed", "last_30_days_start", "month_working_days", "ticked_elapsed", "total_of", "with_ratios"]

_ZERO = Decimal("0")

MONTH_NAMES = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

#: FY months in order, and the months of each FY quarter.
FY_MONTH_ORDER = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
QUARTERS = [
    (1, "Q1 (Apr-Jun)", [4, 5, 6]),
    (2, "Q2 (Jul-Sep)", [7, 8, 9]),
    (3, "Q3 (Oct-Dec)", [10, 11, 12]),
    (4, "Q4 (Jan-Mar)", [1, 2, 3]),
]


def _pad2(n) -> str:
    return f"{int(n):02d}"


def _js_round(value) -> int:
    """Rounds half up for positive values, matching JS ``Math.round``.

    The TS pro-rating uses ``Math.round(enteredWd * curDay / daysInMonth)``.
    JS ``Math.round`` rounds a .5 tie UP (towards positive infinity), which
    differs from Python's bankers rounding, so replicate it explicitly. Working
    days are non-negative here, so rounding towards positive infinity on a tie is
    the right rule.
    """
    return int(math.floor(value + 0.5))


def _settings_initial_fy(profile) -> str:
    """Reads ``initial_financial_year`` for ``profile`` in ONE query (a read).

    Falls back to the model default if the row does not exist yet (no
    get-or-create, so this stays a pure read and does not bump the stamp).
    """
    row = (
        FeesSettings.objects.filter(profile=profile)
        .values("initial_financial_year")
        .first()
    )
    if row and row.get("initial_financial_year"):
        return row["initial_financial_year"]
    return FeesSettings._meta.get_field("initial_financial_year").get_default()


def _today_counts(profile) -> bool:
    """Whether today counts as elapsed for a month whose working days are ticked on the calendar (Dashboard tick box, D262). One query."""
    row = FeesSettings.objects.filter(profile=profile).values("working_today_elapsed").first()
    return True if row is None else bool(row["working_today_elapsed"])


def ticked_elapsed(dates, year, month, now, today_counts=True) -> int:
    """How many of the ticked working days of a month have gone by on ``now``: all of a past month, none of a future month, and in the
    current month the days before today, plus today when ``today_counts`` (D262)."""
    if (year, month) > (now.year, now.month):
        return 0
    if (year, month) < (now.year, now.month):
        return len(dates)
    return sum(1 for day in dates if day < now.day or (day == now.day and today_counts))


def _blank_acc():
    return {
        "num_appearances": 0,
        "num_conferences": 0,
        "num_drafts": 0,
        "amount_billed": _ZERO,
        "amount_received": _ZERO,
        "amount_received_plus_tds": _ZERO,
        "amount_recovered": _ZERO,
    }


def _build_accumulators(profile, now):
    """Builds the ``key -> accumulator`` map from the three GROUP BY queries.

    ``key`` is ``"<financial_year>-<MM>"``. Draft memos always count, as issued
    on ``now`` (``stat_memos``: today's month in the current FY). Returns
    ``(acc, adj_rows)``.
    """
    acc = {}

    def acc_for(key):
        a = acc.get(key)
        if a is None:
            a = _blank_acc()
            acc[key] = a
        return a

    # (1) Memos: counts and billed (stored total_fees) by FY + month. Drafts are
    # in, as issued today (their effective FY and month).
    memo_rows = (
        stat_memos(profile, now)
        .values("eff_fy", "eff_month")
        .annotate(
            apps=Sum("num_appearances"),
            confs=Sum("num_conferences"),
            drafts=Sum("num_drafts"),
            billed=Sum("total_fees"),
        )
    )
    for r in memo_rows:
        a = acc_for(f"{r['eff_fy']}-{_pad2(r['eff_month'])}")
        a["num_appearances"] += r["apps"] or 0
        a["num_conferences"] += r["confs"] or 0
        a["num_drafts"] += r["drafts"] or 0
        a["amount_billed"] = round2(a["amount_billed"] + (r["billed"] or _ZERO))

    # (2) Received (receipt basis): by the PAYMENT date's FY + month.
    recv_rows = (
        Allocation.objects.filter(profile=profile)
        .annotate(
            pay_year=ExtractYear("payment__date_of_payment"),
            pay_month=ExtractMonth("payment__date_of_payment"),
        )
        .values("pay_year", "pay_month")
        .annotate(
            received=Sum("amount"),
            received_plus_tds=Sum("amount") + Sum("tds_amount"),
        )
    )
    for r in recv_rows:
        key = _payment_period_key(r["pay_year"], r["pay_month"])
        a = acc_for(key)
        a["amount_received"] = round2(a["amount_received"] + (r["received"] or _ZERO))
        a["amount_received_plus_tds"] = round2(
            a["amount_received_plus_tds"] + (r["received_plus_tds"] or _ZERO)
        )

    # (3) Recovered: gross paid against NON-DRAFT memos ISSUED in the period
    # (billing basis), attributed to the memo's FY + calendar month.
    recovered_rows = (
        Allocation.objects.filter(profile=profile, memo__is_draft=False)
        .annotate(cal_month=ExtractMonth("memo__date"))
        .values("memo__financial_year", "cal_month")
        .annotate(recovered=Sum("amount") + Sum("tds_amount"))
    )
    for r in recovered_rows:
        key = f"{r['memo__financial_year']}-{_pad2(r['cal_month'])}"
        a = acc_for(key)
        a["amount_recovered"] = round2(
            a["amount_recovered"] + (r["recovered"] or _ZERO)
        )

    adj_rows = list(PeriodAdjustment.objects.filter(profile=profile))
    return acc, adj_rows


def _payment_period_key(year, month) -> str:
    """The ``"<fy>-<MM>"`` period key for a payment's calendar year and month.

    The FY is derived in Python from the payment's calendar year and month (the
    rows are already grouped, so this runs on at most a few dozen rows).
    """
    fy = derive_financial_year(datetime.date(year, month, 1))
    return f"{fy}-{_pad2(month)}"


def _per_week(count, working_days) -> Decimal:
    """``round2(count * 5 / working_days)`` or 0 when working days are not positive."""
    if working_days > 0:
        return round2((Decimal(str(count)) * 5) / Decimal(str(working_days)))
    return _ZERO


def with_ratios(period, eff_wd):
    """Fills the derived figures of a period once its base figures are final: the per-week rates (on ``eff_wd``, the effective
    working days), % Recovered, and Fees / Day (on ``days_completed``). Also keeps ``eff_wd`` as ``effective_working_days`` so that
    several periods can be added up and given the same figures (the Statistics page's Total column, ``total_of``)."""
    days_completed = period.get("days_completed") or 0
    billed = period["amount_billed"]
    recovered = period["amount_recovered"]
    period["effective_working_days"] = eff_wd
    period["appearances_per_week"] = _per_week(period["num_appearances"], eff_wd)
    period["conferences_per_week"] = _per_week(period["num_conferences"], eff_wd)
    period["drafts_per_week"] = _per_week(period["num_drafts"], eff_wd)
    period["fees_per_week"] = _per_week(billed, eff_wd)
    period["percent_recovered"] = (
        round2((recovered / billed) * 100) if billed > 0 else _ZERO
    )
    period["fees_per_day"] = (
        round2(billed / Decimal(str(days_completed))) if days_completed > 0 else _ZERO
    )
    return period


#: The figures of a period that add up across periods; the rest are worked out from them (``with_ratios``).
SUMMED_FIELDS = (
    "num_appearances", "num_conferences", "num_drafts", "amount_billed", "amount_recovered", "amount_received",
    "amount_received_plus_tds", "working_days_entered", "days_completed",
)


def total_of(periods):
    """One period that adds up ``periods`` (the Total column): the summed figures, and the derived ones worked out from those sums by
    the same formulas as each period (so Fees / Week is the total billed over the total effective working days, not a sum of rates)."""
    total = {}
    for field in SUMMED_FIELDS:
        value = sum((p.get(field) or 0 for p in periods), 0)
        total[field] = round2(value) if field.startswith("amount_") else value
    eff_wd = sum((p.get("effective_working_days") or 0 for p in periods), 0)
    return with_ratios(total, eff_wd)


def last_30_days_start(today) -> datetime.date:
    """First day of "the last 30 days": 29 days before today, so the window is exactly 30 calendar days with today included (19 Nov -> 21 Oct; 21 Oct to 19 Nov)."""
    return today - datetime.timedelta(days=29)


def _entered_working_days(profile):
    """``{(financial_year, month): (working days, ticked days or None)}`` for the profile, in ONE query. A month with ticked days
    (Working Days calendar, D262) has as many working days as days ticked."""
    out = {}
    for r in PeriodAdjustment.objects.filter(profile=profile).values("financial_year", "month", "working_days", "working_dates"):
        dates = r["working_dates"]
        out[(r["financial_year"], r["month"])] = (len(dates) if dates is not None else (r["working_days"] or 0), dates)
    return out


def _completed_in_month(entered, year, month, now):
    """Working days completed in one month (unrounded): all of a past month, the current month pro-rated, 0 for a future month."""
    if (year, month) > (now.year, now.month):
        return 0
    if (year, month) == (now.year, now.month):
        return entered * (now.day / monthrange(year, month)[1])
    return entered


def _as_day(now):
    if now is None:
        return datetime.date.today()
    return now.date() if isinstance(now, datetime.datetime) else now


def month_working_days(profile, financial_year=None, now=None, entered=None, today_counts=None):
    """Twelve ``(entered, completed)`` pairs, April to March, for ``financial_year`` (the current one by default).

    ``completed`` follows the Statistics page: a past month in full, the current month pro-rated by the days gone (rounded to
    a whole day, as the Statistics table rounds it), a future month 0. A month with nothing entered is ``(0, 0)``. One query,
    unless ``entered`` (from ``_entered_working_days``) is passed in.
    """
    now = _as_day(now)
    fy = financial_year or derive_financial_year(now)
    if entered is None:
        entered = _entered_working_days(profile)
    if today_counts is None:
        today_counts = _today_counts(profile) if any(dates is not None for _wd, dates in entered.values()) else True
    start = int(fy[:4])
    out = []
    for month in FY_MONTH_ORDER:
        year = start if month >= 4 else start + 1
        wd, dates = entered.get((fy, month), (0, None))
        if dates is not None:
            out.append((wd, ticked_elapsed(dates, year, month, now, today_counts)))
        else:
            out.append((wd, _js_round(_completed_in_month(wd, year, month, now))))
    return out


def working_days_completed(profile, now=None) -> dict:
    """Working days for the Dashboard rates and projections: ``{"month", "year", "last30", "year_total"}`` (whole numbers).

    The working days of each month are the ones entered in Edit Statistics (``PeriodAdjustment.working_days``), read in ONE
    query. A past month counts in full, a future month counts 0, and the current month counts the entered figure pro-rated by
    the days gone (the same rule the Statistics page uses, so the two always agree).

    * ``month``: the current calendar month so far.
    * ``year``: the current financial year so far (1 April up to today).
    * ``last30``: the 30 calendar days ending today (19 Nov: 21 Oct to 19 Nov). Each month in it
      gives its entered working days x (its days inside the window / its days), and the total is rounded to a whole day.
    * ``year_total``: every working day entered for the current financial year (the base of the projected totals).
    """
    now = _as_day(now)
    entered = _entered_working_days(profile)
    today_counts = _today_counts(profile) if any(dates is not None for _wd, dates in entered.values()) else True
    months = month_working_days(profile, derive_financial_year(now), now, entered, today_counts)

    # The last-30-days window: each month it touches gives its entered working days pro-rated by the share of that month's
    # calendar days inside the window. The current month's share is the days gone, so it matches the "this month" figure.
    last30 = 0.0
    counted = {}
    day = last_30_days_start(now)
    while day <= now:
        counted[(day.year, day.month)] = counted.get((day.year, day.month), 0) + 1
        day += datetime.timedelta(days=1)
    start = last_30_days_start(now)
    for (year, month), days_in_window in counted.items():
        wd, dates = entered.get((derive_financial_year(datetime.date(year, month, 1)), month), (0, None))
        if dates is not None:
            # Ticked days are counted exactly: those inside the window, today only when it counts as elapsed (D262).
            for day in dates:
                if not 1 <= day <= monthrange(year, month)[1]:
                    continue
                when = datetime.date(year, month, day)
                if start <= when < now or (when == now and today_counts):
                    last30 += 1
        else:
            last30 += wd * days_in_window / monthrange(year, month)[1]

    current = months[FY_MONTH_ORDER.index(now.month)][1]
    return {
        "month": current,
        "year": sum(completed for _wd, completed in months),
        "last30": _js_round(last30),
        "year_total": sum(wd for wd, _completed in months),
    }


def get_period_statistics(profile, granularity, financial_year, options=None, now=None):
    """Period metrics by month, quarter or financial year (ports ``getPeriodStatistics``).

    ``options`` (all snake_case, all optional):

    * ``pro_rate_current_month`` (default True): pro-rate the current month's
      working days to the elapsed fraction.
    * ``exclude_future_months`` (default True): future months contribute 0
      effective working days.
    * ``exclude_current_month`` (default False): drop the current month from a
      ``'month'`` listing.
    * ``min_financial_year``: a lower FY bound; the effective cutoff is the later
      of this and the settings Initial FY (``maxFy``).

    ``now`` defaults to ``datetime.date.today()`` and is injectable for tests.

    Returns ``{"granularity", "financial_year", "periods": [...]}`` where each
    period carries the same keys as the TS ``StatPeriod`` (snake_case).
    """
    options = options or {}
    pro_rate = options.get("pro_rate_current_month", True)
    exclude_future = options.get("exclude_future_months", True)
    exclude_current = options.get("exclude_current_month", False)

    initial_fy = _settings_initial_fy(profile)
    min_financial_year = max_fy(options.get("min_financial_year"), initial_fy)

    if granularity != "financialYear" and not financial_year:
        raise ValueError(
            "financial_year is required for month / quarter granularity"
        )

    now = today_of(now)
    cur_year = now.year
    cur_month = now.month
    cur_day = now.day

    acc, adj_rows = _build_accumulators(profile, now)
    # Read only when a month has ticked days, so the usual case stays at the same number of queries.
    today_counts = _today_counts(profile) if any(r.working_dates is not None for r in adj_rows) else True
    adj_by_key = {
        f"{r.financial_year}-{_pad2(r.month)}": r for r in adj_rows
    }

    def resolve_working_days(cal_month, cal_year, entered_wd, dates=None):
        """Working days for per-week math: future 0, current pro-rated (or, for ticked days, the ticked days gone by), past as entered."""
        is_current = cal_year == cur_year and cal_month == cur_month
        is_future = cal_year > cur_year or (
            cal_year == cur_year and cal_month > cur_month
        )
        if is_future:
            eff = entered_wd if not exclude_future else 0
            return eff, is_current, is_future, 0
        if is_current and pro_rate and dates is not None:
            done = ticked_elapsed(dates, cal_year, cal_month, now, today_counts)
            return done, is_current, is_future, done
        if is_current and pro_rate:
            dim = monthrange(cal_year, cal_month)[1]
            done = _js_round(entered_wd * (cur_day / dim))
            return done, is_current, is_future, done
        return entered_wd, is_current, is_future, entered_wd

    def cal_year_for_fy_month(fy, cal_month):
        first = int(fy[:4])
        return first if cal_month >= 4 else first + 1

    def month_part(fy, month):
        """One month's final period dict (overrides, extras, pro-rating applied)."""
        key = f"{fy}-{_pad2(month)}"
        a = acc.get(key) or _blank_acc()
        adj = adj_by_key.get(key)
        entered = (adj.working_days if adj else 0) or 0
        dates = adj.working_dates if adj else None
        if dates is not None:
            entered = len(dates)   # ticked on the Working Days calendar
        eff_wd, is_current, is_future, days_completed = resolve_working_days(
            month, cal_year_for_fy_month(fy, month), entered, dates
        )
        overridden = []

        def pick(computed, ov, name):
            if ov is not None:
                overridden.append(name)
                return ov
            return computed

        extra_app = (adj.extra_appearances if adj else 0) or 0
        extra_conf = (adj.extra_conferences if adj else 0) or 0
        extra_draft = (adj.extra_drafts if adj else 0) or 0
        extra_recovered = (adj.extra_recovered if adj else _ZERO) or _ZERO
        period = {
            "key": key,
            "label": MONTH_NAMES[month - 1],
            "financial_year": fy,
            "month": month,
            "is_current_month": is_current,
            "is_future": is_future,
            "days_completed": days_completed,
            "num_appearances": pick(
                a["num_appearances"] + extra_app,
                adj.ov_appearances if adj else None,
                "num_appearances",
            ),
            "num_conferences": pick(
                a["num_conferences"] + extra_conf,
                adj.ov_conferences if adj else None,
                "num_conferences",
            ),
            "num_drafts": pick(
                a["num_drafts"] + extra_draft,
                adj.ov_drafts if adj else None,
                "num_drafts",
            ),
            "extra_appearances": extra_app,
            "extra_conferences": extra_conf,
            "extra_drafts": extra_draft,
            "amount_billed": pick(
                a["amount_billed"], adj.ov_billed if adj else None, "amount_billed"
            ),
            "amount_received": pick(
                a["amount_received"],
                adj.ov_received if adj else None,
                "amount_received",
            ),
            "amount_received_plus_tds": pick(
                a["amount_received_plus_tds"],
                adj.ov_received_plus_tds if adj else None,
                "amount_received_plus_tds",
            ),
            "amount_recovered": round2(a["amount_recovered"] + extra_recovered),   # plus the amount added in Edit Statistics (D258)
            "extra_recovered": extra_recovered,
            # The ENTERED working days are reported; rates use the effective ones.
            "working_days": entered,
            "working_days_entered": entered,
        }
        if overridden:
            period["overridden"] = overridden
        with_ratios(period, eff_wd)
        return {"period": period, "eff_wd": eff_wd}

    def months_of(fy):
        return [month_part(fy, month) for month in FY_MONTH_ORDER]

    def aggregate(parts, key, label, fy):
        """Sums month parts into one quarter / year period."""
        overridden = []
        seen = set()
        for part in parts:
            for name in part["period"].get("overridden", []):
                if name not in seen:
                    seen.add(name)
                    overridden.append(name)
        eff_wd = sum(part["eff_wd"] for part in parts)

        def s(field):
            return sum(part["period"][field] for part in parts)

        period = {
            "key": key,
            "label": label,
            "financial_year": fy,
            "month": None,
            "days_completed": eff_wd,
            "num_appearances": s("num_appearances"),
            "num_conferences": s("num_conferences"),
            "num_drafts": s("num_drafts"),
            "extra_appearances": s("extra_appearances"),
            "extra_conferences": s("extra_conferences"),
            "extra_drafts": s("extra_drafts"),
            "extra_recovered": round2(s("extra_recovered")),
            "amount_billed": round2(s("amount_billed")),
            "amount_received": round2(s("amount_received")),
            "amount_received_plus_tds": round2(s("amount_received_plus_tds")),
            "amount_recovered": round2(s("amount_recovered")),
            # For a rolled-up period "working days" is the effective (elapsed) total; the entered total is kept beside it.
            "working_days": eff_wd,
            "working_days_entered": s("working_days_entered"),
        }
        if overridden:
            period["overridden"] = overridden
        with_ratios(period, eff_wd)
        return period

    if granularity == "month":
        periods = [
            part["period"]
            for part in months_of(financial_year)
            if not (exclude_current and part["period"]["is_current_month"])
        ]
    elif granularity == "quarter":
        fy = financial_year
        parts = months_of(fy)
        periods = []
        for q, label, months in QUARTERS:
            q_parts = [p for p in parts if p["period"]["month"] in months]
            periods.append(aggregate(q_parts, f"{fy}-Q{q}", label, fy))
    else:
        fy_set = set()
        for k in acc.keys():
            fy_set.add(k[:-3])
        for r in adj_rows:
            fy_set.add(r.financial_year)
        fys = [
            fy
            for fy in fy_set
            if FY_RE.match(fy) and (not min_financial_year or fy >= min_financial_year)
        ]
        # FY labels sort chronologically; we want descending (newest first).
        fys.sort(reverse=True)
        periods = [aggregate(months_of(fy), fy, fy, fy) for fy in fys]

    return {
        "granularity": granularity,
        "financial_year": financial_year,
        "periods": periods,
    }
