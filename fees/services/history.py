"""The Fee Register's History log: one ``FeesHistory`` row per action, written by the services.

``record`` is called inside the same ``transaction.atomic()`` as the change it describes, so a change that is
rolled back leaves no line. The signed-in user is not passed down through every service: ``FeesActorMiddleware``
remembers the current request and ``record`` reads ``request.user`` from it. Outside a request (an import run
from the command line, tests that call a service directly) the user is empty and the History tab shows "System".
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from django.db.models import Count, Q

from fees.models import FeesHistory

#: How many rows a profile keeps (and the History tab shows). Older rows are removed as new ones are added (D247).
MAX_ROWS = 100
LIMIT = MAX_ROWS

#: At most this many changed fields are stored on one line, and each value is cut at ``VALUE_LIMIT`` characters.
MAX_CHANGES = 20
VALUE_LIMIT = 120

ACTION_LABELS = {
    "create": "Added",
    "update": "Changed",
    "delete": "Deleted",
    "finalise": "Finalised",
    "write_off": "Wrote off",
    "unwrite_off": "Removed write-off from",
    "move": "Moved",
    "restore": "Restored",
    "import": "Imported",
    "clear": "Cleared",
}

OBJECT_LABELS = {
    "memo": "memo",
    "payment": "payment",
    "firm": "firm",
    "group": "partner",
    "client": "client",
    "matter": "matter",
    "settings": "settings",
    "bank": "bank account",
    "profile": "Fee Register",
}

_request = ContextVar("fees_history_request", default=None)
_quiet = ContextVar("fees_history_quiet", default=False)


@contextmanager
def quiet():
    """Inside this block ``record`` writes nothing. A bulk job (the memo import) uses it and then records one summary line."""
    token = _quiet.set(True)
    try:
        yield
    finally:
        _quiet.reset(token)


def set_request(request):
    """Remember the request being served (returns the token ``reset_request`` needs)."""
    return _request.set(request)


def reset_request(token):
    _request.reset(token)


def current_user():
    """The signed-in user of the request being served, or None outside a request."""
    request = _request.get()
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    return None


def clip(value, limit=VALUE_LIMIT):
    """A value as stored in ``changes``: None stays None, anything else is text cut at ``limit`` with an ellipsis."""
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _clean_changes(changes):
    """``[[label, old, new], ...]`` with every value clipped and at most ``MAX_CHANGES`` entries."""
    out = []
    for item in list(changes or [])[:MAX_CHANGES]:
        label, old, new = item
        out.append([clip(label, 60), clip(old), clip(new)])
    return out


def record(profile, action, object_type, object_id=None, summary="", changes=None):
    """Add one line to the History of ``profile``, then trim it to the newest ``MAX_ROWS``.

    ``changes`` is a list of ``[label, old, new]`` (see ``fees.services.history_changes``). Call this inside the
    transaction of the change.
    """
    if _quiet.get():
        return None
    row = FeesHistory.objects.create(
        profile=profile,
        user=current_user(),
        action=action,
        object_type=object_type,
        object_id=object_id,
        summary=(summary or "")[:300],
        changes=_clean_changes(changes),
    )
    prune(profile)
    return row


def prune(profile):
    """Delete the profile's rows older than its newest ``MAX_ROWS`` (order ``-at, -id``, as on the page) with one
    DELETE. Returns the number of rows deleted."""
    rows = FeesHistory.objects.filter(profile=profile)
    boundary = list(rows.order_by("-at", "-id").values_list("at", "pk")[MAX_ROWS - 1:MAX_ROWS])
    if not boundary:
        return 0
    when, pk = boundary[0]
    return rows.filter(Q(at__lt=when) | Q(at=when, pk__lt=pk)).delete()[0]


def oversized_profile_ids():
    """Ids of the profiles holding more than ``MAX_ROWS`` lines (for the nightly catch-up)."""
    return (
        FeesHistory.objects.order_by().values("profile").annotate(n=Count("id")).filter(n__gt=MAX_ROWS).values_list("profile", flat=True)
    )


def memo_name(memo):
    """How a memo is named in a summary: its number, or "draft" before it has one."""
    return f"memo {memo.memo_number}" if memo.memo_number else "draft memo"


def recent(profile, limit=LIMIT, object_type=None):
    """The latest ``limit`` actions in ``profile`` (of one ``object_type`` if given), newest first, with the user loaded."""
    rows = FeesHistory.objects.filter(profile=profile)
    if object_type:
        rows = rows.filter(object_type=object_type)
    return list(rows.select_related("user").order_by("-at", "-id")[:limit])
