"""Version history housekeeping: thinning by age tiers, the owner's switch, the nightly command, and deleting old versions."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.urls import reverse

from journal import entries as svc
from journal import library
from journal.models import EntryVersion

from .base import JTestCase, at

NOW = at(2026, 12, 17, 12)


def make_item(user, body="Body text"):
    item, _ = library.save_item(user, {"title": "Clause", "body": body, "location": "", "tags": None, "folder": ""}, now=NOW)
    return item


class Versions(JTestCase):
    """Helpers: an entry whose versions are written directly at chosen ages."""

    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(title="T", body="now", now=NOW)

    def add(self, obj, days, hours=0, frozen=False):
        link = {"item": obj} if hasattr(obj, "folder") else {"entry": obj}
        return EntryVersion.objects.create(saved_at=NOW - timedelta(days=days, hours=hours), title="t", body="b%s-%s" % (days, hours), frozen=frozen, **link)

    def kept(self, obj):
        return set(obj.versions.values_list("pk", flat=True))


class Thinning(Versions):
    def test_everything_in_the_last_seven_days_is_kept(self):
        made = [self.add(self.entry, 1, h) for h in range(5)] + [self.add(self.entry, 6, 3)]
        svc.thin_versions(self.entry, NOW)
        self.assertTrue({v.pk for v in made} <= self.kept(self.entry))

    def test_one_a_day_between_a_week_and_a_month_and_the_last_of_the_day_wins(self):
        early, late = self.add(self.entry, 10, 5), self.add(self.entry, 10, 1)
        other_day = self.add(self.entry, 12)
        svc.thin_versions(self.entry, NOW)
        kept = self.kept(self.entry)
        self.assertIn(late.pk, kept)
        self.assertNotIn(early.pk, kept)
        self.assertIn(other_day.pk, kept)

    def test_one_a_week_between_a_month_and_a_year(self):
        # 2026-12-17 is a Thursday; days 40 and 41 are Sat 7 Nov and Fri 6 Nov (same ISO week), day 47 is Sat 31 Oct (the week before).
        a, b, c = self.add(self.entry, 40), self.add(self.entry, 41), self.add(self.entry, 47)
        svc.thin_versions(self.entry, NOW)
        kept = self.kept(self.entry)
        self.assertIn(a.pk, kept)
        self.assertNotIn(b.pk, kept)
        self.assertIn(c.pk, kept)

    def test_one_a_month_beyond_a_year(self):
        a, b, c = self.add(self.entry, 400), self.add(self.entry, 401), self.add(self.entry, 440)
        svc.thin_versions(self.entry, NOW)
        kept = self.kept(self.entry)
        self.assertIn(a.pk, kept)
        self.assertNotIn(b.pk, kept)
        self.assertIn(c.pk, kept)

    def test_frozen_versions_and_the_newest_are_always_kept(self):
        frozen = [self.add(self.entry, 10, 5, frozen=True), self.add(self.entry, 10, 4, frozen=True)]
        ordinary = self.add(self.entry, 10, 3)
        latest = self.entry.versions.order_by("-saved_at").first()
        svc.thin_versions(self.entry, NOW + timedelta(days=500))
        kept = self.kept(self.entry)
        self.assertTrue({f.pk for f in frozen} <= kept)
        self.assertIn(latest.pk, kept)
        self.assertIn(ordinary.pk, kept)

    def test_plan_thinning_reports_the_ids_without_touching_rows(self):
        rows = [(1, NOW - timedelta(days=10, hours=5), False), (2, NOW - timedelta(days=10, hours=1), False), (3, NOW, False)]
        self.assertEqual(svc.plan_thinning(rows, NOW), [1])

    def test_cap_still_applies_to_recent_versions(self):
        for i in range(svc.MAX_VERSIONS + 20):
            EntryVersion.objects.create(entry=self.entry, saved_at=NOW - timedelta(minutes=i + 1), title="t", body=str(i))
        svc.prune_versions(self.entry, NOW)
        self.assertEqual(self.entry.versions.count(), svc.MAX_VERSIONS)

    def test_saving_thins_old_versions(self):
        old = [self.add(self.entry, 10, 5), self.add(self.entry, 10, 1)]
        svc.save(self.user, {"title": "T", "body": "newer text"}, entry=self.entry, now=NOW + timedelta(hours=1))
        kept = self.kept(self.entry)
        self.assertNotIn(old[0].pk, kept)
        self.assertIn(old[1].pk, kept)

    def test_switch_off_skips_thinning_when_saving_and_nightly(self):
        row = self.user.journal_settings
        row.thin_versions = False
        row.save()
        old = [self.add(self.entry, 10, 5), self.add(self.entry, 10, 1)]
        svc.save(self.user, {"title": "T", "body": "newer text"}, entry=self.entry, now=NOW + timedelta(hours=1))
        self.assertEqual(svc.thin_all(NOW + timedelta(hours=1)), 0)
        self.assertTrue({v.pk for v in old} <= self.kept(self.entry))

    def test_library_items_are_thinned_too(self):
        item = make_item(self.user)
        a, b = self.add(item, 10, 5), self.add(item, 10, 1)
        self.assertEqual(svc.thin_all(NOW), 1)
        self.assertNotIn(a.pk, self.kept(item))
        self.assertIn(b.pk, self.kept(item))

    def test_thin_all_covers_every_owner_and_only_those_with_it_on(self):
        theirs = self.make_entry(user=self.other, title="x", body="y", now=NOW)
        self.add(theirs, 10, 5), self.add(theirs, 10, 1)
        self.add(self.entry, 10, 5), self.add(self.entry, 10, 1)
        row = self.other.journal_settings
        row.thin_versions = False
        row.save()
        self.assertEqual(svc.thin_all(NOW), 1)
        self.assertEqual(theirs.versions.count(), 3)

    def test_command_runs(self):
        self.add(self.entry, 10, 5), self.add(self.entry, 10, 1)
        out = StringIO()
        call_command("journal_thin_versions", stdout=out)
        self.assertIn("1 thinned out", out.getvalue())

    def test_setting_is_on_by_default_and_saved_from_the_page(self):
        self.assertTrue(self.user.journal_settings.thin_versions)
        self.client.post(reverse("journal_settings"), {"thin_versions": "0"})
        self.user.journal_settings.refresh_from_db()
        self.assertFalse(self.user.journal_settings.thin_versions)


class Deleting(Versions):
    def setUp(self):
        super().setUp()
        self.v1, self.v2, self.v3 = self.add(self.entry, 100), self.add(self.entry, 40), self.add(self.entry, 3)
        self.frozen = self.add(self.entry, 200, frozen=True)
        self.current = self.entry.versions.order_by("-saved_at", "-id").first()

    def url(self, version, name="journal_version_delete"):
        return reverse(name, args=[self.entry.pk, version.pk])

    def test_get_asks_and_deletes_nothing(self):
        page = self.client.get(self.url(self.v1))
        self.assertContains(page, "Delete this version?")
        self.assertIn(self.v1.pk, self.kept(self.entry))

    def test_post_deletes_one(self):
        self.assertEqual(self.client.post(self.url(self.v1)).status_code, 302)
        kept = self.kept(self.entry)
        self.assertNotIn(self.v1.pk, kept)
        self.assertIn(self.v2.pk, kept)

    def test_a_frozen_version_can_be_deleted_one_by_one(self):
        self.client.post(self.url(self.frozen))
        self.assertNotIn(self.frozen.pk, self.kept(self.entry))

    def test_the_current_version_is_never_deleted(self):
        self.assertEqual(self.client.post(self.url(self.current)).status_code, 404)
        self.assertEqual(self.client.get(self.url(self.current)).status_code, 404)
        self.assertIn(self.current.pk, self.kept(self.entry))

    def test_other_user_gets_404_and_nothing_is_deleted(self):
        other = self.client_for(self.other)
        self.assertEqual(other.post(self.url(self.v1)).status_code, 404)
        self.assertEqual(other.get(reverse("journal_versions_delete_older", args=[self.entry.pk]) + "?older=all").status_code, 404)
        self.assertEqual(other.post(reverse("journal_versions_delete_older", args=[self.entry.pk]), {"older": "all"}).status_code, 404)
        self.assertIn(self.v1.pk, self.kept(self.entry))

    def test_post_needs_a_csrf_token(self):
        from django.test import Client

        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        strict.post("/journal/lock/", {"passcode": "correct horse"})
        self.assertEqual(strict.post(self.url(self.v1)).status_code, 403)
        self.assertIn(self.v1.pk, self.kept(self.entry))

    def test_a_version_of_another_entry_is_a_404(self):
        second = self.make_entry(day=svc.today() - timedelta(days=3), title="u", body="v", now=NOW)
        foreign = self.add(second, 50)
        self.assertEqual(self.client.post(self.url(foreign)).status_code, 404)

    def older(self, choice, post=True):
        url = reverse("journal_versions_delete_older", args=[self.entry.pk])
        return self.client.post(url, {"older": choice}) if post else self.client.get(url, {"older": choice})

    def test_older_than_30_days_keeps_frozen_and_newer(self):
        # svc.today() is the real date, so versions are aged against the real clock here.
        EntryVersion.objects.filter(entry=self.entry).update(saved_at=svc.timezone.now())
        now = svc.timezone.now()
        for pk, days in ((self.v1.pk, 100), (self.v2.pk, 40), (self.v3.pk, 3), (self.frozen.pk, 200)):
            EntryVersion.objects.filter(pk=pk).update(saved_at=now - timedelta(days=days))
        self.current = self.entry.versions.order_by("-saved_at", "-id").first()
        self.older("30")
        kept = self.kept(self.entry)
        self.assertNotIn(self.v1.pk, kept)
        self.assertNotIn(self.v2.pk, kept)
        self.assertIn(self.v3.pk, kept)
        self.assertIn(self.frozen.pk, kept)
        self.assertIn(self.current.pk, kept)

    def test_all_but_the_current_removes_frozen_too(self):
        self.older("all")
        self.assertEqual(self.kept(self.entry), {self.current.pk})

    def test_get_shows_the_count_and_deletes_nothing(self):
        before = self.kept(self.entry)
        page = self.older("all", post=False)
        self.assertContains(page, "<b>%d</b> versions" % (len(before) - 1))
        self.assertEqual(self.kept(self.entry), before)

    def test_unknown_choice_is_a_404(self):
        self.assertEqual(self.older("7", post=False).status_code, 404)
        self.assertEqual(self.older("7").status_code, 404)

    def test_versions_page_has_the_buttons(self):
        page = self.client.get(reverse("journal_versions", args=[self.entry.pk]) + "?v=%d" % self.v1.pk)
        self.assertContains(page, "Delete this version")
        self.assertContains(page, "?older=365")

    def test_library_items_delete_too(self):
        item = make_item(self.user)
        old = self.add(item, 50)
        current = item.versions.order_by("-saved_at", "-id").first()
        self.assertEqual(self.client.get(reverse("journal_library_version_delete", args=[item.pk, old.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("journal_library_version_delete", args=[item.pk, current.pk])).status_code, 404)
        self.client.post(reverse("journal_library_versions_delete_older", args=[item.pk]), {"older": "all"})
        self.assertEqual(self.kept(item), {current.pk})
        other = self.client_for(self.other)
        self.assertEqual(other.post(reverse("journal_library_versions_delete_older", args=[item.pk]), {"older": "all"}).status_code, 404)


class Figures(Versions):
    def test_storage_figures_count_title_and_body(self):
        EntryVersion.objects.all().delete()
        EntryVersion.objects.create(entry=self.entry, saved_at=NOW, title="abc", body="defgh")
        self.assertEqual(svc.storage_figures(self.user), (1, 8))
        self.assertEqual(svc.storage_figures(self.other), (0, 0))
