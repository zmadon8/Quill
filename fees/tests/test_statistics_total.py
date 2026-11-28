"""The Total column of Statistics > Standard: amounts and counts add up; the rates are worked out from the totals, not added."""
from decimal import Decimal

from django.test import SimpleTestCase

from fees.services.statistics.periods import total_of, with_ratios
from fees.views_statistics import _display_table


def period(apps, billed, recovered, eff_wd, days_completed=None):
    p = {
        "num_appearances": apps, "num_conferences": 2, "num_drafts": 1,
        "amount_billed": Decimal(billed), "amount_recovered": Decimal(recovered),
        "amount_received": Decimal("100"), "amount_received_plus_tds": Decimal("110"),
        "working_days_entered": eff_wd, "days_completed": eff_wd if days_completed is None else days_completed,
    }
    return with_ratios(p, eff_wd)


class TotalTests(SimpleTestCase):
    def setUp(self):
        self.periods = [period(10, "20000", "10000", 20), period(5, "10000", "10000", 10)]

    def test_counts_and_amounts_add_up(self):
        total = total_of(self.periods)
        self.assertEqual(total["num_appearances"], 15)
        self.assertEqual(total["amount_billed"], Decimal("30000.00"))
        self.assertEqual(total["amount_received_plus_tds"], Decimal("220.00"))
        self.assertEqual(total["days_completed"], 30)

    def test_rates_use_the_totals(self):
        total = total_of(self.periods)
        self.assertEqual(total["percent_recovered"], Decimal("66.67"))     # 20000 / 30000
        self.assertEqual(total["fees_per_day"], Decimal("1000.00"))        # 30000 / 30 days
        self.assertEqual(total["appearances_per_week"], Decimal("2.50"))   # 15 * 5 / 30
        self.assertEqual(total["conferences_per_week"], Decimal("0.67"))   # 4 * 5 / 30
        self.assertEqual(total["fees_per_week"], Decimal("5000.00"))       # 30000 * 5 / 30

    def test_a_month_with_no_working_days_completed_adds_nothing_to_the_rates(self):
        future = period(0, "0", "0", 0)
        self.assertEqual(total_of(self.periods + [future])["fees_per_week"], Decimal("5000.00"))

    def test_every_row_of_the_page_table_has_a_total(self):
        rows = _display_table({"periods": self.periods})
        self.assertTrue(all(row["total"] is not None for row in rows), [r["key"] for r in rows if r["total"] is None])
        by_key = {row["key"]: row["total"] for row in rows}
        self.assertEqual(by_key["fees_per_day"], Decimal("1000.00"))
        self.assertEqual(by_key["percent_recovered"], Decimal("66.67"))
