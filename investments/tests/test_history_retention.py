"""The Investments History keeps the last HISTORY_RETENTION_DAYS days (D248)."""
import uuid
from datetime import timedelta
from decimal import Decimal as D
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from accounts.purge import purge_old_history
from accounts.suite import KEY_INVESTMENTS
from backups import services
from investments.errors import InvestmentsError
from investments.models import InvestmentHistory
from investments.services import history, transactions as tx

from .base import InvTestCase


def put(profile, days_ago, record_type="transaction", record_id=None, version=1, group=None, kind="edit"):
    """Create one history row ``days_ago`` days old, bypassing ``record``."""
    row = InvestmentHistory.objects.create(profile=profile, record_type=record_type, record_id=record_id or (days_ago * 1000 + version),
                                           version=version, snapshot={"portfolio_id": 1} if record_type == "transaction" else {},
                                           change_kind=kind, group=group)
    InvestmentHistory.objects.filter(pk=row.pk).update(changed_at=timezone.now() - timedelta(days=days_ago))
    return row.pk


@override_settings(HISTORY_RETENTION_DAYS=30)
class PurgeTests(InvTestCase):
    def test_rows_older_than_the_window_are_removed_and_newer_kept_in_every_profile(self):
        other = Profile.objects.create(name="other-inv", program=KEY_INVESTMENTS)
        old = [put(self.profile, 31), put(self.profile, 90, record_id=7), put(other, 45)]
        keep = [put(self.profile, 29), put(self.profile, 1, record_id=8), put(other, 2)]
        self.assertEqual(set(history.purgeable().values_list("pk", flat=True)), set(old))
        self.assertEqual(history.purge(), 3)
        self.assertEqual(set(InvestmentHistory.objects.values_list("pk", flat=True)) & set(old), set())
        self.assertEqual(InvestmentHistory.objects.filter(pk__in=keep).count(), 3)
        self.assertEqual(history.purge(), 0)

    def test_the_newest_version_of_a_record_is_not_kept_when_old(self):
        put(self.profile, 40, record_id=5, version=1)
        put(self.profile, 35, record_id=5, version=2)
        history.purge()
        self.assertFalse(InvestmentHistory.objects.filter(record_id=5).exists())

    @override_settings(HISTORY_RETENTION_DAYS=5)
    def test_the_window_follows_the_setting(self):
        old = put(self.profile, 6)
        keep = put(self.profile, 4)
        self.assertEqual(list(history.purgeable().values_list("pk", flat=True)), [old])
        history.purge()
        self.assertTrue(InvestmentHistory.objects.filter(pk=keep).exists())

    def test_record_never_deletes_old_rows(self):
        old = put(self.profile, 400)
        self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        self.assertTrue(InvestmentHistory.objects.filter(pk=old).exists())

    def test_switch_transaction_rows_stay_with_a_switch_inside_the_window(self):
        group = uuid.uuid4()
        buy_row = put(self.profile, 31, group=group, record_id=1)               # same group, just older than the window
        switch_row = put(self.profile, 29, record_type="switch", record_id=900, group=group)
        unrelated = put(self.profile, 31, group=uuid.uuid4(), record_id=2)
        history.purge()
        self.assertTrue(InvestmentHistory.objects.filter(pk=buy_row).exists())
        self.assertTrue(InvestmentHistory.objects.filter(pk=switch_row).exists())
        self.assertFalse(InvestmentHistory.objects.filter(pk=unrelated).exists())

    def test_switch_transaction_rows_go_with_a_switch_row_that_is_old(self):
        group = uuid.uuid4()
        put(self.profile, 40, record_type="switch", record_id=900, group=group)
        put(self.profile, 40, group=group, record_id=1)
        put(self.profile, 40, group=group, record_id=2)
        history.purge()
        self.assertFalse(InvestmentHistory.objects.filter(group=group).exists())

    def test_version_numbering_continues_while_a_row_of_the_record_survives(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        InvestmentHistory.objects.filter(profile=self.profile, record_id=txn.pk).update(changed_at=timezone.now() - timedelta(days=60))
        tx.edit_transaction(self.profile, self.user, txn.pk, units=D("11"))     # version 2 is recent
        history.purge()
        self.assertEqual(list(InvestmentHistory.objects.filter(record_id=txn.pk).values_list("version", flat=True)), [2])
        tx.edit_transaction(self.profile, self.user, txn.pk, units=D("12"))
        newest = InvestmentHistory.objects.filter(profile=self.profile, record_type="transaction", record_id=txn.pk).order_by("-version").first()
        self.assertEqual(newest.version, 3)

    def test_a_recent_delete_can_be_restored_after_the_purge_ran(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        InvestmentHistory.objects.filter(profile=self.profile, record_id=txn.pk).update(changed_at=timezone.now() - timedelta(days=60))
        tx.delete_transaction(self.profile, self.user, txn.pk)
        history.purge()
        row = InvestmentHistory.objects.get(profile=self.profile, change_kind="delete")
        self.assertTrue(history.can_restore(self.profile, row))
        history.restore(self.profile, self.user, row.pk)
        self.assertTrue(type(txn).objects.filter(pk=txn.pk).exists())

    def test_a_delete_that_aged_out_cannot_be_restored(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        tx.delete_transaction(self.profile, self.user, txn.pk)
        row = InvestmentHistory.objects.get(profile=self.profile, change_kind="delete")
        InvestmentHistory.objects.filter(profile=self.profile, record_id=txn.pk).update(changed_at=timezone.now() - timedelta(days=31))
        history.purge()
        self.assertFalse(InvestmentHistory.objects.filter(pk=row.pk).exists())
        with self.assertRaises(InvestmentsError) as caught:
            history.restore(self.profile, self.user, row.pk)
        self.assertEqual(caught.exception.status, 404)


@override_settings(HISTORY_RETENTION_DAYS=30)
class PageTests(InvTestCase):
    def get(self):
        self.client.force_login(self.user)
        return self.client.get(reverse("investments_history"))

    def test_the_page_lists_only_rows_in_the_window_and_says_the_days(self):
        put(self.profile, 2, record_id=1)
        put(self.profile, 45, record_id=2)          # older than the window but not yet purged
        response = self.get()
        self.assertEqual([r.record_id for r in response.context["rows"]], [1])
        self.assertContains(response, "last 30 days")
        self.assertContains(response, "within 30 days of being deleted")

    @override_settings(HISTORY_RETENTION_DAYS=14)
    def test_the_wording_follows_the_setting(self):
        self.assertContains(self.get(), "last 14 days")

    def test_an_edit_whose_earlier_version_aged_out_shows_no_changes(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        tx.edit_transaction(self.profile, self.user, txn.pk, units=D("11"))
        InvestmentHistory.objects.filter(profile=self.profile, record_id=txn.pk, version=1).delete()
        edited = [r for r in self.get().context["rows"] if r.record_id == txn.pk and r.version == 2][0]
        self.assertEqual(edited.changes, [])

    def test_the_home_card_source_hides_rows_older_than_the_window(self):
        from accounts.home_cards import _investments_recent

        old = put(self.profile, 45, record_id=3)
        InvestmentHistory.objects.filter(pk=old).update(summary="Ancient change")
        recent = put(self.profile, 1, record_id=4)
        InvestmentHistory.objects.filter(pk=recent).update(summary="Fresh change")
        what = [item["what"] for item in _investments_recent(self.profile)]
        self.assertIn("Fresh change", what)
        self.assertNotIn("Ancient change", what)


@override_settings(HISTORY_RETENTION_DAYS=30)
class NightlyPurgeTests(InvTestCase):
    def test_the_nightly_job_removes_old_rows_after_a_backup(self):
        old = put(self.profile, 40)
        keep = put(self.profile, 3, record_id=9)
        services.create_backup("daily")
        log = purge_old_history()
        self.assertTrue(log.success)
        self.assertEqual(log.counts.get("investments.InvestmentHistory"), 1)
        self.assertFalse(InvestmentHistory.objects.filter(pk=old).exists())
        self.assertTrue(InvestmentHistory.objects.filter(pk=keep).exists())

    def test_the_nightly_job_refuses_without_a_backup(self):
        old = put(self.profile, 40)
        log = purge_old_history()
        self.assertFalse(log.success)
        self.assertIn("1 Investments row", log.message)
        self.assertTrue(InvestmentHistory.objects.filter(pk=old).exists())

    def test_the_command_runs_the_purge(self):
        old = put(self.profile, 40)
        services.create_backup("daily")
        call_command("purge_old_history", stdout=StringIO())
        self.assertFalse(InvestmentHistory.objects.filter(pk=old).exists())
