"""Pieces shared by the Journal views: the page shell context and small parsers."""
import datetime

from django.http import Http404
from django.urls import reverse


def nav(active, library=False):
    items = [("today", "Today", "journal_today"), ("timeline", "Timeline", "journal_timeline"), ("calendar", "Calendar", "journal_calendar"),
             ("tags", "Tags", "journal_tags")]
    if library:  # the Library tab and menu row only show while the Library is switched on
        items.append(("library", "Library", "journal_library"))
    return [{"name": name, "url": reverse(url), "on": key == active} for key, name, url in items]


def shell(request, active, title, **extra):
    """Context every journal page needs: the nav, the title, and what journal.js reads (timeout, addresses)."""
    row = getattr(request, "journal", None)
    context = {
        "jn_nav": nav(active, bool(row and row.library_enabled)),
        "page_title_text": title,
        "jn_timeout": (row.lock_timeout_minutes if row else 10),
        "jn_lock_label": "Locks again after %d minute%s of no use, and when this tab closes." % (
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
