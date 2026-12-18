"""Round 5: link button removed, reader view prints the date once and hides the editor fields, calendar shows titles only, compact tags."""
import re
from datetime import date, timedelta

from django.urls import reverse

from journal import entries as svc
from journal import library

from .base import JTestCase


def main_html(page):
    """The page without its <title>, so the date is counted where the reader can see it."""
    return re.sub(r"<title>.*?</title>", "", page, flags=re.S)


class LinkButtonRemoved(JTestCase):
    def test_editor_pages_have_no_link_button_or_popover(self):
        entry = self.make_entry(body="x")
        item, _ = library.save_item(self.user, {"title": "T", "body": "x", "location": "", "tags": None, "folder": ""}, scope="library")
        for url in (reverse("journal_entry", args=[entry.pk]), reverse("journal_library_item", args=[item.pk]), reverse("journal_today")):
            page = self.client.get(url).content.decode()
            self.assertNotIn('data-fmt="link"', page)
            self.assertNotIn("data-j-link", page)
            self.assertIn('data-fmt="bold"', page)  # the rest of the toolbar is still there

    def test_editor_script_has_no_link_popover_code(self):
        from pathlib import Path

        script = (Path(__file__).resolve().parents[2] / "static" / "js" / "journal-editor.js").read_text(encoding="utf-8")
        self.assertNotIn("data-j-link", script)
        self.assertIn("safeUrl(text)", script)  # a pasted address over selected words still makes a link

    def test_saved_links_still_render_as_links(self):
        day = svc.today() - timedelta(days=3)
        entry = self.make_entry(day=day, body="see [site](https://example.com/a)")
        page = self.client.get(reverse("journal_entry", args=[entry.pk])).content.decode()
        self.assertIn('href="https://example.com/a"', page)


class ReaderDateOnce(JTestCase):
    def setUp(self):
        super().setUp()
        self.day = svc.today() - timedelta(days=10)
        self.label = self.day.strftime("%A, ") + str(self.day.day) + self.day.strftime(" %B %Y")

    def page(self, **kw):
        entry = self.make_entry(day=self.day, title=kw.pop("title", "First Entry"), body="Body words", **kw)
        return self.client.get(reverse("journal_entry", args=[entry.pk])).content.decode()

    def test_read_only_page_prints_the_date_once(self):
        page = main_html(self.page())
        self.assertEqual(page.count(self.label), 1)
        self.assertIn('class="r-date"', page)

    def test_read_only_page_keeps_the_editor_fields_hidden(self):
        page = self.page()
        self.assertIn('class="j-fields" data-j-fields hidden', page)
        before = page.split('data-j-fields hidden', 1)[0]
        # the date, title and tag inputs exist only after the hidden marker, never before it
        for hook in ("data-j-date", "data-j-title", "data-j-tag-input", "data-j-location"):
            self.assertNotIn(hook, before)
            self.assertIn(hook, page)

    def test_read_only_page_has_the_reader_class_for_every_browser(self):
        self.assertIn("j-reading", self.page())

    def test_toolbar_is_present_with_edit_visible(self):
        page = self.page()
        self.assertIn("data-j-edit>Edit", page)
        self.assertIn("Read-only", page)

    def test_todays_entry_opens_for_editing_with_one_visible_date_and_no_reader(self):
        entry = self.make_entry(title="Now", body="b")
        page = main_html(self.client.get(reverse("journal_entry", args=[entry.pk])).content.decode())
        label = svc.today().strftime("%A, ") + str(svc.today().day) + svc.today().strftime(" %B %Y")
        self.assertEqual(page.count(">" + label + "<"), 1)  # the editor heading (the other copy is the sheet's aria-label)
        self.assertNotIn("j-reading", page)
        self.assertNotIn("data-j-fields", page)

    def test_edit_button_starts_hidden_when_editing(self):
        entry = self.make_entry(title="Now", body="b")
        page = self.client.get(reverse("journal_entry", args=[entry.pk])).content.decode()
        self.assertRegex(page, r'data-j-edit hidden>Edit')

    def test_library_item_reader_keeps_fields_hidden(self):
        item, _ = library.save_item(self.user, {"title": "Clause", "body": "x", "location": "", "tags": None, "folder": ""}, scope="library")
        page = self.client.get(reverse("journal_library_item", args=[item.pk])).content.decode()
        self.assertIn('data-j-fields hidden', page)
        self.assertIn("j-reading", page)

    def test_css_has_no_selector_ending_in_a_comma(self):
        from pathlib import Path

        css = (Path(__file__).resolve().parents[2] / "static" / "css" / "journal.css").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r",\s*\{", css))  # an empty selector drops the whole rule in every browser (this hid the reader view)


class TagControl(JTestCase):
    def test_tag_box_is_the_compact_one_and_tabs_have_no_negative_overlap(self):
        entry = self.make_entry(body="x", tags=["court"])
        self.make_entry(day=entry.entry_date, body="y", new=True)
        page = self.client.get(reverse("journal_entry", args=[entry.pk])).content.decode()
        self.assertIn('class="j-field j-tag-add"', page)
        self.assertIn('placeholder="+ tag"', page)
        self.assertNotIn("dashed", page.split('data-j-chips', 1)[1].split("</label>", 1)[0])
        self.assertNotIn("margin-top:-12px", page)
        self.assertIn("j-entry-tabs", page)


class CalendarTitles(JTestCase):
    URL = "journal_calendar"

    def cal(self, client=None):
        return (client or self.client).get(reverse(self.URL) + "?y=2026&m=12").content.decode()

    def set_text(self, text):
        self.client.post(reverse("journal_settings"), {"calendar_untitled_text": text})

    def test_titled_entry_shows_its_title_and_not_the_body(self):
        self.make_entry(day=date(2026, 12, 16), title="Hearing notes", body="secret body words")
        page = self.cal()
        self.assertIn("<small>Hearing notes</small>", page)
        self.assertNotIn("secret body words", page)

    def test_untitled_entry_shows_the_custom_text(self):
        self.set_text("Untitled note")
        self.make_entry(day=date(2026, 12, 16), body="body only")
        page = self.cal()
        self.assertIn("<small>Untitled note</small>", page)
        self.assertNotIn("body only", page)

    def test_blank_custom_text_shows_nothing_but_the_day_is_still_marked(self):
        self.make_entry(day=date(2026, 12, 16), body="body only")
        page = self.cal()
        self.assertNotIn("body only", page)
        self.assertIn('<span class="dot"></span></a>', page)
        self.assertIn("has an entry", page)
        self.assertIn("1 entry this month", page)

    def test_extra_entries_on_a_day_show_a_plus_count(self):
        self.make_entry(day=date(2026, 12, 16), title="First", body="a")
        self.make_entry(day=date(2026, 12, 16), title="Second", body="b", new=True)
        self.make_entry(day=date(2026, 12, 16), title="Third", body="c", new=True)
        page = self.cal()
        self.assertIn("First", page)
        self.assertNotIn("Second", page)
        self.assertIn("+2", page)

    def test_untitled_first_entry_and_a_blank_text_still_count_the_others(self):
        self.make_entry(day=date(2026, 12, 16), body="a")
        self.make_entry(day=date(2026, 12, 16), title="Second", body="b", new=True)
        page = self.cal()
        self.assertIn("+1", page)
        self.assertNotIn("Second", page)

    def test_other_users_text_and_entries_do_not_leak(self):
        other = self.client_for(self.other)
        other.post(reverse("journal_settings"), {"calendar_untitled_text": "Their text"})
        self.make_entry(user=self.other, day=date(2026, 12, 16), body="theirs")
        mine = self.cal()
        self.assertNotIn("Their text", mine)
        self.make_entry(day=date(2026, 12, 17), body="mine")
        self.assertNotIn("Their text", self.cal())
        self.assertIn("1 entry this month", self.cal())

    def test_setting_is_saved_trimmed_and_capped(self):
        self.set_text("  Written   in my book  ")
        row = self.user.journal_settings
        row.refresh_from_db()
        self.assertEqual(row.calendar_untitled_text, "Written in my book")
        self.set_text("x" * 100)
        row.refresh_from_db()
        self.assertEqual(len(row.calendar_untitled_text), 40)

    def test_blank_post_clears_it_and_an_omitted_field_leaves_it(self):
        self.set_text("Keep me")
        self.client.post(reverse("journal_settings"), {"focus_width": "narrow"})
        row = self.user.journal_settings
        row.refresh_from_db()
        self.assertEqual(row.calendar_untitled_text, "Keep me")
        self.set_text("")
        row.refresh_from_db()
        self.assertEqual(row.calendar_untitled_text, "")

    def test_settings_page_shows_the_row_with_only_you_tag(self):
        self.set_text("Hello")
        page = self.client.get(reverse("journal_settings")).content.decode()
        self.assertIn("Calendar text for untitled entries", page)
        self.assertIn('name="calendar_untitled_text"', page)
        self.assertIn('value="Hello"', page)

    def test_year_label_is_not_visible_but_the_select_is_labelled(self):
        page = self.cal()
        self.assertIn('<label class="visually-hidden" for="j-year">Year</label>', page)
        self.assertNotRegex(page, r"<label[^>]*>\s*Year\s*<select")

    def test_backup_carries_the_setting(self):
        from journal import backup

        self.set_text("Backed up")
        self.assertEqual(backup.settings_data(self.user)["calendar_untitled_text"], "Backed up")
