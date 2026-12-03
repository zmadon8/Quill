"""Statistics-service tests for the Fee Register (T3.8, design section 11).

Ports the three TypeScript statistics test files to Django ``TestCase``:

* ``statisticsService.test.ts``: the legacy ``get_statistics`` breakdown (by
  firm, FY descending), the Initial-FY / ``min_financial_year`` cutoff,
  ``mattersNew`` semantics, and receipt-basis attribution across
  ``get_period_statistics`` / ``get_year_end_summary`` / ``get_statistics`` /
  ``get_pivot``.
* ``statisticsPeriods.test.ts``: quarter roll-up equals the FY total,
  recovered vs received, fees-per-day, a monthly override replacing the computed
  value and rolling into the quarter / year then reverting when blanked,
  include-drafts counting in the current month, the year-end appearances
  agreeing with the table, the annual per-firm / per-matter breakdown with
  receipts by payment date, the multi-firm pivot filter, and the per-week
  measure from the period engine (5 * 5 / 20 = 1.25) raising when firm-filtered
  or given non-time rows.
* ``statisticsService.property.test.ts``: ported as a seeded ``random.Random``
  loop of 200 cases (not Hypothesis), each asserting ``get_statistics`` totals
  equal the sum of the individual memo values.

Plus query-count discipline (``assertNumQueries`` on the period engine and the
pivot) and ``memory``-tagged gates (statistics under 5 MB, pivot under 8 MB on
the planning dataset).

Conventions mirror ``test_outstanding.py`` / ``test_stats_cache.py``: a
``Profile(program=KEY_FEES)``, firms / groups / matters seeded with the raw ORM,
memos via ``memos.create_memo`` (so ``total_fees`` is stored) and payments via
``payments.add_payment_to_memo``. An early Initial FY is set with
``settings.update_settings`` in ``setUp`` so the historical FYs the tests seed
are not filtered by the cutoff (gotcha 2: use the settings service, never
``FeesSettings.objects.create`` after a mutator has touched the profile).

The TS source calls the sub-firm division "partner"; the model is ``Group``, so
the pivot ``partner`` dimension reads the group.
"""
import datetime
import random
from decimal import Decimal

from unittest import mock

from django.test import TestCase, tag

from accounts.models import Profile
from accounts.suite import KEY_FEES
from fees.errors import FeesError
from fees.models import Firm, Group, Matter
from fees.services import outstanding, payments, settings, stats_cache
from fees.services import memos as memos_service
from fees.services.statistics import (
    get_annual_breakdown,
    get_period_statistics,
    get_pivot,
    get_statistics,
    get_year_end_summary,
    list_adjustments,
    save_adjustment,
)
from fees.tests.datasets import build_planning_dataset
from fees.tests.memory import assert_peak_under

# A fixed "now" in the middle of 2025-26 keeps pro-rating out of past months.
NOW = datetime.date(2026, 2, 20)  # 20 Feb 2026


def fees_profile(name="Ziyad-Stats"):
    return Profile.objects.create(program=KEY_FEES, name=name)


def early_initial_fy(profile):
    """Set an early Initial FY so historical FYs are not filtered (gotcha 2)."""
    settings.update_settings(
        profile, {"initial_financial_year": "2019-20", "feebook_start_year": "2019-20"}
    )


def make_firm(profile, name):
    return Firm.objects.create(profile=profile, name=name)


def make_group(profile, firm, name):
    return Group.objects.create(profile=profile, firm=firm, name=name)


def make_matter(profile, firm, group, name):
    return Matter.objects.create(profile=profile, firm=firm, group=group, name=name)


def make_memo(profile, matter, date, apps=0, fee=0, misc=0, confs=0, fee_conf=0,
              drafts=0, is_draft=False):
    """Creates a memo through the service so ``total_fees`` is stored."""
    return memos_service.create_memo(
        profile,
        dict(
            date=date,
            matter_id=matter.pk,
            addressee_line1="A",
            num_appearances=apps,
            fees_per_appearance=fee,
            num_conferences=confs,
            fees_per_conference=fee_conf,
            fees_misc_drafting=misc,
            num_drafts=drafts,
        ),
        is_draft,
    )


# ---------------------------------------------------------------------------
# statisticsService.test.ts
# ---------------------------------------------------------------------------

class LegacyStatisticsTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)

    def test_aggregates_appearances_billed_received_by_firm(self):
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        matter = make_matter(self.profile, firm, group, "M")
        memo = make_memo(self.profile, matter, "2026-07-15", apps=3, fee=1000, misc=500)
        payments.add_payment_to_memo(
            self.profile, memo.pk, dict(amount=2000, date_of_payment="2026-08-01")
        )

        stats = get_statistics(self.profile, "firm")
        self.assertEqual(len(stats["rows"]), 1)
        self.assertEqual(stats["rows"][0]["num_appearances"], 3)
        self.assertEqual(stats["rows"][0]["amount_billed"], Decimal("3500"))
        self.assertEqual(stats["rows"][0]["amount_received"], Decimal("2000"))
        self.assertEqual(stats["totals"]["amount_billed"], Decimal("3500"))

    def test_orders_financial_year_breakdown_descending(self):
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        matter = make_matter(self.profile, firm, group, "M")
        make_memo(self.profile, matter, "2025-07-15", apps=1, fee=100)
        make_memo(self.profile, matter, "2026-07-15", apps=1, fee=100)
        stats = get_statistics(self.profile, "financialYear")
        self.assertEqual(
            [r["key"] for r in stats["rows"]], ["2026-27", "2025-26"]
        )

    def test_year_wise_honours_min_financial_year_cutoff(self):
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        matter = make_matter(self.profile, firm, group, "M")
        make_memo(self.profile, matter, "2024-07-15", apps=1, fee=100)
        make_memo(self.profile, matter, "2025-07-15", apps=1, fee=100)
        make_memo(self.profile, matter, "2026-07-15", apps=1, fee=100)

        all_p = get_period_statistics(self.profile, "financialYear", None, {})
        self.assertEqual(
            [p["key"] for p in all_p["periods"]], ["2026-27", "2025-26", "2024-25"]
        )
        capped = get_period_statistics(
            self.profile, "financialYear", None, {"min_financial_year": "2026-27"}
        )
        self.assertEqual([p["key"] for p in capped["periods"]], ["2026-27"])

    def test_matters_new_counts_only_in_first_ever_fy(self):
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        ma = make_matter(self.profile, firm, group, "MA")
        make_memo(self.profile, ma, "2025-07-15", apps=1, fee=100)
        make_memo(self.profile, ma, "2026-07-15", apps=1, fee=100)
        mb = make_matter(self.profile, firm, group, "MB")
        make_memo(self.profile, mb, "2026-08-01", apps=1, fee=100)

        pivot = get_pivot(
            self.profile,
            {"measure": "mattersNew", "row_dim": "financialYear", "col_dim": "none"},
        )
        by_fy = {r["key"]: r["total"] for r in pivot["rows"]}
        self.assertEqual(by_fy["2025-26"], 1)
        self.assertEqual(by_fy["2026-27"], 1)
        self.assertEqual(pivot["grand_total"], 2)

        distinct = get_pivot(
            self.profile,
            {"measure": "matters", "row_dim": "financialYear", "col_dim": "none"},
        )
        d_by_fy = {r["key"]: r["total"] for r in distinct["rows"]}
        self.assertEqual(d_by_fy["2025-26"], 1)
        self.assertEqual(d_by_fy["2026-27"], 2)

    def test_matters_new_ignores_memos_outside_range_when_deciding_first(self):
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        matter = make_matter(self.profile, firm, group, "M")
        make_memo(self.profile, matter, "2024-07-15", apps=1, fee=100)
        make_memo(self.profile, matter, "2026-07-15", apps=1, fee=100)
        pivot = get_pivot(
            self.profile,
            {
                "measure": "mattersNew",
                "row_dim": "financialYear",
                "col_dim": "none",
                "from_fy": "2025-26",
            },
        )
        self.assertEqual(pivot["grand_total"], 0)


class ReceiptBasisTests(TestCase):
    """Received is attributed by the payment date (receipt basis)."""

    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        # A memo billed in FY 2025-26, paid in FY 2026-27.
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        matter = make_matter(self.profile, firm, group, "M")
        memo = make_memo(self.profile, matter, "2026-01-10", misc=5000)  # FY 2025-26
        payments.add_payment_to_memo(
            self.profile,
            memo.pk,
            dict(
                amount=4500,
                auto_tds=False,
                tds_amount=500,
                date_of_payment="2026-08-25",  # FY 2026-27
            ),
        )

    def test_period_statistics_received_in_payment_year(self):
        by_fy = get_period_statistics(self.profile, "financialYear", None, {})
        p2025 = next(p for p in by_fy["periods"] if p["key"] == "2025-26")
        p2026 = next(p for p in by_fy["periods"] if p["key"] == "2026-27")
        self.assertEqual(p2025["amount_billed"], Decimal("5000"))
        self.assertEqual(p2025["amount_received"], Decimal("0"))
        self.assertEqual(p2026["amount_received"], Decimal("4500"))
        self.assertEqual(p2026["amount_received_plus_tds"], Decimal("5000"))
        self.assertEqual(p2026["amount_billed"], Decimal("0"))

    def test_year_end_summary_received_and_tds_in_payment_year(self):
        bill_year = get_year_end_summary(self.profile, "2025-26")
        self.assertEqual(bill_year["total_billed"], Decimal("5000"))
        self.assertEqual(bill_year["total_received"], Decimal("0"))
        self.assertEqual(bill_year["total_tds"], Decimal("0"))

        pay_year = get_year_end_summary(self.profile, "2026-27")
        self.assertEqual(pay_year["total_billed"], Decimal("0"))
        self.assertEqual(pay_year["total_received"], Decimal("4500"))
        self.assertEqual(pay_year["total_tds"], Decimal("500"))

    def test_get_statistics_fy_breakdown_received_by_payment_year(self):
        stats = get_statistics(self.profile, "financialYear")
        rows = {r["key"]: r for r in stats["rows"]}
        self.assertEqual(rows["2025-26"]["amount_billed"], Decimal("5000"))
        self.assertEqual(rows["2025-26"]["amount_received"], Decimal("0"))
        self.assertEqual(rows["2026-27"]["amount_received"], Decimal("4500"))
        self.assertEqual(stats["totals"]["amount_received"], Decimal("4500"))

    def test_get_pivot_received_by_fy_uses_payment_year(self):
        pivot = get_pivot(
            self.profile,
            {"measure": "received", "row_dim": "financialYear", "col_dim": "none"},
        )
        by_fy = {r["key"]: r["total"] for r in pivot["rows"]}
        self.assertEqual(by_fy["2026-27"], Decimal("4500"))
        self.assertEqual(by_fy.get("2025-26", Decimal("0")), Decimal("0"))
        self.assertEqual(pivot["grand_total"], Decimal("4500"))

        gross = get_pivot(
            self.profile,
            {
                "measure": "receivedPlusTds",
                "row_dim": "financialYear",
                "col_dim": "none",
            },
        )
        g_by_fy = {r["key"]: r["total"] for r in gross["rows"]}
        self.assertEqual(g_by_fy["2026-27"], Decimal("5000"))


# ---------------------------------------------------------------------------
# statisticsPeriods.test.ts
# ---------------------------------------------------------------------------

class PeriodsWorld:
    """Two firms, two groups, two matters and a memo-maker (mirrors the TS ``world``)."""

    def __init__(self, profile):
        self.profile = profile
        self.f = make_firm(profile, "Firm A")
        self.f2 = make_firm(profile, "Firm B")
        self.p = make_group(profile, self.f, "P")
        self.p2 = make_group(profile, self.f2, "P2")
        self.m = make_matter(profile, self.f, self.p, "M1")
        self.m2 = make_matter(profile, self.f2, self.p2, "M2")

    def mk(self, matter, date, apps, fee):
        return make_memo(self.profile, matter, date, apps=apps, fee=fee)


class QuarterStatisticsTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def test_sums_months_into_fy_quarters_and_matches_year_total(self):
        w = self.w
        w.mk(w.m, "2025-04-10", 2, 1000)  # Q1
        w.mk(w.m, "2025-06-10", 1, 1000)  # Q1
        w.mk(w.m, "2025-08-10", 4, 1000)  # Q2
        w.mk(w.m, "2026-01-10", 3, 1000)  # Q4
        q = get_period_statistics(self.profile, "quarter", "2025-26", {}, NOW)
        self.assertEqual(
            [p["key"] for p in q["periods"]],
            ["2025-26-Q1", "2025-26-Q2", "2025-26-Q3", "2025-26-Q4"],
        )
        self.assertEqual(
            [p["num_appearances"] for p in q["periods"]], [3, 4, 0, 3]
        )
        self.assertEqual(q["periods"][0]["amount_billed"], Decimal("3000"))

        y = next(
            p
            for p in get_period_statistics(
                self.profile, "financialYear", None, {}, NOW
            )["periods"]
            if p["key"] == "2025-26"
        )
        self.assertEqual(y["num_appearances"], 10)
        self.assertEqual(y["amount_billed"], Decimal("10000"))


class RecoveredFeesAndOverrideTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def test_recovered_counts_gross_paid_on_memos_issued_in_period(self):
        w = self.w
        a = w.mk(w.m, "2025-04-10", 1, 1000)
        payments.add_payment_to_memo(
            self.profile, a.pk, dict(amount=400, date_of_payment="2025-07-01")
        )
        apr = next(
            p
            for p in get_period_statistics(
                self.profile, "month", "2025-26", {}, NOW
            )["periods"]
            if p["month"] == 4
        )
        self.assertEqual(apr["amount_recovered"], Decimal("400"))
        self.assertEqual(apr["percent_recovered"], Decimal("40"))
        jul = next(
            p
            for p in get_period_statistics(
                self.profile, "month", "2025-26", {}, NOW
            )["periods"]
            if p["month"] == 7
        )
        self.assertEqual(jul["amount_received"], Decimal("400"))
        self.assertEqual(jul["amount_recovered"], Decimal("0"))

    def test_fees_per_day_is_billed_over_days_completed(self):
        w = self.w
        w.mk(w.m, "2025-04-10", 1, 1000)
        save_adjustment(
            self.profile,
            {
                "financial_year": "2025-26",
                "month": 4,
                "working_days": 20,
                "extra_appearances": 0,
                "extra_conferences": 0,
                "extra_drafts": 0,
            },
        )
        apr = next(
            p
            for p in get_period_statistics(
                self.profile, "month", "2025-26", {}, NOW
            )["periods"]
            if p["month"] == 4
        )
        self.assertEqual(apr["fees_per_day"], Decimal("50"))

    def test_monthly_override_replaces_computed_rolls_up_then_reverts(self):
        w = self.w
        w.mk(w.m, "2025-04-10", 2, 1000)
        save_adjustment(
            self.profile,
            {
                "financial_year": "2025-26",
                "month": 4,
                "working_days": 0,
                "extra_appearances": 0,
                "extra_conferences": 0,
                "extra_drafts": 0,
                "override_appearances": 9,
                "override_billed": 5000,
            },
        )
        apr = next(
            p
            for p in get_period_statistics(
                self.profile, "month", "2025-26", {}, NOW
            )["periods"]
            if p["month"] == 4
        )
        self.assertEqual(apr["num_appearances"], 9)
        self.assertEqual(apr["amount_billed"], Decimal("5000"))
        self.assertIn("num_appearances", apr["overridden"])
        self.assertIn("amount_billed", apr["overridden"])

        q1 = get_period_statistics(self.profile, "quarter", "2025-26", {}, NOW)[
            "periods"
        ][0]
        self.assertEqual(q1["num_appearances"], 9)
        y = next(
            p
            for p in get_period_statistics(
                self.profile, "financialYear", None, {}, NOW
            )["periods"]
            if p["key"] == "2025-26"
        )
        self.assertEqual(y["amount_billed"], Decimal("5000"))

        # Blank override (null) goes back to the computed figure.
        save_adjustment(
            self.profile,
            {
                "financial_year": "2025-26",
                "month": 4,
                "working_days": 0,
                "extra_appearances": 0,
                "extra_conferences": 0,
                "extra_drafts": 0,
            },
        )
        self.assertIsNone(
            list_adjustments(self.profile, "2025-26")[0]["override_appearances"]
        )
        reverted = next(
            p
            for p in get_period_statistics(
                self.profile, "month", "2025-26", {}, NOW
            )["periods"]
            if p["month"] == 4
        )
        self.assertEqual(reverted["num_appearances"], 2)


class IncludeDraftTests(TestCase):
    """Draft memos count in every statistics path as if issued today (D251): today's month, the current FY."""

    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def draft(self, date="", matter=None, **kw):
        return make_memo(self.profile, matter or self.w.m, date, is_draft=True, **kw)

    def period(self, granularity, fy, month):
        periods = get_period_statistics(self.profile, granularity, fy, {}, NOW)["periods"]
        return next(p for p in periods if p["month"] == month)

    def test_a_draft_with_no_date_counts_in_the_current_month(self):
        # NOW is 20 Feb 2026, so a draft counts as issued in Feb 2026 (2025-26).
        self.draft(apps=2, fee=500, confs=1, fee_conf=300, drafts=3)
        feb = self.period("month", "2025-26", 2)
        self.assertEqual(feb["amount_billed"], Decimal("1300"))
        self.assertEqual(feb["num_appearances"], 2)
        self.assertEqual(feb["num_conferences"], 1)
        self.assertEqual(feb["num_drafts"], 3)
        self.assertEqual(self.period("month", "2025-26", 1)["amount_billed"], Decimal("0"))

    def test_the_include_drafts_option_is_gone_and_changes_nothing(self):
        self.draft(apps=2, fee=500)
        periods = get_period_statistics(self.profile, "month", "2025-26", {"include_drafts": False}, NOW)["periods"]
        self.assertEqual(next(p for p in periods if p["month"] == 2)["amount_billed"], Decimal("1000"))

    def test_a_draft_with_an_old_date_still_counts_today(self):
        self.draft("2024-05-10", apps=1, fee=700)
        self.assertEqual(self.period("month", "2025-26", 2)["amount_billed"], Decimal("700"))
        self.assertEqual(self.period("month", "2024-25", 5)["amount_billed"], Decimal("0"))

    def test_quarters_and_financial_years_include_the_draft_and_issued_memos_are_unchanged(self):
        self.w.mk(self.w.m, "2025-04-10", 1, 100)
        self.draft(apps=2, fee=500)
        quarters = get_period_statistics(self.profile, "quarter", "2025-26", {}, NOW)["periods"]
        self.assertEqual([q["amount_billed"] for q in quarters], [Decimal("100"), Decimal("0"), Decimal("0"), Decimal("1000")])
        years = get_period_statistics(self.profile, "financialYear", None, {}, NOW)["periods"]
        self.assertEqual(years[0]["financial_year"], "2025-26")
        self.assertEqual(years[0]["amount_billed"], Decimal("1100"))
        self.assertEqual(years[0]["num_appearances"], 3)

    def test_a_year_with_only_a_draft_is_listed(self):
        self.draft(apps=1, fee=100)
        years = get_period_statistics(self.profile, "financialYear", None, {}, NOW)["periods"]
        self.assertEqual([y["financial_year"] for y in years], ["2025-26"])

    def test_extras_add_to_and_overrides_replace_the_draft_figures(self):
        self.draft(apps=2, fee=500)
        save_adjustment(self.profile, {"financial_year": "2025-26", "month": 2, "extra_appearances": 4})
        self.assertEqual(self.period("month", "2025-26", 2)["num_appearances"], 6)
        save_adjustment(self.profile, {"financial_year": "2025-26", "month": 2, "override_billed": Decimal("5")})
        self.assertEqual(self.period("month", "2025-26", 2)["amount_billed"], Decimal("5"))

    def test_finalising_a_draft_does_not_count_it_twice(self):
        memo = self.draft("2026-02-20", apps=2, fee=500)
        memos_service.finalize_draft(self.profile, memo.pk)
        self.assertEqual(self.period("month", "2025-26", 2)["amount_billed"], Decimal("1000"))
        self.assertEqual(self.period("month", "2025-26", 2)["num_appearances"], 2)

    def test_the_year_end_summary_counts_the_draft(self):
        self.w.mk(self.w.m, "2025-04-10", 1, 100)
        self.draft("", self.w.m2, apps=2, fee=500)
        ye = get_year_end_summary(self.profile, "2025-26", None, NOW)
        self.assertEqual(ye["memo_count"], 2)
        self.assertEqual(ye["total_billed"], Decimal("1100"))
        self.assertEqual(ye["active_firms"], 2)
        self.assertEqual(ye["new_matters"], 2)
        self.assertEqual(ye["num_appearances"], 3)

    def test_the_year_end_of_another_year_ignores_the_draft(self):
        self.draft("2024-05-10", apps=2, fee=500)
        ye = get_year_end_summary(self.profile, "2024-25", None, NOW)
        self.assertEqual(ye["memo_count"], 0)
        self.assertEqual(ye["total_billed"], Decimal("0"))

    def test_a_matter_first_billed_before_the_draft_is_not_new(self):
        self.w.mk(self.w.m, "2024-05-10", 1, 100)
        self.draft(apps=1, fee=100)
        self.assertEqual(get_year_end_summary(self.profile, "2025-26", None, NOW)["new_matters"], 0)

    def test_the_annual_breakdown_counts_the_draft_in_the_current_year_only(self):
        self.draft("2024-05-10", self.w.m2, apps=2, fee=500, confs=1, fee_conf=100, drafts=2)
        rows = get_annual_breakdown(self.profile, "2025-26", "firm", NOW)
        self.assertEqual([r["name"] for r in rows], ["Firm B"])
        self.assertEqual(rows[0]["memos"], 1)
        self.assertEqual(rows[0]["appearances"], 2)
        self.assertEqual(rows[0]["conferences"], 1)
        self.assertEqual(rows[0]["drafts"], 2)
        self.assertEqual(rows[0]["billed"], Decimal("1100"))
        self.assertEqual(get_annual_breakdown(self.profile, "2024-25", "matter", NOW), [])

    def test_the_legacy_breakdown_counts_the_draft(self):
        self.w.mk(self.w.m, "2024-05-10", 1, 100)
        self.draft(apps=2, fee=500)
        by_year = get_statistics(self.profile, "financialYear", NOW)
        self.assertEqual([(r["label"], r["amount_billed"]) for r in by_year["rows"]],
                         [("2025-26", Decimal("1000")), ("2024-25", Decimal("100"))])
        by_firm = get_statistics(self.profile, "firm", NOW)
        self.assertEqual(by_firm["totals"]["amount_billed"], Decimal("1100"))
        self.assertEqual(by_firm["totals"]["num_appearances"], 3)

    def test_the_pivot_counts_the_draft_by_today(self):
        self.draft("2024-05-10", apps=2, fee=500, drafts=4)
        for measure, expected in (("billed", Decimal("1000")), ("appearances", Decimal("2")),
                                  ("drafts", Decimal("4")), ("memos", Decimal("1"))):
            result = get_pivot(self.profile, {"measure": measure, "row_dim": "month", "col_dim": "none"}, NOW)
            self.assertEqual([r["label"] for r in result["rows"]], ["Feb 2025-26"], measure)
            self.assertEqual(result["grand_total"], expected, measure)
        by_fy = get_pivot(self.profile, {"measure": "billed", "row_dim": "financialYear", "col_dim": "calendarMonth"}, NOW)
        self.assertEqual(by_fy["rows"][0]["cells"], {"2": Decimal("1000")})
        self.assertEqual(get_pivot(self.profile, {"measure": "billed", "row_dim": "firm", "col_dim": "none",
                                                  "from_fy": "2025-26", "to_fy": "2025-26"}, NOW)["grand_total"], Decimal("1000"))
        self.assertEqual(get_pivot(self.profile, {"measure": "billed", "row_dim": "firm", "col_dim": "none",
                                                  "to_fy": "2024-25"}, NOW)["grand_total"], Decimal("0"))

    def test_the_pivot_matters_new_counts_a_draft_only_matter(self):
        self.w.mk(self.w.m, "2024-05-10", 1, 100)
        self.draft(matter=self.w.m2, apps=1, fee=100)
        self.draft(apps=1, fee=100)
        result = get_pivot(self.profile, {"measure": "mattersNew", "row_dim": "financialYear", "col_dim": "none"}, NOW)
        self.assertEqual({r["label"]: r["total"] for r in result["rows"]},
                         {"2024-25": Decimal("1"), "2025-26": Decimal("1")})

    def test_the_per_week_pivot_counts_the_draft(self):
        save_adjustment(self.profile, {"financial_year": "2025-26", "month": 2, "working_days": 20})
        self.draft(apps=2, fee=500)
        # 20 Feb of 28 days: 20 x 20/28 rounds to 14 working days; 2 x 5 / 14.
        result = get_pivot(self.profile, {"measure": "appearancesPerWeek", "row_dim": "month", "col_dim": "none"}, NOW)
        self.assertEqual([r["total"] for r in result["rows"] if r["label"] == "Feb 2025-26"], [Decimal("0.71")])

    def test_outstanding_still_leaves_drafts_out(self):
        self.draft(apps=2, fee=500)
        self.assertEqual(outstanding.list_outstanding(self.profile), [])


class DraftStatisticsCacheTests(TestCase):
    """A cached figure never outlives a draft change or the day it was made on."""

    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def figure(self):
        return stats_cache.get_or_compute(
            self.profile, "dashboard", {"k": 1},
            lambda: str(get_year_end_summary(self.profile, "2025-26", None, NOW)["total_billed"]),
            today_sensitive=True,
        )

    def test_a_draft_created_edited_and_deleted_refreshes_the_figure(self):
        self.assertEqual(Decimal(self.figure()), Decimal("0"))
        draft = make_memo(self.profile, self.w.m, "", apps=1, fee=100, is_draft=True)
        self.assertEqual(Decimal(self.figure()), Decimal("100"))
        memos_service.update_memo(
            self.profile, draft.pk,
            dict(date="", matter_id=self.w.m.pk, addressee_line1="A", num_appearances=3, fees_per_appearance=100),
        )
        self.assertEqual(Decimal(self.figure()), Decimal("300"))
        memos_service.delete_memo(self.profile, draft.pk)
        self.assertEqual(Decimal(self.figure()), Decimal("0"))

    def test_a_today_sensitive_figure_is_recomputed_the_next_day(self):
        calls = []
        compute = lambda: calls.append(1) or len(calls)  # noqa: E731
        with mock.patch("fees.services.stats_cache._today", return_value=NOW):
            stats_cache.get_or_compute(self.profile, "dashboard", {"k": 2}, compute, today_sensitive=True)
            stats_cache.get_or_compute(self.profile, "dashboard", {"k": 2}, compute, today_sensitive=True)
        self.assertEqual(len(calls), 1)
        with mock.patch("fees.services.stats_cache._today", return_value=NOW + datetime.timedelta(days=1)):
            stats_cache.get_or_compute(self.profile, "dashboard", {"k": 2}, compute, today_sensitive=True)
        self.assertEqual(len(calls), 2)


class YearEndAndAnnualTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def test_year_end_appearances_agree_with_the_table(self):
        w = self.w
        w.mk(w.m, "2025-04-10", 3, 100)
        save_adjustment(
            self.profile,
            {
                "financial_year": "2025-26",
                "month": 5,
                "working_days": 0,
                "extra_appearances": 4,
                "extra_conferences": 0,
                "extra_drafts": 0,
            },
        )
        ye = get_year_end_summary(self.profile, "2025-26")
        self.assertEqual(ye["num_appearances"], 7)

    def test_breaks_year_down_per_firm_and_matter_with_receipts(self):
        w = self.w
        a = w.mk(w.m, "2025-04-10", 1, 1000)
        w.mk(w.m2, "2025-05-10", 2, 500)
        payments.add_payment_to_memo(
            self.profile,
            a.pk,
            dict(
                amount=600, auto_tds=False, tds_amount=60, date_of_payment="2025-09-01"
            ),
        )
        by_firm = get_annual_breakdown(self.profile, "2025-26", "firm")
        self.assertEqual([r["name"] for r in by_firm], ["Firm A", "Firm B"])
        self.assertEqual(by_firm[0]["memos"], 1)
        self.assertEqual(by_firm[0]["billed"], Decimal("1000"))
        self.assertEqual(by_firm[0]["received"], Decimal("600"))
        self.assertEqual(by_firm[0]["tds"], Decimal("60"))
        self.assertEqual(by_firm[1]["memos"], 1)
        self.assertEqual(by_firm[1]["appearances"], 2)
        self.assertEqual(by_firm[1]["billed"], Decimal("1000"))
        self.assertEqual(by_firm[1]["received"], Decimal("0"))

        by_matter = get_annual_breakdown(self.profile, "2025-26", "matter")
        self.assertEqual([r["firm_name"] for r in by_matter], ["Firm A", "Firm B"])


class PivotExtraTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def test_filters_by_several_firms(self):
        w = self.w
        w.mk(w.m, "2025-04-10", 1, 1000)
        w.mk(w.m2, "2025-04-11", 1, 300)
        both = get_pivot(
            self.profile,
            {
                "measure": "billed",
                "row_dim": "financialYear",
                "col_dim": "none",
                "firm_ids": [w.f.pk, w.f2.pk],
            },
        )
        self.assertEqual(both["grand_total"], Decimal("1300"))
        one = get_pivot(
            self.profile,
            {
                "measure": "billed",
                "row_dim": "financialYear",
                "col_dim": "none",
                "firm_ids": [w.f2.pk],
            },
        )
        self.assertEqual(one["grand_total"], Decimal("300"))
        all_p = get_pivot(
            self.profile,
            {"measure": "billed", "row_dim": "financialYear", "col_dim": "none"},
        )
        self.assertEqual(all_p["grand_total"], Decimal("1300"))

    def test_per_week_measures_from_the_period_engine_need_time_rows(self):
        w = self.w
        w.mk(w.m, "2025-04-10", 5, 100)
        save_adjustment(
            self.profile,
            {
                "financial_year": "2025-26",
                "month": 4,
                "working_days": 20,
                "extra_appearances": 0,
                "extra_conferences": 0,
                "extra_drafts": 0,
            },
        )
        r = get_pivot(
            self.profile,
            {
                "measure": "appearancesPerWeek",
                "row_dim": "month",
                "col_dim": "none",
                "from_fy": "2025-26",
                "to_fy": "2025-26",
            },
        )
        apr = next(x for x in r["rows"] if x["label"].startswith("Apr"))
        self.assertEqual(apr["total"], Decimal("1.25"))  # 5 * 5 / 20

        with self.assertRaises(FeesError):
            get_pivot(
                self.profile,
                {
                    "measure": "appearancesPerWeek",
                    "row_dim": "firm",
                    "col_dim": "none",
                },
            )


# ---------------------------------------------------------------------------
# Query-count discipline (assertNumQueries bounds, design line 75)
# ---------------------------------------------------------------------------

class QueryCountTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)
        # Seed several memos and payments across FYs so the count is exercised
        # against real data, not an empty profile.
        for i, date in enumerate(
            ["2024-05-10", "2025-04-10", "2025-08-10", "2026-01-10", "2026-02-02"]
        ):
            memo = self.w.mk(self.w.m, date, i + 1, 100)
            payments.add_payment_to_memo(
                self.profile, memo.pk, dict(amount=50, date_of_payment=date)
            )

    def test_period_statistics_is_a_constant_small_number_of_queries(self):
        # settings read + three group-bys (memos, receipts, recovered) + the
        # adjustments read = five queries, independent of dataset size.
        with self.assertNumQueries(5):
            get_period_statistics(self.profile, "financialYear", None, {}, NOW)

    def test_period_statistics_month_also_five_queries(self):
        with self.assertNumQueries(5):
            get_period_statistics(self.profile, "month", "2025-26", {}, NOW)

    def test_pivot_billed_is_three_queries(self):
        # settings read + the single memo driving query + the Edit Statistics figures (one read, D229).
        with self.assertNumQueries(3):
            get_pivot(
                self.profile,
                {"measure": "billed", "row_dim": "financialYear", "col_dim": "none"},
            )

    def test_pivot_matters_new_is_three_queries(self):
        # settings read + first-memo-by-matter read + the memo driving query.
        with self.assertNumQueries(3):
            get_pivot(
                self.profile,
                {
                    "measure": "mattersNew",
                    "row_dim": "financialYear",
                    "col_dim": "none",
                },
            )


# ---------------------------------------------------------------------------
# Property test (seeded loop of 200 cases, ported from the fast-check property)
# ---------------------------------------------------------------------------

class PropertyTests(TestCase):
    def test_aggregates_equal_the_sum_of_individual_memo_values(self):
        rng = random.Random(2108)
        for _case in range(200):
            profile = fees_profile(name=f"prop-{_case}")
            settings.update_settings(
                profile, {"initial_financial_year": "2019-20"}
            )
            firm = make_firm(profile, "Firm")
            group = make_group(profile, firm, "P")
            matter = make_matter(profile, firm, group, "M")

            expect_apps = 0
            expect_billed = Decimal("0")
            count = rng.randint(0, 8)
            for _i in range(count):
                n_app = rng.randint(0, 50)
                f_app = rng.randint(0, 10000)
                misc = rng.randint(0, 10000)
                make_memo(profile, matter, "2026-07-15", apps=n_app, fee=f_app, misc=misc)
                expect_apps += n_app
                expect_billed = (
                    expect_billed
                    + Decimal(n_app * f_app)
                    + Decimal(misc)
                )

            stats = get_statistics(profile, "firm")
            totals = stats["totals"]
            self.assertEqual(totals["num_appearances"], expect_apps)
            self.assertLess(
                abs(totals["amount_billed"] - expect_billed), Decimal("0.01")
            )
            self.assertEqual(totals["amount_received"], Decimal("0"))


# ---------------------------------------------------------------------------
# Memory gates (tagged `memory`): statistics < 5 MB, pivot < 8 MB.
# ---------------------------------------------------------------------------

@tag("memory")
class StatisticsMemoryTests(TestCase):
    def test_period_statistics_peaks_under_5_mb_on_planning_dataset(self):
        profile = fees_profile("mem-stats")
        build_planning_dataset(profile)
        with assert_peak_under(self, 5):
            get_period_statistics(profile, "financialYear", None, {})

    def test_pivot_peaks_under_8_mb_on_planning_dataset(self):
        profile = fees_profile("mem-pivot")
        build_planning_dataset(profile)
        with assert_peak_under(self, 8):
            get_pivot(
                profile,
                {"measure": "billed", "row_dim": "month", "col_dim": "financialYear"},
            )


class ExploreUsesEditStatisticsTests(TestCase):
    """Explore uses the figures typed in Settings > Edit Statistics, as Standard does (D229)."""

    def setUp(self):
        from fees.services.statistics import save_adjustment

        self.profile = fees_profile("Explore-Adjust")
        early_initial_fy(self.profile)
        firm = make_firm(self.profile, "Firm")
        group = make_group(self.profile, firm, "P")
        matter = make_matter(self.profile, firm, group, "M")
        make_memo(self.profile, matter, "2026-07-15", apps=1, fee=100)   # July 2026: 1 appearance, billed 100
        self.firm = firm
        save_adjustment(self.profile, {"financial_year": "2026-27", "month": 7, "extra_appearances": 2, "override_billed": Decimal("500")})
        save_adjustment(self.profile, {"financial_year": "2026-27", "month": 8, "override_billed": Decimal("300")})   # no memo in August

    def pivot(self, **req):
        return get_pivot(self.profile, {"col_dim": "none", **req})

    def test_extras_and_replacements_change_the_time_rows(self):
        apps = self.pivot(measure="appearances", row_dim="month")
        by_month = {r["key"]: r["total"] for r in apps["rows"]}
        self.assertEqual(by_month["2026-27-07"], 3)
        self.assertTrue(apps["adjusted"])
        billed = self.pivot(measure="billed", row_dim="financialYear")
        self.assertEqual({r["key"]: r["total"] for r in billed["rows"]}["2026-27"], Decimal("800"))
        by_month = {r["key"]: r["total"] for r in self.pivot(measure="billed", row_dim="month")["rows"]}
        self.assertEqual((by_month["2026-27-07"], by_month["2026-27-08"]), (Decimal("500"), Decimal("300")))

    def test_firm_rows_or_a_chosen_firm_leave_them_out_and_say_so(self):
        by_firm = self.pivot(measure="billed", row_dim="firm")
        self.assertEqual(by_firm["grand_total"], Decimal("100"))
        self.assertFalse(by_firm["adjusted"])
        self.assertTrue(by_firm["adjustments_left_out"])
        one_firm = self.pivot(measure="billed", row_dim="financialYear", firm_id=self.firm.pk)
        self.assertEqual(one_firm["grand_total"], Decimal("100"))

    def test_a_year_outside_the_range_is_not_used(self):
        later = self.pivot(measure="billed", row_dim="financialYear", from_fy="2027-28")
        self.assertEqual(later["grand_total"], 0)
