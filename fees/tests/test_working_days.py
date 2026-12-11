"""Working Days (D262): a month's working days typed as a number or ticked on a calendar, the days gone by counted exactly for
ticked days, the "today counts as elapsed" switch on the Dashboard, and the page itself."""
import datetime
import io

from django.contrib.messages import get_messages
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from fees.models import FeesSettings, PeriodAdjustment
from fees.services import settings as settings_service
from fees.services.statistics import get_period_statistics
from fees.services.statistics.adjustments import save_working_days
from fees.services.statistics.periods import month_working_days, ticked_elapsed, working_days_completed
from fees.tests import xlsx_support as xs
from fees.tests.test_statistics import NOW, early_initial_fy, fees_profile
from fees.tests.test_views_read import SeededViewsBase


class TickedElapsedTests(SimpleTestCase):
    def test_past_future_and_current_month(self):
        today = datetime.date(2026, 7, 15)
        self.assertEqual(ticked_elapsed([1, 2, 3], 2026, 6, today), 3)
        self.assertEqual(ticked_elapsed([1, 2, 3], 2026, 8, today), 0)
        self.assertEqual(ticked_elapsed([14, 15, 16], 2026, 7, today, today_counts=True), 2)
        self.assertEqual(ticked_elapsed([14, 15, 16], 2026, 7, today, today_counts=False), 1)


class TickedStatisticsTests(TestCase):
    """NOW is 20 February 2026: February is the current month of 2025-26."""

    def setUp(self):
        self.profile = fees_profile()
        early_initial_fy(self.profile)
        save_working_days(self.profile, "2025-26", {2: (0, [19, 20, 23]), 1: (0, [5, 6])})

    def february(self):
        return next(p for p in get_period_statistics(self.profile, "month", "2025-26", {}, NOW)["periods"] if p["month"] == 2)

    def test_the_count_is_the_ticked_days_and_the_days_gone_by_are_counted_exactly(self):
        february = self.february()
        self.assertEqual((february["working_days"], february["days_completed"]), (3, 2))
        pairs = dict(zip((4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3), month_working_days(self.profile, "2025-26", NOW)))
        self.assertEqual((pairs[1], pairs[2], pairs[3]), ((2, 2), (3, 2), (0, 0)))
        days = working_days_completed(self.profile, NOW)
        self.assertEqual((days["month"], days["year"], days["last30"], days["year_total"]), (2, 4, 2, 5))

    def test_today_can_be_left_out(self):
        settings_service.update_settings(self.profile, {"working_today_elapsed": False})
        self.assertEqual(self.february()["days_completed"], 1)
        days = working_days_completed(self.profile, NOW)
        self.assertEqual((days["month"], days["last30"], days["year_total"]), (1, 1, 5))

    def test_saving_a_number_clears_the_ticked_days(self):
        save_working_days(self.profile, "2025-26", {2: (12, None)})
        row = PeriodAdjustment.objects.get(profile=self.profile, financial_year="2025-26", month=2)
        self.assertEqual((row.working_days, row.working_dates), (12, None))
        self.assertEqual(self.february()["working_days"], 12)


class WorkingDaysPageTests(SeededViewsBase):
    def url(self, fy="2026-27"):
        return reverse("fees_working_days") + "?fy=" + fy

    def save(self, data, user=None):
        self.login(user or self.editor)
        return self.client.post(reverse("fees_working_days"), {"fy": "2026-27", **data})

    def month(self, month):
        return PeriodAdjustment.objects.filter(profile=self.profile, financial_year="2026-27", month=month).first()

    def said(self, response):
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_the_page_shows_twelve_months_with_a_number_and_a_calendar(self):
        self.login(self.editor)
        text = self.client.get(self.url()).content.decode()
        self.assertIn("<h1>Working Days</h1>", text)
        self.assertEqual(text.count("data-wd-month"), 12)
        self.assertIn('name="working_days__4" value="20"', text)   # the seeded April figure
        self.assertIn('name="mode__4" value="number" data-wd-mode checked', text)
        self.assertIn('aria-label="Wednesday 1 April 2026"', text)
        self.assertIn('name="day__3" value="31"', text)            # March 2027 has 31 days
        self.assertNotIn('name="day__2" value="29"', text)         # February 2027 has 28
        self.assertIn("js/fees/working-days.js", text)

    def test_a_reader_sees_it_read_only_and_cannot_save(self):
        self.login(self.reader)
        text = self.client.get(self.url()).content.decode()
        self.assertIn('<fieldset class="section-fields" disabled>', text)
        self.assertNotIn('<button type="submit" class="primary">Save</button>', text)
        self.assertEqual(self.save({"mode__5": "number", "working_days__5": "9"}, user=self.reader).status_code, 403)

    def test_ticking_days_saves_them_and_their_count(self):
        response = self.save({"mode__5": "calendar", "day__5": ["5", "1", "4"]})
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.assertIn("Working days for 2026-27 saved (1 month changed).", self.said(response))
        may = self.month(5)
        self.assertEqual((may.working_dates, may.working_days), ([1, 4, 5], 3))
        text = self.client.get(self.url()).content.decode()
        self.assertIn('name="day__5" value="4" data-weekday="0" checked', text)   # 4 May 2026 is a Monday
        self.assertIn('name="mode__5" value="calendar" data-wd-mode checked', text)

    def test_choosing_number_again_clears_the_ticked_days(self):
        self.save({"mode__5": "calendar", "day__5": ["1", "4"]})
        self.save({"mode__5": "number", "working_days__5": "18"})
        may = self.month(5)
        self.assertEqual((may.working_dates, may.working_days), (None, 18))

    def test_a_mistake_anywhere_saves_nothing(self):
        for data, reason in (
            ({"mode__6": "number", "working_days__6": "5", "mode__5": "calendar", "day__5": ["32"]}, "32 is not a day"),
            ({"mode__6": "number", "working_days__6": "5", "mode__7": "number", "working_days__7": "40"}, "more than the days"),
            ({"mode__6": "number", "working_days__6": "x"}, "June 2026: Working days must be a whole number."),
        ):
            with self.subTest(reason=reason):
                response = self.save(data)
                self.assertTrue(any(reason in m and m.startswith("Nothing was saved.") for m in self.said(response)), self.said(response))
                self.assertIsNone(self.month(6))

    def test_unchanged_months_are_not_saved(self):
        response = self.save({"mode__4": "number", "working_days__4": "20", "mode__8": "number", "working_days__8": "0"})
        self.assertIn("No changes to save.", self.said(response))
        self.assertIsNone(self.month(8))

    def test_the_edit_statistics_grid_keeps_ticked_days(self):
        self.save({"mode__5": "calendar", "day__5": ["1", "4", "5"]})
        grid = reverse("fees_settings_statistics_grid")
        self.client.post(grid, {"return_to": "settings", "grid": "1", "fy": "2026-27", "extra_appearances__2026-27__5": "2"})
        may = self.month(5)
        self.assertEqual((may.working_dates, may.working_days, may.extra_appearances), ([1, 4, 5], 3, 2))
        response = self.client.post(grid, {"return_to": "settings", "grid": "1", "fy": "2026-27", "working_days__2026-27__5": "10"})
        self.assertTrue(any("ticked on the Working Days page" in m for m in self.said(response)))
        self.assertEqual(self.month(5).working_days, 3)

    def test_the_grid_without_a_working_days_box_keeps_the_saved_figure(self):
        self.login(self.editor)
        self.client.post(reverse("fees_settings_statistics_grid"),
                         {"return_to": "settings", "grid": "1", "fy": "2026-27", "extra_drafts__2026-27__4": "3"})
        april = self.month(4)
        self.assertEqual((april.working_days, april.extra_drafts), (20, 3))

    def test_the_dashboard_has_the_button_and_the_today_switch(self):
        self.login(self.editor)
        text = self.client.get(reverse("fees_dashboard")).content.decode()
        self.assertIn('href="%s"' % reverse("fees_working_days"), text)
        self.assertIn('name="today_elapsed" value="1" checked', text)
        response = self.client.post(reverse("fees_working_days_today"), {"today_elapsed": ["0"]})
        self.assertRedirects(response, reverse("fees_dashboard") + "#working-days", fetch_redirect_response=False)
        self.assertFalse(FeesSettings.objects.get(profile=self.profile).working_today_elapsed)
        self.client.post(reverse("fees_working_days_today"), {"today_elapsed": ["0", "1"]})
        self.assertTrue(FeesSettings.objects.get(profile=self.profile).working_today_elapsed)
        self.login(self.reader)
        reader = self.client.get(reverse("fees_dashboard")).content.decode()
        self.assertIn("Today counts as elapsed.", reader)
        self.assertNotIn('name="today_elapsed"', reader)

    def test_the_excel_backup_carries_the_ticked_days(self):
        from openpyxl import load_workbook

        from fees.services import excel_backup, excel_restore

        self.save({"mode__5": "calendar", "day__5": ["1", "4", "5"]})
        with excel_backup.export_workbook(self.profile) as fileobj:
            data = fileobj.read()
        book = load_workbook(io.BytesIO(data), read_only=True)
        try:
            rows = [list(r) for r in book["WebPeriodExtras"].iter_rows(values_only=True)]
        finally:
            book.close()
        self.assertIn(["2026-27", 5, 0, "1,4,5"], [[r[0], r[1], r[2], r[3]] for r in rows[1:]])
        excel_restore.restore_workbook(self.profile, io.BytesIO(data), excel_restore.RESTORE_CONFIRMATION, backup_func=xs.no_backup)
        may = self.month(5)
        self.assertEqual((may.working_dates, may.working_days), ([1, 4, 5], 3))

    def test_the_next_financial_year_can_be_chosen_and_saved(self):
        from fees.views_working_days import next_financial_year

        upcoming = next_financial_year()
        self.assertEqual(next_financial_year(datetime.date(2026, 12, 11)), "2027-28")
        self.assertEqual(next_financial_year(datetime.date(2027, 2, 1)), "2027-28")
        self.login(self.editor)
        text = self.client.get(self.url()).content.decode()
        self.assertIn('<option value="%s"' % upcoming, text)
        self.assertIn('href="%s?fy=%s"' % (reverse("fees_working_days"), upcoming), text)
        self.assertIn("Next financial year (%s)" % upcoming, text)
        page = self.client.get(self.url(upcoming)).content.decode()
        self.assertIn("This is next financial year.", page)
        self.assertNotIn("Next financial year (", page)
        self.client.post(reverse("fees_working_days"), {"fy": upcoming, "mode__4": "calendar", "day__4": ["1", "2"],
                                                        "mode__5": "number", "working_days__5": "21"})
        rows = {r.month: r for r in PeriodAdjustment.objects.filter(profile=self.profile, financial_year=upcoming)}
        self.assertEqual((rows[4].working_dates, rows[4].working_days, rows[5].working_days), ([1, 2], 2, 21))

