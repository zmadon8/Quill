"""The editor page: the Details menu above the text box, and older entries and Library items opening read-only with an Edit button."""
from datetime import timedelta

from django.urls import reverse

from journal import entries as svc
from journal import library

from .base import JTestCase

READ_ONLY = 'data-readonly="1"'


def make_item(user, title="Clause", body="Body text"):
    item, _ = library.save_item(user, {"title": title, "body": body, "location": "", "tags": None, "folder": ""})
    return item


class DetailsMenu(JTestCase):
    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(body="Some words here", title="T")
        self.page = self.client.get(reverse("journal_entry", args=[self.entry.pk])).content.decode()

    def test_details_button_is_a_collapsed_menu_button(self):
        self.assertIn("data-j-details", self.page)
        self.assertIn('aria-expanded="false"', self.page)
        self.assertIn('aria-controls="j-details-panel"', self.page)

    def test_details_sits_above_the_text_box(self):
        self.assertLess(self.page.index("data-j-details-panel"), self.page.index("data-j-body"))

    def test_save_state_history_and_bin_are_inside_the_panel(self):
        start = self.page.index('data-j-details-panel')
        end = self.page.index("</div>", start)
        panel = self.page[start:end]
        for text in ("data-j-state", "Started", "last changed", "Version history", "Move to Bin"):
            self.assertIn(text, panel)

    def test_no_footer_line_outside_the_panel(self):
        start = self.page.index("data-j-details-panel")
        outside = self.page[:start] + self.page[self.page.index("</div>", start):]
        self.assertNotIn("Started", outside)
        self.assertNotIn("last changed", outside)
        self.assertNotIn("j-foot", outside)
        self.assertNotIn("data-j-state", outside)

    def test_no_template_comment_leaks_into_the_page(self):
        item = make_item(self.user)
        pages = [self.page, self.client.get(reverse("journal_library_item", args=[item.pk])).content.decode()]
        for page in pages:
            self.assertNotIn("{#", page)
            self.assertNotIn("#}", page)

    def test_problem_hooks_exist(self):
        self.assertIn("data-j-attn", self.page)
        self.assertIn("data-j-alert", self.page)

    def test_library_item_keeps_copy_visible_and_moves_the_rest_to_details(self):
        item = make_item(self.user)
        page = self.client.get(reverse("journal_library_item", args=[item.pk])).content.decode()
        panel_start = page.index("data-j-details-panel")
        self.assertLess(page.index("data-j-copy"), panel_start)
        panel = page[panel_start:page.index("</div>", panel_start)]
        self.assertIn("Version history", panel)
        self.assertIn("Move to Bin", panel)
        self.assertIn("data-j-state", panel)


class OlderReadOnly(JTestCase):
    def older(self):
        return self.make_entry(day=svc.today() - timedelta(days=3), body="An older **entry**")

    def get(self, entry):
        return self.client.get(reverse("journal_entry", args=[entry.pk])).content.decode()

    def test_default_is_on(self):
        self.assertTrue(self.user.journal_settings.open_older_read_only)

    def test_older_entry_opens_read_only_with_edit_button(self):
        page = self.get(self.older())
        self.assertIn(READ_ONLY, page)
        self.assertIn("data-j-read", page)
        self.assertIn("<strong>entry</strong>", page)
        self.assertIn("data-j-edit", page)
        self.assertNotIn("data-j-edit hidden", page)

    def test_todays_entry_is_editable(self):
        page = self.get(self.make_entry(body="Today"))
        self.assertNotIn(READ_ONLY, page)
        self.assertNotIn("data-j-read", page.replace("data-j-read-note", ""))
        self.assertIn("data-j-edit hidden", page)

    def test_today_page_and_blank_day_are_editable(self):
        self.assertNotIn(READ_ONLY, self.client.get(reverse("journal_today")).content.decode())
        blank = svc.today() - timedelta(days=9)
        self.assertNotIn(READ_ONLY, self.client.get(reverse("journal_day", args=[blank])).content.decode())

    def test_new_second_entry_is_editable(self):
        day = svc.today() - timedelta(days=3)
        self.make_entry(day=day, body="x")
        page = self.client.get("%s?date=%s" % (reverse("journal_second"), day.isoformat())).content.decode()
        self.assertNotIn(READ_ONLY, page)

    def test_older_day_page_opens_read_only(self):
        entry = self.older()
        page = self.client.get(reverse("journal_day", args=[entry.entry_date])).content.decode()
        self.assertIn(READ_ONLY, page)

    def test_setting_off_restores_direct_editing(self):
        entry = self.older()
        row = self.user.journal_settings
        row.open_older_read_only = False
        row.save()
        page = self.get(entry)
        self.assertNotIn(READ_ONLY, page)
        self.assertIn("data-j-edit hidden", page)

    def test_search_hit_without_the_setting_still_click_to_edit(self):
        entry = self.older()
        row = self.user.journal_settings
        row.open_older_read_only = False
        row.save()
        page = self.client.get(reverse("journal_entry", args=[entry.pk]) + "?q=older").content.decode()
        self.assertIn("data-j-read", page)
        self.assertNotIn(READ_ONLY, page)
        self.assertIn("Click the text to edit", page)

    def test_another_users_setting_does_not_affect_mine(self):
        row = self.other.journal_settings
        row.open_older_read_only = False
        row.save()
        self.assertIn(READ_ONLY, self.get(self.older()))
        mine = self.user.journal_settings
        mine.refresh_from_db()
        self.assertTrue(mine.open_older_read_only)

    def test_library_item_follows_the_setting(self):
        item = make_item(self.user, body="Library **text**")
        url = reverse("journal_library_item", args=[item.pk])
        page = self.client.get(url).content.decode()
        self.assertIn(READ_ONLY, page)
        self.assertIn("<strong>text</strong>", page)
        row = self.user.journal_settings
        row.open_older_read_only = False
        row.save()
        self.assertNotIn(READ_ONLY, self.client.get(url).content.decode())

    def test_new_library_item_is_editable(self):
        self.assertNotIn(READ_ONLY, self.client.get(reverse("journal_library_new")).content.decode())


class SettingsRow(JTestCase):
    def fresh(self):
        row = self.user.journal_settings
        row.refresh_from_db()
        return row

    def test_row_is_in_the_opening_card_with_only_you_tag(self):
        page = self.client.get(reverse("journal_settings")).content.decode()
        self.assertIn("Open older entries read-only", page)
        row = page[page.index("Open older entries read-only"):]
        self.assertIn("Only you", row[:200])

    def test_post_saves_the_field(self):
        self.client.post(reverse("journal_settings"), {"open_older_read_only": "0"})
        self.assertFalse(self.fresh().open_older_read_only)
        self.client.post(reverse("journal_settings"), {"open_older_read_only": "1"})
        self.assertTrue(self.fresh().open_older_read_only)

    def test_other_settings_posts_leave_it_alone(self):
        self.client.post(reverse("journal_settings"), {"opening_screen": "timeline"})
        self.assertTrue(self.fresh().open_older_read_only)
