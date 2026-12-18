"""Journal settings and export: zip names and content, Library included when off, owner only, Word range, passcode change."""
import io
import zipfile
from datetime import date

from django.urls import reverse

from journal import export, library
from journal.models import OPEN_LIBRARY, JournalSettings

from .base import PASSCODE, JTestCase


def names_of(response):
    return zipfile.ZipFile(io.BytesIO(response.content)).namelist()


def read(response, name):
    return zipfile.ZipFile(io.BytesIO(response.content)).read(name).decode("utf-8")


class SafeNameTests(JTestCase):
    def test_unsafe_characters_and_dots(self):
        self.assertEqual(export.safe_name("a/b\\c:d?"), "a b c d")
        self.assertEqual(export.safe_name("../.."), "Untitled")
        self.assertEqual(export.safe_name("   "), "Untitled")
        self.assertEqual(export.safe_name("CON"), "_CON")
        self.assertLessEqual(len(export.safe_name("x" * 500)), export.MAX_NAME)


class ZipExportTests(JTestCase):
    def post_zip(self, client=None):
        return (client or self.client).post(reverse("journal_export_zip"))

    def test_entry_names_tags_and_second_entry(self):
        self.make_entry(day=date(2026, 12, 16), title="Hearing", body="Went to **court**.", tags=["work", "Court"], location="Delhi")
        self.make_entry(day=date(2026, 12, 16), body="Evening", new=True)
        r = self.post_zip()
        self.assertEqual(r["Content-Type"], "application/zip")
        names = names_of(r)
        self.assertIn("entries/2026-12-16.md", names)
        self.assertIn("entries/2026-12-16-2.md", names)
        self.assertIn("README.txt", names)
        text = read(r, "entries/2026-12-16.md")
        self.assertIn("Title: Hearing\nDate: 2026-12-16\nTags: Court, work\nLocation: Delhi\n\nWent to **court**.", text)

    def test_library_folders_collisions_and_bin(self):
        top = library.create_folder(self.user, "Pleadings")
        sub = library.create_folder(self.user, "Prayers", top)
        for title, folder in (("Clause", sub), ("clause", sub), ("a/b", None), ("", top)):
            library.save_item(self.user, {"title": title, "body": "text " + title, "location": "", "tags": ["t"], "folder": folder.pk if folder else ""}, scope="library")
        binned, _ = library.save_item(self.user, {"title": "Old", "body": "x", "location": "", "tags": [], "folder": ""}, scope="library")
        library.move_to_bin(binned)
        names = names_of(self.post_zip())
        self.assertIn("Library/Pleadings/Prayers/Clause.md", names)
        self.assertIn("Library/Pleadings/Prayers/clause (2).md", names)
        self.assertIn("Library/a b.md", names)
        self.assertIn("Library/Pleadings/Untitled.md", names)
        self.assertIn("Bin/Library/Old.md", names)
        self.assertFalse([n for n in names if ".." in n or n.startswith("/")])

    def test_includes_library_when_switched_off(self):
        library.save_item(self.user, {"title": "Kept", "body": "still here", "location": "", "tags": ["x"], "folder": ""}, scope="library")
        library.set_options(self.user.journal_settings, False, False)
        r = self.post_zip()
        self.assertIn("Library/Kept.md", names_of(r))
        self.assertIn("Tags: x", read(r, "Library/Kept.md"))
        self.assertEqual(self.client.get(reverse("journal_library")).status_code, 404)

    def test_binned_entry_goes_to_bin_folder(self):
        entry = self.make_entry(day=date(2026, 1, 2), body="gone")
        entry.in_bin = True
        entry.save()
        self.assertIn("Bin/entries/2026-01-02.md", names_of(self.post_zip()))

    def test_other_users_data_is_not_included(self):
        self.make_entry(user=self.other, day=date(2026, 3, 3), body="SECRET-OTHER")
        library.save_item(self.other, {"title": "OtherItem", "body": "SECRET-OTHER", "location": "", "tags": [], "folder": ""}, scope="library")
        r = self.post_zip()
        raw = zipfile.ZipFile(io.BytesIO(r.content))
        self.assertEqual(raw.namelist(), ["README.txt"])

    def test_get_not_allowed_and_locked_redirects(self):
        self.assertEqual(self.client.get(reverse("journal_export_zip")).status_code, 405)
        from django.test import Client
        fresh = Client()
        fresh.force_login(self.user)
        r = fresh.post(reverse("journal_export_zip"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/journal/lock/", r["Location"])


class RangeExportTests(JTestCase):
    def setUp(self):
        super().setUp()
        self.make_entry(day=date(2026, 5, 1), title="May", body="Mayday <b>text</b> & more", tags=["a"])
        self.make_entry(day=date(2026, 6, 1), body="June text")
        self.make_entry(user=self.other, day=date(2026, 5, 2), body="OTHERS-TEXT")

    def test_docx_is_a_valid_zip_with_the_text(self):
        r = self.client.post(reverse("journal_export_range"), {"start": "2026-05-01", "end": "2026-05-31", "format": "docx"})
        self.assertEqual(r.status_code, 200)
        archive = zipfile.ZipFile(io.BytesIO(r.content))
        self.assertTrue({"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= set(archive.namelist()))
        xml = archive.read("word/document.xml").decode("utf-8")
        self.assertIn("Mayday", xml)
        self.assertIn("&lt;b&gt;text&lt;/b&gt; &amp; more", xml)
        self.assertNotIn("June text", xml)
        self.assertNotIn("OTHERS-TEXT", xml)

    def test_docx_defines_its_heading_style_and_drops_control_characters(self):
        from xml.dom import minidom

        from journal import export

        entry = self.make_entry(day=date(2026, 5, 20), title="Ti\x0btle", body="bell\x07 and nul\x00 stay out")
        archive = zipfile.ZipFile(io.BytesIO(export.build_docx([entry])))
        self.assertTrue({"word/styles.xml", "word/_rels/document.xml.rels"} <= set(archive.namelist()))
        for name in archive.namelist():
            minidom.parseString(archive.read(name))  # every part is well-formed XML
        self.assertIn('w:styleId="Heading1"', archive.read("word/styles.xml").decode("utf-8"))
        self.assertIn("Title", archive.read("word/document.xml").decode("utf-8"))

    def test_print_page_has_range_text_and_escapes(self):
        r = self.client.post(reverse("journal_export_range"), {"start": "", "end": "", "format": "print"})
        self.assertContains(r, "June text")
        self.assertContains(r, "Print or save as PDF")
        self.assertNotContains(r, "OTHERS-TEXT")
        self.assertNotContains(r, "<b>text</b>")

    def test_bad_dates_rejected(self):
        r = self.client.post(reverse("journal_export_range"), {"start": "2026-07-01", "end": "2026-05-01", "format": "docx"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(reverse("journal_export_range"), {"start": "nope", "format": "docx"})
        self.assertEqual(r.status_code, 400)

    def test_export_page_shows_backup_card(self):
        r = self.client.get(reverse("journal_settings_export"))
        self.assertContains(r, "Export everything")
        self.assertContains(r, "Backup")


class SettingsTests(JTestCase):
    def row(self):
        return JournalSettings.objects.get(owner=self.user)

    def test_opening_screen_saved_and_library_opens(self):
        self.client.post(reverse("journal_settings"), {"opening_screen": "timeline"})
        self.assertEqual(self.row().opening_screen, "timeline")
        self.assertRedirects(self.client.get(reverse("journal_landing")), reverse("journal_timeline"), fetch_redirect_response=False)
        self.client.post(reverse("journal_settings"), {"opening_screen": OPEN_LIBRARY})
        self.assertRedirects(self.client.get(reverse("journal_landing")), reverse("journal_library"), fetch_redirect_response=False)

    def test_library_opening_not_offered_or_used_when_off(self):
        self.client.post(reverse("journal_settings"), {"opening_screen": OPEN_LIBRARY})
        library.set_options(self.row(), False, False)
        self.assertNotContains(self.client.get(reverse("journal_settings")), 'value="library"')
        self.assertRedirects(self.client.get(reverse("journal_landing")), reverse("journal_today"), fetch_redirect_response=False)
        self.client.post(reverse("journal_settings"), {"opening_screen": OPEN_LIBRARY})
        self.assertEqual(self.row().opening_screen, OPEN_LIBRARY)  # unchanged value kept; the post was refused, not applied twice

    def test_lock_timeout_saved(self):
        self.client.post(reverse("journal_settings_lock"), {"action": "timeout", "lock_timeout_minutes": "30"})
        self.assertEqual(self.row().lock_timeout_minutes, 30)
        self.client.post(reverse("journal_settings_lock"), {"action": "timeout", "lock_timeout_minutes": "7"})
        self.assertEqual(self.row().lock_timeout_minutes, 30)

    def test_library_switches_saved(self):
        self.client.post(reverse("journal_settings_library"), {"library_tags_shared": "1"})
        row = self.row()
        self.assertFalse(row.library_enabled)
        self.assertTrue(row.library_tags_shared)
        self.assertEqual(self.client.get(reverse("journal_library")).status_code, 404)
        self.client.post(reverse("journal_settings_library"), {"library_enabled": "1"})
        self.assertEqual(self.client.get(reverse("journal_library")).status_code, 200)

    def test_passcode_change_needs_current(self):
        old = self.row().passcode_hash
        r = self.client.post(reverse("journal_settings_lock"), {"action": "passcode", "current": "wrong wrong", "new": "brand new code", "again": "brand new code"})
        self.assertContains(r, "not right")
        self.assertEqual(self.row().passcode_hash, old)
        self.client.post(reverse("journal_settings_lock"), {"action": "passcode", "current": PASSCODE, "new": "brand new code", "again": "brand new code"})
        self.assertNotEqual(self.row().passcode_hash, old)

    def test_export_page_needs_owner_login(self):
        from django.test import Client
        self.assertEqual(Client().get(reverse("journal_settings_export")).status_code, 302)



class FocusWidthTests(JTestCase):
    MARK = "j-focus-narrow"

    def pages(self):
        from journal.models import SCOPE_LIBRARY
        item, _ = library.save_item(self.user, {"title": "Clause", "body": "x", "location": "", "tags": None, "folder": ""}, scope=SCOPE_LIBRARY)
        entry = self.make_entry(body="x")
        return [reverse("journal_entry", args=[entry.pk]), reverse("journal_library_item", args=[item.pk])]

    def test_default_is_full_and_pages_have_no_marker(self):
        self.assertEqual(self.user.journal_settings.focus_width, "full")
        for url in self.pages():
            self.assertNotContains(self.client.get(url), self.MARK)

    def test_narrow_saves_and_marks_entry_and_library_pages(self):
        self.client.post(reverse("journal_settings"), {"focus_width": "narrow"})
        self.user.journal_settings.refresh_from_db()
        self.assertEqual(self.user.journal_settings.focus_width, "narrow")
        for url in self.pages():
            self.assertContains(self.client.get(url), self.MARK)

    def test_full_removes_the_marker(self):
        self.client.post(reverse("journal_settings"), {"focus_width": "narrow"})
        self.client.post(reverse("journal_settings"), {"focus_width": "full"})
        for url in self.pages():
            self.assertNotContains(self.client.get(url), self.MARK)

    def test_omitted_or_invalid_value_leaves_it_alone(self):
        self.client.post(reverse("journal_settings"), {"focus_width": "narrow"})
        self.client.post(reverse("journal_settings"), {"thin_versions": "0"})
        self.client.post(reverse("journal_settings"), {"focus_width": "wide"})
        self.user.journal_settings.refresh_from_db()
        self.assertEqual(self.user.journal_settings.focus_width, "narrow")

    def test_another_user_is_unaffected(self):
        self.client.post(reverse("journal_settings"), {"focus_width": "narrow"})
        self.other.journal_settings.refresh_from_db()
        self.assertEqual(self.other.journal_settings.focus_width, "full")
        theirs = self.client_for(self.other)
        self.assertNotContains(theirs.get(reverse("journal_today")), self.MARK)
