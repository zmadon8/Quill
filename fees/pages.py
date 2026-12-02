"""Small helpers shared by the Fee Register views: rendering, JSON, file responses and query-string filters.

Nothing here touches the services' data rules. A view parses the request, calls a service and hands the
result to one of these helpers.
"""
from django.core.serializers.json import DjangoJSONEncoder
from django.http import FileResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse

from accounts.models import ROLE_EDITOR
from accounts.profiles import request_memberships, request_role
from accounts.suite import KEY_FEES
from fees import scope
from fees.exports.filenames import content_disposition
from fees.services import prefs

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT_TYPE = "text/plain; charset=utf-8"
PDF_TYPE = "application/pdf"

#: The ``default_tab`` setting value to the URL name of that page.
TAB_URL_NAMES = {
    "memos": "fees_memos",
    "dashboard": "fees_dashboard",
    "statistics": "fees_statistics",
    "firms": "fees_firms",
    "feebook": "fees_feebook",
    "outstanding": "fees_outstanding",
    "settings": "fees_settings",
}

#: Header entries: (key, label, url name, url-name prefixes that mark it current).
#: Statistics is one entry whose first tab is the Dashboard; with Statistics switched off the entry is left out.
_NAV = (
    ("statistics", "Statistics", "fees_dashboard", ("fees_dashboard", "fees_statistics")),
    ("memos", "Memos", "fees_memos", ("fees_memo", "fees_payment")),
    ("firms", "Firms", "fees_firms", ("fees_firm", "fees_matter")),
    ("feebook", "Feebook", "fees_feebook", ("fees_feebook",)),
    ("outstanding", "Outstanding", "fees_outstanding", ("fees_outstanding",)),
    ("history", "History", "fees_history", ("fees_history",)),
)


def _flag(settings, name):
    """A switch read from a ``FeesSettings`` row, an unsaved defaults row or a settings dict; on when unknown."""
    if settings is None:
        return True
    if isinstance(settings, dict):
        return bool(settings.get(name, True))
    return bool(getattr(settings, name, True))


def dashboard_on(settings):
    """True unless the user has switched Statistics off (Settings > Fee Register > Display); one switch covers the Dashboard too."""
    return _flag(settings, "statistics_enabled")


def overdue_on(settings):
    """True when "Overdue after (days)" is above 0 in Settings; at 0 no overdue filter, key or button is shown."""
    days = settings.get("overdue_days") if isinstance(settings, dict) else getattr(settings, "overdue_days", 0)
    return int(days or 0) > 0


def bank_on(settings):
    """True unless Bank is switched off in Settings (Payments): then no filter, column, form field or list shows it."""
    return _flag(settings, "show_bank")


def written_off_on(settings):
    """True unless the Written Off feature is switched off in Settings: then no write-off button, tick, key or column
    shows, and a memo written off earlier counts as unpaid. The flag on the memos is kept."""
    return _flag(settings, "written_off_enabled")


def drafts_on(settings):
    """True unless Draft memos are switched off in Settings > Memos: then the Drafts and Memos tabs, the Save as Draft button and the
    Drafts page are gone (the setting cannot be switched off while the profile has a draft memo)."""
    return _flag(settings, "draft_memos_enabled")


def custom_number_on(settings):
    """True unless the Custom memo number tick is switched off in Settings > Memos: then the "Custom" tick and its
    number box are hidden on the memo form (creating, editing and numbering a draft). Existing memos are untouched."""
    return _flag(settings, "custom_memo_number_enabled")


def nav_for(request, settings):
    """The header entries for this page. The first entry is Statistics with the Dashboard as its first tab; it is left
    out when Statistics (which covers the Dashboard) is switched off. A page renamed in Settings > Display shows its
    renamed name in the header bar only."""
    match = getattr(request, "resolver_match", None)
    current = (match.url_name or "") if match else ""
    labels = {}
    if settings is not None:
        raw = settings.get("header_labels") if isinstance(settings, dict) else getattr(settings, "header_labels", {})
        labels = raw or {}
    items = []
    for key, label, url_name, prefixes in _NAV:
        if key == "statistics" and not dashboard_on(settings):
            continue
        items.append({"url": reverse(url_name), "name": labels.get(key) or label, "on": current.startswith(prefixes), "key": key})
    return items


def _col_widths(request, profile):
    user = getattr(request, "user", None)
    if profile is None or user is None or not user.is_authenticated:
        return {}
    return prefs.get_all_widths(profile, user)


def render_page(request, template, context=None, status=200):
    """Render a Fee Register page with the profile, settings, role flag and header entries added."""
    profile, settings = scope.context(request)
    base = {
        "fees_profile": profile,
        "fees_settings": settings,
        # Show status markers (Settings); read once per request from the cached settings, so no extra query.
        "fees_dots": settings is None or settings.show_status_dots,
        "can_edit": request_role(request, KEY_FEES) == ROLE_EDITOR,
        "fees_nav": nav_for(request, settings),
        # Switches read by the header link, the Statistics tabs and every template that would show a bank.
        "fees_dashboard_on": dashboard_on(settings),
        "fees_bank_on": bank_on(settings),
        # False when "Overdue after (days)" is 0: then no overdue filter, legend or button shows anywhere.
        "fees_overdue_on": overdue_on(settings),
        # False when Written off memos is switched off in Settings: no write-off control, key or status shows anywhere.
        "fees_written_off_on": written_off_on(settings),
        "fees_drafts_on": drafts_on(settings),
        # False when the Custom memo number tick is switched off in Settings > Memos: the "Custom" tick and its
        # number box are hidden on the memo form. Existing memos are untouched.
        "fees_custom_number_on": custom_number_on(settings),
        # The user's other Fee Register profiles, for the header switcher (memberships are cached, so no query).
        "fees_other_profiles": [m.profile for m in request_memberships(request, KEY_FEES)[1:]],
        # The user's saved column widths per table id, embedded in the page (one small query).
        "fees_col_widths": _col_widths(request, profile),
    }
    base.update(context or {})
    return render(request, template, base, status=status)


def json_ok(data=None, status=200, **extra):
    """``{"ok": true, ...}`` as JSON. ``data`` (a dict) is merged first, then ``extra``."""
    body = {"ok": True}
    if data:
        body.update(data)
    body.update(extra)
    return JsonResponse(body, status=status, encoder=DjangoJSONEncoder)


def file_response(result, content_type):
    """A download for a ``(file_name, file object)`` export result. The file closes when sent."""
    file_name, fileobj = result
    response = FileResponse(fileobj, as_attachment=False, content_type=content_type)
    response["Content-Disposition"] = content_disposition(file_name)
    return response


def bytes_response(file_name, data, content_type):
    """A download for bytes already in memory (the template and the signature image)."""
    from django.http import HttpResponse

    response = HttpResponse(data, content_type=content_type)
    response["Content-Disposition"] = content_disposition(file_name)
    return response


# ---------------------------------------------------------------------------
# Query-string parsing
# ---------------------------------------------------------------------------


def int_or_none(value):
    """``int(value)`` for a plain digit string, else None."""
    text = str(value).strip() if value is not None else ""
    return int(text) if text.isdigit() else None


def flag(value):
    """True for ``1``, ``true``, ``on`` or ``yes`` (any case)."""
    return str(value or "").strip().lower() in ("1", "true", "on", "yes")


def int_list(value):
    """``"1,2,x,3"`` -> ``[1, 2, 3]``."""
    return [n for n in (int_or_none(part) for part in str(value or "").split(",")) if n is not None]


def _year_filter(query, default_year):
    """The ``fy`` filter: the value given; nothing for an explicit blank (All years); else ``default_year``."""
    text = (query.get("fy") or "").strip()
    if text:
        return text
    return None if "fy" in query else default_year


def _client(query, filters):
    """``client``: a client's id, or ``blank`` for matters with no client (``fees.services.client_scope``)."""
    from fees.services import client_scope

    value = client_scope.parse(query.get("client"))
    if value is not None:
        filters["client_id"] = value


def memo_filters(query, default_year=None):
    """Memo list filters from a query string: ``fy``, ``firm``, ``group`` (the Partner), ``client``, ``matter``, ``unpaid``.

    ``default_year`` (the current financial year on the pages) is used only when ``fy`` is absent altogether; an
    explicit ``fy=`` (the All years choice) means every year. Exports pass no default.
    """
    filters = {}
    year = _year_filter(query, default_year)
    if year:
        filters["financial_year"] = year
    for key, name in (("firm", "firm_id"), ("group", "group_id"), ("matter", "matter_id")):
        number = int_or_none(query.get(key))
        if number is not None:
            filters[name] = number
    _client(query, filters)
    if flag(query.get("unpaid")):
        filters["unpaid_only"] = True
    return filters


def feebook_filters(query, default_year=None, with_bank=True):
    """Feebook filters: ``fy``, ``firm``, ``group`` (the Partner), ``matter``, ``client``, ``bank``, ``unaccounted`` (``default_year`` as for the memos).
    ``with_bank=False`` (Bank switched off) ignores a ``bank`` left in an old link, so nothing is filtered unseen."""
    filters = {}
    year = _year_filter(query, default_year)
    if year:
        filters["financial_year"] = year
    keys = (("firm", "firm_id"), ("group", "group_id"), ("matter", "matter_id")) + ((("bank", "bank_account_id"),) if with_bank else ())
    for key, name in keys:
        number = int_or_none(query.get(key))
        if number is not None:
            filters[name] = number
    _client(query, filters)
    if flag(query.get("unaccounted")):
        filters["unaccounted_only"] = True
    return filters


AGE_KEYS = ("0-30", "31-60", "61-90", "90+")


def outstanding_filters(query, overdue_enabled=True):
    """Outstanding filters: ``firm``, ``group`` (the Partner), ``client``, ``matter``, ``written_off``, ``overdue``, ``age``.

    ``age`` is one of the ageing card ranges (``AGE_KEYS``). ``overdue_enabled=False`` (Overdue after days is 0)
    ignores ``overdue`` in an old link.
    """
    filters = {}
    for key, name in (("firm", "firm_id"), ("group", "group_id"), ("matter", "matter_id")):
        number = int_or_none(query.get(key))
        if number is not None:
            filters[name] = number
    _client(query, filters)
    if flag(query.get("written_off")):
        filters["include_written_off"] = True
    if overdue_enabled and flag(query.get("overdue")):
        filters["overdue_only"] = True
    # Plain "+" in a URL arrives as a space, so accept "90 " too.
    age = str(query.get("age") or "").replace(" ", "+")
    if age in AGE_KEYS:
        filters["age"] = age
    return filters


def page_number(query):
    """The ``page`` query value as an int of at least 1."""
    return max(1, int_or_none(query.get("page")) or 1)
