from datetime import date

from django.urls import reverse

from journal import search, tags
from journal.models import Entry, EntryTag, Tag
from journal.tests.base import JTestCase


class Search(JTestCase):
    def setUp(self):
        super().setUp()
        self.cafe = self.make_entry(day=date(2026, 3, 1), title="Caf\u00e9 visit", body="Met the clerk about the Listing Date.\nSecond line.", tags=["Court"], location="Fort, Mumbai")
        self.plain = self.make_entry(day=date(2025, 6, 1), body="Nothing about it", tags=["home"])

    def hits(self, q="", **kw):
        return [h.entry.pk for h in search.run(self.user, q, **kw)]

    def test_ignores_case_and_accents(self):
        self.assertEqual(self.hits("CAFE"), [self.cafe.pk])
        self.assertEqual(self.hits("caf\u00e9"), [self.cafe.pk])
        self.assertEqual(self.hits("listing date"), [self.cafe.pk])

    def test_all_words_must_match_in_any_order(self):
        self.assertEqual(self.hits("date listing"), [self.cafe.pk])
        self.assertEqual(self.hits("listing zebra"), [])

    def test_searches_tags_but_not_other_fields_by_accident(self):
        self.assertEqual(self.hits("court"), [self.cafe.pk])
        self.assertEqual(self.hits("home"), [self.plain.pk])

    def test_punctuation_is_ignored(self):
        self.assertEqual(self.hits("listing-date!"), [self.cafe.pk])

    def test_filters(self):
        self.assertEqual(sorted(self.hits("", date_from=date(2026, 1, 1))), [self.cafe.pk])
        self.assertEqual(self.hits("", date_to=date(2025, 12, 31)), [self.plain.pk])
        self.assertEqual(self.hits("", location="mumbai"), [self.cafe.pk])
        self.assertEqual(self.hits("", location="FORT"), [self.cafe.pk])
        self.assertEqual(self.hits("", tag=Tag.objects.get(owner=self.user, entrytag__entry=self.plain)), [self.plain.pk])

    def test_matched_line_is_shown_and_highlighted(self):
        hit = search.run(self.user, "listing")[0]
        self.assertIn("Listing Date", hit.line)
        page = self.client.get(reverse("journal_search") + "?q=listing")
        self.assertContains(page, "<mark>Listing</mark>")

    def test_opened_entry_highlights_the_query(self):
        page = self.client.get(reverse("journal_entry", args=[self.cafe.pk]) + "?q=clerk")
        self.assertContains(page, "<mark>clerk</mark>")

    def test_search_page_without_a_query_asks_for_one(self):
        self.assertContains(self.client.get(reverse("journal_search")), "Type words")

    def test_results_exclude_other_owners(self):
        self.make_entry(user=self.other, day=date(2026, 3, 2), body="secret listing date of someone else")
        self.assertNotContains(self.client.get(reverse("journal_search") + "?q=someone"), "someone else")

    def test_query_text_is_escaped(self):
        page = self.client.get(reverse("journal_search") + "?q=%3Cscript%3Ealert(1)%3C/script%3E")
        self.assertNotContains(page, "<script>alert(1)")


class Tags(JTestCase):
    def test_names_match_ignoring_case_and_accents(self):
        a = self.make_entry(day=date(2026, 1, 1), body="a", tags=["Caf\u00e9"])
        b = self.make_entry(day=date(2026, 1, 2), body="b", tags=["cafe", "CAF\u00c9"])
        self.assertEqual(Tag.objects.count(), 1)
        self.assertEqual(tags.names_for(a), tags.names_for(b))

    def test_counts_exclude_binned_entries(self):
        from journal import entries as svc

        self.make_entry(day=date(2026, 1, 1), body="a", tags=["x"])
        gone = self.make_entry(day=date(2026, 1, 2), body="b", tags=["x"])
        svc.move_to_bin(gone)
        self.assertEqual([(t.name, n) for t, n in tags.with_counts(self.user)], [("x", 1)])
        self.assertContains(self.client.get(reverse("journal_tags")), "x")

    def test_tag_page_lists_its_entries(self):
        self.make_entry(day=date(2026, 1, 1), body="has the tag", tags=["x"])
        self.make_entry(day=date(2026, 1, 2), body="does not", tags=["y"])
        tag = Tag.objects.get(owner=self.user, entrytag__entry__entry_date=date(2026, 1, 1))
        page = self.client.get(reverse("journal_tags") + f"?tag={tag.pk}")
        self.assertContains(page, "has the tag")
        self.assertNotContains(page, "does not")

    def test_rename(self):
        self.make_entry(day=date(2026, 1, 1), body="a", tags=["old"])
        tag = Tag.objects.get()
        self.client.post(reverse("journal_tag_rename", args=[tag.pk]), {"name": "new"})
        tag.refresh_from_db()
        self.assertEqual(tag.name, "new")

    def test_rename_to_an_existing_name_is_refused(self):
        self.make_entry(day=date(2026, 1, 1), body="a", tags=["one", "two"])
        one = next(t for t in Tag.objects.all() if t.name == "one")
        self.client.post(reverse("journal_tag_rename", args=[one.pk]), {"name": "TWO"})
        one.refresh_from_db()
        self.assertEqual(one.name, "one")

    def test_merge_moves_entries_and_removes_the_source(self):
        a = self.make_entry(day=date(2026, 1, 1), body="a", tags=["src"])
        b = self.make_entry(day=date(2026, 1, 2), body="b", tags=["src", "dst"])
        src = next(t for t in Tag.objects.all() if t.name == "src")
        dst = next(t for t in Tag.objects.all() if t.name == "dst")
        self.client.post(reverse("journal_tag_merge", args=[src.pk]), {"into": dst.pk})
        self.assertEqual(Tag.objects.count(), 1)
        self.assertEqual(tags.names_for(a), ["dst"])
        self.assertEqual(tags.names_for(b), ["dst"])
        self.assertEqual(EntryTag.objects.filter(tag=dst).count(), 2)

    def test_delete_needs_confirmation_and_keeps_entries(self):
        entry = self.make_entry(day=date(2026, 1, 1), body="stay", tags=["x"])
        tag = Tag.objects.get()
        self.assertContains(self.client.get(reverse("journal_tags") + f"?tag={tag.pk}&delete=1"), "No entry is deleted")
        self.assertEqual(Tag.objects.count(), 1)
        self.client.post(reverse("journal_tag_delete", args=[tag.pk]))
        self.assertFalse(Tag.objects.exists())
        self.assertTrue(Entry.objects.filter(pk=entry.pk).exists())

    def test_tag_suggestions(self):
        self.make_entry(day=date(2026, 1, 1), body="a", tags=["family", "famine relief", "work"])
        got = self.client.get(reverse("journal_suggest_tags") + "?q=fam").json()["tags"]
        self.assertEqual(got, ["family", "famine relief"])

    def test_tag_rules(self):
        entry = self.make_entry(day=date(2026, 1, 1), body="a", tags=["  spaced   out  ", "", "x" * 100])
        names = tags.names_for(entry)
        self.assertIn("spaced out", names)
        self.assertTrue(all(len(n) <= tags.MAX_NAME for n in names))
        self.assertEqual(len(names), 2)
