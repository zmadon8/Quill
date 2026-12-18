"""The manual journal backup: Download backup gives the owner one zip (JSON plus readable Markdown), and nothing is ever emailed."""
import json
import os
import tempfile
import zipfile
from io import BytesIO, StringIO
from pathlib import Path

from django.conf import settings as django_settings
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from journal import backup, library
from journal.models import Entry, EntryVersion, JournalSettings, LibraryItem

from .base import JTestCase, make_user

SECRET = "zebra-secret-sentence-9431"
LIB_SECRET = "clause-secret-text-7712"
OLD_SECRET = "first-draft-wording-3308"


class BackupBase(JTestCase):
    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(title="Title " + SECRET, body="Body " + SECRET, tags=["work"])
        EntryVersion.objects.create(entry=self.entry, saved_at=timezone.now(), title="Old", body=OLD_SECRET)
        library.save_item(self.user, {"title": "Clause", "body": LIB_SECRET, "tags": ["std"]})

    def download(self, client=None):
        return (client or self.client).post(reverse("journal_backup_download"))

    def names(self, raw):
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            return archive.namelist()


class FileTests(BackupBase):
    def test_file_is_a_plain_zip_that_opens_without_any_key(self):
        raw, number = backup.build_file(self.user)
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            self.assertIn(backup.MEMBER, archive.namelist())
            for info in archive.infolist():
                self.assertFalse(info.flag_bits & 0x1)  # not password protected
                self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED)
        data = backup.read_file(raw)
        self.assertEqual(number["entries"], 1)
        self.assertEqual(number["items"], 1)
        self.assertIn(SECRET, data["entries"][0]["body"])
        self.assertEqual(data["items"][0]["body"], LIB_SECRET)

    def test_holds_every_version_tags_library_settings_and_readable_files(self):
        raw, _ = backup.build_file(self.user)
        data = backup.read_file(raw)
        self.assertEqual(len(data["versions"]), EntryVersion.objects.filter(entry__owner=self.user).count() + EntryVersion.objects.filter(item__owner=self.user).count())
        self.assertIn(OLD_SECRET, json.dumps(data["versions"]))
        self.assertEqual(sorted(t["name"] for t in data["tags"]), ["std", "work"])
        self.assertEqual(data["settings"]["opening_screen"], "today")
        self.assertIn("focus_width", data["settings"])
        text = json.dumps(data)
        self.assertNotIn("passcode", text)
        self.assertNotIn(JournalSettings.objects.get(owner=self.user).passcode_hash, text)
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            readable = [n for n in archive.namelist() if n.startswith(backup.READABLE) and n.endswith(".md")]
            self.assertEqual(len(readable), 2)  # one entry and one Library item
            self.assertTrue(any(SECRET in archive.read(n).decode("utf-8") for n in readable))
            self.assertTrue(any(LIB_SECRET in archive.read(n).decode("utf-8") for n in readable))

    def test_something_that_is_not_a_backup_zip_is_refused(self):
        with self.assertRaises(ValueError):
            backup.read_file(b"not a zip")
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("other.json", "{}")
        with self.assertRaises(ValueError):
            backup.read_file(buffer.getvalue())
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(backup.MEMBER, json.dumps({"format": "something-else"}))
        with self.assertRaises(ValueError):
            backup.read_file(buffer.getvalue())

    def test_other_users_data_is_never_in_the_file(self):
        self.make_entry(user=self.other, body="OTHERPRIVATE-5521", tags=["theirs"])
        raw, number = backup.build_file(self.user)
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            everything = b"".join(archive.read(n) for n in archive.namelist()).decode("utf-8")
        self.assertNotIn("OTHERPRIVATE-5521", everything)
        self.assertNotIn("theirs", everything)
        self.assertEqual(number["entries"], 1)

    def test_file_name(self):
        self.assertRegex(backup.file_name(), r"^journal-backup-\d{4}-\d{2}-\d{2}\.zip$")


class DownloadTests(BackupBase):
    def test_button_downloads_the_zip_with_everything(self):
        r = self.download()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/zip")
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertRegex(r["Content-Disposition"], r"journal-backup-\d{4}-\d{2}-\d{2}\.zip")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertIn("private", r["Cache-Control"])
        data = backup.read_file(r.content)
        self.assertIn(SECRET, data["entries"][0]["body"])
        self.assertEqual(data["items"][0]["body"], LIB_SECRET)
        self.assertIn(OLD_SECRET, json.dumps(data["versions"]))

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("journal_backup_download")).status_code, 405)

    def test_it_records_the_time_and_the_page_shows_it(self):
        page = reverse("journal_settings_export")
        self.assertContains(self.client.get(page), "never")
        self.download()
        self.assertIsNotNone(backup.last_downloaded(self.user))
        r = self.client.get(page)
        self.assertContains(r, "Download backup")
        self.assertContains(r, "no password")
        self.assertNotContains(r, "never</b>")

    def test_each_owner_only_gets_their_own_journal(self):
        self.make_entry(user=self.other, body="OTHERPRIVATE-5521")
        mine = self.download().content
        theirs = self.download(self.client_for(self.other)).content
        self.assertIn(SECRET, json.dumps(backup.read_file(mine)))
        self.assertNotIn("OTHERPRIVATE-5521", json.dumps(backup.read_file(mine)))
        self.assertIn("OTHERPRIVATE-5521", json.dumps(backup.read_file(theirs)))
        self.assertNotIn(SECRET, json.dumps(backup.read_file(theirs)))

    def test_locked_or_anonymous_cannot_use_it(self):
        self.assertEqual(Client().post(reverse("journal_backup_download")).status_code, 302)
        locked = Client()
        locked.force_login(self.user)
        r = locked.post(reverse("journal_backup_download"))
        self.assertEqual(r.status_code, 302)
        self.assertNotEqual(r.get("Content-Type"), "application/zip")

    def test_admin_and_users_without_journal_access_get_not_found(self):
        admin = make_user("boss", admin=True, journal=False)
        client = Client()
        client.force_login(admin)
        self.assertEqual(client.post(reverse("journal_backup_download")).status_code, 404)
        type(self.user).objects.filter(pk=self.user.pk).update(journal_enabled=False)
        self.assertEqual(self.download().status_code, 404)


class NoEmailTests(BackupBase):
    def test_downloading_sends_no_email(self):
        self.user.email = "owner@example.com"
        self.user.save()
        self.download()
        self.assertEqual(mail.outbox, [])

    def test_no_email_code_or_cron_step_is_left(self):
        for name in ("deliver", "send_backup", "run_due", "is_due", "status"):
            self.assertFalse(hasattr(backup, name), name)
        self.assertNotIn("mailer", Path(backup.__file__).read_text())
        root = Path(django_settings.BASE_DIR)
        self.assertNotIn("send_journal_backups", (root / "render.yaml").read_text())
        self.assertFalse((root / "journal" / "management" / "commands" / "send_journal_backups.py").exists())

    def test_settings_card_has_no_weekly_email_text(self):
        r = self.client.get(reverse("journal_settings_export"))
        self.assertNotContains(r, "weekly")
        self.assertNotContains(r, "Back Up Now")


class RestoreCommandTests(BackupBase):
    def write(self):
        raw = self.download().content  # the downloaded file itself
        handle, path = tempfile.mkstemp(suffix=".zip")
        os.write(handle, raw)
        os.close(handle)
        self.addCleanup(os.remove, path)
        return path

    def test_list(self):
        out = StringIO()
        call_command("journal_restore_backup", self.write(), "--list", stdout=out)
        self.assertIn("1 entries", out.getvalue())

    def test_restore_into_empty_journal_only(self):
        path = self.write()
        with self.assertRaises(CommandError):
            call_command("journal_restore_backup", path, "--restore", "--user", "owner", stdout=StringIO())
        call_command("journal_restore_backup", path, "--restore", "--user", "other", stdout=StringIO())
        entry = Entry.objects.get(owner=self.other)
        self.assertIn(SECRET, entry.body)
        self.assertEqual(LibraryItem.objects.get(owner=self.other).body, LIB_SECRET)
        self.assertEqual(sorted(t.name for t in entry.tags.all()), ["work"])
        self.assertTrue(EntryVersion.objects.filter(entry=entry, body__contains=OLD_SECRET).exists())

    def test_wrong_file(self):
        handle, path = tempfile.mkstemp()
        os.write(handle, b"not a backup")
        os.close(handle)
        self.addCleanup(os.remove, path)
        with self.assertRaises(CommandError):
            call_command("journal_restore_backup", path, stdout=StringIO())
