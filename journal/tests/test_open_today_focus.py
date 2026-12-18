"""The opening screen "Today, in Focus mode": it opens Today with Focus already on, and only through the opening redirect."""
from django.urls import reverse

from journal import backup
from journal.models import JournalSettings, OPENING_CHOICES

from .base import JTestCase


class OpenTodayFocusTests(JTestCase):
    def choose(self, value):
        return self.client.post(reverse("journal_settings"), {"opening_screen": value})

    def test_value_fits_the_column(self):
        field = JournalSettings._meta.get_field("opening_screen")
        self.assertTrue(all(len(value) <= field.max_length for value, _ in OPENING_CHOICES))

    def test_choice_is_offered_and_saves(self):
        self.assertContains(self.client.get(reverse("journal_settings")), "Today, in Focus mode")
        self.choose("todayfocus")
        self.assertEqual(JournalSettings.objects.get(owner=self.user).opening_screen, "todayfocus")

    def test_invalid_choice_is_ignored(self):
        self.choose("todayfocus")
        self.choose("today_focus_nope")
        self.assertEqual(JournalSettings.objects.get(owner=self.user).opening_screen, "todayfocus")

    def test_landing_redirects_to_today_with_focus(self):
        self.choose("todayfocus")
        self.assertEqual(self.client.get(reverse("journal_landing"))["Location"], reverse("journal_today") + "?focus=1")

    def test_unlocking_lands_on_today_in_focus(self):
        self.choose("todayfocus")
        other = self.client_for(self.user)
        resp = other.post("/journal/lock/", {"passcode": "correct horse"}, follow=True)
        self.assertEqual(resp.redirect_chain[-1][0], reverse("journal_today") + "?focus=1")
        self.assertContains(resp, "j-focus")

    def test_page_renders_in_focus_only_when_asked(self):
        focused = self.client.get(reverse("journal_today") + "?focus=1").content.decode()
        plain = self.client.get(reverse("journal_today")).content.decode()
        self.assertRegex(focused, r'<body[^>]* class="[^"]*\bj-focus\b(?!-)')
        self.assertNotRegex(plain, r'<body[^>]* class="[^"]*\bj-focus\b(?!-)')

    def test_today_tab_stays_plain_after_choosing_it(self):
        self.choose("todayfocus")
        plain = self.client.get(reverse("journal_today")).content.decode()
        self.assertNotRegex(plain, r'<body[^>]* class="[^"]*\bj-focus\b(?!-)')

    def test_backup_round_trips_the_value(self):
        self.choose("todayfocus")
        raw, _ = backup.build_file(self.user)
        self.assertEqual(backup.read_file(raw)["settings"]["opening_screen"], "todayfocus")
        self.assertIn("opening_screen", backup.SETTING_FIELDS)
