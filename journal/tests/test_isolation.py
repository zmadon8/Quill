"""Admin restriction guard tests (FEAT-006, docs/JOURNAL.md "WARNING: Admin restriction").

These prove that no Admin tool, other role, or other user reaches journal text through the app. They must stay green: a new generic
export, backup or listing that touches journal tables, or a new journal model that is not listed below, fails here.
"""
import gzip
import json
import re
from datetime import date

from django.apps import apps
from django.test import Client, SimpleTestCase
from django.urls import NoReverseMatch, reverse

from accounts import programs
from accounts.forms import UserEditForm
from backups import registry, services
from diary.tests.helpers import join_main
from journal import checks, library, lock
from journal import urls as journal_urls
from journal.models import Entry, EntryVersion, JournalSettings, LibraryItem, Tag
from journal.tests.base import PASSCODE, JTestCase, make_user

SECRETS = ["ZEBRAQUILLTITLE", "ZEBRAQUILLBODY", "ZEBRAQUILLTAG", "ZEBRAQUILLPLACE", "ZEBRAQUILLCLAUSE", "ZEBRAQUILLFOLDER"]
MAX = 10 * 1024 * 1024

#: Every journal model and why it is safe. A new model must be added here on purpose, which is the moment to extend these tests.
ALLOWED_MODELS = {
    "JournalSettings": "one row per user; passcode hash and options; not in any backup file",
    "Tag": "name, owner scoped",
    "Entry": "text, owner scoped",
    "EntryTag": "link row, reached only through an owner's entry",
    "LibraryFolder": "name, owner scoped",
    "LibraryItem": "text, owner scoped",
    "ItemTag": "link row, reached only through an owner's item",
    "EntryVersion": "earlier text, reached only through an owner's entry or item",
}


def body_of(response):
    if getattr(response, "streaming", False):
        return b"".join(response.streaming_content)
    return response.content


def sample_kwargs(pattern, pks):
    """Arguments to reverse one journal URL, using the owner's real ids so a leak would show as a 200."""
    names = re.findall(r"<(?:\w+:)?(\w+)>", str(pattern.pattern))
    name = pattern.name
    if "tag" in name:
        kind = "tag"
    elif "folder" in name:
        kind = "folder"
    elif "library" in name or "bin_item" in name:
        kind = "item"
    else:
        kind = "entry"
    out = {}
    for arg in names:
        if arg == "day":
            out[arg] = date(2026, 3, 1)
        elif arg == "version_pk":
            out[arg] = pks["item_version" if kind == "item" else "entry_version"]
        else:
            out[arg] = pks[kind]
    return out


class IsolationBase(JTestCase):
    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(day=date(2026, 3, 1), title="ZEBRAQUILLTITLE", body="ZEBRAQUILLBODY", tags=["ZEBRAQUILLTAG"],
                                     location="ZEBRAQUILLPLACE")
        folder = library.create_folder(self.user, "ZEBRAQUILLFOLDER")
        self.item, _ = library.save_item(self.user, {"title": "ZEBRAQUILLCLAUSE", "body": "ZEBRAQUILLBODY", "location": "", "tags": None,
                                                     "folder": str(folder.pk)})
        self.pks = {
            "entry": self.entry.pk,
            "tag": Tag.objects.get(owner=self.user).pk,
            "folder": folder.pk,
            "item": self.item.pk,
            "entry_version": EntryVersion.objects.filter(entry=self.entry).first().pk,
            "item_version": EntryVersion.objects.filter(item=self.item).first().pk,
        }
        self.admin = make_user("boss", admin=True)
        self.editor = join_main(make_user("edith"), "editor")
        self.reader = join_main(make_user("reema"), "reader")

    def assert_no_secret(self, body, where):
        for word in SECRETS:
            self.assertNotIn(word.encode(), body, f"{word} leaked in {where}")

    def journal_urls(self):
        """(name, url, uses_owner_ids) for every pattern in journal/urls.py, with the owner's real ids filled in."""
        rows = []
        for pattern in journal_urls.urlpatterns:
            kwargs = sample_kwargs(pattern, self.pks)
            rows.append((pattern.name, reverse(pattern.name, kwargs=kwargs), bool(kwargs)))
        return rows


class EveryJournalUrl(IsolationBase):
    """(a) Each URL under /journal/ is closed to an Admin, an Editor, a Reader and an anonymous visitor."""

    def test_enumeration_covers_every_url_under_journal(self):
        from django.urls import get_resolver

        resolver = get_resolver()
        names = {p.name for p in journal_urls.urlpatterns}
        self.assertEqual(len(names), len(journal_urls.urlpatterns), "journal URL names must be unique")
        found = set()
        for pattern in resolver.url_patterns:
            if str(pattern.pattern) == "journal/":
                found = {p.name for p in pattern.url_patterns}
        self.assertEqual(found, names, "a journal URL is not covered by journal.urls.urlpatterns")

    def check_closed(self, client, label, anonymous=False):
        for name, url, _ids in self.journal_urls():
            for method in ("get", "post"):
                resp = getattr(client, method)(url)
                where = f"{label} {method.upper()} {url}"
                self.assert_no_secret(body_of(resp), where)
                if resp.status_code == 200:
                    # The only page that may open for someone with no unlocked journal of their own: the lock and set-up page.
                    self.assertEqual(name, "journal_lock", where)  # the lock page, which only ever sets up or opens the user's own journal
                    self.assertFalse(anonymous, where)
                elif resp.status_code in (301, 302):
                    target = resp["Location"]
                    self.assertTrue("/login" in target or "/journal/lock/" in target, f"{where} redirects to {target}")
                else:
                    self.assertIn(resp.status_code, (401, 403, 404, 405), where)

    def test_anonymous_gets_login_or_refusal(self):
        self.check_closed(Client(), "anonymous", anonymous=True)
        resp = Client().get("/journal/today/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("login", resp["Location"])

    def test_admin_editor_reader_without_a_passcode(self):
        """Signed in but with no journal of their own, while the owner's journal is unlocked in another browser."""
        for user in (self.admin, self.editor, self.reader):
            client = Client()
            client.force_login(user)
            self.check_closed(client, user.username)

    def test_admin_editor_reader_with_their_own_unlocked_journal(self):
        """With their own passcode and unlock they still get 404 for every URL that names one of the owner's rows."""
        for user in (self.admin, self.editor, self.reader):
            lock.set_passcode(user, "their own passcode")
            client = Client()
            client.force_login(user)
            client.post("/journal/lock/", {"passcode": "their own passcode"})
            for name, url, uses_ids in self.journal_urls():
                if name in ("journal_day",):
                    uses_ids = False
                for method in ("get", "post"):
                    # Some URLs lock the journal (lock/now/) or count a wrong passcode (lock/): open it again before every request.
                    client.post("/journal/lock/", {"passcode": "their own passcode"})
                    resp = getattr(client, method)(url)
                    where = f"{user.username} {method.upper()} {url}"
                    self.assert_no_secret(body_of(resp), where)
                    if uses_ids:
                        self.assertIn(resp.status_code, (404, 405), where)
        self.assertTrue(Entry.objects.filter(pk=self.pks["entry"], in_bin=False).exists())
        self.assertTrue(LibraryItem.objects.filter(pk=self.pks["item"], in_bin=False).exists())
        self.assertTrue(Tag.objects.filter(pk=self.pks["tag"]).exists())

    def test_owner_data_is_unchanged_after_all_of_that(self):
        self.test_admin_editor_reader_with_their_own_unlocked_journal()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.body, "ZEBRAQUILLBODY")


class SecretsNeverLeave(IsolationBase):
    """(b) Journal words never appear in an Admin's screens, a backup file, or the other exports."""

    def admin_client(self):
        client = Client()
        client.force_login(self.admin)
        return client

    def test_admin_screens_do_not_contain_journal_words(self):
        client = self.admin_client()
        urls = ["/", "/users/", "/profiles/", "/settings/", "/settings/find/", "/backups/", reverse("home_figures")]
        urls += [f"/find/?q={word}" for word in SECRETS] + [f"/settings/find/?q={word}" for word in SECRETS]
        urls += ["/find/?q=journal", "/settings/find/?q=journal"]
        for url in urls:
            resp = client.get(url, follow=True)
            body = body_of(resp)
            if "?q=" in url:
                # A search page repeats what was typed (in the search box and in "0 results for ..."). That is the query, not a result, so
                # only those two echoes are removed. A secret anywhere else on the page, a result row included, still fails the check.
                query = url.split("?q=", 1)[1].encode()
                for echo in (b'value="' + query + b'"', b"&ldquo;" + query + b"&rdquo;"):
                    body = body.replace(echo, b"")
            self.assert_no_secret(body, url)

    def test_home_and_search_show_no_entry_count_or_text(self):
        body = body_of(self.client.get("/", follow=True)).decode()
        self.assert_no_secret(body.encode(), "owner Home")
        self.assert_no_secret(body_of(self.client.get("/find/?q=ZEBRAQUILL", follow=True)), "owner suite search")

    def test_the_settings_catalogue_has_only_the_access_entry(self):
        """Find-a-setting lists only the Admin's access tick and the Journal name (name only). No journal setting of the owner is listed."""
        from accounts import settings_catalogue

        with open(settings_catalogue.__file__, encoding="utf-8") as handle:
            lines = [line for line in handle.read().lower().splitlines() if "journal" in line]
        self.assertTrue(lines)
        for line in lines:
            self.assertTrue("can use the journal" in line or "journal diary private access" in line or "hides the journal" in line
                            or "private journal" in line or "journal name" in line or "rename journal diary" in line, line)
        other_lines = [line for line in lines if "journal name" not in line and "rename journal diary" not in line]
        for owner_setting in ("lock timeout", "opening screen", "library switch", "backup", "passcode"):
            self.assertFalse([line for line in other_lines if owner_setting in line], owner_setting)

    def test_backup_file_has_no_journal_table_and_no_secret_word(self):
        backup = services.create_backup("manual", self.admin)
        raw = bytes(backup.data)
        self.assert_no_secret(raw, "the stored backup bytes")
        text = gzip.decompress(raw)
        self.assert_no_secret(text, "the backup JSON")
        document = json.loads(text.decode("utf-8"))
        self.assertFalse([label for label in document["models"] if label.lower().startswith("journal.")])
        for name in (b"journal_settings", b"journal_entry", b"journal_tag", b"journal_library", b"journal_itemtag", b"journal_entryversion"):
            self.assertNotIn(name, text)
        self.assertNotIn(b"passcode_hash", text)

    def test_backup_download_and_list_pages(self):
        backup = services.create_backup("manual", self.admin)
        client = self.admin_client()
        download = client.get(reverse("backup_download", args=[backup.pk]))
        self.assertEqual(download.status_code, 200)
        data = body_of(download)
        self.assert_no_secret(data, "backup download")
        self.assert_no_secret(gzip.decompress(data), "backup download, unzipped")
        self.assert_no_secret(body_of(client.get(reverse("backup_list"))), "backups page")
        self.assert_no_secret(body_of(client.get(reverse("restore_upload"))), "restore page")
        self.assert_no_secret(body_of(client.get(reverse("restore_preview", args=[backup.pk]))), "restore preview")

    def test_other_exports_do_not_contain_journal_words(self):
        client = self.admin_client()
        names = ["export_download", "fees_backup_download", "fees_feebook_export", "fees_memos_export", "fees_outstanding_export"]
        for name in names:
            try:
                url = reverse(name)
            except NoReverseMatch:
                self.fail(f"{name} is no longer a URL name: update this list")
            self.assert_no_secret(body_of(client.get(url, follow=True)), name)

    def test_a_restore_neither_fails_nor_touches_the_journal(self):
        document = services.parse_backup(services.create_backup("manual", self.admin).data, MAX)
        services.restore_backup(document, self.admin)
        self.assertTrue(Entry.objects.filter(pk=self.pks["entry"], owner=self.user).exists())
        self.assertEqual(Entry.objects.get(pk=self.pks["entry"]).body, "ZEBRAQUILLBODY")
        self.assertTrue(JournalSettings.objects.filter(owner=self.user).exists())
        self.assertEqual(LibraryItem.objects.get(pk=self.pks["item"]).title, "ZEBRAQUILLCLAUSE")

    def test_deleting_a_journal_owner_in_the_users_screen_keeps_the_journal(self):
        client = self.admin_client()
        client.post(reverse("user_delete", args=[self.user.pk]))
        self.assertTrue(Entry.objects.filter(pk=self.pks["entry"]).exists())
        from accounts import user_trash

        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.deleted_at)
        self.assertEqual(user_trash.purge_expired_users(), None)
        self.assertTrue(Entry.objects.filter(pk=self.pks["entry"]).exists())


class NotInTheGenericTools(SimpleTestCase):
    """(c) No journal model is in the backup registry or a profile model list, and the system check says so."""

    def test_registry_has_no_journal_model(self):
        self.assertFalse([label for label in registry.BACKUP_MODELS if label.lower().startswith("journal.")])
        self.assertFalse([label for label in registry.OPTIONAL_MODELS if label.lower().startswith("journal.")])
        self.assertFalse([m for m in registry.get_models() if m._meta.app_label == "journal"])
        for labels in registry.PROGRAM_PROFILE_MODELS.values():
            self.assertFalse([label for label in labels if label.lower().startswith("journal.")])
        for program in programs.PROGRAMS.values():
            self.assertFalse([label for label in program.profile_models() if label.lower().startswith("journal.")])
        self.assertEqual(checks.journal_labels_in_generic_tools(), [])
        self.assertEqual(checks.journal_not_in_generic_tools(None), [])

    def test_the_check_fails_when_a_journal_model_is_added(self):
        from unittest import mock

        with mock.patch.object(registry, "BACKUP_MODELS", [*registry.BACKUP_MODELS, "journal.Entry"]):
            errors = checks.journal_not_in_generic_tools(None)
        self.assertEqual([e.id for e in errors], ["journal.E001"])

    def test_no_django_admin(self):
        self.assertFalse(apps.is_installed("django.contrib.admin"))


class PasscodeIsNotAdminBusiness(IsolationBase):
    """(d) An Admin cannot see or reset another user's journal passcode, and resetting a password does not touch it."""

    def test_user_form_has_only_the_access_tick(self):
        """The Admin's only Journal control is the "Can use the Journal" tick; nothing about the passcode or any content."""
        form = UserEditForm(instance=self.user, editing_user=self.admin)
        for field in form.fields:
            self.assertNotIn("passcode", field.lower())
            if "journal" in field.lower():
                self.assertEqual(field, "journal_enabled")

    def test_user_screens_do_not_mention_the_passcode(self):
        client = Client()
        client.force_login(self.admin)
        for url in ("/users/", reverse("user_edit", args=[self.user.pk]), reverse("user_delete", args=[self.user.pk])):
            text = body_of(client.get(url)).decode().lower()
            self.assertNotIn("passcode", text, url)
            self.assertNotIn(JournalSettings.objects.get(owner=self.user).passcode_hash.lower(), text, url)

    def test_admin_password_reset_leaves_the_passcode_alone(self):
        before = JournalSettings.objects.get(owner=self.user).passcode_hash
        client = Client()
        client.force_login(self.admin)
        new_password = "Brand-new-pw-4471-xyz"
        resp = client.post(reverse("user_edit", args=[self.user.pk]),
                           {"username": self.user.username, "email": "", "is_active": "on", "new_password": new_password})
        self.assertEqual(resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password), "the Admin's reset did not run, so this test proved nothing")
        self.assertEqual(JournalSettings.objects.get(owner=self.user).passcode_hash, before)
        self.assertEqual(lock.check_passcode(self.user, PASSCODE)[0], lock.OK)

    def test_no_journal_url_lets_another_user_set_a_passcode(self):
        before = JournalSettings.objects.get(owner=self.user).passcode_hash
        client = Client()
        client.force_login(self.admin)
        for url in ("/journal/settings/lock/", "/journal/lock/"):
            client.post(url, {"passcode": "hijack passcode", "again": "hijack passcode", "new_passcode": "hijack passcode"})
        self.assertEqual(JournalSettings.objects.get(owner=self.user).passcode_hash, before)


class EveryModelIsAccountedFor(SimpleTestCase):
    """(e) A new journal model fails this test until it is added to ALLOWED_MODELS (and these tests are extended for it)."""

    def test_models_match_the_allow_list(self):
        names = {m.__name__ for m in apps.get_app_config("journal").get_models()}
        self.assertEqual(names, set(ALLOWED_MODELS), "A journal model was added or removed: update ALLOWED_MODELS and extend the isolation tests.")

    def test_every_model_with_an_owner_column_is_owner_scoped_on_delete(self):
        from django.db.models import PROTECT

        for model in apps.get_app_config("journal").get_models():
            for field in model._meta.get_fields():
                if field.name == "owner":
                    self.assertIs(field.remote_field.on_delete, PROTECT, model.__name__)
