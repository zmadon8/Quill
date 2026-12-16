"""Weekly emailed journal backup and Back Up Now. The mailer is mocked (``journal.backup.deliver``); nothing is really sent."""
import json
import os
import tempfile
import zipfile
from datetime import timedelta
from io import BytesIO, StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone

from journal import backup, library
from journal.models import Entry, JournalSettings, LibraryItem

from .base import JTestCase

SECRET = "zebra-secret-sentence-9431"
LIB_SECRET = "clause-secret-text-7712"


class BackupBase(JTestCase):
    def setUp(self):
        super().setUp()
        self.user.email = "owner@example.com"
        self.user.save()
        self.row = JournalSettings.objects.get(owner=self.user)
        self.other.email = "other@example.com"
        self.other.save()
        self.make_entry(title="Title " + SECRET, body="Body " + SECRET, tags=["work"])
        library.save_item(self.user, {"title": "Clause", "body": LIB_SECRET, "tags": ["std"]})
        patcher = mock.patch("journal.backup.deliver")
        self.deliver = patcher.start()
        self.addCleanup(patcher.stop)
        conf = mock.patch("journal.backup.mail_services.is_configured", return_value=True)
        conf.start()
        self.addCleanup(conf.stop)

    def refresh(self):
        self.row.refresh_from_db()
        return self.row


class FileTests(BackupBase):
    def test_file_is_a_plain_zip_that_opens_without_any_key(self):
        raw, number = backup.build_file(self.user)
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            self.assertEqual(archive.namelist(), [backup.MEMBER])
            self.assertFalse(archive.infolist()[0].flag_bits & 0x1)  # not password protected
            self.assertEqual(archive.infolist()[0].compress_type, zipfile.ZIP_DEFLATED)
        data = backup.read_file(raw)
        self.assertEqual(number["entries"], 1)
        self.assertEqual(number["items"], 1)
        self.assertIn(SECRET, data["entries"][0]["body"])
        self.assertEqual(data["items"][0]["body"], LIB_SECRET)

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
        text = json.dumps(backup.read_file(raw))
        self.assertNotIn("OTHERPRIVATE-5521", text)
        self.assertNotIn("theirs", text)
        self.assertEqual(number["entries"], 1)

    def test_file_name(self):
        self.assertRegex(backup.file_name(), r"^journal-backup-\d{4}-\d{2}-\d{2}\.zip$")


class SendTests(BackupBase):
    def test_send_attaches_file_and_body_has_no_text(self):
        ok, message = backup.send_backup(self.row)
        self.assertTrue(ok, message)
        to, subject, body = self.deliver.call_args.args[:3]
        name, raw = self.deliver.call_args.args[3]
        self.assertEqual(to, "owner@example.com")
        self.assertTrue(name.endswith(".zip"))
        self.assertIn("no password", body)
        self.assertNotIn(SECRET, body + subject)
        self.assertNotIn(LIB_SECRET, body + subject)
        self.assertEqual(backup.read_file(raw)["entries"][0]["body"], "Body " + SECRET)
        self.assertIsNotNone(self.refresh().last_backup_at)
        self.assertEqual(self.row.last_backup_error, "")

    def test_failure_is_recorded_and_not_raised(self):
        self.deliver.side_effect = OSError("smtp down")
        ok, message = backup.send_backup(self.row)
        self.assertFalse(ok)
        self.assertIn("could not be sent", message)
        self.assertIsNone(self.refresh().last_backup_at)
        self.assertIn("smtp down", self.row.last_backup_error)
        self.assertTrue(backup.is_due(self.row))

    def test_too_large_sends_plain_notice(self):
        with mock.patch("journal.backup.MAX_BYTES", 10):
            ok, message = backup.send_backup(self.row)
        self.assertFalse(ok)
        self.assertIn("too big", message)
        self.assertEqual(len(self.deliver.call_args.args), 3)  # no attachment
        self.assertIn("Export everything", self.deliver.call_args.args[2])
        self.assertIsNone(self.refresh().last_backup_at)
        self.assertIsNotNone(self.row.last_backup_notice_at)
        self.assertIn("too big", self.row.last_backup_error)
        self.assertFalse(backup.is_due(self.row))  # the notice counts as this week's send

    def test_no_email_address(self):
        self.user.email = ""
        self.user.save()
        ok, message = backup.send_backup(JournalSettings.objects.select_related("owner").get(owner=self.user))
        self.assertFalse(ok)
        self.assertIn("no email address", message)
        self.deliver.assert_not_called()

    def test_email_not_set_up(self):
        with mock.patch("journal.backup.mail_services.is_configured", return_value=False):
            ok, message = backup.send_backup(self.row)
        self.assertFalse(ok)
        self.assertIn("EMAIL_HOST", message)
        self.deliver.assert_not_called()


class NightlyTests(BackupBase):
    def run_command(self):
        out = StringIO()
        call_command("send_journal_backups", stdout=out)
        return out.getvalue()

    def only_owner(self):
        """``other`` also has Journal access, a passcode and an email, so would be sent a backup; these tests are about ``owner`` alone."""
        self.other.email = ""
        self.other.save()

    def test_sends_when_never_sent_then_waits_seven_days(self):
        self.only_owner()
        now = timezone.now()
        self.assertEqual(len(backup.run_due(now)), 1)
        self.assertEqual(self.deliver.call_count, 1)
        self.assertEqual(backup.run_due(now + timedelta(days=6, hours=23)), [])
        self.assertEqual(self.deliver.call_count, 1)
        self.assertEqual(len(backup.run_due(now + timedelta(days=7, minutes=1))), 1)
        self.assertEqual(self.deliver.call_count, 2)

    def test_still_sent_weekly_when_nothing_changed(self):
        self.only_owner()
        now = timezone.now()
        backup.run_due(now)
        backup.run_due(now + timedelta(days=8))
        self.assertEqual(self.deliver.call_count, 2)

    def test_failure_is_retried_next_night(self):
        now = timezone.now()
        self.deliver.side_effect = OSError("down")
        results = backup.run_due(now)
        self.assertFalse(results[0][1])
        self.deliver.side_effect = None
        results = backup.run_due(now + timedelta(days=1))
        self.assertTrue(results[0][1])

    def test_user_without_journal_access_is_skipped(self):
        type(self.user).objects.filter(pk=self.user.pk).update(journal_enabled=False)
        self.assertEqual([r[0] for r in backup.run_due()], ["other"])

    def test_the_cap_is_still_15_mb(self):
        self.assertEqual(backup.MAX_BYTES, 15 * 1024 * 1024)

    def test_user_without_email_is_skipped(self):
        self.only_owner()
        self.user.email = ""
        self.user.save()
        self.assertEqual(backup.run_due(), [])
        self.deliver.assert_not_called()

    def test_command_exit_status_zero_on_failure(self):
        self.deliver.side_effect = OSError("down")
        out = self.run_command()  # call_command raises on a non-zero exit through CommandError; it must not
        self.assertIn("NOT SENT", out)

    def test_command_survives_unexpected_error(self):
        with mock.patch("journal.backup.send_backup", side_effect=RuntimeError("boom")):
            out = self.run_command()
        self.assertIn("NOT SENT", out)

    def test_command_does_nothing_while_the_journal_is_switched_off(self):
        from django.test import override_settings

        with override_settings(JOURNAL_ENABLED=False):
            out = self.run_command()
        self.assertIn("switched off", out)
        self.deliver.assert_not_called()

    def test_command_with_email_off(self):
        with mock.patch("journal.backup.mail_services.is_configured", return_value=False), \
                mock.patch("journal.management.commands.send_journal_backups.mail_services.is_configured", return_value=False):
            out = self.run_command()
        self.assertIn("not set up", out)
        self.deliver.assert_not_called()

    def test_each_owner_only_gets_their_own_journal(self):
        self.make_entry(user=self.other, body="OTHERPRIVATE-5521")
        backup.run_due()
        self.assertEqual(self.deliver.call_count, 2)
        for call in self.deliver.call_args_list:
            to, raw = call.args[0], call.args[3][1]
            text = json.dumps(backup.read_file(raw))
            self.assertEqual("OTHERPRIVATE-5521" in text, to == "other@example.com")
            self.assertEqual(SECRET in text, to == "owner@example.com")


class BackUpNowTests(BackupBase):
    def test_button_sends_to_owner_and_shows_result(self):
        r = self.client.post(reverse("journal_backup_now"), follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.deliver.call_args.args[0], "owner@example.com")
        self.assertContains(r, "Backup sent to owner@example.com")
        self.assertIsNotNone(self.refresh().last_backup_at)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("journal_backup_now")).status_code, 405)

    def test_no_email_shows_plain_message(self):
        self.user.email = ""
        self.user.save()
        r = self.client.post(reverse("journal_backup_now"), follow=True)
        self.assertContains(r, "no email address")
        self.deliver.assert_not_called()

    def test_locked_or_anonymous_cannot_use_it(self):
        from django.test import Client

        self.assertEqual(Client().post(reverse("journal_backup_now")).status_code, 302)
        locked = Client()
        locked.force_login(self.user)
        r = locked.post(reverse("journal_backup_now"))
        self.assertEqual(r.status_code, 302)
        self.deliver.assert_not_called()

    def test_backup_goes_to_the_signed_in_owner_only(self):
        client = self.client_for(self.other)
        client.post(reverse("journal_backup_now"))
        self.assertEqual(self.deliver.call_args.args[0], "other@example.com")

    def test_card_shows_last_time_and_error(self):
        self.row.last_backup_error = "Failed: SMTPAuthenticationError"
        self.row.save()
        r = self.client.get(reverse("journal_settings_export"))
        self.assertContains(r, "Back Up Now")
        self.assertContains(r, "SMTPAuthenticationError")
        self.assertContains(r, "never")
        self.assertContains(r, "no password")


class RestoreCommandTests(BackupBase):
    def write(self):
        raw, _ = backup.build_file(self.user)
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

    def test_wrong_file(self):
        handle, path = tempfile.mkstemp()
        os.write(handle, b"not a backup")
        os.close(handle)
        self.addCleanup(os.remove, path)
        with self.assertRaises(CommandError):
            call_command("journal_restore_backup", path, stdout=StringIO())

