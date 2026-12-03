"""The Fee Register History's Changes column: labelled old and new values written by the services (D247)."""
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.models import ROLE_EDITOR, Profile, ProfileMembership
from accounts.suite import KEY_FEES
from fees.models import FeesHistory
from fees.services import clients, firms, history, history_changes, matters, memos, payments, settings as settings_service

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


class FormatTests(SimpleTestCase):
    def test_values_are_shown_as_the_reader_would_see_them(self):
        import datetime
        from decimal import Decimal

        self.assertEqual(history_changes.format_value(datetime.date(2026, 12, 1)), "1 Dec 2026")
        self.assertEqual(history_changes.format_value(Decimal("1234567.00")), "12,34,567")
        self.assertEqual(history_changes.format_value(Decimal("1250.50")), "1,250.50")
        self.assertEqual(history_changes.format_value(True), "Yes")
        self.assertEqual(history_changes.format_value(False), "No")
        self.assertIsNone(history_changes.format_value(""))
        self.assertIsNone(history_changes.format_value(None))
        self.assertEqual(history_changes.format_value(["a", "b"]), "a, b")
        self.assertEqual(len(history_changes.format_value("x" * 500)), history.VALUE_LIMIT)
        self.assertTrue(history_changes.format_value("x" * 500).endswith("..."))

    def test_diff_lists_only_what_changed_in_label_order(self):
        labels = {"a": "A", "b": "B", "c": "C"}
        self.assertEqual(history_changes.diff_fields({"a": "1", "b": "2", "c": None}, {"a": "1", "b": "3", "c": "x"}, labels),
                         [["B", "2", "3"], ["C", None, "x"]])
        self.assertEqual(history_changes.diff_fields({"a": "1"}, {"a": "1"}, labels), [])


class RecordTests(TestCase):
    def setUp(self):
        self.profile = Profile.objects.create(program=KEY_FEES, name="Chg-Fees")

    def test_record_stores_clipped_changes_and_caps_the_list(self):
        changes = [[f"F{n}", "o" * 300, None] for n in range(30)]
        row = history.record(self.profile, "update", "firm", 1, "x", changes=changes)
        row.refresh_from_db()
        self.assertEqual(len(row.changes), history.MAX_CHANGES)
        self.assertEqual(len(row.changes[0][1]), history.VALUE_LIMIT)
        self.assertIsNone(row.changes[0][2])

    def test_a_line_without_changes_stores_an_empty_list(self):
        row = history.record(self.profile, "create", "firm", 1, "x")
        row.refresh_from_db()
        self.assertEqual(row.changes, [])


class ServiceChangesTests(TestCase):
    def setUp(self):
        self.profile = Profile.objects.create(program=KEY_FEES, name="Chg-Fees")
        self.firm = firms.create_firm(self.profile, "Acme Legal")
        self.group = firms.add_group(self.profile, self.firm.pk, "Senior")
        self.matter = matters.create_matter(self.profile, self.firm.pk, self.group.pk, "Suit 1")

    def last(self):
        return FeesHistory.objects.filter(profile=self.profile).order_by("-id").first()

    def test_additions_carry_no_changes(self):
        memos.create_memo(self.profile, memo_data(self.matter.pk))
        self.assertEqual(self.last().changes, [])

    def test_memo_update_lists_date_money_and_total(self):
        memo = memos.create_memo(self.profile, memo_data(self.matter.pk))
        memos.update_memo(self.profile, memo.pk, memo_data(self.matter.pk, date="2026-08-01", fees_per_appearance="6000"))
        changes = self.last().changes
        self.assertIn(["Date", "15 Jul 2026", "1 Aug 2026"], changes)
        self.assertIn(["Fees per appearance", "5,000", "6,000"], changes)
        self.assertIn(["Total fees", "10,000", "12,000"], changes)
        self.assertNotIn("Addressee line 1", [c[0] for c in changes])

    def test_memo_update_that_changes_nothing_lists_nothing(self):
        memo = memos.create_memo(self.profile, memo_data(self.matter.pk))
        memos.update_memo(self.profile, memo.pk, memo_data(self.matter.pk))
        self.assertEqual(self.last().changes, [])

    def test_memo_boolean_and_cleared_value(self):
        memo = memos.create_memo(self.profile, memo_data(self.matter.pk, addressee_line2="Floor 2"))
        memos.update_memo(self.profile, memo.pk, memo_data(self.matter.pk, addressee_line2="", include_signature=True))
        changes = self.last().changes
        self.assertIn(["Addressee line 2", "Floor 2", None], changes)
        self.assertIn(["Signature", "No", "Yes"], changes)

    def test_deleting_a_memo_lists_its_main_values(self):
        memo = memos.create_memo(self.profile, memo_data(self.matter.pk))
        number = memo.memo_number
        memos.delete_memo(self.profile, memo.pk)
        changes = self.last().changes
        self.assertIn(["Memo number", number, None], changes)
        self.assertIn(["Date", "15 Jul 2026", None], changes)
        self.assertIn(["Matter", "Suit 1", None], changes)
        self.assertIn(["Firm", "Acme Legal", None], changes)
        self.assertIn(["Total fees", "10,000", None], changes)

    def test_payment_update_and_delete(self):
        memo = memos.create_memo(self.profile, memo_data(self.matter.pk))
        payment = payments.add_payment_to_memo(
            self.profile, memo.pk, {"amount": "1000", "date_of_payment": "2026-07-20", "tds_rate": "0", "auto_tds": False, "payee": "Acme"}
        )
        payments.update_payment(
            self.profile, payment["id"],
            {"amount": "1500", "date_of_payment": "2026-07-22", "tds_rate": "0", "auto_tds": False, "payee": "Acme"},
        )
        changes = self.last().changes
        self.assertIn(["Amount", "1,000", "1,500"], changes)
        self.assertIn(["Date", "20 Jul 2026", "22 Jul 2026"], changes)
        self.assertNotIn("Payee", [c[0] for c in changes])
        payments.delete_payment(self.profile, payment["id"])
        gone = self.last().changes
        self.assertIn(["Amount", "1,500", None], gone)
        self.assertIn(["Date", "22 Jul 2026", None], gone)
        self.assertIn(["Payee", "Acme", None], gone)

    def test_matter_move_shows_firm_and_partner_names(self):
        other = firms.create_firm(self.profile, "Beta Law")
        other_group = firms.add_group(self.profile, other.pk, "Junior")
        matters.update_matter(self.profile, self.matter.pk, firm_id=other.pk, group_id=other_group.pk)
        changes = self.last().changes
        self.assertIn(["Firm", "Acme Legal", "Beta Law"], changes)
        self.assertIn(["Partner", "Senior", "Junior"], changes)
        self.assertEqual(self.last().action, "move")

    def test_matter_rename_and_archive(self):
        matters.update_matter(self.profile, self.matter.pk, name="Suit 2")
        self.assertEqual(self.last().changes, [["Name", "Suit 1", "Suit 2"]])
        matters.archive_matter(self.profile, self.matter.pk)
        self.assertEqual(self.last().changes, [["Archived", "No", "Yes"]])

    def test_firm_status_and_notes_and_name(self):
        firms.update_firm(self.profile, self.firm.pk, name="Acme Law", notes="Key client")
        self.assertEqual(self.last().changes, [["Name", "Acme Legal", "Acme Law"], ["Notes", None, "Key client"]])
        firms.set_firm_status(self.profile, self.firm.pk, "archived")
        self.assertEqual(self.last().changes, [["Status", "Active", "Archived"]])

    def test_partner_rename_and_removal(self):
        firms.update_group(self.profile, self.group.pk, "Principal")
        self.assertEqual(self.last().changes, [["Name", "Senior", "Principal"]])
        firms.remove_group(self.profile, self.firm.pk, self.group.pk)
        self.assertEqual(self.last().changes, [["Name", "Principal", None], ["Firm", "Acme Legal", None]])

    def test_client_rename_and_removal(self):
        client = clients.create_client(self.profile, self.firm.pk, "Ravi")
        self.assertEqual(self.last().changes, [])
        clients.rename_client(self.profile, client.pk, "Ravi K")
        self.assertEqual(self.last().changes, [["Name", "Ravi", "Ravi K"]])
        clients.delete_client(self.profile, client.pk)
        self.assertEqual(self.last().changes, [["Name", "Ravi K", None], ["Firm", "Acme Legal", None]])

    def test_bank_account_rename_and_removal(self):
        account = settings_service.add_bank_account(self.profile, "HDFC")
        self.assertEqual(self.last().changes, [])
        settings_service.update_bank_account(self.profile, account.pk, "HDFC Current")
        self.assertEqual(self.last().changes, [["Name", "HDFC", "HDFC Current"]])
        settings_service.delete_bank_account(self.profile, account.pk)
        self.assertEqual(self.last().changes, [["Name", "HDFC Current", None]])

    def test_settings_update_lists_labelled_old_and_new_values(self):
        settings_service.update_settings(self.profile, {"default_fees_per_appearance": "7500", "overdue_days": 30})
        labels = {c[0]: c for c in self.last().changes}
        self.assertEqual(labels["Default fees per appearance"][2], "7,500")
        self.assertEqual(labels["Overdue days"][2], "30")

    def test_settings_hide_pan_and_bank_details(self):
        settings_service.update_settings(self.profile, {"memo_default_pan": "ABCDE1234F", "memo_default_bank_details": "A/c 99"})
        changes = {c[0]: c for c in self.last().changes}
        self.assertEqual(changes["PAN"], ["PAN", None, "(set)"])
        self.assertEqual(changes["Bank details"], ["Bank details", None, "(set)"])
        self.assertNotIn("ABCDE1234F", str(self.last().changes))

    def test_long_settings_text_is_cut(self):
        settings_service.update_settings(self.profile, {"memo_default_address": "Road " * 100})
        value = self.last().changes[0][2]
        self.assertLessEqual(len(value), history.VALUE_LIMIT)
        self.assertTrue(value.endswith("..."))


@override_settings(SECURE_SSL_REDIRECT=False, HISTORY_RETENTION_DAYS=30)
class PageTests(TestCase):
    def setUp(self):
        self.profile = Profile.objects.create(program=KEY_FEES, name="Page-Fees")
        self.editor = User.objects.create_user(username="edna", password=PASSWORD)
        ProfileMembership.objects.create(user=self.editor, profile=self.profile, role=ROLE_EDITOR)
        self.client.force_login(self.editor)

    def get(self, query=""):
        return self.client.get(reverse("fees_history") + query).content.decode()

    def test_the_page_has_a_changes_column_with_old_and_new(self):
        history.record(self.profile, "update", "firm", None, "Changed firm Acme", changes=[["Name", "Acme", None], ["Notes", None, "Key"]])
        html = self.get()
        self.assertIn('<th scope="col">Changes</th>', html)
        self.assertIn('<div class="chg"><b>Name</b>: Acme &rarr; none</div>', html)
        self.assertIn('<div class="chg"><b>Notes</b>: none &rarr; Key</div>', html)
        self.assertIn("last 30 days", html)

    def test_an_old_line_without_details_has_an_empty_changes_cell(self):
        FeesHistory.objects.create(profile=self.profile, action="create", object_type="firm", summary="Added firm Old")
        html = self.get()
        self.assertIn("Added firm Old", html)
        self.assertNotIn('class="chg"', html)

    def test_the_record_filter_narrows_the_rows(self):
        history.record(self.profile, "create", "firm", None, "Added firm Acme")
        history.record(self.profile, "create", "payment", None, "Added payment P")
        html = self.get("?type=payment")
        self.assertIn("Added payment P", html)
        self.assertNotIn("Added firm Acme", html)
        self.assertIn('<option value="payment" selected>Payment</option>', html)

    def test_an_invalid_filter_is_ignored(self):
        history.record(self.profile, "create", "firm", None, "Added firm Acme")
        history.record(self.profile, "create", "payment", None, "Added payment P")
        html = self.get("?type=profile")
        self.assertIn("Added firm Acme", html)
        self.assertIn("Added payment P", html)
        html = self.get("?type=nonsense")
        self.assertIn("Added firm Acme", html)

    def test_values_are_escaped(self):
        history.record(self.profile, "update", "firm", None, "x", changes=[["Name", "<b>bad</b>", "ok"]])
        html = self.get()
        self.assertNotIn("<b>bad</b>", html)
        self.assertIn("&lt;b&gt;bad&lt;/b&gt;", html)
