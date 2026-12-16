"""Library: folders, items, Bin, tags separate or shared, the on/off switch, Global Search labels, versions and privacy. No Library password exists."""
import json
from datetime import timedelta

from django.core.management import call_command
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from journal import entries as svc
from journal import library, tags
from journal.models import SCOPE_JOURNAL, SCOPE_LIBRARY, EntryVersion, ItemTag, LibraryFolder, LibraryItem, Tag

from .base import PASSCODE, JTestCase, make_user


class LibraryCase(JTestCase):
    def folder(self, name, parent=None, user=None):
        return library.create_folder(user or self.user, name, parent)

    def item(self, title="Clause", body="Body text", folder=None, user=None, tag_names=None, scope=SCOPE_LIBRARY, **kw):
        data = {"title": title, "body": body, "location": kw.pop("location", ""), "tags": tag_names, "folder": str(folder.pk) if folder else ""}
        data.update(kw)
        item, _ = library.save_item(user or self.user, data, scope=scope, now=kw.get("now"))
        return item

    def autosave(self, payload, client=None):
        return (client or self.client).post(reverse("journal_library_autosave"), json.dumps(payload), content_type="application/json")

    def switches(self, enabled=True, shared=False):
        row = self.user.journal_settings
        library.set_options(row, enabled, shared)
        row.refresh_from_db()
        return row


class Folders(LibraryCase):
    def test_nesting_and_counts(self):
        a = self.folder("Pleadings")
        b = self.folder("Prayers", a)
        self.item("one", folder=a)
        self.item("two", folder=b)
        self.item("three")
        top = library.tree(self.user)
        self.assertEqual([n["folder"].name for n in top], ["Pleadings"])
        self.assertEqual(top[0]["count"], 2)
        self.assertEqual(top[0]["children"][0]["count"], 1)
        self.assertEqual([label for _f, label in library.flat_folders(self.user)], ["Pleadings", "Pleadings / Prayers"])

    def test_folder_view_lists_items_of_the_folder_and_below(self):
        a = self.folder("Pleadings")
        b = self.folder("Prayers", a)
        self.item("in a", folder=a)
        self.item("in b", folder=b)
        self.item("loose")
        page = self.client.get(reverse("journal_library") + f"?folder={a.pk}")
        self.assertContains(page, "in a")
        self.assertContains(page, "in b")
        self.assertNotContains(page, "loose")

    def test_duplicate_sibling_names_rejected_ignoring_case(self):
        self.folder("Letters")
        with self.assertRaises(library.LibraryError):
            self.folder("letters")
        with self.assertRaises(library.LibraryError):
            self.folder("  ")

    def test_rename(self):
        f = self.folder("Old")
        library.rename_folder(f, "New")
        f.refresh_from_db()
        self.assertEqual(f.name, "New")

    def test_move_and_cycle_rejection(self):
        a = self.folder("A")
        b = self.folder("B", a)
        c = self.folder("C", b)
        with self.assertRaises(library.LibraryError):
            library.move_folder(a, a)
        with self.assertRaises(library.LibraryError):
            library.move_folder(a, c)
        library.move_folder(c, None)
        c.refresh_from_db()
        self.assertIsNone(c.parent)
        library.move_folder(b, c)
        b.refresh_from_db()
        self.assertEqual(b.parent_id, c.pk)

    def test_move_through_the_view_reports_a_cycle_and_changes_nothing(self):
        a = self.folder("A")
        b = self.folder("B", a)
        self.client.post(reverse("journal_library_folder_move", args=[a.pk]), {"parent": b.pk})
        a.refresh_from_db()
        self.assertIsNone(a.parent)

    def test_delete_page_asks_first_then_bins_every_item_at_every_depth(self):
        a = self.folder("A")
        b = self.folder("B", a)
        c = self.folder("C", b)
        keep = self.folder("Keep")
        i1, i2, i3 = self.item("i1", folder=a), self.item("i2", folder=b), self.item("i3", folder=c)
        safe = self.item("safe", folder=keep)
        page = self.client.get(reverse("journal_library_folder_delete", args=[a.pk]))
        self.assertContains(page, "3 items")
        self.assertTrue(LibraryFolder.objects.filter(pk=a.pk).exists())  # the GET changed nothing
        self.client.post(reverse("journal_library_folder_delete", args=[a.pk]))
        self.assertFalse(LibraryFolder.objects.filter(pk__in=[a.pk, b.pk, c.pk]).exists())
        for obj in (i1, i2, i3):
            obj.refresh_from_db()
            self.assertTrue(obj.in_bin)
            self.assertIsNone(obj.folder_id)
        safe.refresh_from_db()
        self.assertFalse(safe.in_bin)
        self.assertEqual(LibraryItem.objects.filter(owner=self.user).count(), 4)  # nothing was deleted for good

    def test_restore_after_folder_delete_recreates_a_top_level_restored_folder(self):
        a = self.folder("A")
        b = self.folder("B", a)
        i1, i2 = self.item("i1", folder=a), self.item("i2", folder=b)
        library.delete_folder(a)
        self.client.post(reverse("journal_bin_item_restore", args=[i1.pk]))
        self.client.post(reverse("journal_bin_item_restore", args=[i2.pk]))
        i1.refresh_from_db()
        i2.refresh_from_db()
        self.assertFalse(i1.in_bin)
        self.assertEqual(i1.folder.name, "Restored")
        self.assertIsNone(i1.folder.parent)
        self.assertEqual(i1.folder_id, i2.folder_id)  # one Restored folder, not two
        self.assertEqual(LibraryFolder.objects.filter(owner=self.user, name="Restored").count(), 1)

    def test_restore_returns_to_the_same_folder_when_it_still_exists(self):
        a = self.folder("A")
        item = self.item("x", folder=a)
        library.move_to_bin(item)
        library.restore_from_bin(item)
        item.refresh_from_db()
        self.assertEqual(item.folder_id, a.pk)

    def test_item_without_folder_restores_without_a_folder(self):
        item = self.item("loose")
        library.move_to_bin(item)
        library.restore_from_bin(item)
        item.refresh_from_db()
        self.assertIsNone(item.folder_id)


class Items(LibraryCase):
    def test_pinned_first_then_title_or_last_changed(self):
        base = timezone.now()
        self.item("Charlie", now=base - timedelta(days=1))
        self.item("alpha", now=base - timedelta(days=3))
        pinned = self.item("Zulu", now=base - timedelta(days=5))
        library.set_pinned(pinned, True)
        by_title = [h.item.title for h in library.search_items(self.user, SCOPE_LIBRARY)]
        self.assertEqual(by_title, ["Zulu", "alpha", "Charlie"])
        by_changed = [h.item.title for h in library.search_items(self.user, SCOPE_LIBRARY, sort=library.SORT_CHANGED)]
        self.assertEqual(by_changed, ["Zulu", "Charlie", "alpha"])

    def test_sort_choice_in_the_page_and_no_dates_shown(self):
        self.item("Beta", body="two")
        self.item("alpha", body="one")
        page = self.client.get(reverse("journal_library") + "?sort=title").content.decode()
        self.assertLess(page.index("alpha"), page.index("Beta"))
        self.assertContains(self.client.get(reverse("journal_library")), "No date is shown.")

    def test_own_search_matches_title_text_and_tags_ignoring_case_and_accents(self):
        self.item("Verification", body="I hereby verify", tag_names=["Café"])
        self.item("Zzz unrelated", body="nothing")
        for query in ("VERIFY", "verification", "cafe"):
            found = library.search_items(self.user, SCOPE_LIBRARY, query=query)
            self.assertEqual([h.item.title for h in found], ["Verification"], query)
        page = self.client.get(reverse("journal_library") + "?q=cafe")
        self.assertContains(page, "Verification")
        self.assertNotContains(page, "Zzz unrelated")

    def test_location_filter(self):
        self.item("a", location="Bombay High Court")
        self.item("b", location="Delhi")
        found = library.search_items(self.user, SCOPE_LIBRARY, location="bombay")
        self.assertEqual([h.item.title for h in found], ["a"])

    def test_first_save_creates_the_row_and_open_page_does_not(self):
        self.client.get(reverse("journal_library_new"))
        self.assertEqual(LibraryItem.objects.count(), 0)
        reply = self.autosave({"id": None, "title": "T", "body": "B", "location": "", "tags": [], "folder": "", "pinned": False})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(LibraryItem.objects.count(), 1)
        item = LibraryItem.objects.get()
        self.assertEqual((item.title, item.body, item.owner_id), ("T", "B", self.user.pk))
        self.autosave({"id": item.pk, "title": "T2", "body": "B", "location": "Delhi", "tags": ["x"], "folder": "", "pinned": True})
        item.refresh_from_db()
        self.assertEqual((item.title, item.location, item.pinned), ("T2", "Delhi", True))
        self.assertEqual(tags.names_for_item(item, SCOPE_LIBRARY), ["x"])

    def test_item_text_is_plain_in_the_database(self):
        from django.db import connection

        item = self.item("Secret clause", body="private words")
        with connection.cursor() as cur:
            cur.execute("SELECT title, body FROM journal_libraryitem WHERE id = %s", [item.pk])
            raw = " ".join(str(v) for v in cur.fetchone())
        self.assertIn("Secret clause", raw)
        self.assertIn("private words", raw)

    def test_autosave_rejects_someone_elses_folder_and_item(self):
        theirs = self.folder("Theirs", user=self.other)
        reply = self.autosave({"id": None, "title": "x", "body": "y", "tags": [], "folder": str(theirs.pk)})
        self.assertEqual(reply.status_code, 404)
        other_item = self.item("o", user=self.other)
        self.assertEqual(self.autosave({"id": other_item.pk, "title": "hijack", "body": "", "tags": []}).status_code, 404)
        other_item.refresh_from_db()
        self.assertEqual(other_item.title, "o")

    def test_stale_library_save_is_refused_and_kept_as_a_version(self):
        reply = self.autosave({"id": None, "title": "T", "body": "phone text", "tags": [], "base": 0}).json()
        stale = self.autosave({"id": reply["id"], "title": "T", "body": "stale text", "tags": [], "base": reply["changed_ms"] - 1000})
        self.assertEqual(stale.status_code, 409)
        item = LibraryItem.objects.get()
        self.assertEqual(item.body, "phone text")
        self.assertTrue(item.versions.filter(body="stale text", frozen=True).exists())

    def test_library_retry_after_a_lost_reply_is_not_a_conflict(self):
        first = self.autosave({"id": None, "title": "T", "body": "same text", "tags": [], "base": 0}).json()
        retry = self.autosave({"id": first["id"], "title": "T", "body": "same text", "tags": [], "base": 0})  # the reply was lost, so base is old
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(LibraryItem.objects.count(), 1)
        other = self.autosave({"id": first["id"], "title": "T", "body": "different", "tags": [], "base": 0})
        self.assertEqual(other.status_code, 409)

    def test_non_numeric_item_id_is_a_404_not_a_500(self):
        for bad in ("abc", [1], {"a": 1}):
            self.assertEqual(self.autosave({"id": bad, "title": "x", "body": "y", "tags": []}).status_code, 404)

    def test_pin_toggle_view(self):
        item = self.item("p")
        self.client.post(reverse("journal_library_pin", args=[item.pk]))
        item.refresh_from_db()
        self.assertTrue(item.pinned)
        self.client.post(reverse("journal_library_pin", args=[item.pk]))
        item.refresh_from_db()
        self.assertFalse(item.pinned)

    def test_preview_has_copy_button_and_escaped_html(self):
        self.item("Clause", body="**bold** <script>alert(1)</script>")
        page = self.client.get(reverse("journal_library")).content.decode()
        self.assertIn("data-j-copy", page)
        self.assertIn("<strong>bold</strong>", page)
        self.assertNotIn("<script>alert", page)

    def test_render_endpoint_for_copy(self):
        reply = self.client.post(reverse("journal_library_render"), json.dumps({"title": "T", "body": "**x** [a](javascript:alert(1))"}), content_type="application/json")
        data = reply.json()
        self.assertIn("<strong>x</strong>", data["html"])
        self.assertNotIn("javascript:", data["html"])
        self.assertTrue(data["text"].startswith("T"))
        self.assertEqual(LibraryItem.objects.count(), 0)

    def test_editor_page_has_copy_and_no_date_field(self):
        item = self.item("Clause")
        page = self.client.get(reverse("journal_library_item", args=[item.pk]))
        self.assertContains(page, "data-copy-render")
        self.assertNotContains(page, "data-j-date")

    def test_location_suggestions_are_shared_with_entries(self):
        self.make_entry(location="Mumbai office")
        self.item("a", location="Bombay High Court")
        got = self.client.get(reverse("journal_suggest_locations") + "?q=").json()["locations"]
        self.assertIn("Mumbai office", got)
        self.assertIn("Bombay High Court", got)
        self.switches(enabled=False)
        got = self.client.get(reverse("journal_suggest_locations") + "?q=").json()["locations"]
        self.assertNotIn("Bombay High Court", got)


class Versions(LibraryCase):
    def test_versions_kept_and_restored_as_a_new_version(self):
        base = timezone.now() - timedelta(days=2)  # in the past, so the restore (made now) is the newest version
        item = self.item("v", body="v0", now=base)
        for n in range(1, 35):
            library.save_item(self.user, {"title": "v", "body": f"v{n}", "location": "", "folder": str(item.folder_id or ""), "tags": None},
                              item=item, now=base + timedelta(minutes=10 * n))
        versions = svc.versions(item)
        self.assertGreaterEqual(len(versions), 30)
        oldest = versions[-1]
        self.client.post(reverse("journal_library_version_restore", args=[item.pk, oldest.pk]))
        item.refresh_from_db()
        self.assertEqual(item.body, oldest.body)
        after = svc.versions(item)
        self.assertEqual(len(after), len(versions) + 1)
        self.assertTrue(after[0].frozen)
        self.assertEqual(EntryVersion.objects.filter(entry__isnull=False).count(), 0)  # item versions never attach to an entry

    def test_version_pages_render(self):
        item = self.item("v", body="first")
        library.save_item(self.user, {"title": "v", "body": "second", "location": "", "tags": None}, item=item, now=timezone.now() + timedelta(hours=1))
        page = self.client.get(reverse("journal_library_versions", args=[item.pk]))
        self.assertContains(page, "second")
        self.assertEqual(self.client.get(reverse("journal_library_versions", args=[item.pk]) + "?v=999999").status_code, 404)

    def test_version_of_another_item_cannot_be_restored(self):
        a, b = self.item("a", body="a1"), self.item("b", body="b1")
        vb = b.versions.first()
        reply = self.client.post(reverse("journal_library_version_restore", args=[a.pk, vb.pk]))
        self.assertEqual(reply.status_code, 404)


class Separation(LibraryCase):
    def test_library_items_never_appear_in_journal_screens(self):
        self.item("Library only title", body="library only text")
        for name in ("journal_timeline", "journal_calendar", "journal_today", "journal_tags"):
            self.assertNotContains(self.client.get(reverse(name)), "Library only")
        self.assertEqual(svc.on_this_day(self.user, svc.today() + timedelta(days=365)), [])
        self.assertEqual(svc.month_counts(self.user), {})
        self.assertEqual(svc.years(self.user), [])

    def test_bin_shows_items_beside_entries(self):
        entry = self.make_entry(title="an entry")
        svc.move_to_bin(entry)
        item = self.item("an item")
        library.move_to_bin(item)
        page = self.client.get(reverse("journal_bin"))
        self.assertContains(page, "an entry")
        self.assertContains(page, "an item")
        self.assertContains(page, "Library")
        self.client.post(reverse("journal_bin_item_delete", args=[item.pk]))
        self.assertFalse(LibraryItem.objects.filter(pk=item.pk).exists())

    def test_item_bin_confirm_page_then_post(self):
        item = self.item("gone")
        self.assertContains(self.client.get(reverse("journal_library_bin", args=[item.pk])), "Move this item to the Bin")
        item.refresh_from_db()
        self.assertFalse(item.in_bin)
        self.client.post(reverse("journal_library_bin", args=[item.pk]))
        item.refresh_from_db()
        self.assertTrue(item.in_bin)
        self.assertEqual(self.client.get(reverse("journal_library_item", args=[item.pk])).status_code, 404)

    def test_bin_purges_items_after_thirty_days(self):
        old, young = self.item("old"), self.item("young")
        now = timezone.now()
        library.move_to_bin(old, now=now - timedelta(days=31))
        library.move_to_bin(young, now=now - timedelta(days=29))
        self.assertEqual(svc.purge_bin(now=now), 1)
        self.assertFalse(LibraryItem.objects.filter(pk=old.pk).exists())
        self.assertTrue(LibraryItem.objects.filter(pk=young.pk).exists())
        library.move_to_bin(young, now=now - timedelta(days=40))
        call_command("journal_purge_bin")
        self.assertFalse(LibraryItem.objects.filter(pk=young.pk).exists())

    def test_empty_bin_removes_items_too(self):
        item = self.item("x")
        library.move_to_bin(item)
        self.client.post(reverse("journal_bin_empty"))
        self.assertEqual(LibraryItem.objects.count(), 0)


class TagModes(LibraryCase):
    def test_separate_by_default_and_own_lists(self):
        self.make_entry(tags=["court"])
        self.item("a", tag_names=["prayer"])
        self.assertEqual([t.name for t in tags.owner_tags(self.user, SCOPE_JOURNAL)], ["court"])
        self.assertEqual([t.name for t in tags.owner_tags(self.user, SCOPE_LIBRARY)], ["prayer"])
        self.assertEqual(self.client.get(reverse("journal_library_suggest_tags") + "?q=").json()["tags"], ["prayer"])
        self.assertEqual(self.client.get(reverse("journal_suggest_tags") + "?q=").json()["tags"], ["court"])

    def test_switch_to_shared_copies_by_name_without_duplicates_and_deletes_nothing(self):
        self.make_entry(tags=["Prayer"])
        item = self.item("a", tag_names=["prayer", "Café"])
        before_links = ItemTag.objects.count()
        before_tags = Tag.objects.count()
        row = self.switches(shared=True)
        self.assertTrue(row.library_tags_shared)
        journal_names = sorted(tags.fold(t.name) for t in tags.owner_tags(self.user, SCOPE_JOURNAL))
        self.assertEqual(journal_names, ["cafe", "prayer"])  # Prayer matched "prayer" by name: no duplicate
        self.assertGreaterEqual(Tag.objects.count(), before_tags)
        self.assertGreaterEqual(ItemTag.objects.count(), before_links)
        self.assertEqual(sorted(tags.names_for_item(item, SCOPE_LIBRARY)), ["Café", "prayer"])  # old tags and links still there
        self.assertEqual(sorted(tags.fold(n) for n in tags.names_for_item(item, SCOPE_JOURNAL)), ["cafe", "prayer"])
        self.assertEqual(tags.with_counts(self.user)[1][0].name, "Prayer")  # the journal's own spelling is kept
        self.switches(shared=True)  # saving again changes nothing
        self.assertEqual(len(tags.owner_tags(self.user, SCOPE_JOURNAL)), 2)

    def test_shared_mode_uses_the_journal_list_for_suggestions_and_new_tags(self):
        self.make_entry(tags=["court"])
        self.switches(shared=True)
        self.assertEqual(self.client.get(reverse("journal_library_suggest_tags") + "?q=").json()["tags"], ["court"])
        reply = self.autosave({"id": None, "title": "t", "body": "b", "tags": ["court", "new one"], "folder": ""})
        item = LibraryItem.objects.get(pk=reply.json()["id"])
        self.assertEqual(tags.names_for_item(item, SCOPE_JOURNAL), ["court", "new one"])
        self.assertEqual(len(tags.owner_tags(self.user, SCOPE_JOURNAL)), 2)

    def test_switch_back_keeps_every_tag_where_it_is_used(self):
        self.make_entry(tags=["court"])
        item = self.item("a", tag_names=["prayer"])
        self.switches(shared=True)
        library.save_item(self.user, {"title": "a", "body": "Body text", "location": "", "tags": ["prayer", "added while shared"]}, item=item, scope=SCOPE_JOURNAL)
        tags_before = Tag.objects.count()
        links_before = ItemTag.objects.count() + svc.Entry.objects.filter(owner=self.user).count()
        self.switches(shared=False)
        self.assertGreaterEqual(Tag.objects.count(), tags_before)  # nothing deleted
        self.assertGreaterEqual(ItemTag.objects.count() + svc.Entry.objects.count(), links_before)
        self.assertEqual(sorted(tags.names_for_item(item, SCOPE_LIBRARY)), ["added while shared", "prayer"])
        self.assertIn("added while shared", [t.name for t in tags.owner_tags(self.user, SCOPE_JOURNAL)])  # still in the journal list too
        self.assertEqual(sorted(t.name for t in tags.owner_tags(self.user, SCOPE_LIBRARY)), ["added while shared", "prayer"])

    def test_merging_a_shared_tag_keeps_library_links(self):
        self.make_entry(tags=["a", "b"])
        item = self.item("x", tag_names=["b"])
        self.switches(shared=True)
        a = tags.find(self.user, "a")
        b = tags.find(self.user, "b")
        tags.merge(b, a)
        self.assertIn("a", tags.names_for_item(item, SCOPE_JOURNAL))

    def test_settings_page_posts_the_two_switches(self):
        self.assertContains(self.client.get(reverse("journal_settings_library")), "Use the Library")
        self.client.post(reverse("journal_settings_library"), {"library_enabled": "1", "library_tags_shared": "1"})
        row = self.user.journal_settings
        row.refresh_from_db()
        self.assertTrue(row.library_enabled)
        self.assertTrue(row.library_tags_shared)
        self.client.post(reverse("journal_settings_library"), {"library_tags_shared": "0"})
        row.refresh_from_db()
        self.assertFalse(row.library_enabled)
        self.assertFalse(row.library_tags_shared)


class SwitchedOff(LibraryCase):
    URLS = [("journal_library", []), ("journal_library_new", []), ("journal_library_folder_new", []), ("journal_library_autosave", []),
            ("journal_library_render", []), ("journal_library_suggest_tags", [])]

    def test_off_hides_screen_menu_search_and_404s_the_urls_but_keeps_data(self):
        folder = self.folder("F")
        item = self.item("Findable clause", body="needle text", folder=folder)
        self.assertContains(self.client.get(reverse("journal_today")), "Library</a>")
        self.switches(enabled=False)
        self.assertNotContains(self.client.get(reverse("journal_today")), reverse("journal_library"))
        self.assertNotContains(self.client.get(reverse("journal_search") + "?q=needle"), "Findable clause")
        urls = [reverse(n, args=a) for n, a in self.URLS] + [
            reverse("journal_library_item", args=[item.pk]), reverse("journal_library_pin", args=[item.pk]),
            reverse("journal_library_bin", args=[item.pk]), reverse("journal_library_versions", args=[item.pk]),
            reverse("journal_library_folder_delete", args=[folder.pk]), reverse("journal_library_folder_rename", args=[folder.pk])]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404, url)
            self.assertEqual(self.client.post(url, {}).status_code, 404, url)
        self.assertTrue(LibraryItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(LibraryFolder.objects.filter(pk=folder.pk).exists())
        self.assertEqual(self.client.get(reverse("journal_settings_library")).status_code, 200)  # the switch can still be turned back on
        self.switches(enabled=True)
        self.assertContains(self.client.get(reverse("journal_library")), "Findable clause")

    def test_off_hides_library_items_in_the_bin_page(self):
        item = self.item("binned lib")
        library.move_to_bin(item)
        self.switches(enabled=False)
        self.assertNotContains(self.client.get(reverse("journal_bin")), "binned lib")
        self.assertEqual(self.client.post(reverse("journal_bin_item_restore", args=[item.pk])).status_code, 404)


class GlobalSearch(LibraryCase):
    def test_hits_are_labelled_journal_or_library(self):
        self.make_entry(title="Journal hit", body="needle in the journal")
        self.item("Library hit", body="needle in the library")
        page = self.client.get(reverse("journal_search") + "?q=needle").content.decode()
        self.assertIn("Journal hit", page)
        self.assertIn("Library hit", page)
        self.assertIn(">Journal</span>", page)
        self.assertIn(">Library</span>", page)
        self.assertIn(reverse("journal_library_item", args=[LibraryItem.objects.get().pk]), page)

    def test_date_range_leaves_the_undated_library_out(self):
        self.make_entry(title="J", body="needle")
        self.item("L", body="needle")
        page = self.client.get(reverse("journal_search") + "?q=needle&from=2000-01-01")
        self.assertNotContains(page, ">Library</span>")

    def test_no_locked_library_line_or_second_prompt(self):
        page = self.client.get(reverse("journal_search") + "?q=zzz").content.decode().lower()
        self.assertNotIn("library is locked", page)
        self.assertNotIn("library passcode", page)

    def test_search_keeps_other_users_items_out(self):
        self.item("mine", body="needle", user=self.user)
        self.item("theirs", body="needle", user=self.other)
        page = self.client.get(reverse("journal_search") + "?q=needle").content.decode()
        self.assertIn("mine", page)
        self.assertNotIn("theirs", page)

    def test_command_g_target_is_the_search_page(self):
        self.assertContains(self.client.get(reverse("journal_library")), f'data-search="{reverse("journal_search")}"')


class Privacy(LibraryCase):
    def setUp(self):
        super().setUp()
        self.theirs_folder = self.folder("Theirs", user=self.other)
        self.theirs = self.item("their private clause", body="their private words", folder=self.theirs_folder, user=self.other)

    def test_other_users_get_404_on_every_library_address(self):
        pk, fk = self.theirs.pk, self.theirs_folder.pk
        gets = [reverse("journal_library_item", args=[pk]), reverse("journal_library_bin", args=[pk]), reverse("journal_library_versions", args=[pk]),
                reverse("journal_library_folder_delete", args=[fk]), reverse("journal_library") + f"?folder={fk}",
                reverse("journal_library") + f"?folder={fk}&sel={pk}"]
        for url in gets:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        posts = [reverse("journal_library_pin", args=[pk]), reverse("journal_library_folder_rename", args=[fk]), reverse("journal_library_folder_move", args=[fk]),
                 reverse("journal_library_folder_delete", args=[fk]), reverse("journal_library_bin", args=[pk]),
                 reverse("journal_library_version_restore", args=[pk, self.theirs.versions.first().pk])]
        for url in posts:
            self.assertEqual(self.client.post(url, {"name": "x"}).status_code, 404, url)
        self.assertTrue(LibraryFolder.objects.filter(pk=fk).exists())
        self.assertFalse(LibraryItem.objects.get(pk=pk).in_bin)
        self.assertNotContains(self.client.get(reverse("journal_library")), "their private")
        self.assertNotContains(self.client.get(reverse("journal_bin")), "their private")

    def test_admin_gets_no_access(self):
        from journal import lock

        admin = make_user("boss", admin=True)
        lock.set_passcode(admin, PASSCODE)
        client = self.client_for(admin)  # unlocked with their own passcode
        self.assertEqual(client.get(reverse("journal_library_item", args=[self.theirs.pk])).status_code, 404)
        self.assertNotContains(client.get(reverse("journal_library")), "their private")

    def test_library_needs_the_journal_unlock_and_no_other_password(self):
        from django.test import Client

        fresh = Client()
        fresh.force_login(self.user)
        reply = fresh.get(reverse("journal_library"))
        self.assertEqual(reply.status_code, 302)
        self.assertIn(reverse("journal_lock"), reply["Location"])
        self.assertEqual(fresh.post(reverse("journal_library_autosave"), "{}", content_type="application/json").status_code, 401)
        self.unlock(fresh)
        self.assertEqual(fresh.get(reverse("journal_library")).status_code, 200)  # the journal passcode is enough

    def test_get_item_helper_hides_other_owners(self):
        with self.assertRaises(Http404):
            library.get_item(self.user, self.theirs.pk)
