"""Two owner switches: the passcode (off: no lock screen, no timeout) and the daily entries (off: only the Library is left)."""
from django.test import Client
from django.urls import reverse

from journal import library, lock

from .base import PASSCODE, JTestCase


def refreshed(user):
    row = user.journal_settings
    row.refresh_from_db()
    return row


class PasscodeSwitch(JTestCase):
    def turn_off(self, code=PASSCODE):
        return self.client.post(reverse("journal_settings_lock"), {"action": "off", "current": code})

    def test_wrong_passcode_keeps_it_on(self):
        self.assertEqual(self.turn_off("nope").status_code, 200)
        row = refreshed(self.user)
        self.assertTrue(row.passcode_enabled)
        self.assertTrue(row.passcode_hash)

    def test_off_clears_the_hash_and_skips_the_lock(self):
        self.assertRedirects(self.turn_off(), reverse("journal_settings_lock"))
        row = refreshed(self.user)
        self.assertFalse(row.passcode_enabled)
        self.assertEqual(row.passcode_hash, "")
        fresh = Client()  # signed in but never unlocked
        fresh.force_login(self.user)
        self.assertEqual(fresh.get(reverse("journal_today")).status_code, 200)
        self.assertRedirects(fresh.get(reverse("journal_lock")), reverse("journal_landing"), fetch_redirect_response=False)
        self.assertNotEqual(fresh.post(reverse("journal_autosave"), "{}", content_type="application/json").status_code, 401)

    def test_off_hides_the_lock_button_and_never_locks_the_tab(self):
        self.turn_off()
        page = self.client.get(reverse("journal_today"))
        self.assertNotContains(page, "data-j-lock")
        self.assertContains(page, 'data-no-passcode="1"')
        self.assertContains(page, 'data-timeout="0"')

    def test_on_keeps_the_lock_button_and_the_tab_lock(self):
        page = self.client.get(reverse("journal_today"))
        self.assertContains(page, "data-j-lock")
        self.assertNotContains(page, 'data-no-passcode="1"')

    def test_turning_back_on_needs_a_new_passcode(self):
        self.turn_off()
        bad = self.client.post(reverse("journal_settings_lock"), {"action": "on", "new": "abcd", "again": "different"})
        self.assertEqual(bad.status_code, 200)
        self.assertFalse(refreshed(self.user).passcode_enabled)
        self.client.post(reverse("journal_settings_lock"), {"action": "on", "new": "fresh code", "again": "fresh code"})
        row = refreshed(self.user)
        self.assertTrue(row.passcode_enabled)
        self.assertTrue(lock.check_passcode(self.user, "fresh code")[0] == lock.OK)
        other = Client()
        other.force_login(self.user)
        self.assertEqual(other.get(reverse("journal_today")).status_code, 302)  # locked again

    def test_other_users_lock_is_unaffected(self):
        self.turn_off()
        fresh = Client()
        fresh.force_login(self.other)
        self.assertEqual(fresh.get(reverse("journal_today")).status_code, 302)

    def test_home_card_says_open(self):
        self.turn_off()
        fresh = Client()
        fresh.force_login(self.user)
        self.assertEqual(lock.state_label(fresh.get(reverse("journal_today")).wsgi_request, self.user), "Open")

    def test_set_passcode_switches_it_back_on(self):
        self.turn_off()
        lock.set_passcode(self.user, "again again")
        self.assertTrue(refreshed(self.user).passcode_enabled)


class EntriesSwitch(JTestCase):
    def set_entries(self, on):
        return self.client.post(reverse("journal_settings"), {"entries_enabled": "1" if on else "0"})

    def test_off_hides_entry_screens_and_opens_the_library(self):
        entry = self.make_entry(title="Kept")
        self.set_entries(False)
        self.assertFalse(refreshed(self.user).entries_enabled)
        for name in ("journal_today", "journal_timeline", "journal_calendar", "journal_tags", "journal_new"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 404, name)
        self.assertEqual(self.client.get(reverse("journal_entry", args=[entry.pk])).status_code, 404)
        self.assertRedirects(self.client.get(reverse("journal_landing")), reverse("journal_library"), fetch_redirect_response=False)
        page = self.client.get(reverse("journal_library"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, reverse("journal_timeline"))
        self.assertNotContains(page, reverse("journal_today"))

    def test_off_keeps_the_entries_and_back_on_restores_them(self):
        entry = self.make_entry(title="Kept")
        self.set_entries(False)
        entry.refresh_from_db()
        self.set_entries(True)
        self.assertEqual(self.client.get(reverse("journal_entry", args=[entry.pk])).status_code, 200)

    def test_off_autosave_is_refused(self):
        self.set_entries(False)
        self.assertEqual(self.client.post(reverse("journal_autosave"), "{}", content_type="application/json").status_code, 404)

    def test_cannot_turn_off_with_the_library_off(self):
        library.set_options(self.user.journal_settings, False, False)
        self.set_entries(False)
        self.assertTrue(refreshed(self.user).entries_enabled)

    def test_cannot_turn_the_library_off_with_entries_off(self):
        self.set_entries(False)
        self.client.post(reverse("journal_settings_library"), {"library_enabled": "0"})
        self.assertTrue(refreshed(self.user).library_enabled)

    def test_search_leaves_entries_out(self):
        self.make_entry(title="Needle entry", body="needle")
        library.save_item(self.user, {"title": "Needle clause", "body": "needle", "location": "", "tags": None, "folder": ""}, scope="library")
        both = self.client.get(reverse("journal_search"), {"q": "needle"})
        self.assertContains(both, "Needle entry")
        self.set_entries(False)
        only = self.client.get(reverse("journal_search"), {"q": "needle"})
        self.assertNotContains(only, "Needle entry")
        self.assertContains(only, "Needle clause")

    def test_bin_hides_entries_while_off(self):
        from journal import entries as svc

        entry = self.make_entry(title="Binned entry")
        svc.move_to_bin(entry)
        self.set_entries(False)
        self.assertNotContains(self.client.get(reverse("journal_bin")), "Binned entry")
        self.assertEqual(self.client.post(reverse("journal_bin_restore", args=[entry.pk])).status_code, 404)
        self.client.post(reverse("journal_bin_empty"))
        entry.refresh_from_db()  # not deleted by Empty bin while hidden

    def test_only_library_is_offered_as_the_opening_screen(self):
        self.set_entries(False)
        values = [v for v, _ in self.client.get(reverse("journal_settings")).context["choices"]]
        self.assertEqual(values, ["library"])

    def test_backup_still_holds_the_entries(self):
        from journal import backup

        self.make_entry(title="Kept")
        self.set_entries(False)
        data = backup.snapshot(self.user)
        self.assertEqual(len(data["entries"]), 1)
        self.assertFalse(data["settings"]["entries_enabled"])
