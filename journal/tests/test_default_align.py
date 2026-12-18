"""The setting "New entries start as": Left aligned (default) or Justified, for new entries and new Library items only."""
import datetime

from django.urls import reverse

from journal import backup
from journal.models import JournalSettings

from .base import JTestCase

MARK = 'data-default-align="justify"'


class DefaultAlignTests(JTestCase):
    def choose(self, value):
        return self.client.post(reverse("journal_settings"), {"default_align": value})

    def saved(self):
        return JournalSettings.objects.get(owner=self.user).default_align

    def test_default_is_left(self):
        self.assertEqual(self.saved(), "left")
        self.assertContains(self.client.get(reverse("journal_settings")), "New entries start as")

    def test_post_justify_saves_and_invalid_is_ignored(self):
        self.choose("justify")
        self.assertEqual(self.saved(), "justify")
        self.choose("centre")
        self.assertEqual(self.saved(), "justify")

    def test_omitted_field_is_unchanged(self):
        self.choose("justify")
        self.client.post(reverse("journal_settings"), {"focus_width": "narrow"})
        self.assertEqual(self.saved(), "justify")

    def test_new_and_blank_pages_carry_it_only_when_justified(self):
        # journal_new is only the date picker; the editor pages are today, a blank day, and a second entry on a day.
        urls = (reverse("journal_today"), reverse("journal_day", args=[datetime.date(2020, 1, 2)]), reverse("journal_second") + "?date=2020-01-02")
        for url in urls:
            self.assertNotContains(self.client.get(url), MARK)
        self.choose("justify")
        for url in urls:
            self.assertContains(self.client.get(url), MARK)

    def test_existing_entry_never_carries_it(self):
        entry = self.make_entry(body="Some text")
        self.choose("justify")
        self.assertNotContains(self.client.get(reverse("journal_entry", args=[entry.pk])), MARK)

    def test_new_library_item_follows_it(self):
        url = reverse("journal_library_new")
        self.assertNotContains(self.client.get(url), MARK)
        self.choose("justify")
        self.assertContains(self.client.get(url), MARK)

    def test_backup_round_trips_the_value(self):
        self.choose("justify")
        raw, _ = backup.build_file(self.user)
        self.assertEqual(backup.read_file(raw)["settings"]["default_align"], "justify")
        self.assertIn("default_align", backup.SETTING_FIELDS)
