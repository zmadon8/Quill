"""Backups > Storage Used: admin only, measures only on a POST, never shows record contents, and the figures add up."""
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from backups import registry, storage_usage
from backups.models import BackupFile
from diary.models import Subject
from investments.models import AmfiScheme, Instrument, NseSecurity, Price
from diary.tests.helpers import main_profile

User = get_user_model()
PASSWORD = "correct-horse-battery-9"
SECRET_TEXT = "Confidential-Client-Strategy-XYZ"


def make_backup(n, kind="daily", size=200):
    raw = b"x" * size
    return BackupFile.objects.create(
        created_at=timezone.now(), kind=kind, filename=f"f{n}.json.gz", data=raw, size_bytes=len(raw), sha256="0" * 64
    )


@override_settings(SECURE_SSL_REDIRECT=False)
class StorageUsagePageTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", password=PASSWORD, is_superuser=True, is_staff=True)
        self.alice = User.objects.create_user("alice", password=PASSWORD)

    def test_signed_out_goes_to_login_and_non_admin_gets_403(self):
        url = reverse("backup_storage")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.client.login(username="alice", password=PASSWORD)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"action": "export"}).status_code, 403)

    def test_opening_the_page_measures_nothing(self):
        self.client.login(username="boss", password=PASSWORD)
        with mock.patch.object(storage_usage, "measure") as measure:
            response = self.client.get(reverse("backup_list"), {"tab": "storage"})
        self.assertEqual(response.status_code, 200)
        measure.assert_not_called()
        self.assertNotContains(response, "Export (CSV)")
        self.assertContains(response, 'data-section-link="storage"')
        self.assertContains(response, ">Calculate<")
        self.assertNotContains(response, "Worked out at")

    def test_calculate_shows_the_breakdown_and_no_record_text(self):
        make_backup(1)
        make_backup(2, kind="manual")
        Subject.objects.create(profile=main_profile(), name=SECRET_TEXT)
        other = Profile.objects.create(program="diary", name="Junior Diary")
        Subject.objects.create(profile=other, name="Another")
        self.client.login(username="boss", password=PASSWORD)
        response = self.client.post(reverse("backup_storage"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Worked out at")
        self.assertContains(response, "Saved backups")
        self.assertContains(response, "Main")
        self.assertContains(response, "Junior Diary")
        self.assertContains(response, "Calculate Again")
        self.assertNotContains(response, SECRET_TEXT)

    def test_a_failure_shows_a_message_not_a_crash(self):
        self.client.login(username="boss", password=PASSWORD)
        with mock.patch.object(storage_usage, "measure", side_effect=RuntimeError("boom")):
            response = self.client.post(reverse("backup_storage"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be worked out")

    def test_it_is_a_tab_of_settings_backup(self):
        self.client.login(username="boss", password=PASSWORD)
        page = self.client.get(reverse("backup_list")).content.decode()
        self.assertIn('data-section-link="storage"', page)
        self.assertIn('data-section="storage"', page)
        self.assertIn('data-initial="saved"', page)
        # After Calculate the page is the Backup page again, on the Storage Used tab, under the Backup settings tab.
        after = self.client.post(reverse("backup_storage")).content.decode()
        self.assertIn('data-initial="storage"', after)
        self.assertIn('data-section-link="saved"', after)
        tabs = after.split('class="subnav"')[1].split("</nav>")[0]
        self.assertIn('class="on" aria-current="page">Backup</a>', tabs)

    def test_the_old_address_opens_the_tab(self):
        self.client.login(username="boss", password=PASSWORD)
        response = self.client.get(reverse("backup_storage"))
        self.assertRedirects(response, reverse("backup_list") + "?tab=storage")

    def test_export_is_a_csv_file_without_record_text(self):
        make_backup(1)
        Subject.objects.create(profile=main_profile(), name=SECRET_TEXT)
        Profile.objects.create(program="diary", name="=HYPERLINK(\"http://x\")")
        self.client.login(username="boss", password=PASSWORD)
        response = self.client.post(reverse("backup_storage"), {"action": "export"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertRegex(response["Content-Disposition"], r'attachment; filename="storage-used-\d{8}-\d{4}\.csv"')
        text = response.content.decode("utf-8-sig")
        self.assertTrue(text.startswith("Section,Name,Detail,Records,Size (bytes),Note"))
        self.assertIn("Saved backups", text)
        self.assertIn("Main", text)
        self.assertNotIn(SECRET_TEXT, text)

    def test_export_failure_shows_a_message(self):
        self.client.login(username="boss", password=PASSWORD)
        with mock.patch.object(storage_usage, "measure", side_effect=RuntimeError("boom")):
            response = self.client.post(reverse("backup_storage"), {"action": "export"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be worked out")


class MeasureTests(TestCase):
    def test_backups_and_profiles_are_reported(self):
        make_backup(1, kind="daily", size=300)
        make_backup(2, kind="daily", size=300)
        make_backup(3, kind="manual", size=100)
        main = main_profile()
        junior = Profile.objects.create(program="diary", name="Junior Diary")
        Subject.objects.create(profile=main, name="One")
        Subject.objects.create(profile=main, name="Two")
        Subject.objects.create(profile=junior, name="Three")

        report = storage_usage.measure()

        self.assertEqual(report["backups"]["count"], 3)
        self.assertEqual(report["backups"]["payload_bytes"], 700)
        by_kind = {k["kind"]: k for k in report["backups"]["by_kind"]}
        self.assertEqual((by_kind["daily"]["count"], by_kind["daily"]["bytes"]), (2, 600))
        self.assertEqual((by_kind["manual"]["count"], by_kind["manual"]["bytes"]), (1, 100))
        profiles = {p["name"]: p for p in report["profiles"]}
        self.assertEqual(profiles["Main"]["rows"], 2)
        self.assertEqual(profiles["Junior Diary"]["rows"], 1)
        self.assertFalse(profiles["Main"]["deleted"])
        self.assertTrue(any(t["rows"] == 2 for t in profiles["Main"]["tables"]))

    def test_a_deleted_profile_is_marked(self):
        gone = Profile.objects.create(program="diary", name="Gone", deleted_at=timezone.now())
        Subject.objects.create(profile=gone, name="Old")
        report = storage_usage.measure()
        self.assertTrue({p["name"]: p for p in report["profiles"]}["Gone"]["deleted"])

    def test_no_backups_and_no_data(self):
        report = storage_usage.measure()
        self.assertEqual(report["backups"]["count"], 0)
        self.assertEqual(report["backups"]["by_kind"], [])

    @override_settings(DB_DISK_LIMIT_MB=0)
    def test_without_a_disk_size_no_free_space_is_given(self):
        report = storage_usage.measure()
        self.assertIsNone(report["limit_bytes"])
        self.assertIsNone(report["free_bytes"])

    def test_every_profile_model_in_the_registry_really_has_a_profile_column(self):
        for labels in registry.PROGRAM_PROFILE_MODELS.values():
            for label in labels:
                model = apps.get_model(label)
                self.assertIn("profile", [f.name for f in model._meta.concrete_fields], label)

    def test_every_model_with_a_profile_column_is_in_the_registry_or_listed_here(self):
        # Profile-scoped models that are deliberately not in the registry (links, caches and per-person prefs, small and
        # derived), so their space is counted under "the program itself".
        not_in_registry = {
            "accounts.ProfileMembership", "accounts.OfflineLink", "fees.StatsCache", "fees.FeesUserPrefs", "investments.InvestmentsStatsCache",
        }
        listed = {label for labels in registry.PROGRAM_PROFILE_MODELS.values() for label in labels}
        missing = []
        for model in apps.get_models():
            if "profile" in [f.name for f in model._meta.concrete_fields] and model._meta.label not in listed:
                if model._meta.label not in not_in_registry:
                    missing.append(model._meta.label)
        self.assertEqual(missing, [], "Add these to registry.PROGRAM_PROFILE_MODELS (or to not_in_registry here, with a reason)")


class CsvTests(TestCase):
    def test_names_that_a_spreadsheet_would_run_as_formulas_are_quoted(self):
        for text in ("=SUM(A1)", "+1", "-1", "@x"):
            self.assertEqual(storage_usage._cell(text), "'" + text)
        self.assertEqual(storage_usage._cell("Main"), "Main")
        self.assertEqual(storage_usage._cell(None), "")
        self.assertEqual(storage_usage._cell(-5), -5)

    def test_every_row_has_six_columns_and_profiles_are_included(self):
        Profile.objects.create(program="diary", name="=evil")
        Subject.objects.create(profile=Profile.objects.get(name="=evil"), name="x")
        report = storage_usage.measure()
        rows = storage_usage.csv_rows(report)
        self.assertTrue(all(len(r) == 6 for r in rows))
        self.assertIn("Profiles", {r[0] for r in rows})
        text = storage_usage.to_csv(report)
        self.assertIn("'=evil", text)
        self.assertNotIn(",=evil", text)


class InvestmentBreakdownTests(TestCase):
    def setUp(self):
        self.shared = Instrument.objects.create(name="Tata Steel", kind="share", code="TATASTEEL")
        self.private = Instrument.objects.create(name="Private Bond", kind="alternative", profile=Profile.objects.create(program="investments", name="Family"))
        for day in range(1, 4):
            Price.objects.create(instrument=self.shared, date=date(2026, 1, day), close=Decimal("100.5"))
        Price.objects.create(instrument=self.private, date=date(2026, 1, 1), close=Decimal("10"))
        AmfiScheme.objects.create(code="118955", name="HDFC Flexi Cap Fund")
        NseSecurity.objects.create(symbol="TATASTEEL", name="Tata Steel Limited", isin="INE081A01020", series="EQ")

    def test_prices_are_split_by_investment(self):
        report = storage_usage.measure()
        rows = {i["name"]: i for i in report["investments"]["instruments"]}
        self.assertEqual(rows["Tata Steel"]["rows"], 3)
        self.assertEqual(rows["Tata Steel"]["owner"], "Shared by every profile")
        self.assertEqual(rows["Private Bond"]["rows"], 1)
        self.assertEqual(rows["Private Bond"]["owner"], "Family")
        self.assertTrue(any(t["label"] == "Prices" and t["rows"] == 3 for t in rows["Tata Steel"]["tables"]))
        tables = {t["table"]: t for t in report["investments"]["tables"]}
        self.assertEqual(tables[Price._meta.db_table]["rows"], 4)

    def test_the_shared_lists_are_reported_apart_from_any_investment(self):
        report = storage_usage.measure()
        lists = {c["table"]: c for c in report["investments"]["catalogues"]}
        self.assertEqual(lists[AmfiScheme._meta.db_table]["rows"], 1)
        self.assertEqual(lists[NseSecurity._meta.db_table]["rows"], 1)
        names = {i["name"] for i in report["investments"]["instruments"]}
        self.assertNotIn("HDFC Flexi Cap Fund", names)

    def test_profile_scoped_investment_tables_are_not_listed_here(self):
        report = storage_usage.measure()
        listed = {t["table"] for t in report["investments"]["tables"]}
        profile_tables = {apps.get_model(label)._meta.db_table for label in registry.PROGRAM_PROFILE_MODELS["investments"]}
        self.assertEqual(listed & profile_tables, set())

    @override_settings(SECURE_SSL_REDIRECT=False)
    def test_the_page_shows_them(self):
        admin = User.objects.create_user("boss", password=PASSWORD, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.post(reverse("backup_storage"))
        self.assertContains(response, "Investment prices, by investment")
        self.assertContains(response, "Tata Steel")
        self.assertContains(response, "Shared lists of every fund and share")
        self.assertContains(response, AmfiScheme._meta.db_table)


class LeftoverJournalTests(TestCase):
    def test_leftover_tables_are_named_and_a_hint_is_given(self):
        if connection.vendor != "postgresql":
            self.skipTest("sizes need PostgreSQL")
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE journal_entry (id integer, owner_id integer)")
        report = storage_usage.measure()
        self.assertEqual(report["journal_tables"], ["journal_entry"])
        listed = {t["table"]: t for t in report["system"]["tables"]}
        self.assertIn("Left over from the removed Journal", listed["journal_entry"]["note"])
        self.assertTrue(any("drop_journal_tables" in h for h in report["hints"]))

    def test_no_leftover_tables_means_no_journal_hint(self):
        report = storage_usage.measure()
        self.assertEqual(report["journal_tables"], [])
        self.assertFalse(any("Journal" in h for h in report["hints"]))


@override_settings(DB_DISK_LIMIT_MB=1024)
class PostgresFiguresTests(TestCase):
    """Sizes exist only on PostgreSQL (CI and Render); on SQLite these checks are skipped."""

    def setUp(self):
        if connection.vendor != "postgresql":
            self.skipTest("sizes need PostgreSQL")

    def test_the_four_parts_add_up_to_the_database_size(self):
        make_backup(1, size=5000)
        Subject.objects.create(profile=main_profile(), name="One")
        report = storage_usage.measure()
        parts = report["backups"]["bytes"] + report["profiles_bytes"] + report["system"]["bytes"] + report["other_bytes"]
        self.assertEqual(parts, report["db_bytes"])
        self.assertGreater(report["db_bytes"], 0)

    def test_the_profile_estimates_never_exceed_the_real_table_sizes(self):
        Subject.objects.create(profile=main_profile(), name="One")
        report = storage_usage.measure()
        real = storage_usage._table_sizes()
        subject_table = Subject._meta.db_table
        profile_share = sum(t["bytes"] for p in report["profiles"] for t in p["tables"] if t["label"] == "Subjects")
        self.assertLessEqual(profile_share, real[subject_table])
        self.assertGreater(profile_share, 0)

    def test_free_space_and_percent_use_the_disk_size(self):
        report = storage_usage.measure()
        self.assertEqual(report["limit_bytes"], 1024 * 1024 * 1024)
        self.assertEqual(report["free_bytes"], report["limit_bytes"] - report["db_bytes"])
        self.assertFalse(report["warn"])

    @override_settings(DB_DISK_LIMIT_MB=1)
    def test_a_nearly_full_disk_warns(self):
        report = storage_usage.measure()
        self.assertTrue(report["warn"])
        self.assertTrue(any("close to the disk size" in h for h in report["hints"]))

    def test_the_page_shows_sizes(self):
        admin = User.objects.create_user("boss", password=PASSWORD, is_superuser=True)
        self.client.force_login(admin)
        with override_settings(SECURE_SSL_REDIRECT=False):
            response = self.client.post(reverse("backup_storage"))
        self.assertContains(response, "of 1.0")  # "... of 1.0 GB (x%)"
        self.assertContains(response, "<meter")


class StorageReportCommandTests(TestCase):
    def test_the_command_lists_profiles_without_record_text(self):
        Subject.objects.create(profile=main_profile(), name=SECRET_TEXT)
        out = StringIO()
        call_command("db_storage_report", stdout=out)
        text = out.getvalue()
        self.assertIn("Profiles (sizes are estimates", text)
        self.assertIn("Main", text)
        self.assertNotIn(SECRET_TEXT, text)
