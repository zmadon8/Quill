import json
from datetime import date

from django.apps import apps
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from accounts import programs
from accounts.suite import DEFAULT_NAMES
from backups import registry
from journal import home
from journal.models import Entry, JournalSettings, Tag
from journal.tests.base import JTestCase, make_user


class Isolation(JTestCase):
    def setUp(self):
        super().setUp()
        self.theirs = self.make_entry(user=self.other, day=date(2026, 3, 1), title="Their title", body="their private words", tags=["theirtag"])
        self.their_tag = Tag.objects.get(owner=self.other)

    def test_other_users_entry_is_404_for_every_view(self):
        pk = self.theirs.pk
        for name in ("journal_entry", "journal_entry_bin", "journal_versions"):
            self.assertEqual(self.client.get(reverse(name, args=[pk])).status_code, 404, name)
        version = self.theirs.versions.get()
        self.assertEqual(self.client.post(reverse("journal_version_restore", args=[pk, version.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("journal_entry_bin", args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("journal_bin_restore", args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("journal_bin_delete", args=[pk])).status_code, 404)
        self.assertTrue(Entry.objects.filter(pk=pk, in_bin=False).exists())

    def test_autosave_cannot_write_to_another_users_entry(self):
        resp = self.client.post(reverse("journal_autosave"), json.dumps({"id": self.theirs.pk, "date": "2026-03-01", "body": "overwritten"}),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 404)
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.body, "their private words")

    def test_other_users_tag_is_404(self):
        for name in ("journal_tag_rename", "journal_tag_merge", "journal_tag_delete"):
            self.assertEqual(self.client.post(reverse(name, args=[self.their_tag.pk]), {"name": "x", "into": self.their_tag.pk}).status_code, 404, name)
        self.assertTrue(Tag.objects.filter(pk=self.their_tag.pk).exists())

    def test_listings_never_include_other_owners(self):
        mine = self.make_entry(day=date(2026, 3, 1), body="my words")
        for name in ("journal_timeline", "journal_calendar", "journal_tags", "journal_bin", "journal_today"):
            body = self.client.get(reverse(name) + ("?y=2026&m=3" if name == "journal_calendar" else "")).content.decode()
            self.assertNotIn("their private words", body, name)
            self.assertNotIn("Their title", body, name)
            self.assertNotIn("theirtag", body, name)
        self.assertContains(self.client.get(reverse("journal_timeline")), "my words")
        self.assertEqual([e.pk for e in Entry.objects.filter(owner=self.user)], [mine.pk])
        self.assertEqual(self.client.get(reverse("journal_suggest_tags") + "?q=their").json()["tags"], [])

    def test_admin_gets_no_access_to_a_users_journal(self):
        from journal import lock

        admin = make_user("boss", admin=True)
        client = self.client_for_admin(admin)
        # An Admin still needs their own passcode: they cannot open the lock with someone else's. Until then every page is the lock page.
        self.assertContains(client.post("/journal/lock/", {"passcode": "anything"}), "Choose a passcode")
        self.assertEqual(client.get(reverse("journal_entry", args=[self.theirs.pk])).status_code, 302)
        # With their own passcode and unlocked, someone else's entry is a 404, and their lists hold nothing of it.
        lock.set_passcode(admin, "boss passcode")
        client.post("/journal/lock/", {"passcode": "boss passcode"})
        self.assertEqual(client.get(reverse("journal_entry", args=[self.theirs.pk])).status_code, 404)
        self.assertNotContains(client.get(reverse("journal_timeline")), "their private words")
        # An Admin who has not been granted the Journal gets 404 on every page.
        type(admin).objects.filter(pk=admin.pk).update(journal_enabled=False)
        self.assertEqual(client.get(reverse("journal_entry", args=[self.theirs.pk])).status_code, 404)
        self.assertEqual(client.get(reverse("journal_timeline")).status_code, 404)

    def client_for_admin(self, admin):
        from django.test import Client

        client = Client()
        client.force_login(admin)
        return client

    def test_admin_with_own_passcode_still_sees_only_their_own(self):
        from journal import lock

        admin = make_user("boss", admin=True)
        lock.set_passcode(admin, "boss passcode")
        client = self.client_for_admin(admin)
        client.post("/journal/lock/", {"passcode": "boss passcode"})
        self.assertEqual(client.get(reverse("journal_entry", args=[self.theirs.pk])).status_code, 404)
        self.assertNotContains(client.get(reverse("journal_search") + "?q=private"), "their private")

    def test_settings_row_is_per_user(self):
        self.assertEqual(JournalSettings.objects.count(), 2)
        self.assertNotEqual(*[r.passcode_hash for r in JournalSettings.objects.all()])


class NotReachableFromAdminTools(SimpleTestCase):
    def test_not_in_the_backup_registry(self):
        labels = [label for label in registry.BACKUP_MODELS]
        self.assertFalse([label for label in labels if label.lower().startswith("journal.")])
        self.assertFalse([m for m in registry.get_models() if m._meta.app_label == "journal"])

    def test_not_a_registered_program(self):
        self.assertNotIn("journal", programs.program_keys())
        for program in programs.PROGRAMS.values():
            self.assertFalse([label for label in program.profile_models() if label.lower().startswith("journal.")])

    def test_no_journal_model_is_registered_with_a_django_admin(self):
        self.assertFalse(apps.is_installed("django.contrib.admin"))

    def test_rename_exposes_only_the_display_name(self):
        """The Journal is renameable like other modules, but the SuiteName row holds only a display string."""
        from accounts.models import SuiteName

        self.assertEqual(DEFAULT_NAMES["journal"], "Journal")
        self.assertEqual({f.name for f in SuiteName._meta.get_fields()}, {"id", "key", "display_name", "created_at", "updated_at"})
        self.assertFalse([f.name for f in SuiteName._meta.get_fields() if f.is_relation])

    def test_models_have_no_profile_column(self):
        for model in apps.get_app_config("journal").get_models():
            self.assertNotIn("profile", [f.name for f in model._meta.get_fields()])


class HomeCard(JTestCase):
    def request(self, client=None):
        from django.test import RequestFactory

        request = RequestFactory().get("/")
        request.user = self.user
        request.session = (client or self.client).session
        return request

    def test_card_shows_only_name_and_state(self):
        self.make_entry(body="very private text", title="very private title", tags=["private"])
        card = home.card(self.request())
        self.assertEqual(set(card), {"name", "url", "state"})
        self.assertEqual(card["name"], "Journal")
        self.assertEqual(card["state"], "Open")
        self.assertNotIn("private", json.dumps(card))

    def test_locked_state(self):
        self.client.post("/journal/lock/now/")
        self.assertEqual(home.card(self.request())["state"], "Locked")

    def test_card_is_hidden_when_switched_off(self):
        with override_settings(JOURNAL_ENABLED=False):
            self.assertIsNone(home.card(self.request()))

    def test_home_figures_do_not_mention_the_journal(self):
        from accounts import home_cards

        self.assertNotIn("journal", home_cards.DEFAULT_METRICS)


class AccountRemoval(JTestCase):
    def test_a_journal_owner_is_not_purged_with_deleted_users(self):
        from datetime import timedelta

        from django.utils import timezone

        from accounts import user_trash

        self.user.deleted_at = timezone.now() - timedelta(days=400)
        self.user.is_active = False
        self.user.save()
        self.assertEqual(list(user_trash.expired_users().filter(journal_settings__isnull=True)), [])
        self.assertEqual(user_trash.expired_users().count(), 1)
