"""Undo from the History tab: memo and payment actions are put back, never over newer work, and never twice."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import ROLE_EDITOR, ROLE_READER, Profile, ProfileMembership
from accounts.suite import KEY_FEES
from fees.errors import FeesError
from fees.models import Allocation, FeesHistory, Matter, Memo, NumberSequence, Payment
from fees.services import firms, matters, memo_numbers, memos, payments, undo

User = get_user_model()
PASSWORD = "x-Test-Pw-1"


def memo_data(matter_id, **extra):
    data = {
        "matter_id": str(matter_id),
        "date": "2026-07-15",
        "addressee_line1": "Acme Legal",
        "num_appearances": "2",
        "fees_per_appearance": "5000",
    }
    data.update(extra)
    return data


def payment_data(amount="1000"):
    return {"amount": amount, "date_of_payment": "2026-07-20", "tds_rate": "0", "auto_tds": False}


@override_settings(SECURE_SSL_REDIRECT=False, HISTORY_RETENTION_DAYS=30)
class UndoBase(TestCase):
    def setUp(self):
        self.profile = Profile.objects.create(program=KEY_FEES, name="Undo-Fees")
        self.other = Profile.objects.create(program=KEY_FEES, name="Undo-Other")
        self.editor = User.objects.create_user(username="edna", password=PASSWORD)
        self.reader = User.objects.create_user(username="rita", password=PASSWORD)
        ProfileMembership.objects.create(user=self.editor, profile=self.profile, role=ROLE_EDITOR)
        ProfileMembership.objects.create(user=self.reader, profile=self.profile, role=ROLE_READER)
        firm = firms.create_firm(self.profile, "Acme Legal")
        self.matter = matters.create_matter(self.profile, firm.pk, None, "Suit 1")

    def last_line(self, action=None, object_type=None):
        rows = FeesHistory.objects.filter(profile=self.profile)
        if action:
            rows = rows.filter(action=action)
        if object_type:
            rows = rows.filter(object_type=object_type)
        return rows.order_by("-id").first()

    def make_memo(self, **extra):
        return memos.create_memo(self.profile, memo_data(self.matter.pk, **extra))

    def edit_memo(self, memo, **extra):
        """update_memo wants the date and matter every time, like the edit form sends them."""
        return memos.update_memo(self.profile, memo.pk, memo_data(self.matter.pk, **extra))


class MemoUndoTests(UndoBase):
    def test_undo_add_removes_the_memo(self):
        memo = self.make_memo()
        undo.undo_line(self.profile, self.last_line("create", "memo").pk)
        self.assertFalse(Memo.objects.filter(pk=memo.pk).exists())

    def test_undo_change_puts_the_old_values_back(self):
        memo = self.make_memo()
        before_total = Memo.objects.get(pk=memo.pk).total_fees
        self.edit_memo(memo, num_appearances="5", addressee_line1="Other Co")
        self.assertNotEqual(Memo.objects.get(pk=memo.pk).total_fees, before_total)
        undo.undo_line(self.profile, self.last_line("update", "memo").pk)
        memo.refresh_from_db()
        self.assertEqual(memo.total_fees, before_total)
        self.assertEqual(memo.addressee_line1, "Acme Legal")
        self.assertEqual(memo.num_appearances, 2)

    def test_undo_write_off(self):
        memo = self.make_memo()
        memos.set_memo_written_off(self.profile, memo.pk, True)
        undo.undo_line(self.profile, self.last_line("write_off").pk)
        self.assertFalse(Memo.objects.get(pk=memo.pk).written_off)

    def test_undo_finalise_makes_it_a_draft_again(self):
        draft = memos.save_draft(self.profile, memo_data(self.matter.pk))
        self.assertTrue(Memo.objects.get(pk=draft.pk).is_draft)
        memos.finalize_draft(self.profile, draft.pk)
        undo.undo_line(self.profile, self.last_line("finalise").pk)
        memo = Memo.objects.get(pk=draft.pk)
        self.assertTrue(memo.is_draft)
        self.assertIsNone(memo.memo_number)

    def test_undo_move(self):
        memo = self.make_memo()
        target = matters.create_matter(self.profile, self.matter.firm_id, None, "Suit 2")
        memos.move_memo(self.profile, memo.pk, target.pk)
        undo.undo_line(self.profile, self.last_line("move").pk)
        self.assertEqual(Memo.objects.get(pk=memo.pk).matter_id, self.matter.pk)

    def test_undo_delete_brings_back_the_memo_its_payment_and_the_paid_totals(self):
        memo = self.make_memo()
        payments.add_payment_to_memo(self.profile, memo.pk, payment_data("1000"))
        original = Memo.objects.get(pk=memo.pk)
        memos.delete_memo(self.profile, memo.pk)
        self.assertEqual(Payment.objects.filter(profile=self.profile).count(), 0)
        undo.undo_line(self.profile, self.last_line("delete", "memo").pk)
        restored = Memo.objects.get(pk=memo.pk)
        self.assertEqual(restored.memo_number, original.memo_number)
        self.assertEqual(restored.amount_paid, Decimal("1000"))
        self.assertEqual(Payment.objects.filter(profile=self.profile).count(), 1)
        self.assertEqual(Allocation.objects.filter(memo=memo.pk).count(), 1)

    def test_undo_delete_keeps_a_payment_shared_with_another_memo(self):
        first, second = self.make_memo(), self.make_memo()
        payment = payments.add_payment(
            self.profile,
            {**payment_data("3000"), "allocations": [{"memo_id": first.pk, "amount": "1000"}, {"memo_id": second.pk, "amount": "2000"}]},
        )
        memos.delete_memo(self.profile, first.pk)
        self.assertEqual(Allocation.objects.filter(payment_id=payment["id"]).count(), 1)
        undo.undo_line(self.profile, self.last_line("delete", "memo").pk)
        self.assertEqual(Allocation.objects.filter(payment_id=payment["id"]).count(), 2)
        self.assertEqual(Memo.objects.get(pk=first.pk).amount_paid, Decimal("1000"))
        self.assertEqual(Memo.objects.get(pk=second.pk).amount_paid, Decimal("2000"))


class PaymentUndoTests(UndoBase):
    def setUp(self):
        super().setUp()
        self.memo = self.make_memo()

    def paid(self):
        return Memo.objects.get(pk=self.memo.pk).amount_paid

    def test_undo_add_removes_the_payment_and_the_paid_amount(self):
        payments.add_payment_to_memo(self.profile, self.memo.pk, payment_data("1000"))
        self.assertEqual(self.paid(), Decimal("1000"))
        undo.undo_line(self.profile, self.last_line("create", "payment").pk)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(Allocation.objects.count(), 0)
        self.assertEqual(self.paid(), 0)

    def test_undo_change_restores_amount_and_allocation(self):
        payment = payments.add_payment_to_memo(self.profile, self.memo.pk, payment_data("1000"))
        payments.update_payment(self.profile, payment["id"], payment_data("4000"))
        self.assertEqual(self.paid(), Decimal("4000"))
        undo.undo_line(self.profile, self.last_line("update", "payment").pk)
        self.assertEqual(Payment.objects.get(pk=payment["id"]).amount, Decimal("1000"))
        self.assertEqual(Allocation.objects.get(payment_id=payment["id"]).amount, Decimal("1000"))
        self.assertEqual(self.paid(), Decimal("1000"))

    def test_undo_delete_restores_payment_allocation_and_paid_amount(self):
        payment = payments.add_payment_to_memo(self.profile, self.memo.pk, payment_data("1000"))
        payments.delete_payment(self.profile, payment["id"])
        self.assertEqual(self.paid(), 0)
        undo.undo_line(self.profile, self.last_line("delete", "payment").pk)
        self.assertEqual(Payment.objects.get(pk=payment["id"]).amount, Decimal("1000"))
        self.assertEqual(Allocation.objects.filter(payment_id=payment["id"]).count(), 1)
        self.assertEqual(self.paid(), Decimal("1000"))

    def test_undo_attach_makes_the_payment_unaccounted_again(self):
        payment = payments.add_unaccounted_payment(self.profile, payment_data("500"))
        payments.assign_payment_to_memo(self.profile, payment["id"], self.memo.pk)
        self.assertEqual(self.paid(), Decimal("500"))
        undo.undo_line(self.profile, self.last_line("update", "payment").pk)
        self.assertEqual(Allocation.objects.count(), 0)
        self.assertEqual(self.paid(), 0)


class UndoRulesTests(UndoBase):
    def test_a_later_change_blocks_the_earlier_undo_until_it_is_undone(self):
        memo = self.make_memo()
        self.edit_memo(memo, addressee_line1="First")
        first = self.last_line("update", "memo")
        self.edit_memo(memo, addressee_line1="Second")
        second = self.last_line("update", "memo")
        with self.assertRaises(FeesError) as caught:
            undo.undo_line(self.profile, first.pk)
        self.assertEqual(caught.exception.code, "UNDO_CONFLICT")
        self.assertEqual(Memo.objects.get(pk=memo.pk).addressee_line1, "Second")
        undo.undo_line(self.profile, second.pk)
        self.assertEqual(Memo.objects.get(pk=memo.pk).addressee_line1, "First")
        undo.undo_line(self.profile, first.pk)
        self.assertEqual(Memo.objects.get(pk=memo.pk).addressee_line1, "Acme Legal")

    def test_a_payment_added_later_blocks_undoing_the_memo_edit(self):
        memo = self.make_memo()
        self.edit_memo(memo, addressee_line1="First")
        edit = self.last_line("update", "memo")
        payments.add_payment_to_memo(self.profile, memo.pk, payment_data("100"))
        with self.assertRaises(FeesError) as caught:
            undo.undo_line(self.profile, edit.pk)
        self.assertEqual(caught.exception.code, "UNDO_CONFLICT")

    def test_a_line_is_undone_once(self):
        self.make_memo()
        line = self.last_line("create", "memo")
        undo.undo_line(self.profile, line.pk)
        line.refresh_from_db()
        self.assertIsNotNone(line.undone_at)
        with self.assertRaises(FeesError) as caught:
            undo.undo_line(self.profile, line.pk)
        self.assertEqual(caught.exception.code, "UNDO_UNAVAILABLE")

    def test_undo_writes_an_undid_line_that_cannot_itself_be_undone(self):
        self.make_memo()
        undone = undo.undo_line(self.profile, self.last_line("create", "memo").pk)
        self.assertEqual((undone.action, undone.object_type), ("undo", "memo"))
        self.assertTrue(undone.summary.startswith("Undid: Added"))
        self.assertIsNone(undone.undo_data)

    def test_other_kinds_of_line_have_no_undo(self):
        line = self.last_line("create", "matter")
        self.assertIsNone(line.undo_data)
        with self.assertRaises(FeesError) as caught:
            undo.undo_line(self.profile, line.pk)
        self.assertEqual(caught.exception.code, "UNDO_UNAVAILABLE")

    def test_a_line_of_another_profile_is_not_found(self):
        self.make_memo()
        line = self.last_line("create", "memo")
        with self.assertRaises(FeesError) as caught:
            undo.undo_line(self.other, line.pk)
        self.assertEqual(caught.exception.code, "HISTORY_NOT_FOUND")
        self.assertTrue(Memo.objects.filter(profile=self.profile).exists())

    def test_a_failed_undo_changes_nothing(self):
        memo = self.make_memo()
        self.edit_memo(memo, addressee_line1="First")
        first = self.last_line("update", "memo")
        self.edit_memo(memo, addressee_line1="Second")
        count = FeesHistory.objects.count()
        with self.assertRaises(FeesError):
            undo.undo_line(self.profile, first.pk)
        self.assertEqual(FeesHistory.objects.count(), count)
        first.refresh_from_db()
        self.assertIsNone(first.undone_at)

    def test_deleting_a_matter_that_a_deleted_memo_needs_blocks_the_undo(self):
        memo = self.make_memo()
        memos.delete_memo(self.profile, memo.pk)
        Matter.objects.filter(pk=self.matter.pk).delete()  # as deleting its firm would
        with self.assertRaises(FeesError) as caught:
            undo.undo_line(self.profile, self.last_line("delete", "memo").pk)
        self.assertEqual(caught.exception.code, "UNDO_CONFLICT")
        self.assertFalse(Memo.objects.filter(pk=memo.pk).exists())

    def test_nothing_is_stored_inside_quiet(self):
        from fees.services import history

        with history.quiet():
            self.make_memo()
        self.assertFalse(FeesHistory.objects.filter(object_type="memo").exists())


class UndoViewTests(UndoBase):
    def test_editor_sees_undo_and_can_use_it(self):
        memo = self.make_memo()
        line = self.last_line("create", "memo")
        self.client.force_login(self.editor)
        html = self.client.get(reverse("fees_history")).content.decode()
        self.assertIn(reverse("fees_history_undo", args=[line.pk]), html)
        response = self.client.post(reverse("fees_history_undo", args=[line.pk]), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Memo.objects.filter(pk=memo.pk).exists())
        html = self.client.get(reverse("fees_history")).content.decode()
        self.assertIn("Undone", html)
        self.assertNotIn(reverse("fees_history_undo", args=[line.pk]), html)

    def test_reader_has_no_undo_button_and_cannot_post(self):
        memo = self.make_memo()
        line = self.last_line("create", "memo")
        self.client.force_login(self.reader)
        html = self.client.get(reverse("fees_history")).content.decode()
        self.assertNotIn("/undo/", html)
        self.assertEqual(self.client.post(reverse("fees_history_undo", args=[line.pk])).status_code, 403)
        self.assertTrue(Memo.objects.filter(pk=memo.pk).exists())

    def test_get_is_refused(self):
        self.make_memo()
        line = self.last_line("create", "memo")
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(reverse("fees_history_undo", args=[line.pk])).status_code, 405)

    def test_a_conflict_shows_a_message_and_changes_nothing(self):
        memo = self.make_memo()
        self.edit_memo(memo, addressee_line1="First")
        first = self.last_line("update", "memo")
        self.edit_memo(memo, addressee_line1="Second")
        self.client.force_login(self.editor)
        response = self.client.post(reverse("fees_history_undo", args=[first.pk]), follow=True)
        self.assertContains(response, "Undo the later changes first")
        self.assertEqual(Memo.objects.get(pk=memo.pk).addressee_line1, "Second")

    def test_a_line_of_another_profile_is_a_404(self):
        other_line = FeesHistory.objects.create(profile=self.other, action="create", object_type="memo", undo_data={"v": 1})
        self.client.force_login(self.editor)
        self.assertEqual(self.client.post(reverse("fees_history_undo", args=[other_line.pk])).status_code, 404)


class NumberWindBackTests(UndoBase):
    def counter(self, memo):
        return NumberSequence.objects.get(profile=self.profile, financial_year=memo.financial_year).last_seq

    def test_delete_with_reuse_gives_the_number_to_the_next_memo(self):
        first, second = self.make_memo(), self.make_memo()
        self.assertEqual(second.seq, first.seq + 1)
        memos.delete_memo(self.profile, second.pk, release_number=True)
        self.assertEqual(self.counter(first), first.seq)
        third = self.make_memo()
        self.assertEqual(third.memo_number, second.memo_number)
        self.assertIn("can be used again", FeesHistory.objects.filter(action="delete", object_type="memo").first().summary)

    def test_delete_without_reuse_keeps_the_gap(self):
        first, second = self.make_memo(), self.make_memo()
        memos.delete_memo(self.profile, second.pk)
        self.assertEqual(self.make_memo().seq, second.seq + 1)

    def test_only_the_newest_number_can_be_reused_and_nothing_is_deleted_otherwise(self):
        first, second = self.make_memo(), self.make_memo()
        with self.assertRaises(FeesError) as caught:
            memos.delete_memo(self.profile, first.pk, release_number=True)
        self.assertEqual(caught.exception.code, "INVALID_MEMO")
        self.assertTrue(Memo.objects.filter(pk=first.pk).exists())
        self.assertEqual(self.counter(second), second.seq)

    def test_a_draft_has_no_number_to_reuse(self):
        draft = memos.save_draft(self.profile, memo_data(self.matter.pk))
        with self.assertRaises(FeesError):
            memos.delete_memo(self.profile, draft.pk, release_number=True)
        self.assertTrue(Memo.objects.filter(pk=draft.pk).exists())

    def test_is_latest_number(self):
        first, second = self.make_memo(), self.make_memo()
        self.assertFalse(memo_numbers.is_latest_number(self.profile, first.financial_year, first.seq))
        self.assertTrue(memo_numbers.is_latest_number(self.profile, second.financial_year, second.seq))
        self.assertFalse(memo_numbers.is_latest_number(self.profile, second.financial_year, 0))

    def test_undoing_an_add_gives_the_number_back(self):
        first, second = self.make_memo(), self.make_memo()
        undo.undo_line(self.profile, self.last_line("create", "memo").pk)
        self.assertEqual(self.counter(first), first.seq)
        self.assertEqual(self.make_memo().memo_number, second.memo_number)

    def test_undoing_an_add_that_is_not_the_newest_keeps_the_counter(self):
        first = self.make_memo()
        line = self.last_line("create", "memo")
        second = self.make_memo()
        undo.undo_line(self.profile, line.pk)
        self.assertEqual(self.counter(second), second.seq)

    def test_undoing_a_finalise_gives_the_number_back(self):
        draft = memos.save_draft(self.profile, memo_data(self.matter.pk))
        memos.finalize_draft(self.profile, draft.pk)
        number = Memo.objects.get(pk=draft.pk).memo_number
        undo.undo_line(self.profile, self.last_line("finalise").pk)
        self.assertEqual(self.make_memo().memo_number, number)

    def test_undoing_a_delete_with_reuse_takes_the_number_again(self):
        first, second = self.make_memo(), self.make_memo()
        memos.delete_memo(self.profile, second.pk, release_number=True)
        undo.undo_line(self.profile, self.last_line("delete", "memo").pk)
        self.assertEqual(self.counter(second), second.seq)
        self.assertEqual(self.make_memo().seq, second.seq + 1)

    def test_delete_view_reuse_checkbox(self):
        first, second = self.make_memo(), self.make_memo()
        self.client.force_login(self.editor)
        page = self.client.get(reverse("fees_memo_detail", args=[first.pk])).content.decode()
        self.assertNotIn("reuse_number", page)
        page = self.client.get(reverse("fees_memo_detail", args=[second.pk])).content.decode()
        self.assertIn("reuse_number", page)
        self.client.post(reverse("fees_memo_delete", args=[second.pk]), {"confirm": "1", "reuse_number": "1"})
        self.assertFalse(Memo.objects.filter(pk=second.pk).exists())
        self.assertEqual(self.make_memo().memo_number, second.memo_number)
