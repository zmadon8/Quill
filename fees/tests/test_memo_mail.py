"""Email Partner / Email Contact on a memo (Settings > Email): the buttons, the mailto: links, the Option B PDF flag, the save-then-email
buttons of the memo form, the settings, the partner and contact fields, and the History line."""
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

from django.test import SimpleTestCase
from django.urls import reverse

from fees.errors import FeesError
from fees.models import FeesHistory, FeesSettings, Group, Memo
from fees.services import firms, matters, memo_mail
from fees.services import settings as settings_service
from fees.tests.test_views_write import WriteBase

PDF_ON = mock.patch("fees.exports.pdf_graph.available", return_value=True)

MEMO = {
    "memo_number": "12",
    "matter_name": "Ram v. Shyam & Co",
    "is_draft": False,
    "group_nickname": "Raj",
    "group_email": "raj@firm.example",
    "contact_nickname": "Mr Shah",
    "contact_email": "shah@client.example",
}
CONFIG = {
    "email_method": "draft",
    "email_recipients": "both",
    "email_subject": "Memo {memo_number}: {matter}",
    "email_body": "Dear {nickname},\n\nMemo for {matter}.\nRegards",
}


class TagTests(SimpleTestCase):
    def test_known_tags_are_filled_and_unknown_ones_stay(self):
        self.assertEqual(memo_mail.fill_tags("Hi {nickname} {matter} {nope}", {"nickname": "Raj", "matter": "M"}), "Hi Raj M {nope}")

    def test_a_value_with_braces_is_not_filled_again(self):
        self.assertEqual(memo_mail.fill_tags("{nickname}", {"nickname": "{matter}", "matter": "X"}), "{matter}")

    def test_unknown_tags_are_listed_once_in_order(self):
        self.assertEqual(memo_mail.unknown_tags("{a} {nickname}", "{b} {a}"), ["a", "b"])
        self.assertEqual(memo_mail.unknown_tags("{nickname} {matter} {memo_number}", ""), [])


class RecipientTests(SimpleTestCase):
    def kinds(self, memo=None, **config):
        return [r["kind"] for r in memo_mail.recipients(memo or MEMO, {**CONFIG, **config})]

    def test_both_when_both_have_an_address(self):
        self.assertEqual(self.kinds(), ["partner", "contact"])

    def test_contact_only_when_both_are_set_up(self):
        self.assertEqual(self.kinds(email_recipients="contact"), ["contact"])

    def test_contact_only_still_offers_a_partner_when_there_is_no_contact(self):
        self.assertEqual(self.kinds({**MEMO, "contact_email": ""}, email_recipients="contact"), ["partner"])

    def test_no_address_no_button(self):
        self.assertEqual(self.kinds({**MEMO, "group_email": " "}), ["contact"])
        self.assertEqual(self.kinds({**MEMO, "group_email": "", "contact_email": ""}), [])


class BuildTests(SimpleTestCase):
    def link(self, memo=None, kind=1, **config):
        recipient = memo_mail.recipients(memo or MEMO, {**CONFIG, **config})[kind]
        return memo_mail.build(memo or MEMO, recipient, {**CONFIG, **config})

    def test_the_link_carries_the_address_subject_and_body(self):
        built = self.link()
        parts = urlsplit(built["href"])
        self.assertEqual(parts.scheme, "mailto")
        self.assertEqual(parts.path, "shah@client.example")
        query = parse_qs(parts.query, keep_blank_values=True)
        self.assertEqual(query["subject"], ["Memo 12: Ram v. Shyam & Co"])
        self.assertEqual(query["body"], ["Dear Mr Shah,\r\n\r\nMemo for Ram v. Shyam & Co.\r\nRegards"])

    def test_spaces_are_percent_20_not_plus_and_the_ampersand_is_escaped(self):
        href = self.link()["href"]
        self.assertNotIn("+", href.split("?", 1)[1])
        self.assertIn("%26", href)
        self.assertNotIn(" ", href)

    def test_the_nickname_is_the_one_being_emailed(self):
        self.assertIn("Dear Raj,", unquote(self.link(kind=0)["href"]))

    def test_a_draft_has_no_number(self):
        self.assertIn("Memo (draft):", self.link({**MEMO, "memo_number": None})["subject"])

    def test_a_blank_subject_and_body_leave_the_link_bare(self):
        self.assertEqual(self.link(email_subject="", email_body="")["href"], "mailto:shah@client.example")

    def test_a_line_break_in_the_subject_cannot_become_a_header(self):
        built = self.link(email_subject="Memo\r\nBcc: x@y.example")
        self.assertNotIn("%0A", built["href"].split("subject=")[1].split("&")[0])

    def test_pdf_flag(self):
        pdf = {"email_method": "draft_pdf"}
        self.assertTrue(memo_mail.mail_buttons(MEMO, {**CONFIG, **pdf}, pdf_available=True)["with_pdf"])
        self.assertFalse(memo_mail.mail_buttons(MEMO, CONFIG, pdf_available=True)["with_pdf"])
        missing = memo_mail.mail_buttons(MEMO, {**CONFIG, **pdf}, pdf_available=False)
        self.assertEqual((missing["with_pdf"], missing["pdf_missing"]), (False, True))
        draft = memo_mail.mail_buttons({**MEMO, "is_draft": True}, {**CONFIG, **pdf}, pdf_available=True)
        self.assertEqual((draft["with_pdf"], draft["pdf_missing"]), (False, False))   # a draft has no PDF: only the draft opens

    def test_validators(self):
        self.assertEqual(memo_mail.clean_email("  a@b.example "), "a@b.example")
        self.assertEqual(memo_mail.clean_email(""), "")
        with self.assertRaises(ValueError):
            memo_mail.clean_email("not an address")
        with self.assertRaises(ValueError):
            memo_mail.clean_nickname("x" * 61)


class MailBase(WriteBase):
    def setUp(self):
        super().setUp()
        self.memo = self.seed["memo_a"]
        self.matter = self.seed["matter_1"]
        self.group = Group.objects.get(pk=self.matter.group_id)

    def set_partner(self, nickname="Raj", email="raj@firm.example"):
        firms.update_group(self.profile, self.group.pk, self.group.name, nickname=nickname, email=email)

    def set_contact(self, nickname="Mr Shah", email="shah@client.example"):
        matters.update_matter(self.profile, self.matter.pk, contact_nickname=nickname, contact_email=email)

    def configure(self, **values):
        settings_service.update_settings(self.profile, values)

    def detail(self, user=None):
        if user is not None:
            self.client.force_login(user)
        return self.client.get(reverse("fees_memo_detail", kwargs={"memo_id": self.memo.pk})).content.decode()


class PartnerAndContactFieldTests(MailBase):
    def test_partner_nickname_and_email_save_and_clear(self):
        self.set_partner()
        self.group.refresh_from_db()
        self.assertEqual((self.group.nickname, self.group.email), ("Raj", "raj@firm.example"))
        firms.update_group(self.profile, self.group.pk, self.group.name)   # not given: kept
        self.group.refresh_from_db()
        self.assertEqual(self.group.email, "raj@firm.example")
        firms.update_group(self.profile, self.group.pk, self.group.name, nickname="", email="")
        self.group.refresh_from_db()
        self.assertEqual((self.group.nickname, self.group.email), ("", ""))

    def test_a_bad_partner_email_is_refused(self):
        with self.assertRaises(FeesError) as cm:
            firms.update_group(self.profile, self.group.pk, self.group.name, email="nope")
        self.assertEqual(cm.exception.status, 422)

    def test_the_partner_form_saves_them(self):
        response = self.post("fees_group_rename", {"name": self.group.name, "nickname": "Raj", "email": "raj@firm.example"},
                             {"firm_id": self.group.firm_id, "group_id": self.group.pk})
        self.assertEqual(response.status_code, 302)
        self.group.refresh_from_db()
        self.assertEqual((self.group.nickname, self.group.email), ("Raj", "raj@firm.example"))

    def test_the_history_names_the_change(self):
        self.set_partner()
        line = FeesHistory.objects.filter(profile=self.profile, object_type="group").order_by("-id").first()
        self.assertEqual(line.summary, f"Changed partner {self.group.name}")
        self.assertEqual([c[0] for c in line.changes], ["Nickname", "Email"])

    def test_the_matter_form_saves_the_contact(self):
        post = {"firm_id": str(self.matter.firm_id), "group_id": str(self.matter.group_id), "contact_nickname": "Mr Shah", "contact_email": "shah@client.example"}
        response = self.post("fees_matter_edit", post, {"matter_id": self.matter.pk})
        self.assertEqual(response.status_code, 302)
        self.matter.refresh_from_db()
        self.assertEqual((self.matter.contact_nickname, self.matter.contact_email), ("Mr Shah", "shah@client.example"))

    def test_a_bad_contact_email_shows_the_form_again(self):
        post = {"firm_id": str(self.matter.firm_id), "group_id": str(self.matter.group_id), "contact_email": "nope"}
        response = self.post("fees_matter_edit", post, {"matter_id": self.matter.pk})
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "not a valid email address", status_code=422)

    def test_a_matter_form_without_the_boxes_keeps_the_contact(self):
        self.set_contact()
        post = {"firm_id": str(self.matter.firm_id), "group_id": str(self.matter.group_id)}
        self.post("fees_matter_edit", post, {"matter_id": self.matter.pk})
        self.matter.refresh_from_db()
        self.assertEqual(self.matter.contact_email, "shah@client.example")

    def test_the_contact_is_not_copied_onto_a_new_memo(self):
        self.set_contact()
        page = self.client.get(reverse("fees_memo_new") + f"?matter={self.matter.pk}").content.decode()
        self.assertNotIn("shah@client.example", page)


class SettingsTests(MailBase):
    def test_defaults(self):
        config = settings_service.get_settings(self.profile)
        self.assertEqual((config["email_method"], config["email_recipients"]), ("draft", "both"))
        self.assertIn("{nickname}", config["email_body"])
        self.assertIn("{matter}", config["email_subject"])

    def test_they_save_and_are_validated(self):
        self.configure(email_method="draft_pdf", email_recipients="contact", email_subject="A\nB", email_body="Hello {nickname}")
        config = settings_service.get_settings(self.profile)
        self.assertEqual((config["email_method"], config["email_recipients"], config["email_subject"]), ("draft_pdf", "contact", "A B"))
        for bad in ({"email_method": "x"}, {"email_recipients": "x"}, {"email_subject": "s" * 201}, {"email_body": "b" * (memo_mail.MAX_BODY + 1)}):
            with self.assertRaises(FeesError):
                self.configure(**bad)

    def test_the_settings_page_saves_them_and_warns_about_an_unknown_tag(self):
        response = self.post("fees_settings", {"tab": "email", "email_method": "draft_pdf", "email_recipients": "contact",
                                               "email_subject": "Memo {memo_number} {oops}", "email_body": "Dear {nickname}"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("?tab=email"))
        self.assertTrue(any("{oops}" in m for m in self.messages(response)))
        self.assertEqual(FeesSettings.objects.get(profile=self.profile).email_method, "draft_pdf")
        page = self.client.get(reverse("fees_settings") + "?tab=email").content.decode()
        self.assertIn('data-section-link="email"', page)
        self.assertIn('name="email_method" value="draft_pdf" checked', page)

    def test_a_reader_cannot_save_them(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.post("fees_settings", {"tab": "email", "email_method": "draft_pdf"}).status_code, 403)


class MemoPageTests(MailBase):
    def test_no_address_no_buttons(self):
        page = self.detail()
        self.assertNotIn("data-mail-button", page)
        self.assertNotIn("memo-mail.js", page)

    def test_both_buttons_for_everyone_who_can_open_the_memo(self):
        self.set_partner()
        self.set_contact()
        for user in (self.editor, self.reader):
            page = self.detail(user)
            self.assertIn("Email Partner", page, user.username)
            self.assertIn("Email Contact", page, user.username)
            self.assertIn('href="mailto:raj@firm.example?', page)
            self.assertIn("memo-mail.js", page)
            self.assertNotIn("data-mail-pdf", page)   # Option A

    def test_contact_only_setting(self):
        self.set_partner()
        self.set_contact()
        self.configure(email_recipients="contact")
        page = self.detail()
        self.assertIn("Email Contact", page)
        self.assertNotIn("Email Partner", page)

    def test_option_b_gives_the_buttons_the_pdf_address(self):
        self.set_contact()
        self.configure(email_method="draft_pdf")
        with PDF_ON:
            page = self.detail()
        self.assertIn('data-mail-pdf="%s"' % reverse("fees_memo_pdf", kwargs={"memo_id": self.memo.pk}), page)

    def test_option_b_without_pdf_still_offers_the_draft_and_says_so(self):
        self.set_contact()
        self.configure(email_method="draft_pdf")
        page = self.detail()   # PDF export is not set up in the tests
        self.assertIn("data-mail-button", page)
        self.assertNotIn("data-mail-pdf", page)
        self.assertIn("The PDF is not available to you", page)

    def test_a_draft_opens_the_draft_only(self):
        self.set_contact()
        self.configure(email_method="draft_pdf")
        draft = self.seed["draft"]
        matters.update_matter(self.profile, draft.matter_id, contact_email="d@client.example")
        with PDF_ON:
            page = self.client.get(reverse("fees_memo_detail", kwargs={"memo_id": draft.pk})).content.decode()
        self.assertIn("data-mail-button", page)
        self.assertNotIn("data-mail-pdf", page)

    def test_arriving_from_the_memo_form_runs_the_button_once(self):
        self.set_contact()
        url = reverse("fees_memo_detail", kwargs={"memo_id": self.memo.pk})
        self.assertIn('data-mail-auto="contact"', self.client.get(url + "?mail=contact").content.decode())
        self.assertNotIn("data-mail-auto", self.client.get(url + "?mail=partner").content.decode())   # no partner address
        self.assertNotIn("data-mail-auto", self.client.get(url + "?mail=bogus").content.decode())

    def test_the_subject_and_body_use_the_settings(self):
        self.set_contact()
        self.configure(email_subject="Fees for {matter}", email_body="Hello {nickname}")
        page = self.detail()
        self.assertIn("subject=Fees%20for%20Matter%20One", page)
        self.assertIn("body=Hello%20Mr%20Shah", page)


class MemoFormTests(MailBase):
    def edit_url(self):
        return reverse("fees_memo_edit", kwargs={"memo_id": self.memo.pk})

    def memo_post(self, memo, **over):
        data = {"matter_id": str(memo.matter_id), "date": "2026-08-10", "addressee_line1": "Typed addressee",
                "num_appearances": "2", "fees_per_appearance": "1000", "action": "save"}
        data.update(over)
        return data

    def test_the_edit_form_has_the_buttons_and_the_new_memo_form_has_none(self):
        self.set_partner()
        self.set_contact()
        page = self.client.get(self.edit_url()).content.decode()
        self.assertIn('value="save_mail_partner"', page)
        self.assertIn('value="save_mail_contact"', page)
        new = self.client.get(reverse("fees_memo_new") + f"?matter={self.matter.pk}").content.decode()
        self.assertNotIn("save_mail_", new)

    def test_save_then_email_saves_and_lands_on_the_memo_with_the_button_to_run(self):
        self.set_contact()
        response = self.client.post(self.edit_url(), self.memo_post(self.memo, action="save_mail_contact", addressee_line1="Changed addressee"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("fees_memo_detail", kwargs={"memo_id": self.memo.pk}) + "?mail=contact")
        self.assertEqual(Memo.objects.get(pk=self.memo.pk).addressee_line1, "Changed addressee")

    def test_a_draft_saved_with_an_email_button_stays_a_draft(self):
        draft = self.seed["draft"]
        matters.update_matter(self.profile, draft.matter_id, contact_email="d@client.example")
        url = reverse("fees_memo_edit", kwargs={"memo_id": draft.pk})
        response = self.client.post(url, {"matter_id": str(draft.matter_id), "addressee_line1": "Still a draft", "action": "save_mail_contact"})
        self.assertEqual(response.status_code, 302)
        saved = Memo.objects.get(pk=draft.pk)
        self.assertTrue(saved.is_draft)
        self.assertIsNone(saved.memo_number)
        self.assertEqual(saved.addressee_line1, "Still a draft")

    def test_a_reader_cannot_use_the_form_buttons(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(self.edit_url(), self.memo_post(self.memo, action="save_mail_contact")).status_code, 403)


class LogTests(MailBase):
    def url(self, memo=None):
        return reverse("fees_memo_mail_log", kwargs={"memo_id": (memo or self.memo).pk})

    def test_it_writes_a_history_line_for_any_role(self):
        self.set_contact()
        for user in (self.editor, self.reader):
            self.client.force_login(user)
            response = self.client.post(self.url(), {"kind": "contact", "pdf": "1"})
            self.assertEqual(response.status_code, 200, user.username)
            line = FeesHistory.objects.filter(profile=self.profile, action="email").order_by("-id").first()
            self.assertEqual(line.user_id, user.pk)
            self.assertEqual((line.object_type, line.object_id), ("memo", self.memo.pk))
            self.assertIn("Mr Shah", line.summary)
            self.assertIn("PDF downloaded", line.summary)
            self.assertIsNone(line.undo_data)   # nothing to undo

    def test_without_the_pdf_the_line_says_nothing_about_it(self):
        self.set_contact()
        self.client.post(self.url(), {"kind": "contact"})
        self.assertNotIn("PDF", FeesHistory.objects.filter(action="email").first().summary)

    def test_a_button_the_memo_does_not_have_is_refused(self):
        self.set_contact()
        self.assertEqual(self.client.post(self.url(), {"kind": "partner"}).status_code, 422)
        self.assertEqual(self.client.post(self.url(), {"kind": "x"}).status_code, 422)
        self.assertFalse(FeesHistory.objects.filter(action="email").exists())

    def test_get_is_refused(self):
        self.assertEqual(self.client.get(self.url()).status_code, 405)

    def test_another_profiles_memo_is_a_404(self):
        theirs = self.other_seed["memo_a"]
        self.assertEqual(self.client.post(self.url(theirs), {"kind": "contact"}).status_code, 404)

    def test_the_history_page_shows_it(self):
        self.set_contact()
        self.client.post(self.url(), {"kind": "contact"})
        page = self.client.get(reverse("fees_history")).content.decode()
        self.assertIn("Email for memo", page)
        self.assertIn("Opened an email draft to the contact (Mr Shah)", page)


class BackupTests(MailBase):
    def test_the_site_backup_carries_the_new_fields(self):
        from backups import registry

        self.assertIn("fees.Group", registry.BACKUP_MODELS)
        self.assertIn("fees.Matter", registry.BACKUP_MODELS)
        self.assertIn("fees.FeesSettings", registry.BACKUP_MODELS)
        for model, names in ((Group, ("nickname", "email")), (FeesSettings, ("email_method", "email_body"))):
            fields = {f.name for f in model._meta.concrete_fields}
            self.assertLessEqual(set(names), fields)

