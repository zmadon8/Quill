"""The reader view: an older entry or Library item opened read-only shows a reading column, with the changed time and version count only in Details."""
import re
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as date_format

from journal import entries as svc
from journal import library
from journal.models import Entry, EntryVersion, LibraryItem

from .base import JTestCase, at

PANEL = re.compile(r'<div class="j-details-panel".*?</div>', re.S)


def local(moment):
    """The changed time as the Details template shows it: site time zone, ``j M Y, g:i a``."""
    return date_format(timezone.localtime(moment), "j M Y, g:i a")


def split_panel(page):
    """``(page without the Details panel, the panel)``."""
    panel = PANEL.search(page).group(0)
    return page.replace(panel, ""), panel


class ReaderEntry(JTestCase):
    def setUp(self):
        super().setUp()
        self.day = svc.today() - timedelta(days=10)

    def older(self, **kw):
        return self.make_entry(day=kw.pop("day", self.day), title=kw.pop("title", "A title"), body=kw.pop("body", "Some **words**"), **kw)

    def get(self, entry, user_client=None):
        return (user_client or self.client).get(reverse("journal_entry", args=[entry.pk])).content.decode()

    def test_reader_layout_shows_the_facts_once(self):
        first = self.older(location="Chambers", tags=["court", "notes"])
        self.make_entry(day=self.day, title="Second", body="two", new=True)
        page = self.get(first)
        self.assertIn('class="r-only r-head"', page)
        self.assertIn("r-date", page)
        self.assertIn('<p class="r-title">A title</p>', page)
        self.assertIn("<span>Entry 1 of 2</span>", page)
        self.assertIn("<span>Chambers</span>", page)
        self.assertIn('<span class="j-tag">court</span>', page)
        self.assertIn("<strong>words</strong>", page)
        self.assertIn("Press E or the button to edit", page)
        self.assertIn("data-j-edit>Edit", page)
        self.assertIn("data-j-edit-proxy", page)

    def test_info_line_has_only_the_items_present(self):
        page = self.get(self.older())
        info = re.search(r'<p class="r-info">(.*?)</p>', page, re.S).group(1)
        self.assertEqual(info, "")  # one entry that day, no location, no tags: nothing and so no separator

    def test_changed_time_and_versions_only_in_details(self):
        entry = self.older()
        changed = at(2024, 3, 2, 21, 15)
        Entry.objects.filter(pk=entry.pk).update(created_at=at(2024, 3, 2, 8, 5), changed_at=changed)
        for n in range(3):
            EntryVersion.objects.create(entry=entry, saved_at=at(2024, 3, 2, 10 + n), title="t", body="v%d" % n)
        page = self.get(entry)
        outside, panel = split_panel(page)
        shown = local(changed)
        self.assertNotIn(shown, outside)
        self.assertNotIn("last changed", outside)
        self.assertNotRegex(outside, r"\b\d+ versions?\b")
        self.assertNotIn("Version history", outside)
        self.assertIn(shown, panel)
        self.assertIn("Version history (%d)" % entry.versions.count(), panel)

    def test_on_this_day_is_folded_only_with_the_setting_and_earlier_entries(self):
        later = self.older()
        long_ago = self.make_entry(day=later.entry_date.replace(year=later.entry_date.year - 2), title="Long ago", body="old words")
        page = self.get(later)
        self.assertIn('<details class="r-only r-otd">', page)
        self.assertIn("old words", page)
        self.assertNotIn("r-otd", self.get(long_ago))  # nothing earlier than the oldest
        row = self.user.journal_settings
        row.show_on_this_day = False
        row.save()
        self.assertNotIn("r-otd", self.get(later))

    def test_previous_and_next_neighbours_and_ends(self):
        a = self.older(day=self.day - timedelta(days=5), title="Oldest")
        b = self.older(title="Middle")
        c = self.older(day=self.day + timedelta(days=4), title="Newest")
        page = self.get(b)
        self.assertIn('class="r-card r-prev" href="%s"' % reverse("journal_entry", args=[a.pk]), page)
        self.assertIn('class="r-card r-next" href="%s"' % reverse("journal_entry", args=[c.pk]), page)
        oldest = self.get(a)
        self.assertNotIn("r-prev", oldest)
        self.assertNotIn("Previous entry", oldest)
        self.assertIn("r-next", oldest)
        self.assertNotIn("r-next", self.get(c))
        self.assertIn("r-prev", self.get(c))

    def test_neighbours_on_the_same_day_follow_the_sequence(self):
        first = self.older(title="One")
        second = self.make_entry(day=self.day, title="Two", body="b", new=True)
        self.assertIn(reverse("journal_entry", args=[second.pk]), self.get(first).split("r-nav")[1])
        self.assertIn('r-prev" href="%s"' % reverse("journal_entry", args=[first.pk]), self.get(second))

    def test_other_users_and_binned_entries_are_never_neighbours(self):
        mine = self.older(title="Mine")
        theirs = self.make_entry(user=self.other, day=self.day + timedelta(days=1), title="Theirs", body="secret")
        binned = self.older(day=self.day - timedelta(days=1), title="Binned")
        Entry.objects.filter(pk=binned.pk).update(in_bin=True)
        page = self.get(mine)
        self.assertNotIn(reverse("journal_entry", args=[theirs.pk]), page)
        self.assertNotIn(reverse("journal_entry", args=[binned.pk]), page)
        self.assertNotIn("Theirs", page)
        self.assertNotIn("r-card", page)

    def test_setting_off_and_today_open_the_editor(self):
        entry = self.older()
        today = self.make_entry(body="now")
        self.assertNotIn("r-head", self.get(today))
        self.assertNotIn("Press E", self.get(today))
        row = self.user.journal_settings
        row.open_older_read_only = False
        row.save()
        page = self.get(entry)
        self.assertNotIn('class="r-only r-head"', page)
        self.assertNotIn("r-bar", page)
        self.assertIn("data-j-edit hidden", page)

    def test_reader_pieces_are_not_in_the_editor_markup_and_bar_sits_at_the_foot(self):
        page = self.get(self.older())
        self.assertIn('class="r-only r-bar"', page)
        self.assertNotIn("{#", page)
        css = open("static/css/journal.css", encoding="utf-8").read()
        self.assertRegex(css, r"\.r-bar[^}]*position: fixed; left: 0; right: 0; bottom: 0")
        self.assertIn("safe-area-inset-bottom", css)

    def test_e_key_script_is_in_the_shared_script(self):
        js = open("static/js/journal.js", encoding="utf-8").read()
        self.assertIn("[data-j-editor][data-readonly] [data-j-edit]", js)
        self.assertIn('e.key !== "e"', js)


class ReaderLibrary(JTestCase):
    def setUp(self):
        super().setUp()
        row = self.user.journal_settings
        library.set_options(row, True, False)

    def item(self, **kw):
        data = {"title": "Clause", "body": "Body **text**", "location": "Office", "tags": ["draft"], "folder": ""}
        data.update(kw)
        return library.save_item(self.user, data)[0]

    def test_library_item_reader_layout(self):
        folder = library.create_folder(self.user, "Pleadings")
        item = self.item(folder=str(folder.pk))
        changed = at(2024, 3, 2, 21, 15)
        LibraryItem.objects.filter(pk=item.pk).update(changed_at=changed)
        page = self.client.get(reverse("journal_library_item", args=[item.pk])).content.decode()
        self.assertIn('class="r-only r-head"', page)
        self.assertIn("Library / Pleadings", page)
        self.assertIn('<h1 class="r-title r-h1">Clause</h1>', page)
        self.assertIn("<span>Office</span>", page)
        self.assertIn('<span class="j-tag">draft</span>', page)
        self.assertIn("<strong>text</strong>", page)
        self.assertIn("data-j-edit>Edit", page)
        self.assertNotIn("Entry 1 of", page)
        self.assertNotIn("r-otd", page)
        self.assertNotIn("r-nav", page)
        outside, panel = split_panel(page)
        self.assertNotIn(local(changed), outside)
        self.assertIn(local(changed), panel)
        self.assertNotIn("last changed", outside)

    def test_setting_off_opens_the_editor(self):
        item = self.item()
        row = self.user.journal_settings
        row.open_older_read_only = False
        row.save()
        page = self.client.get(reverse("journal_library_item", args=[item.pk])).content.decode()
        self.assertNotIn('class="r-only r-head"', page)
        self.assertIn("data-j-edit hidden", page)
