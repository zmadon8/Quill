"""The Journal's name is set on Settings > Display > Names and used wherever the Journal shows its name. Default: Journal."""
from django.test import Client
from django.urls import reverse

from accounts import suite
from journal import backup, home
from journal.tests.base import JTestCase, make_user
from journal.tests.test_backup import BackupBase

NAME = "Moods Diary"


class Rename(JTestCase):
    def rename(self, name=NAME):
        suite.set_names({suite.KEY_JOURNAL: name})

    def test_default_is_journal(self):
        self.assertEqual(suite.get_names()["journal"], "Journal")
        self.assertEqual(home.name(), "Journal")
        self.assertContains(self.client.get("/journal/timeline/"), "Journal")

    def test_header_title_and_settings_use_the_name(self):
        self.rename()
        for url in ("/journal/timeline/", "/journal/settings/", "/journal/search/"):
            page = self.client.get(url)
            self.assertContains(page, "&middot; %s</title>" % NAME, msg_prefix=url)
            self.assertNotContains(page, 'title="Journal">', msg_prefix=url)
        self.assertContains(self.client.get("/journal/settings/"), "%s settings" % NAME)

    def test_lock_and_reset_screens_use_the_name(self):
        self.rename()
        client = Client()
        client.force_login(self.user)
        lock_page = client.get("/journal/lock/")
        self.assertContains(lock_page, "<h1 style=\"font-size:1.6rem\">%s</h1>" % NAME, html=False)
        self.assertContains(lock_page, "%s passcode" % NAME)
        self.assertContains(client.get("/journal/lock/reset/"), NAME)

    def test_home_card_uses_the_name(self):
        self.rename()
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'aria-label="%s"' % NAME)
        self.assertContains(page, ">%s</a>" % NAME)

    def test_blank_name_goes_back_to_the_default(self):
        self.rename()
        self.rename("")
        self.assertEqual(home.name(), "Journal")


class RenameOnNamesPage(JTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", admin=True)
        self.admin_client = Client()
        self.admin_client.force_login(self.admin)

    def post(self, **extra):
        data = {"home_name": "Home", "diary_name": "Case Law Diary", "fees_name": "Fee Register", "investments_name": "Investments"}
        data.update(extra)
        return self.admin_client.post(reverse("settings"), data)

    def test_field_shown_with_default_and_nothing_else_about_journals(self):
        self.make_entry(body="PRIVATE-TEXT-4417", title="PRIVATE-TITLE-4417")
        page = self.admin_client.get(reverse("settings"))
        self.assertEqual(page.context["form"].fields["journal_name"].label, "Journal name")
        self.assertEqual(page.context["form"].fields["journal_name"].initial, "Journal")
        self.assertNotContains(page, "PRIVATE-")

    def test_admin_saves_the_name(self):
        self.assertRedirects(self.post(journal_name="  Moods   Diary "), reverse("settings"))
        self.assertEqual(suite.get_names()["journal"], NAME)
        self.assertEqual(self.admin_client.get(reverse("settings")).context["form"].fields["journal_name"].initial, NAME)

    def test_left_out_of_a_post_keeps_the_name(self):
        suite.set_names({suite.KEY_JOURNAL: NAME})
        self.post()
        self.assertEqual(suite.get_names()["journal"], NAME)

    def test_blank_resets_and_clash_or_long_is_refused(self):
        suite.set_names({suite.KEY_JOURNAL: NAME})
        self.post(journal_name="")
        self.assertEqual(suite.get_names()["journal"], "Journal")
        self.assertEqual(self.post(journal_name="HOME").status_code, 200)
        self.assertEqual(self.post(journal_name="x" * 61).status_code, 200)
        self.assertEqual(suite.get_names()["journal"], "Journal")

    def test_non_admin_cannot_rename(self):
        self.assertEqual(self.client.post(reverse("settings"), {"home_name": "H", "diary_name": "D", "journal_name": "Mine"}).status_code, 403)
        self.assertEqual(suite.get_names()["journal"], "Journal")


class RenameInBackupMail(BackupBase):
    def test_subject_uses_the_name(self):
        suite.set_names({suite.KEY_JOURNAL: NAME})
        ok, message = backup.send_backup(self.row)
        self.assertTrue(ok, message)
        subject = self.deliver.call_args.args[1]
        self.assertIn("%s backup" % NAME, subject)
