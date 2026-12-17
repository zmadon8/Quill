"""The Journal's card on Home. It shows the name, whether the journal is Locked or Open, and a link. Never a count, a date or any text from
an entry, and it reads no entry: Home must reveal nothing about what is in the journal. Only a user whose Admin ticked "Can use the Journal" sees it."""
from django.conf import settings
from django.urls import reverse

from accounts import suite

from . import lock

NAME = suite.DEFAULT_NAMES[suite.KEY_JOURNAL]


def name():
    """The Journal's display name (Settings > Names), \"Journal\" unless an Admin renamed it. Never raises."""
    try:
        return suite.get_names()[suite.KEY_JOURNAL]
    except Exception:
        return NAME


def card(request):
    if not getattr(settings, "JOURNAL_ENABLED", False) or not request.user.is_authenticated:
        return None
    if not request.user.journal_enabled:
        return None
    return {"name": name(), "url": reverse("journal_landing"), "state": lock.state_label(request, request.user)}
