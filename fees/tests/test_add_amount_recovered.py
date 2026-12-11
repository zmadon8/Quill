"""Edit Statistics: "Add amount recovered", an amount added to a month's Amount Recovered (D258)."""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from fees.models import PeriodAdjustment
from fees.services.statistics import get_period_statistics, list_adjustments, save_adjustment
from fees.tests.test_statistics import NOW, PeriodsWorld, early_initial_fy, fees_profile
from fees.tests import xlsx_support as xs
from fees.tests.test_views_read import SeededViewsBase


def month(stats, number):
    return next(p for p in stats["periods"] if p["month"] == number)


class AddedRecoveredStatisticsTests(TestCase):
    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        self.w = PeriodsWorld(self.profile)

    def test_the_added_amount_is_in_amount_recovered_percent_recovered_and_the_rollups(self):
        self.w.mk(self.w.m, "2025-04-10", 2, 1000)   # 2000 billed, nothing paid
        save_adjustment(self.profile, {"financial_year": "2025-26", "month": 4, "extra_recovered": Decimal("500")})
        april = month(get_period_statistics(self.profile, "month", "2025-26", {}, NOW), 4)
        self.assertEqual(april["amount_recovered"], Decimal("500"))
        self.assertEqual(april["extra_recovered"], Decimal("500"))
        self.assertEqual(april["percent_recovered"], Decimal("25"))
        self.assertEqual(april["amount_received"], Decimal("0"))   # Received is not changed
        q1 = get_period_statistics(self.profile, "quarter", "2025-26", {}, NOW)["periods"][0]
        self.assertEqual(q1["amount_recovered"], Decimal("500"))
        year = next(p for p in get_period_statistics(self.profile, "financialYear", None, {}, NOW)["periods"] if p["key"] == "2025-26")
        self.assertEqual(year["amount_recovered"], Decimal("500"))

    def test_it_is_saved_and_listed_and_defaults_to_zero(self):
        save_adjustment(self.profile, {"financial_year": "2025-26", "month": 5, "working_days": 3})
        self.assertEqual(list_adjustments(self.profile, "2025-26")[0]["extra_recovered"], Decimal("0"))
        save_adjustment(self.profile, {"financial_year": "2025-26", "month": 5, "extra_recovered": Decimal("1234.50")})
        self.assertEqual(list_adjustments(self.profile, "2025-26")[0]["extra_recovered"], Decimal("1234.50"))


class AddedRecoveredGridTests(SeededViewsBase):
    def post_grid(self, data):
        self.login(self.editor)
        return self.client.post(reverse("fees_settings_statistics_grid"), {"return_to": "settings", "grid": "1", "fy": "2026-27", **data})

    def test_the_grid_has_the_column_and_saves_it(self):
        self.login(self.editor)
        text = self.client.get(reverse("fees_settings") + "?tab=years&fy=2026-27").content.decode()
        self.assertIn("Add amount recovered", text)
        self.assertIn('name="extra_recovered__2026-27__5"', text)
        self.assertIn('aria-label="Add amount recovered, May 2026-27"', text)
        self.post_grid({"extra_recovered__2026-27__5": "12,500.50"})
        may = PeriodAdjustment.objects.get(profile=self.profile, financial_year="2026-27", month=5)
        self.assertEqual(may.extra_recovered, Decimal("12500.50"))
        text = self.client.get(reverse("fees_settings") + "?tab=years&fy=2026-27").content.decode()
        self.assertIn('name="extra_recovered__2026-27__5" value="12500.50"', text)

    def test_blank_means_nothing_added_and_a_bad_figure_saves_nothing(self):
        self.post_grid({"extra_recovered__2026-27__6": ""})
        self.assertFalse(PeriodAdjustment.objects.filter(profile=self.profile, financial_year="2026-27", month=6).exists())
        response = self.post_grid({"working_days__2026-27__6": "4", "extra_recovered__2026-27__7": "lots"})
        self.assertFalse(PeriodAdjustment.objects.filter(profile=self.profile, financial_year="2026-27", month=6).exists())
        self.assertIn("July 2026-27: Add amount recovered must be a number.", self.client.get(response["Location"]).content.decode())

    def test_the_excel_backup_carries_it_and_a_restore_brings_it_back(self):
        import io

        from openpyxl import load_workbook

        from fees.services import excel_backup, excel_restore

        PeriodAdjustment.objects.filter(profile=self.profile, financial_year="2026-27", month=4).update(extra_recovered=Decimal("750"))
        with excel_backup.export_workbook(self.profile) as fileobj:
            data = fileobj.read()
        book = load_workbook(io.BytesIO(data), read_only=True)
        try:
            rows = [list(r) for r in book["WebPeriodExtras"].iter_rows(values_only=True)]
        finally:
            book.close()
        self.assertEqual(rows[0], ["financial_year", "month", "extra_recovered", "working_dates"])
        self.assertEqual(rows[1][:2], ["2026-27", 4])
        self.assertEqual(Decimal(str(rows[1][2])), Decimal("750"))
        self.assertEqual(len(rows), 2)   # only months with an amount added
        excel_restore.restore_workbook(self.profile, io.BytesIO(data), excel_restore.RESTORE_CONFIRMATION,
                                       backup_func=xs.no_backup)
        april = PeriodAdjustment.objects.get(profile=self.profile, financial_year="2026-27", month=4)
        self.assertEqual((april.extra_recovered, april.working_days), (Decimal("750.00"), 20))
