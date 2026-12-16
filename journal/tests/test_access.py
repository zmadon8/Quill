"""Admin-granted Journal access: off by default, one tick per user, never shows content to the Admin, revoking keeps the journal."""
from datetime import date

from django.test import Client, RequestFactory
from django.urls import reverse

from accounts.models import User
from journal import home
from journal import urls as journal_urls
from journal.models import Entry, JournalSettings
from journal.tests.base import JTestCase, make_user
from journal.tests.test_isolation import sample_kwargs


def _urls(pks):
    out = []
    for pattern in journal_urls.urlpatterns:
        out.append((pattern.name, reverse(pattern.name, kwargs=sample_kwargs(pattern, pks))))
    return out


class Granting(JTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", admin=True, journal=False)
        self.admin_client = Client()
        self.admin_client.force_login(self.admin)

    def test_default_is_off(self):
        self.assertFalse(User.objects.create_user(username="fresh", password="pw-for-tests-1").journal_enabled)
        self.assertFalse(User._meta.get_field("journal_enabled").default)

    def test_admin_ticks_it_when_adding_and_editing(self):
        resp = self.admin_client.get(reverse("user_create"))
        self.assertContains(resp, "Can use the Journal")
        target = make_user("newbie", journal=False)
        url = reverse("user_edit", args=[target.pk])
        self.assertContains(self.admin_client.get(url), "Can use the Journal")
        self.admin_client.post(url, {"username": "newbie", "is_active": "on", "journal_enabled": "on"})
        target.refresh_from_db()
        self.assertTrue(target.journal_enabled)
        self.admin_client.post(url, {"username": "newbie", "is_active": "on"})
        target.refresh_from_db()
        self.assertFalse(target.journal_enabled)


class Blocked(JTestCase):
    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(day=date(2026, 3, 1), title="Kept title", body="kept words", tags=["kept"])

    def revoke(self):
        User.objects.filter(pk=self.user.pk).update(journal_enabled=False)

    def card(self):
        request = RequestFactory().get("/")
        request.user = User.objects.get(pk=self.user.pk)
        request.session = self.client.session
        return home.card(request)

    def test_granted_user_has_the_card(self):
        self.assertEqual(self.card()["name"], "Journal")

    def test_revoked_user_has_no_card_and_a_404_on_every_journal_url(self):
        self.revoke()
        self.assertIsNone(self.card())
        pks = {"entry": self.entry.pk, "tag": 1, "folder": 1, "item": 1, "entry_version": 1, "item_version": 1}
        for name, url in _urls(pks):
            for method in ("get", "post"):
                resp = getattr(self.client, method)(url)
                self.assertEqual(resp.status_code, 404, f"{method.upper()} {url}")
        self.assertNotContains(self.client.get("/", follow=True), reverse("journal_landing"))

    def test_ungranted_user_cannot_even_reach_the_lock_page_or_search(self):
        self.revoke()
        self.assertEqual(self.client.get("/journal/lock/").status_code, 404)
        self.assertEqual(self.client.get("/journal/search/?q=kept").status_code, 404)
        self.assertEqual(self.client.get("/journal/api/ping/").status_code, 404)

    def test_revoking_keeps_the_journal_and_granting_again_restores_it(self):
        self.revoke()
        self.assertTrue(Entry.objects.filter(pk=self.entry.pk, owner=self.user).exists())
        self.assertTrue(JournalSettings.objects.filter(owner=self.user).exists())
        User.objects.filter(pk=self.user.pk).update(journal_enabled=True)
        client = self.client_for(User.objects.get(pk=self.user.pk))
        self.assertContains(client.get(reverse("journal_entry", args=[self.entry.pk])), "kept words")

    def test_never_granted_user_with_no_journal_is_blocked(self):
        stranger = make_user("stranger", journal=False)
        client = Client()
        client.force_login(stranger)
        self.assertEqual(client.get("/journal/").status_code, 404)
        self.assertEqual(client.get("/journal/lock/").status_code, 404)
        self.assertFalse(JournalSettings.objects.filter(owner=stranger).exists())


class AdminSeesNothing(JTestCase):
    def test_granted_admin_sees_only_their_own_journal(self):
        mine = make_user("boss", admin=True)
        lock_code = "admin own code"
        from journal import lock

        lock.set_passcode(mine, lock_code)
        theirs = self.make_entry(day=date(2026, 3, 1), body="owner private words")
        client = Client()
        client.force_login(mine)
        client.post("/journal/lock/", {"passcode": lock_code})
        self.assertEqual(client.get(reverse("journal_entry", args=[theirs.pk])).status_code, 404)
        self.assertNotContains(client.get("/journal/search/?q=private"), "owner private words")
        self.assertNotContains(client.get(reverse("user_edit", args=[self.user.pk])), "owner private words")
