"""Pieces shared by the Journal views: the page shell context and small parsers."""
import datetime

from django.http import Http404, JsonResponse
from django.urls import reverse
from django.utils import timezone

from . import entries as entry_svc
from .home import name as journal_name
from .models import FOCUS_NARROW


def nav(active, library=False, entries=True):
    items = []
    if entries:  # switched off in the journal settings: only the Library is left
        items = [("today", "Today", "journal_today"), ("timeline", "Timeline", "journal_timeline"), ("calendar", "Calendar", "journal_calendar"),
                 ("tags", "Tags", "journal_tags")]
    if library:  # the Library tab and menu row only show while the Library is switched on
        items.append(("library", "Library", "journal_library"))
    return [{"name": name, "url": reverse(url), "on": key == active} for key, name, url in items]


def shell(request, active, title, **extra):
    """Context every journal page needs: the nav, the title, and what journal.js reads (timeout, addresses)."""
    row = getattr(request, "journal", None)
    context = {
        "jn_nav": nav(active, bool(row and row.library_enabled), row.entries_enabled if row else True),
        "jn_no_entries": bool(row and not row.entries_enabled),
        "jn_no_passcode": bool(row and not row.passcode_enabled),  # absent or False on any page that skips shell(): the lock then stays on
        "page_title_text": title.replace("Journal", journal_name(), 1) if title.startswith("Journal") else title,
        "jn_focus_narrow": bool(row and row.focus_width == FOCUS_NARROW),
        "jn_timeout": (row.lock_timeout_minutes if (row and row.passcode_enabled) else (10 if not row else 0)),
        "jn_lock_label": "Locks again after %d minute%s of no use. Opening a journal page in a new tab or after a tab was closed locks it again." % (
            row.lock_timeout_minutes if row else 10, "" if (row and row.lock_timeout_minutes == 1) else "s"),
    }
    context.update(extra)
    return context


def parse_date(text, default=None):
    """A ``YYYY-MM-DD`` text as a date, or ``default`` when it is empty or not a real date."""
    try:
        return datetime.date.fromisoformat((text or "").strip())
    except ValueError:
        return default


def require_post(request):
    if request.method != "POST":
        raise Http404("POST only")


def parse_base(data):
    """The revision (ms) an autosave says it was based on: ``(value, True)``, ``(None, True)`` when absent, ``(None, False)`` when not a number."""
    raw = data.get("base")
    if raw is None:
        return None, True
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        return None, False
    try:
        return int(raw), True
    except ValueError:
        return None, False


def conflict_response(obj):
    """409 for a save based on an old copy. The stored text was not changed and the refused text was kept as a frozen version."""
    return JsonResponse({
        "conflict": True,
        "error": "Changed on another device. Your text was kept in Version history.",
        "changed_ms": entry_svc.changed_ms(obj),
        "saved_at": timezone.localtime(obj.changed_at).strftime("%-I:%M %p").lower(),
    }, status=409)
