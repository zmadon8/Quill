"""The Investments History keeps the newest 100 rows per profile (D246)."""
import uuid
from datetime import timedelta
from decimal import Decimal as D
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from accounts.models import Profile
from accounts.purge import purge_old_history
from accounts.suite import KEY_INVESTMENTS
from backups import services
from investments.errors import InvestmentsError
from investments.models import InvestmentHistory
from investments.services import history, transactions as tx

from .base import InvTestCase

LIMIT = history.MAX_ROWS


def put(profile, n, record_type="transaction", record_id=None, version=1, group=None, kind="edit"):
    """Create one history row ``n`` minutes after a fixed start (so a bigger ``n`` is newer), bypassing ``record``."""
    row = InvestmentHistory.objects.create(profile=profile, record_type=record_type, record_id=record_id or n, version=version,
                                           snapshot={"portfolio_id": 1} if record_type == "transaction" else {}, change_kind=kind,
                                           group=group)
    InvestmentHistory.objects.filter(pk=row.pk).update(changed_at=timezone.now() - timedelta(days=1) + timedelta(minutes=n))
    return row.pk


class HistoryCapTests(InvTestCase):
    def test_prune_keeps_exactly_the_newest_rows_and_leaves_other_profiles(self):
        other = Profile.objects.create(name="other-inv", program=KEY_INVESTMENTS)
        for n in range(1, LIMIT + 31):
            put(self.profile, n)
        for n in range(1, 6):
            put(other, n)
        self.assertEqual(history.prune(self.profile), 30)
        kept = InvestmentHistory.objects.filter(profile=self.profile)
        self.assertEqual(kept.count(), LIMIT)
        self.assertEqual(min(kept.values_list("record_id", flat=True)), 31)
        self.assertEqual(InvestmentHistory.objects.filter(profile=other).count(), 5)
        self.assertEqual(history.prune(self.profile), 0)

    def test_prune_does_nothing_up_to_the_limit(self):
        for n in range(1, LIMIT + 1):
            put(self.profile, n)
        self.assertEqual(history.prune(self.profile), 0)
        self.assertEqual(InvestmentHistory.objects.filter(profile=self.profile).count(), LIMIT)

    def test_record_prunes_as_it_writes(self):
        filler_pks = [put(self.profile, n) for n in range(1, LIMIT + 1)]
        self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        rows = InvestmentHistory.objects.filter(profile=self.profile)
        self.assertEqual(rows.count(), LIMIT)
        new_rows = rows.exclude(pk__in=filler_pks).count()
        self.assertGreater(new_rows, 0)
        kept_fillers = rows.filter(pk__in=filler_pks)
        self.assertEqual(kept_fillers.count(), LIMIT - new_rows)
        self.assertFalse(rows.filter(pk=filler_pks[0]).exists())      # the oldest filler went first

    def test_switch_transaction_rows_stay_with_a_kept_switch(self):
        group = uuid.uuid4()
        for n in range(1, 3):                                   # two old transaction rows of a switch
            put(self.profile, n, group=group)
        for n in range(3, 3 + LIMIT - 1):                       # filler, then the switch row inside the newest 100
            put(self.profile, n)
        put(self.profile, 3 + LIMIT, record_type="switch", record_id=900, group=group)
        history.prune(self.profile)
        rows = InvestmentHistory.objects.filter(profile=self.profile)
        self.assertEqual(rows.filter(group=group, record_type="transaction").count(), 2)
        self.assertEqual(rows.count(), LIMIT + 2)

    def test_switch_transaction_rows_go_when_the_switch_row_is_old(self):
        group = uuid.uuid4()
        put(self.profile, 1, record_type="switch", record_id=900, group=group)
        put(self.profile, 2, group=group)
        for n in range(3, 3 + LIMIT):
            put(self.profile, n)
        history.prune(self.profile)
        self.assertFalse(InvestmentHistory.objects.filter(profile=self.profile, group=group).exists())

    def test_version_numbering_continues_after_pruning(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        for n in range(1, LIMIT + 1):
            put(self.profile, n)
        tx.edit_transaction(self.profile, self.user, txn.pk, units=D("11"))
        newest = InvestmentHistory.objects.filter(profile=self.profile, record_type="transaction", record_id=txn.pk).order_by("-version").first()
        self.assertEqual(newest.version, 2)
        tx.edit_transaction(self.profile, self.user, txn.pk, units=D("12"))
        newest = InvestmentHistory.objects.filter(profile=self.profile, record_type="transaction", record_id=txn.pk).order_by("-version").first()
        self.assertEqual(newest.version, 3)

    def test_a_recent_delete_can_still_be_restored(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        tx.delete_transaction(self.profile, self.user, txn.pk)
        row = InvestmentHistory.objects.filter(profile=self.profile, change_kind="delete").first()
        self.assertTrue(history.can_restore(self.profile, row))
        history.restore(self.profile, self.user, row.pk)
        self.assertTrue(type(txn).objects.filter(pk=txn.pk).exists())

    def test_a_pruned_delete_cannot_be_restored(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        tx.delete_transaction(self.profile, self.user, txn.pk)
        row = InvestmentHistory.objects.filter(profile=self.profile, change_kind="delete").first()
        for n in range(1, LIMIT + 1):                             # newer than the delete row
            pk = put(self.profile, 1000 + n)
            InvestmentHistory.objects.filter(pk=pk).update(changed_at=timezone.now() + timedelta(minutes=n))
        history.prune(self.profile)
        self.assertFalse(InvestmentHistory.objects.filter(pk=row.pk).exists())
        with self.assertRaises(InvestmentsError):
            history.restore(self.profile, self.user, row.pk)

    def test_changes_are_empty_not_wrong_when_the_earlier_version_was_pruned(self):
        txn = self.buy(timezone.localdate() - timedelta(days=5), "10", "100")
        tx.edit_transaction(self.profile, self.user, txn.pk, units=D("11"))
        InvestmentHistory.objects.filter(profile=self.profile, record_id=txn.pk, version=1).delete()
        from django.urls import reverse

        self.client.force_login(self.user)
        response = self.client.get(reverse("investments_history"))
        self.assertEqual(response.status_code, 200)
        edited = [r for r in response.context["rows"] if r.record_id == txn.pk and r.version == 2][0]
        self.assertEqual(edited.changes, [])


class OversizedProfileTests(InvTestCase):
    def test_only_profiles_with_prunable_rows_are_listed(self):
        other = Profile.objects.create(name="other-inv2", program=KEY_INVESTMENTS)
        for n in range(1, LIMIT + 1):                           # exactly the limit: nothing to prune
            put(other, n)
        group = uuid.uuid4()
        for n in range(1, 3):                                   # old switch transaction rows kept with a kept switch
            put(self.profile, n, group=group)
        for n in range(3, 3 + LIMIT - 1):
            put(self.profile, n)
        put(self.profile, 3 + LIMIT, record_type="switch", record_id=900, group=group)
        self.assertEqual(InvestmentHistory.objects.filter(profile=self.profile).count(), LIMIT + 2)
        self.assertEqual(history.prune(self.profile), 0)
        self.assertEqual(list(history.oversized_profile_ids()), [])

    def test_a_profile_with_rows_to_delete_is_listed(self):
        for n in range(1, LIMIT + 4):
            put(self.profile, n)
        self.assertEqual(list(history.oversized_profile_ids()), [self.profile.pk])


class NightlyCatchUpTests(InvTestCase):
    def test_nightly_purge_prunes_an_oversized_profile(self):
        for n in range(1, LIMIT + 21):
            put(self.profile, n)
        services.create_backup("daily")
        log = purge_old_history()
        self.assertTrue(log.success)
        self.assertEqual(log.counts.get("investments.InvestmentHistory"), 20)
        self.assertEqual(InvestmentHistory.objects.filter(profile=self.profile).count(), LIMIT)

    def test_nightly_purge_refuses_without_a_backup(self):
        for n in range(1, LIMIT + 21):
            put(self.profile, n)
        log = purge_old_history()
        self.assertFalse(log.success)
        self.assertEqual(InvestmentHistory.objects.filter(profile=self.profile).count(), LIMIT + 20)

    def test_command_runs_the_catch_up(self):
        for n in range(1, LIMIT + 3):
            put(self.profile, n)
        services.create_backup("daily")
        call_command("purge_old_history", stdout=StringIO())
        self.assertEqual(InvestmentHistory.objects.filter(profile=self.profile).count(), LIMIT)
