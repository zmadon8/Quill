from django.test import Client

from journal import lock
from journal.models import JournalSettings
from journal.tests.base import PASSCODE, PASSWORD, JTestCase, make_user

URL = "/journal/lock/reset/"
NEW = "brand new code"


def good(**kw):
    data = {"login_password": PASSWORD, "passcode": NEW, "passcode_again": NEW}
    data.update(kw)
    return data


class ResetWithLoginPassword(JTestCase):
    def locked_client(self):
        client = Client()
        client.force_login(self.user)  # signed in, journal not unlocked
        return client

    def test_lock_page_links_to_reset(self):
        page = self.locked_client().get("/journal/lock/")
        self.assertContains(page, "Forgot passcode?")
        self.assertContains(page, URL)
        self.assertContains(self.locked_client().get(URL), "Quill login password")

    def test_wrong_password_refused_and_counted(self):
        client = self.locked_client()
        page = client.post(URL, good(login_password="nope"))
        self.assertContains(page, "not your Quill password")
        self.assertEqual(JournalSettings.objects.get(owner=self.user).failed_attempts, 1)
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)  # old passcode untouched
        self.assertEqual(client.get("/journal/today/").status_code, 302)

    def test_rate_limit(self):
        client = self.locked_client()
        for _ in range(lock.MAX_WRONG):
            client.post(URL, good(login_password="nope"))
        row = JournalSettings.objects.get(owner=self.user)
        self.assertIsNotNone(row.locked_until)
        page = client.post(URL, good())  # right password, but the wait is running
        self.assertContains(page, "Too many wrong attempts")
        self.assertEqual(lock.check_passcode(self.user, NEW)[0], lock.WAITING)
        row.refresh_from_db()
        self.assertTrue(row.passcode_hash)

    def test_mismatched_and_short_passcode_refused(self):
        client = self.locked_client()
        self.assertContains(client.post(URL, good(passcode_again="different")), "not the same")
        self.assertContains(client.post(URL, good(passcode="ab", passcode_again="ab")), "at least")
        self.assertEqual(JournalSettings.objects.get(owner=self.user).failed_attempts, 0)
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)

    def test_success_resets_keeps_entries_clears_wait_and_unlocks(self):
        entry = self.make_entry(title="Kept", body="still here")
        JournalSettings.objects.filter(owner=self.user).update(failed_attempts=3)
        client = self.locked_client()
        done = client.post(URL, good())
        self.assertEqual(done.status_code, 302)
        row = JournalSettings.objects.get(owner=self.user)
        self.assertEqual((row.failed_attempts, row.locked_until), (0, None))
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.WRONG)
        self.assertEqual(lock.check_passcode(self.user, NEW)[0], lock.OK)
        follow = client.get("/journal/today/")
        self.assertContains(follow, "passcode was changed")  # the confirmation shows once, on the first page after the reset
        page = client.get(f"/journal/entry/{entry.pk}/")
        self.assertEqual(page.status_code, 200)  # unlocked, entry still readable
        self.assertContains(page, "still here")

    def test_other_user_cannot_reset_someone_elses(self):
        # The form always acts on request.user, so another user's password does nothing to the owner's passcode.
        client = Client()
        client.force_login(self.other)
        client.post(URL, good())
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)
        self.assertEqual(lock.check_passcode(self.other, NEW)[0], lock.OK)

    def test_admin_has_no_path_for_another_user(self):
        admin = make_user("boss", admin=True, journal=False)
        client = Client()
        client.force_login(admin)
        self.assertEqual(client.get(URL).status_code, 404)
        self.assertEqual(client.post(URL, good(user=self.user.pk)).status_code, 404)
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)

    def test_ungranted_user_and_anonymous(self):
        plain = make_user("plain", journal=False)
        client = Client()
        client.force_login(plain)
        self.assertEqual(client.get(URL).status_code, 404)
        self.assertEqual(client.post(URL, good()).status_code, 404)
        self.assertEqual(Client().get(URL).status_code, 302)  # signed out: sent to sign in

    def test_not_started_journal_is_404(self):
        newbie = make_user("newbie")
        client = Client()
        client.force_login(newbie)
        self.assertEqual(client.get(URL).status_code, 404)
        self.assertFalse(JournalSettings.objects.filter(owner=newbie).exists())

    def test_post_needs_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(URL, good()).status_code, 403)
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)
