"""The History tab: the actions of the last ``HISTORY_RETENTION_DAYS`` days in the open profile, by any user, with who did them and what changed.

Any Fee Register role may read it (Reader or Editor), like every other list. An Editor can **Undo** a memo or
payment line (``fees.services.undo``): it puts the record back as it was before that action, as long as nothing has
changed it since, and writes an "Undid" line. Other kinds of line (firms, matters, settings...) cannot be undone, and
a record deleted long ago is brought back from a backup. ``?type=`` narrows the page to one kind of record (a value
that is not a known kind is ignored).
"""
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from fees import scope
from fees.decorators import fees_editor, fees_reader, handle_fees_errors, safe_back
from fees.models import Firm, Matter, Memo
from fees.pages import render_page
from fees.services import history, undo

#: The kinds the Record filter offers (a subset of ``history.OBJECT_LABELS``), with the label shown in the select.
TYPE_LABELS = {
    "memo": "Memo",
    "payment": "Payment",
    "matter": "Matter",
    "firm": "Firm",
    "group": "Partner",
    "client": "Client",
    "settings": "Settings",
    "bank": "Bank account",
}

#: object type -> (model, url name) for the types that have a page of their own.
_LINKS = {"memo": (Memo, "fees_memo_detail"), "firm": (Firm, "fees_firm_detail"), "matter": (Matter, "fees_matter_detail")}


def _rows(profile, object_type=None):
    """The latest lines (of one kind if given) with a display name for the user and a link to the record while it still exists."""
    rows = history.recent(profile, object_type=object_type)
    alive = {}
    for kind, (model, _name) in _LINKS.items():
        ids = {r.object_id for r in rows if r.object_type == kind and r.object_id and r.action != "delete"}
        alive[kind] = set(model.objects.filter(profile=profile, pk__in=ids).values_list("pk", flat=True)) if ids else set()
    for row in rows:
        row.who = (row.user.get_full_name() or row.user.get_username()) if row.user_id else "System"
        row.what = history.ACTION_LABELS.get(row.action, row.action.capitalize())
        row.kind = history.OBJECT_LABELS.get(row.object_type, row.object_type)
        link = _LINKS.get(row.object_type)
        row.can_undo = row.has_undo and row.undone_at is None
        row.url = reverse(link[1], args=[row.object_id]) if link and row.object_id in alive[row.object_type] else None
    return rows


@require_safe
@fees_reader
def history_page(request):
    profile, _settings = scope.context(request)
    record_type = request.GET.get("type", "")
    if record_type not in TYPE_LABELS:
        record_type = ""
    context = {"rows": _rows(profile, record_type or None), "days": settings.HISTORY_RETENTION_DAYS, "type_labels": TYPE_LABELS, "record_type": record_type}
    return render_page(request, "fees/history.html", context)


@fees_editor
@handle_fees_errors(fallback="fees_history")
@require_POST
def history_undo(request, line_id):
    profile, _settings = scope.context(request)
    line = undo.undo_line(profile, line_id)
    messages.success(request, f"{line.summary}.")
    return redirect(safe_back(request, reverse("fees_history")))
