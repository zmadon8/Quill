import datetime

from django.urls import path, register_converter

from . import views_bin, views_browse, views_entries, views_lock, views_search, views_settings


class IsoDateConverter:
    regex = r"\d{4}-\d{2}-\d{2}"

    def to_python(self, value):
        return datetime.date.fromisoformat(value)  # a ValueError (e.g. 2026-02-30) makes the URL not match: 404

    def to_url(self, value):
        return value.isoformat()


register_converter(IsoDateConverter, "isodate")

urlpatterns = [
    path("", views_lock.landing, name="journal_landing"),
    path("lock/", views_lock.lock_page, name="journal_lock"),
    path("lock/now/", views_lock.lock_now, name="journal_lock_now"),
    path("today/", views_entries.today_view, name="journal_today"),
    path("day/<isodate:day>/", views_entries.day_view, name="journal_day"),
    path("entry/<int:pk>/", views_entries.entry_view, name="journal_entry"),
    path("entry/<int:pk>/bin/", views_entries.bin_confirm, name="journal_entry_bin"),
    path("entry/<int:pk>/versions/", views_entries.versions_view, name="journal_versions"),
    path("entry/<int:pk>/versions/<int:version_pk>/restore/", views_entries.version_restore, name="journal_version_restore"),
    path("new/", views_entries.new_page, name="journal_new"),
    path("new/start/", views_entries.new_start, name="journal_new_start"),
    path("new/second/", views_entries.second_view, name="journal_second"),
    path("api/autosave/", views_entries.autosave, name="journal_autosave"),
    path("api/ping/", views_entries.ping, name="journal_ping"),
    path("api/tags/", views_entries.suggest_tags, name="journal_suggest_tags"),
    path("api/locations/", views_entries.suggest_locations, name="journal_suggest_locations"),
    path("timeline/", views_browse.timeline, name="journal_timeline"),
    path("calendar/", views_browse.calendar_view, name="journal_calendar"),
    path("tags/", views_browse.tags_view, name="journal_tags"),
    path("tags/<int:pk>/rename/", views_browse.tag_rename, name="journal_tag_rename"),
    path("tags/<int:pk>/merge/", views_browse.tag_merge, name="journal_tag_merge"),
    path("tags/<int:pk>/delete/", views_browse.tag_delete, name="journal_tag_delete"),
    path("search/", views_search.search_view, name="journal_search"),
    path("bin/", views_bin.bin_view, name="journal_bin"),
    path("bin/<int:pk>/restore/", views_bin.restore, name="journal_bin_restore"),
    path("bin/<int:pk>/delete/", views_bin.delete_now, name="journal_bin_delete"),
    path("bin/empty/", views_bin.empty, name="journal_bin_empty"),
    path("settings/", views_settings.settings_page, name="journal_settings"),
    path("settings/lock/", views_settings.lock_settings, name="journal_settings_lock"),
]
