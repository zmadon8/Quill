import json
from datetime import date, timedelta

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from journal import entries as svc
from journal import search
from journal.models import Entry, EntryVersion
from journal.tests.base import JTestCase, at


class Autosave(JTestCase):
    def post(self, payload, client=None):
        return (client or self.client).post(reverse("journal_autosave"), json.dumps(payload), content_type="application/json")

    def test_opening_today_creates_nothing(self):
        self.assertEqual(self.client.get(reverse("journal_today")).status_code, 200)
        self.assertEqual(Entry.objects.count(), 0)

    def test_first_autosave_creates_then_updates_the_same_row(self):
        day = svc.today().isoformat()
        first = self.post({"date": day, "title": "", "body": "Hello", "location": "", "tags": []}).json()
        self.assertTrue(first["created"])
        again = self.post({"id": first["id"], "date": day, "title": "T", "body": "Hello world", "location": "Pune", "tags": ["a", "b"]}).json()
        self.assertFalse(again["created"])
        self.assertEqual(Entry.objects.count(), 1)
        entry = Entry.objects.get()
        self.assertEqual((entry.title, entry.body, entry.location), ("T", "Hello world", "Pune"))
        self.assertEqual(sorted(t.name for t in entry.tags.all()), ["a", "b"])

    def test_autosave_without_id_uses_the_days_existing_entry(self):
        day = svc.today().isoformat()
        self.post({"date": day, "body": "one"})
        self.post({"date": day, "body": "two"})
        self.assertEqual(Entry.objects.count(), 1)
        self.assertEqual(Entry.objects.get().body, "two")

    def test_stale_save_is_refused_and_its_text_kept_as_a_version(self):
        day = svc.today().isoformat()
        first = self.post({"date": day, "body": "from the phone", "base": 0}).json()
        # A laptop tab that opened the same entry earlier (base older than the stored row) is refused.
        stale = self.post({"id": first["id"], "date": day, "body": "from a stale laptop tab", "base": first["changed_ms"] - 1000})
        self.assertEqual(stale.status_code, 409)
        self.assertTrue(stale.json()["conflict"])
        entry = Entry.objects.get()
        self.assertEqual(entry.body, "from the phone")
        bodies = [v.body for v in entry.versions.all()]
        self.assertIn("from the phone", bodies)
        self.assertIn("from a stale laptop tab", bodies)
        self.assertTrue(entry.versions.get(body="from a stale laptop tab").frozen)
        # With the current revision the save goes through.
        ok = self.post({"id": first["id"], "date": day, "body": "edited", "base": first["changed_ms"]})
        self.assertEqual(ok.status_code, 200)

    def test_page_opened_empty_does_not_overwrite_the_days_entry(self):
        day = svc.today().isoformat()
        self.post({"date": day, "body": "written on the phone"})
        resp = self.post({"date": day, "body": "laptop", "base": 0})
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(Entry.objects.get().body, "written on the phone")

    def test_retry_after_a_lost_reply_is_not_a_conflict(self):
        day = svc.today().isoformat()
        self.post({"date": day, "body": "same text", "base": 0})  # committed, reply lost
        retry = self.post({"date": day, "body": "same text", "base": 0})  # first save again: no id, old base
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(Entry.objects.count(), 1)
        saved = self.post({"id": retry.json()["id"], "date": day, "body": "same text", "base": 0})  # an update retried with the old base
        self.assertEqual(saved.status_code, 200)
        self.assertGreater(saved.json()["changed_ms"], 0)

    def test_a_draft_written_on_an_old_revision_is_refused_after_a_newer_save(self):
        day = svc.today().isoformat()
        first = self.post({"date": day, "body": "v1", "base": 0}).json()
        self.post({"id": first["id"], "date": day, "body": "phone v2", "base": first["changed_ms"]})
        # A draft restored with its own (old) base is refused and keeps its text; the phone text stays.
        draft = self.post({"id": first["id"], "date": day, "body": "laptop draft", "base": first["changed_ms"] - 1000})
        self.assertEqual(draft.status_code, 409)
        self.assertEqual(Entry.objects.get().body, "phone v2")
        self.assertTrue(Entry.objects.get().versions.filter(body="laptop draft", frozen=True).exists())

    def test_a_second_stale_save_after_the_first_is_refused_too(self):
        day = svc.today().isoformat()
        first = self.post({"date": day, "body": "phone", "base": 0}).json()
        stale = first["changed_ms"] - 1000
        self.assertEqual(self.post({"id": first["id"], "date": day, "body": "laptop one", "base": stale}).status_code, 409)
        self.assertEqual(self.post({"id": first["id"], "date": day, "body": "laptop two", "base": stale}).status_code, 409)
        self.assertEqual(Entry.objects.get().body, "phone")

    def test_bad_base_is_a_400(self):
        day = svc.today().isoformat()
        self.assertEqual(self.post({"date": day, "body": "x", "base": "soon"}).status_code, 400)
        self.assertEqual(self.post({"date": day, "body": "x", "base": [1]}).status_code, 400)

    def test_bad_date_and_bad_json(self):
        self.assertEqual(self.post({"date": "2026-02-30", "body": "x"}).status_code, 400)
        resp = self.client.post(reverse("journal_autosave"), "nope", content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_autosave_needs_post(self):
        self.assertEqual(self.client.get(reverse("journal_autosave")).status_code, 405)

    def test_open_entry_page_shows_text(self):
        entry = self.make_entry(title="My title", body="Some **bold** words")
        page = self.client.get(reverse("journal_entry", args=[entry.pk]))
        self.assertContains(page, "My title")
        self.assertContains(page, "Some **bold** words")


class OnePerDay(JTestCase):
    def test_one_entry_per_day_by_default(self):
        day = date(2026, 12, 16)
        a = self.make_entry(day=day, body="a")
        b = self.make_entry(day=day, body="b")
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(Entry.objects.filter(entry_date=day).count(), 1)

    def test_second_entry_has_its_own_sequence_and_time(self):
        day = date(2026, 12, 16)
        a = self.make_entry(day=day, body="a", now=at(2026, 12, 16, 8))
        b = self.make_entry(day=day, body="b", new=True, now=at(2026, 12, 16, 20))
        self.assertNotEqual(a.pk, b.pk)
        self.assertEqual((a.sequence, b.sequence), (1, 2))
        self.assertLess(a.created_at, b.created_at)
        self.assertEqual([e.pk for e in svc.entries_on(self.user, day)], [a.pk, b.pk])

    def test_second_entry_page_is_blank_and_creates_nothing(self):
        day = date(2026, 12, 16)
        self.make_entry(day=day, body="a")
        page = self.client.get(reverse("journal_second") + "?date=2026-12-16")
        self.assertContains(page, "Entry 2 of 2")
        self.assertEqual(Entry.objects.count(), 1)

    def test_new_start_goes_to_a_blank_day_or_a_second_entry(self):
        empty = self.client.get(reverse("journal_new_start") + "?date=2026-01-05")
        self.assertEqual(empty["Location"], reverse("journal_day", args=[date(2026, 1, 5)]))
        self.make_entry(day=date(2026, 1, 5), body="x")
        taken = self.client.get(reverse("journal_new_start") + "?date=2026-01-05")
        self.assertIn(reverse("journal_second"), taken["Location"])

    def test_changing_the_date_moves_the_entry(self):
        entry = self.make_entry(day=date(2026, 5, 1), body="x")
        svc.save(self.user, {"title": "", "body": "x", "location": "", "tags": None}, entry=entry, day=date(2026, 5, 2))
        entry.refresh_from_db()
        self.assertEqual(entry.entry_date, date(2026, 5, 2))


class Versions(JTestCase):
    def test_typing_in_one_sitting_is_one_version(self):
        entry = self.make_entry(body="a", now=at(2026, 1, 1, 9, 0))
        for i, text in enumerate(["ab", "abc", "abcd"], 1):
            svc.save(self.user, {"title": "", "body": text, "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 9, i))
        self.assertEqual(entry.versions.count(), 1)
        self.assertEqual(entry.versions.get().body, "abcd")

    def test_a_pause_starts_a_new_version(self):
        entry = self.make_entry(body="a", now=at(2026, 1, 1, 9, 0))
        svc.save(self.user, {"title": "", "body": "b", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 10, 0))
        self.assertEqual(entry.versions.count(), 2)

    def test_at_least_thirty_versions_are_kept(self):
        entry = self.make_entry(body="v0", now=at(2026, 1, 1, 0, 0))
        for i in range(1, 45):
            svc.save(self.user, {"title": "", "body": f"v{i}", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 0, 0) + timedelta(hours=i))
        self.assertEqual(entry.versions.count(), 45)
        self.assertGreaterEqual(entry.versions.count(), 30)

    def test_old_versions_are_pruned_beyond_the_limit(self):
        entry = self.make_entry(body="v0", now=at(2026, 1, 1, 0, 0))
        for i in range(1, svc.MAX_VERSIONS + 10):
            svc.save(self.user, {"title": "", "body": f"v{i}", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 0, 0) + timedelta(hours=i))
        self.assertEqual(entry.versions.count(), svc.MAX_VERSIONS)
        self.assertEqual(svc.versions(entry)[0].body, f"v{svc.MAX_VERSIONS + 9}")

    def test_restore_makes_a_new_version_and_keeps_later_ones(self):
        entry = self.make_entry(body="first", now=at(2026, 1, 1, 9))
        svc.save(self.user, {"title": "", "body": "second", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 12))
        svc.save(self.user, {"title": "", "body": "third", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 15))
        oldest = svc.versions(entry)[-1]
        self.assertEqual(oldest.body, "first")
        svc.restore_version(entry, oldest, now=at(2026, 1, 1, 18))
        entry.refresh_from_db()
        self.assertEqual(entry.body, "first")
        bodies = [v.body for v in svc.versions(entry)]
        self.assertEqual(sorted(bodies), ["first", "first", "second", "third"])
        self.assertEqual(bodies[0], "first")

    def test_restore_through_the_page(self):
        # The page restores at the real current time, so the two versions are recent: the thinning rule keeps every version of the last 7 days.
        start = timezone.now() - timedelta(hours=5)
        entry = self.make_entry(body="first", now=start)
        svc.save(self.user, {"title": "", "body": "second", "location": ""}, entry=entry, day=entry.entry_date, now=start + timedelta(hours=2))
        resp = self.client.post(reverse("journal_version_restore", args=[entry.pk, svc.versions(entry)[-1].pk]))
        self.assertEqual(resp["Location"], reverse("journal_entry", args=[entry.pk]))
        entry.refresh_from_db()
        self.assertEqual(entry.body, "first")
        self.assertEqual(entry.versions.count(), 3)

    def test_typing_after_a_restore_does_not_change_the_restored_version(self):
        entry = self.make_entry(body="first", now=at(2026, 1, 1, 9))
        svc.save(self.user, {"title": "", "body": "second", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 12))
        svc.restore_version(entry, svc.versions(entry)[-1], now=at(2026, 1, 1, 13))
        svc.save(self.user, {"title": "", "body": "after", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 13, 1))
        self.assertEqual(EntryVersion.objects.filter(entry=entry, body="first").count(), 2)

    def test_version_pages_render(self):
        entry = self.make_entry(body="first", now=at(2026, 1, 1, 9))
        svc.save(self.user, {"title": "", "body": "second", "location": ""}, entry=entry, day=entry.entry_date, now=at(2026, 1, 1, 12))
        page = self.client.get(reverse("journal_versions", args=[entry.pk]))
        self.assertContains(page, "second")
        old = svc.versions(entry)[-1]
        self.assertContains(self.client.get(reverse("journal_versions", args=[entry.pk]) + f"?v={old.pk}"), "Restore this version")


class Bin(JTestCase):
    def test_move_restore_and_delete_now(self):
        entry = self.make_entry(body="bye")
        self.assertContains(self.client.get(reverse("journal_entry_bin", args=[entry.pk])), "Move this entry to the Bin")
        self.client.post(reverse("journal_entry_bin", args=[entry.pk]))
        entry.refresh_from_db()
        self.assertTrue(entry.in_bin)
        self.assertEqual(self.client.get(reverse("journal_entry", args=[entry.pk])).status_code, 404)
        self.assertContains(self.client.get(reverse("journal_bin")), "bye")
        self.client.post(reverse("journal_bin_restore", args=[entry.pk]))
        entry.refresh_from_db()
        self.assertFalse(entry.in_bin)
        self.client.post(reverse("journal_entry_bin", args=[entry.pk]))
        self.client.post(reverse("journal_bin_delete", args=[entry.pk]))
        self.assertFalse(Entry.objects.exists())

    def test_binned_entries_leave_timeline_calendar_search_and_on_this_day(self):
        entry = self.make_entry(day=date(2020, 3, 3), body="needle")
        svc.move_to_bin(entry)
        self.assertNotContains(self.client.get(reverse("journal_timeline")), "needle")
        self.assertEqual(search.run(self.user, "needle"), [])
        self.assertEqual(svc.on_this_day(self.user, date(2026, 3, 3)), [])

    def test_purge_removes_after_thirty_days_only(self):
        young = self.make_entry(day=date(2026, 1, 1), body="young")
        old = self.make_entry(day=date(2026, 1, 2), body="old")
        now = timezone.now()
        svc.move_to_bin(young, now=now - timedelta(days=29))
        svc.move_to_bin(old, now=now - timedelta(days=31))
        self.assertEqual(svc.purge_bin(now=now), 1)
        self.assertEqual(list(Entry.objects.values_list("pk", flat=True)), [young.pk])
        self.assertEqual(svc.days_left(young, now=now), 1)

    def test_management_command_and_lazy_purge(self):
        old = self.make_entry(day=date(2026, 1, 2), body="old")
        svc.move_to_bin(old, now=timezone.now() - timedelta(days=40))
        call_command("journal_purge_bin")
        self.assertFalse(Entry.objects.exists())
        again = self.make_entry(day=date(2026, 1, 3), body="again")
        svc.move_to_bin(again, now=timezone.now() - timedelta(days=40))
        self.client.get(reverse("journal_bin"))
        self.assertFalse(Entry.objects.exists())

    def test_deleting_an_entry_removes_versions_and_links(self):
        entry = self.make_entry(body="x", tags=["t"])
        svc.move_to_bin(entry)
        self.client.post(reverse("journal_bin_delete", args=[entry.pk]))
        self.assertFalse(EntryVersion.objects.exists())


class Browse(JTestCase):
    def test_on_this_day_lists_earlier_years_only_and_hides_when_none(self):
        page = self.client.get(reverse("journal_day", args=[date(2026, 12, 16)]))
        self.assertNotContains(page, "On this day")
        self.make_entry(day=date(2025, 12, 16), body="last year")
        self.make_entry(day=date(2023, 12, 16), body="three years ago")
        self.make_entry(day=date(2026, 12, 17), body="tomorrow")
        self.make_entry(day=date(2025, 12, 15), body="wrong day")
        self.make_entry(day=date(2027, 12, 16), body="future")
        page = self.client.get(reverse("journal_day", args=[date(2026, 12, 16)]))
        self.assertContains(page, "On this day")
        self.assertContains(page, "last year")
        self.assertContains(page, "three years ago")
        for text in ("tomorrow", "wrong day", "future"):
            self.assertNotContains(page, text)

    def test_timeline_groups_by_month_newest_first(self):
        self.make_entry(day=date(2026, 12, 16), body="dec entry", title="December title")
        self.make_entry(day=date(2026, 11, 30), body="nov entry")
        page = self.client.get(reverse("journal_timeline")).content.decode()
        self.assertIn("December 2026", page)
        self.assertIn("November 2026", page)
        self.assertLess(page.index("December 2026"), page.index("November 2026"))
        self.assertIn("December title", page)
        self.assertIn("nov entry", page)

    def test_timeline_filters_by_year_and_tag(self):
        self.make_entry(day=date(2026, 1, 1), body="in 2026", tags=["keep"])
        self.make_entry(day=date(2025, 1, 1), body="in 2025")
        page = self.client.get(reverse("journal_timeline") + "?year=2026")
        self.assertContains(page, "in 2026")
        self.assertNotContains(page, "in 2025")
        from journal.models import Tag

        tag = Tag.objects.get()
        page = self.client.get(reverse("journal_timeline") + f"?tag={tag.pk}")
        self.assertContains(page, "in 2026")
        self.assertNotContains(page, "in 2025")

    def test_calendar_marks_days_with_entries(self):
        self.make_entry(day=date(2026, 12, 16), title="Marked day title", body="marked day body")
        page = self.client.get(reverse("journal_calendar") + "?y=2026&m=12")
        self.assertContains(page, "Marked day title")
        self.assertNotContains(page, "marked day body")
        self.assertContains(page, "December 2026")
        self.assertContains(page, "1 entry this month")

    def test_calendar_bad_month_falls_back(self):
        self.assertEqual(self.client.get(reverse("journal_calendar") + "?y=2026&m=13").status_code, 200)
        self.assertEqual(self.client.get(reverse("journal_calendar") + "?y=abc").status_code, 200)

    def test_calendar_jump_opens_the_day(self):
        resp = self.client.get(reverse("journal_calendar") + "?go=2024-02-29")
        self.assertEqual(resp["Location"], reverse("journal_day", args=[date(2024, 2, 29)]))

    def test_day_url_with_impossible_date_is_404(self):
        self.assertEqual(self.client.get("/journal/day/2026-02-30/").status_code, 404)

    def test_landing_follows_the_opening_screen(self):
        self.assertEqual(self.client.get(reverse("journal_landing"))["Location"], reverse("journal_today"))
        self.client.post(reverse("journal_settings"), {"opening_screen": "timeline"})
        self.assertEqual(self.client.get(reverse("journal_landing"))["Location"], reverse("journal_timeline"))

    def test_location_suggestions(self):
        self.make_entry(day=date(2026, 1, 1), body="x", location="Bombay High Court, Court Room 12")
        self.make_entry(day=date(2026, 1, 2), body="y", location="Marine Drive")
        got = self.client.get(reverse("journal_suggest_locations") + "?q=court").json()["locations"]
        self.assertEqual(got, ["Bombay High Court, Court Room 12"])


class OnThisDaySetting(JTestCase):
    """The per-owner "Show On this day on Today" setting."""

    def setUp(self):
        super().setUp()
        self.url = reverse("journal_day", args=[date(2026, 12, 16)])
        self.make_entry(day=date(2025, 12, 16), body="remembered from last year")

    def set_option(self, client, on):
        return client.post(reverse("journal_settings"), {"show_on_this_day": ["0", "1"] if on else "0"})

    def test_default_is_on_and_shows_earlier_years(self):
        self.assertTrue(self.user.journal_settings.show_on_this_day)
        page = self.client.get(self.url)
        self.assertContains(page, "On this day")
        self.assertContains(page, "remembered from last year")
        self.assertContains(self.client.get(reverse("journal_settings")), "Show On this day on Today")

    def test_off_hides_it_and_the_card_uses_the_full_width_then_on_restores_it(self):
        self.set_option(self.client, False)
        self.user.journal_settings.refresh_from_db()
        self.assertFalse(self.user.journal_settings.show_on_this_day)
        page = self.client.get(self.url)
        self.assertNotContains(page, "On this day")
        self.assertNotContains(page, "remembered from last year")
        self.assertContains(page, "j-solo")
        self.set_option(self.client, True)
        self.assertContains(self.client.get(self.url), "remembered from last year")

    def test_a_post_without_the_field_leaves_it_alone(self):
        self.set_option(self.client, False)
        self.client.post(reverse("journal_settings"), {"opening_screen": "today"})
        self.assertNotContains(self.client.get(self.url), "On this day")

    def test_another_users_setting_does_not_affect_yours(self):
        self.set_option(self.client_for(self.other), False)
        self.assertContains(self.client.get(self.url), "remembered from last year")
