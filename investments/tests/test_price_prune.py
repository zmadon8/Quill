"""Prune one investment's stored prices to its pinned dates and each 31 March, for every date older than N years."""
from datetime import date as d
from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.urls import reverse

from investments.errors import InvestmentsError
from investments.models import CatalogueHistory, ManualPrice, PinnedPrice, Price
from investments.services import catalogue, masters
from investments.tests.base import InvTestCase

TODAY = d(2026, 11, 9)


def weekdays(start, end):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


class PrunePreviewTests(InvTestCase):
    def setUp(self):
        super().setUp()
        for day in weekdays(d(2019, 1, 1), d(2022, 12, 30)):
            Price.objects.create(instrument=self.reliance, date=day, close=D(100), source="api", basis="split_adjusted")
        Price.objects.filter(instrument=self.reliance, date=d(2020, 6, 10)).update(source="upload")
        ManualPrice.objects.create(instrument=self.reliance, date=d(2020, 7, 1), close=D(99))
        PinnedPrice.objects.create(instrument=self.reliance, asked_date=d(2021, 7, 15), trading_date=d(2021, 7, 15), close=D(100), reason="transaction")
        self.cutoff = d(2022, 11, 9)            # 4 years before TODAY

    def old(self):
        return Price.objects.filter(instrument=self.reliance, date__lt=self.cutoff)

    def test_preview_counts_what_goes_and_what_stays(self):
        preview = catalogue.prune_years_preview(self.reliance, 4, TODAY)
        self.assertEqual((preview["problem"], preview["cutoff"]), ("", self.cutoff))
        # 31 March 2019 is a Sunday, so the last stored day on or before it is Friday 29 March; the other three are weekdays.
        self.assertEqual(preview["kept_year_end"], 4)
        self.assertEqual(preview["kept_pinned"], 1)
        self.assertEqual(preview["remove_uploaded"], 1)
        self.assertEqual(preview["remove"], self.old().count() - 4 - 1 - 1)

    def test_prune_keeps_pinned_dates_and_each_31_march_and_everything_recent(self):
        recent = Price.objects.filter(instrument=self.reliance, date__gte=self.cutoff).count()
        removed = catalogue.prune_to_year_ends(self.user, self.reliance, 4, today=TODAY)
        self.assertGreater(removed, 700)
        self.assertEqual(set(self.old().values_list("date", flat=True)),
                         {d(2019, 3, 29), d(2020, 3, 31), d(2021, 3, 31), d(2022, 3, 31), d(2021, 7, 15), d(2020, 6, 10)})
        self.assertEqual(Price.objects.filter(instrument=self.reliance, date__gte=self.cutoff).count(), recent)
        self.assertTrue(Price.objects.filter(instrument=self.reliance, date=d(2020, 6, 10), source="upload").exists())   # uploads stay unless chosen
        self.assertTrue(ManualPrice.objects.filter(instrument=self.reliance, date=d(2020, 7, 1)).exists())
        self.assertTrue(PinnedPrice.objects.filter(instrument=self.reliance).exists())
        entry = CatalogueHistory.objects.get(record_type="prices_pruned")
        self.assertEqual(entry.new, "")
        self.assertEqual(entry.old, f"{removed} rows")

    def test_uploaded_prices_go_only_when_chosen(self):
        catalogue.prune_to_year_ends(self.user, self.reliance, 4, include_uploaded=True, today=TODAY)
        self.assertFalse(self.old().filter(date=d(2020, 6, 10)).exists())
        self.assertEqual(self.old().count(), 5)

    def test_running_it_twice_removes_nothing_more(self):
        catalogue.prune_to_year_ends(self.user, self.reliance, 4, today=TODAY)
        self.assertEqual(catalogue.prune_to_year_ends(self.user, self.reliance, 4, today=TODAY), 0)

    def test_other_investments_are_not_touched(self):
        for day in weekdays(d(2019, 1, 1), d(2019, 3, 29)):
            Price.objects.create(instrument=self.fund, date=day, close=D(10), source="api")
        before = Price.objects.filter(instrument=self.fund).count()
        catalogue.prune_to_year_ends(self.user, self.reliance, 4, today=TODAY)
        self.assertEqual(Price.objects.filter(instrument=self.fund).count(), before)

    def test_bad_years_an_index_and_a_missing_pin_are_refused(self):
        for years in (None, 0, 1, 61):
            self.assertTrue(catalogue.prune_years_preview(self.reliance, years, TODAY)["problem"], years)
            with self.assertRaises(InvestmentsError):
                catalogue.prune_to_year_ends(self.user, self.reliance, years, today=TODAY)
        masters.ensure_builtin_indices()
        from investments.models import Instrument

        index = Instrument.objects.get(code="^NSEI", profile=None)
        self.assertTrue(catalogue.prune_years_preview(index, 4, TODAY)["problem"])
        with mock.patch("investments.services.pins.blocked_instrument_ids", return_value={self.reliance.pk}):
            preview = catalogue.prune_years_preview(self.reliance, 4, TODAY)
        self.assertIn("pinned price", preview["problem"])
        self.assertEqual(self.old().count() > 5, True)       # nothing was removed by a refused preview


class PrunePageTests(InvTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        today = d.today()
        for day in weekdays(today - timedelta(days=365 * 6), today - timedelta(days=365 * 3)):
            Price.objects.create(instrument=self.reliance, date=day, close=D(100), source="api", basis="split_adjusted")
        self.url = reverse("investments_price_action", args=[self.reliance.pk])

    def test_the_item_page_offers_it(self):
        page = self.client.get(reverse("investments_admin_catalogue_item", args=[self.reliance.pk]))
        self.assertContains(page, 'value="prune_years"')
        self.assertContains(page, "Prune to pinned dates and each 31 March")

    def test_preview_changes_nothing_and_confirm_prunes(self):
        before = Price.objects.filter(instrument=self.reliance).count()
        page = self.client.post(self.url, {"action": "prune_years", "years": "2"})
        self.assertContains(page, "Prune the price history of")
        self.assertContains(page, "Fetched daily prices removed")
        self.assertEqual(Price.objects.filter(instrument=self.reliance).count(), before)
        self.client.post(self.url, {"action": "prune_years", "years": "2", "confirm": "1", "reason": "tidy"})
        left = list(Price.objects.filter(instrument=self.reliance).values_list("date", flat=True))
        self.assertLess(len(left), 10)                       # about one a year
        years = [catalogue._year_end_for(day) for day in left]
        self.assertEqual(len(years), len(set(years)), left)      # one price for each financial year, and nothing else
        self.assertTrue(CatalogueHistory.objects.filter(record_type="prices_pruned", reason="tidy").exists())

    def test_a_bad_number_of_years_says_so_and_removes_nothing(self):
        before = Price.objects.filter(instrument=self.reliance).count()
        page = self.client.post(self.url, {"action": "prune_years", "years": "abc"})
        self.assertContains(page, "whole number of years")
        self.client.post(self.url, {"action": "prune_years", "years": "1", "confirm": "1"})
        self.assertEqual(Price.objects.filter(instrument=self.reliance).count(), before)

    def test_only_an_editor_may_do_it(self):
        from accounts.models import ROLE_READER
        from investments.tests.base import make_user

        reader, _ = make_user("rd12", role=ROLE_READER, profile=self.profile)
        self.client.force_login(reader)
        before = Price.objects.filter(instrument=self.reliance).count()
        self.assertEqual(self.client.post(self.url, {"action": "prune_years", "years": "2", "confirm": "1"}).status_code, 403)
        self.assertEqual(Price.objects.filter(instrument=self.reliance).count(), before)
