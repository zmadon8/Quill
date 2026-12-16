from datetime import timedelta
from unittest import mock

from django.test import Client
from django.utils import timezone

from journal import lock
from journal.models import JournalSettings
from journal.tests.base import PASSCODE, JTestCase, make_user


class Passcode(JTestCase):
    def test_hash_is_not_plaintext_and_verifies(self):
        row = JournalSettings.objects.get(owner=self.user)
        self.assertNotIn(PASSCODE, row.passcode_hash)
        self.assertTrue(row.passcode_hash.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)

    def test_first_visit_sets_passcode(self):
        newbie = make_user("newbie")
        client = Client()
        client.force_login(newbie)
        page = client.get("/journal/lock/")
        self.assertContains(page, "Choose a passcode")
        bad = client.post("/journal/lock/", {"passcode": "abcd", "passcode_again": "abce"})
        self.assertContains(bad, "not the same")
        self.assertFalse(JournalSettings.objects.filter(owner=newbie).exists())
        ok = client.post("/journal/lock/", {"passcode": "abcd1", "passcode_again": "abcd1"})
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(client.get("/journal/today/").status_code, 200)

    def test_too_short_is_refused(self):
        newbie = make_user("newbie")
        client = Client()
        client.force_login(newbie)
        self.assertContains(client.post("/journal/lock/", {"passcode": "ab", "passcode_again": "ab"}), "at least")

    def test_change_needs_current_passcode(self):
        url = "/journal/settings/lock/"
        wrong = self.client.post(url, {"action": "passcode", "current": "nope", "new": "brand new", "again": "brand new"})
        self.assertContains(wrong, "current passcode is not right")
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)
        self.client.post(url, {"action": "passcode", "current": PASSCODE, "new": "brand new", "again": "brand new"})
        self.assertEqual(lock.check_passcode(self.user, "brand new")[0], lock.OK)
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.WRONG)


class Gate(JTestCase):
    def test_locked_session_goes_to_lock_page(self):
        anon_unlocked = Client()
        anon_unlocked.force_login(self.user)
        resp = anon_unlocked.get("/journal/today/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/journal/lock/", resp["Location"])

    def test_signed_out_goes_to_login(self):
        resp = Client().get("/journal/today/")
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("/journal/", resp["Location"].split("?")[0])

    def test_api_returns_401_when_locked(self):
        c = Client()
        c.force_login(self.user)
        resp = c.post("/journal/api/autosave/", "{}", content_type="application/json")
        self.assertEqual(resp.status_code, 401)
        self.assertTrue(resp.json()["locked"])

    def test_lock_now_locks(self):
        self.assertEqual(self.client.get("/journal/today/").status_code, 200)
        self.client.post("/journal/lock/now/")
        self.assertEqual(self.client.get("/journal/today/").status_code, 302)

    def test_inactivity_timeout_is_enforced_by_the_server(self):
        self.assertEqual(self.client.get("/journal/today/").status_code, 200)
        later = timezone.now() + timedelta(minutes=9)
        with mock.patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(self.client.get("/journal/today/").status_code, 200)  # 9 minutes: still open, and counts as use
        much_later = later + timedelta(minutes=11)
        with mock.patch("django.utils.timezone.now", return_value=much_later):
            self.assertEqual(self.client.get("/journal/today/").status_code, 302)

    def test_timeout_follows_the_setting(self):
        JournalSettings.objects.filter(owner=self.user).update(lock_timeout_minutes=1)
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=2)):
            self.assertEqual(self.client.get("/journal/today/").status_code, 302)

    def test_off_switch_is_404(self):
        from django.test import override_settings

        with override_settings(JOURNAL_ENABLED=False):
            self.assertEqual(self.client.get("/journal/today/").status_code, 404)

    def test_missing_key_shows_a_plain_page(self):
        from django.test import override_settings

        with override_settings(JOURNAL_ENCRYPTION_KEY="", JOURNAL_ALLOW_DEV_KEY=False):
            resp = self.client.get("/journal/today/")
        self.assertEqual(resp.status_code, 503)
        self.assertContains(resp, "encryption key", status_code=503)

    def test_lock_redirect_ignores_outside_next(self):
        self.client.post("/journal/lock/now/")
        resp = self.client.post("/journal/lock/", {"passcode": PASSCODE, "next": "https://evil.example/"})
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("evil", resp["Location"])


class WrongAttempts(JTestCase):
    def setUp(self):
        super().setUp()
        self.client.post("/journal/lock/now/")

    def test_five_wrong_start_a_five_minute_wait(self):
        now = timezone.now()
        for i in range(4):
            resp = self.client.post("/journal/lock/", {"passcode": "wrong"})
            self.assertContains(resp, "not right")
        self.assertContains(resp, "1 try left")
        resp = self.client.post("/journal/lock/", {"passcode": "wrong"})
        self.assertContains(resp, "Try again in 5 min")
        row = JournalSettings.objects.get(owner=self.user)
        self.assertIsNotNone(row.locked_until)
        # the right code is refused during the wait
        resp = self.client.post("/journal/lock/", {"passcode": PASSCODE})
        self.assertContains(resp, "Try again in")
        self.assertEqual(self.client.get("/journal/today/").status_code, 302)
        # after the wait the right code works and the counter is clear
        with mock.patch("django.utils.timezone.now", return_value=now + timedelta(minutes=5, seconds=5)):
            resp = self.client.post("/journal/lock/", {"passcode": PASSCODE})
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(self.client.get("/journal/today/").status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.failed_attempts, 0)
        self.assertIsNone(row.locked_until)

    def test_correct_code_resets_the_counter(self):
        for _ in range(3):
            self.client.post("/journal/lock/", {"passcode": "wrong"})
        self.client.post("/journal/lock/", {"passcode": PASSCODE})
        self.assertEqual(JournalSettings.objects.get(owner=self.user).failed_attempts, 0)

    def test_wait_survives_a_new_session(self):
        for _ in range(5):
            self.client.post("/journal/lock/", {"passcode": "wrong"})
        fresh = Client()
        fresh.force_login(self.user)
        self.assertContains(fresh.post("/journal/lock/", {"passcode": PASSCODE}), "Try again in")


class SetPasscodeCommand(JTestCase):
    def run_command(self, username, *codes):
        from django.core.management import call_command

        with mock.patch("getpass.getpass", side_effect=codes):
            call_command("journal_set_passcode", username, stdout=__import__("io").StringIO())

    def test_new_passcode_keeps_entries(self):
        self.make_entry(title="Kept", body="Kept body")
        row = JournalSettings.objects.get(owner=self.user)
        row.failed_attempts, row.locked_until = 3, timezone.now() + timedelta(minutes=5)
        row.save()
        self.run_command("owner", "brand new code", "brand new code")
        self.assertEqual(lock.check_passcode(self.user, "brand new code")[0], lock.OK)
        self.assertEqual(self.user.journal_settings.failed_attempts, 0)
        from journal.models import Entry

        self.assertEqual(Entry.objects.get(owner=self.user).title, "Kept")

    def test_mismatch_and_unknown_user_change_nothing(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            self.run_command("owner", "brand new code", "different")
        with self.assertRaises(CommandError):
            self.run_command("nobody", "x", "x")
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)
