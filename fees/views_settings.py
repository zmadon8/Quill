"""Settings page and its saves, bank accounts, the Word template and signature (upload and download), the
file-name preview and the statistics grid."""
import datetime
import re
from decimal import Decimal
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe, require_POST

from accounts.forms import MyFeesDisplayForm
from fees import forms, scope
from fees.decorators import fees_admin, fees_editor, fees_read_write, fees_reader, handle_fees_errors
from fees.errors import FeesError
from fees.exports import tag_reference
from fees.exports.filenames import DEFAULT_PATTERN, PLACEHOLDERS, memo_export_filename, validate_pattern
from fees.models import BankAccount, Memo, PeriodAdjustment
from fees.pages import DOCX_TYPE, PDF_TYPE, XLSX_TYPE, bytes_response, file_response, json_ok, render_page
from fees.services import settings as settings_service
from fees.services import fy_options, memo_mail, statistics, statistics_excel, word_template
from fees.services.financial_year import current_financial_year
from fees.views_statistics import adjustment_rows, ensure_statistics_on, financial_year_param, is_page_post, page_post

#: Largest Word template accepted (the template prepare step has its own, tighter limits).
MAX_TEMPLATE_UPLOAD = 20 * 1024 * 1024

#: The left-hand sections of the Settings page, in order (the numbers in the menu are 1 to 7).
SETTINGS_SECTIONS = ("memos", "payments", "word", "email", "years", "display", "data")
PAYMENT_AMOUNT_CHOICES = (("zero", "Blank"), ("full", "Full Amount Due"), ("netOfTds", "Amount Due Less TDS"))
PAYMENT_MEMO_ORDER_CHOICES = (("newest", "Newest first"), ("oldest", "Oldest first"))
MONEY_UNIT_CHOICES = (("full", "Full Figures"), ("truncated", "Short (Thousand, Lac, Crore)"))


#: Ready-made file name patterns for the builder (each is checked by ``validate_pattern`` in the tests).
FILENAME_PRESETS = (
    {"label": "Standard", "pattern": DEFAULT_PATTERN},
    {"label": "Number and matter", "pattern": "Memo {memo_no}[ of {fy}] {matter}"},
    {"label": "Date first", "pattern": "{date_iso} {firm} {matter} Memo {memo_no}"},
    {"label": "Owner and number", "pattern": "{owner} Memo {memo_no}[ of {fy}]"},
)
#: Buttons that insert a piece of pattern text at the cursor.
FILENAME_PARTS = (
    {"label": "Memo number", "text": "{memo_no}"},
    {"label": "Financial year", "text": "{fy}"},
    {"label": "Date (dd.mm.yyyy)", "text": "{date}"},
    {"label": "Date (yyyy-mm-dd)", "text": "{date_iso}"},
    {"label": "Today", "text": "{today}"},
    {"label": "Firm", "text": "{firm}"},
    {"label": "Matter", "text": "{matter}"},
    {"label": "Owner name", "text": "{owner}"},
    {"label": "Optional [ ]", "text": "[]"},
    {"label": "Space", "text": " "},
    {"label": "Dash", "text": " - "},
    {"label": "Underscore", "text": "_"},
    {"label": "Brackets ( )", "text": "()"},
)


def settings_context(profile, fy=None, tab="memos", user=None):
    """What the Settings page shows besides the form values.

    ``fy`` is the financial year of the Edit statistics grid (the current year when not given); the grid is
    built only while Statistics is switched on.
    """
    config = settings_service.for_user(settings_service.get_settings(profile), user)
    context = {
        "filename_presets": FILENAME_PRESETS,
        "filename_parts": FILENAME_PARTS,
        "filename_tokens": PLACEHOLDERS,
        "filename_errors": validate_pattern(config["memo_filename_pattern"]),
        "config": config,
        "party_types_text": {"plaintiff": "\n".join(config["plaintiff_types"]), "defendant": "\n".join(config["defendant_types"])},
        "payment_modes_text": "\n".join(config["payment_modes"]),
        "draft_count": Memo.objects.filter(profile=profile, is_draft=True).count(),
        "max_party_types": settings_service.MAX_PARTY_TYPES,
        "max_party_type": settings_service.MAX_PARTY_TYPE,
        "start_year_options": fy_options.start_year_options(
            profile, (config["initial_financial_year"], config["memos_start_year"], config["feebook_start_year"])
        ),
        "bank_accounts": settings_service.list_bank_accounts(profile),
        "template_info": word_template.get_template_info(profile),
        "pdf_status": _pdf_status(),
        "payment_amount_choices": PAYMENT_AMOUNT_CHOICES,
        "payment_memo_order_choices": PAYMENT_MEMO_ORDER_CHOICES,
        "money_unit_choices": MONEY_UNIT_CHOICES,
        "money_unit": config["money_unit"],
        "email_methods": memo_mail.METHODS,
        "email_recipient_modes": memo_mail.RECIPIENT_MODES,
        "email_tags": memo_mail.TAGS,
        "email_max_body": memo_mail.MAX_BODY,
        "tab": tab if tab in SETTINGS_SECTIONS else "memos",
    }
    if config["statistics_enabled"]:
        fy = fy or current_financial_year()
        years = fy_options.financial_year_options(profile, config["initial_financial_year"], fy)
        # Every year in one grid with one Save (owner round 2026-11); the year asked for (the current one by default) is open.
        context.update(
            fy=fy,
            fy_options=years,
            adjustment_rows=adjustment_rows(profile, fy),
            adjustment_years=_adjustment_years(profile, years, fy),
        )
    return context


@fees_read_write
@handle_fees_errors()
@require_http_methods(["GET", "HEAD", "POST"])
def settings_page(request):
    profile, _settings = scope.context(request)
    tab = request.POST.get("tab") or request.GET.get("tab") or ""
    if request.method == "POST":
        try:
            settings_service.update_settings(profile, forms.settings_data_from_post(request.POST))
        except FeesError as err:
            if err.status == 404:
                raise Http404(err.message) from err
            context = settings_context(profile, tab=tab, user=request.user)
            context["personal_form"] = _personal_form(request, profile)
            context["fees_display_form"] = MyFeesDisplayForm(instance=request.user)
            context["errors"] = [err.message]
            return render_page(request, "fees/settings.html", context, status=err.status)
        messages.success(request, "Settings saved.")
        unknown = memo_mail.unknown_tags(request.POST.get("email_subject"), request.POST.get("email_body"))
        if unknown:
            messages.warning(request, "The email text has " + ", ".join("{" + name + "}" for name in unknown) + ", which is not a tag. It will appear as typed. "
                             "Tags: " + ", ".join("{" + name + "}" for name in memo_mail.TAGS) + ".")
        # A save from one section returns to that section; an older form that names none returns to the page.
        return redirect(f"{reverse('fees_settings')}?tab={tab}" if tab in SETTINGS_SECTIONS else "fees_settings")
    context = settings_context(profile, financial_year_param(request.GET, default=False), tab=tab, user=request.user)
    context["personal_form"] = _personal_form(request, profile)
    context["fees_display_form"] = MyFeesDisplayForm(instance=request.user)
    if context["config"]["statistics_enabled"]:
        from fees.views_dashboard import kpi_choice_context   # the Dashboard boxes choice (moved here from the Dashboard's Customise panel)

        context.update(kpi_choice_context(request, context["config"]))
    if context["pdf_status"]["configured"] and request.user.is_admin:
        context["pdf_return_address"], context["pdf_return_problem"] = pdf_return_address(request)
    return render_page(request, "fees/settings.html", context)


def _personal_form(request, profile):
    """My items per page (Only you): saved through My settings (tab "fees"), shown here with the other Display settings."""
    from fees.models import FeesSettings
    from fees.personal_form import FeesPersonalForm

    return FeesPersonalForm(
        prefix="fees", profile=profile, user=request.user, fees_settings=settings_service.for_user(FeesSettings.objects.filter(profile=profile).first(), request.user),
    )


def _bank_account_or_404(profile, account_id):
    if not BankAccount.objects.filter(profile=profile, pk=account_id).exists():
        raise Http404("Bank account not found")


@fees_editor
@handle_fees_errors(fallback="fees_settings")
@require_POST
def bank_account_add(request):
    profile, _settings = scope.context(request)
    settings_service.add_bank_account(profile, request.POST.get("name", ""))
    messages.success(request, "Bank account added.")
    return redirect("fees_settings")


@fees_editor
@handle_fees_errors(fallback="fees_settings")
@require_POST
def bank_account_rename(request, account_id):
    profile, _settings = scope.context(request)
    _bank_account_or_404(profile, account_id)
    settings_service.update_bank_account(profile, account_id, request.POST.get("name", ""))
    messages.success(request, "Bank account renamed.")
    return redirect("fees_settings")


@fees_editor
@handle_fees_errors(fallback="fees_settings")
@require_POST
def bank_account_delete(request, account_id):
    profile, _settings = scope.context(request)
    _bank_account_or_404(profile, account_id)
    settings_service.delete_bank_account(profile, account_id)
    messages.success(request, "Bank account removed.")
    return redirect("fees_settings")


def _uploaded(request, limit, message):
    """``(file name, bytes, content type)`` of the ``file`` upload, read at most ``limit`` bytes plus one."""
    upload = request.FILES.get("file")
    if upload is None:
        raise FeesError("INVALID_UPLOAD", "Choose a file to upload.")
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise FeesError("INVALID_UPLOAD", message)
    return upload.name, data, upload.content_type


@fees_editor
@handle_fees_errors(fallback="fees_settings")
@require_POST
def template_upload(request):
    profile, _settings = scope.context(request)
    name, data, _type = _uploaded(request, MAX_TEMPLATE_UPLOAD, "The template is larger than 20 MB.")
    word_template.upload_template(profile, name, data)
    messages.success(request, "Word template saved.")
    return redirect("fees_settings")


@fees_editor
@handle_fees_errors(fallback="fees_settings")
@require_POST
def signature_upload(request):
    profile, _settings = scope.context(request)
    name, data, content_type = _uploaded(
        request, word_template.MAX_SIGNATURE_BYTES, "The signature image is larger than 2 MB."
    )
    word_template.upload_signature(profile, name, content_type, data)
    messages.success(request, "Signature image saved.")
    return redirect("fees_settings")


@fees_reader
@handle_fees_errors()
@require_safe
def template_download(request):
    profile, _settings = scope.context(request)
    name, data = word_template.download_template(profile)
    return bytes_response(name, data, DOCX_TYPE)


@fees_reader
@handle_fees_errors()
@require_safe
def template_tags_download(request):
    """The Word template tag reference (every tag, its short name, what it fills in, an example)."""
    return bytes_response(tag_reference.FILE_NAME, tag_reference.build_tag_reference(), DOCX_TYPE)


@fees_reader
@handle_fees_errors()
@require_safe
def signature_download(request):
    profile, _settings = scope.context(request)
    name, content_type, data = word_template.download_signature(profile)
    return bytes_response(name, data, content_type or "application/octet-stream")


def _sample_memo():
    """A built-in memo for the preview when the profile has no memo yet."""
    return SimpleNamespace(
        memo_number="2026-27/5",
        seq=5,
        date=datetime.date(2026, 7, 15),
        client_position="Sample Brief on Behalf of",
        matter=SimpleNamespace(name="Sample Matter", short_name=""),
        firm=SimpleNamespace(name="Sample Firm"),
        group=SimpleNamespace(name="Sample Partner"),
    )


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def filename_preview(request):
    """JSON: the file name a memo would get with ``?pattern=``. Uses the same function as the real export."""
    profile, settings = scope.context(request)
    pattern = request.GET.get("pattern", settings.memo_filename_pattern)
    memo = (
        Memo.objects.filter(profile=profile, is_draft=False)
        .select_related("matter", "firm", "group")
        .order_by("-date", "-id")
        .first()
    )
    sample = memo is None
    return json_ok(
        {
            "file_name": memo_export_filename(_sample_memo() if sample else memo, settings, pattern=pattern),
            "errors": validate_pattern(pattern),
            "sample": sample,
        }
    )


def _adjustment_years(profile, years, open_fy):
    """Every year of the Edit Statistics grid, its saved months read in ONE query: [{fy, rows, open}]."""
    from fees.models import PeriodAdjustment
    from fees.services.statistics.adjustments import _to_dto

    saved = {}
    for row in PeriodAdjustment.objects.filter(profile=profile, financial_year__in=years):
        saved.setdefault(row.financial_year, {})[row.month] = _to_dto(row)
    return [{"fy": year, "rows": adjustment_rows(profile, year, saved.get(year, {})), "open": year == open_fy} for year in years]


def _optional(text, parse):
    value = (text or "").strip()
    return parse(value) if value else None


def _parse_adjustment(post, fy, month):
    """One month's adjustment from posted values (``post`` maps the plain field names: working_days, override_billed ...)."""
    adjustment = {
        "financial_year": fy,
        "month": month,
        "working_days": forms.parse_int(post.get("working_days"), "Working days"),
        "extra_appearances": forms.parse_int(post.get("extra_appearances"), "Extra appearances"),
        "extra_conferences": forms.parse_int(post.get("extra_conferences"), "Extra conferences"),
        "extra_drafts": forms.parse_int(post.get("extra_drafts"), "Extra drafts"),
        "extra_recovered": forms.parse_decimal(post.get("extra_recovered"), "Add amount recovered") or Decimal("0"),
    }
    for key in ("override_appearances", "override_conferences", "override_drafts"):
        label = "Replace " + key[len("override_"):]
        adjustment[key] = _optional(post.get(key), lambda v, k=label: forms.parse_int(v, k))
    for key in ("override_billed", "override_received", "override_received_plus_tds"):
        adjustment[key] = forms.parse_decimal(post.get(key), key)
    return adjustment


def _save_adjustment(profile, post):
    """Save one month of the statistics grid from posted form values; returns its financial year."""
    month = forms.parse_int(post.get("month"), "Month", default=0)
    if not 1 <= month <= 12:
        raise FeesError("INVALID_MONTH", "Month must be from 1 to 12.")
    fy = financial_year_param(post)
    statistics.save_adjustment(profile, _parse_adjustment(post, fy, month))
    return fy


_FY_LABEL = re.compile(r"^\d{4}-\d{2}$")
#: A field of the whole Edit Statistics grid: ``<field>__<financial year>__<month>``, e.g. ``working_days__2026-27__4``.
_GRID_FIELD = re.compile(r"^(working_days|extra_appearances|extra_conferences|extra_drafts|extra_recovered|override_appearances|"
                         r"override_conferences|override_drafts|override_billed|override_received|"
                         r"override_received_plus_tds)__(\d{4}-\d{2})__(\d{1,2})$")
_ADJUSTMENT_KEYS = ("working_days", "extra_appearances", "extra_conferences", "extra_drafts", "extra_recovered", "override_appearances",
                    "override_conferences", "override_drafts", "override_billed", "override_received",
                    "override_received_plus_tds")
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December")


def _same(saved, adjustment):
    """True when ``adjustment`` holds what is saved (a month never saved counts as all 0 and no replacements)."""
    for key in _ADJUSTMENT_KEYS:
        old = saved.get(key) if saved else None
        if old is None and not key.startswith("override_"):
            old = 0
        if (old is None) != (adjustment[key] is None) or (old is not None and old != adjustment[key]):
            return False
    return True


def _save_grid(profile, post):
    """Save the whole Edit Statistics grid (every year and month on the page) with its one Save button.

    Every month is read first, so a mistake anywhere saves nothing; then only the months that changed are saved, in one
    transaction. Returns the number of months saved.
    """
    cells = {}
    for name, value in post.items():
        match = _GRID_FIELD.match(name)
        if match:
            key, fy, month = match.group(1), match.group(2), int(match.group(3))
            if 1 <= month <= 12:
                cells.setdefault((fy, month), {})[key] = value
    return _save_cells(profile, cells)


def _save_cells(profile, cells):
    """Save ``{(financial year, month): {grid key: text}}`` as the grid's Save does: every month is checked first, so a mistake
    anywhere saves nothing; then only the months that changed are saved, in one transaction. Returns the number saved.

    A figure the cells leave out keeps what is saved (the grid has no Working days box any more: they are on the Working Days page).
    A month whose working days are ticked on the Working Days calendar keeps them: a different number for it is refused (D262)."""
    years = {fy for fy, _month in cells}
    kept = {}
    for fy in years:
        kept.update({(fy, month): values for month, values in statistics_excel.saved_text(profile, fy).items()})
    ticked = {
        (row["financial_year"], row["month"]): len(row["working_dates"])
        for row in PeriodAdjustment.objects.filter(profile=profile, financial_year__in=years, working_dates__isnull=False)
        .values("financial_year", "month", "working_dates")
    }
    wanted = []
    for (fy, month), values in sorted(cells.items()):
        try:
            adjustment = _parse_adjustment({**kept.get((fy, month), {}), **values}, fy, month)
            if (fy, month) in ticked and adjustment["working_days"] != ticked[(fy, month)]:
                raise FeesError("INVALID_NUMBER", f"its working days are ticked on the Working Days page ({ticked[(fy, month)]}); "
                                                  "change them there.")
            wanted.append(adjustment)
        except FeesError as err:
            raise FeesError(err.code, f"{_MONTH_NAMES[month - 1]} {fy}: {err.message}") from err
    saved = {}
    for fy in {a["financial_year"] for a in wanted}:
        saved.update({(fy, row["month"]): row for row in statistics.list_adjustments(profile, fy)})
    changed = [a for a in wanted if not _same(saved.get((a["financial_year"], a["month"])), a)]
    with transaction.atomic():
        for adjustment in changed:
            statistics.save_adjustment(profile, adjustment)
    return len(changed)


@fees_read_write
@handle_fees_errors(json=True)
@require_http_methods(["GET", "HEAD", "POST"])
def statistics_grid(request):
    """JSON: the month-by-month adjustments of one financial year (GET); save one month (POST, Editor)."""
    profile, config = scope.context(request)
    if request.method == "POST":
        post = request.POST

        def save():
            ensure_statistics_on(config)
            return _save_adjustment(profile, post)

        if is_page_post(request) and post.get("grid") == "1":
            fy = post.get("fy") or ""
            query = {"tab": "years", **({"fy": fy} if _FY_LABEL.match(fy) else {})}
            try:
                ensure_statistics_on(config)
                count = _save_grid(profile, post)
            except FeesError as err:
                if err.status == 404:
                    raise Http404(err.message) from err
                messages.error(request, err.message)
            else:
                if count:
                    messages.success(request, f"Edit Statistics saved ({count} month{'s' if count != 1 else ''} changed).")
                else:
                    messages.info(request, "No changes to save.")
            return redirect(reverse("fees_settings") + "?" + urlencode(query) + "#settings-years")
        if is_page_post(request):
            fy = post.get("fy") or ""
            return page_post(request, save, "Adjustments saved.", _to="fees_settings", _fragment="#settings-years", fy=fy)
        fy = save()
        return json_ok({"financial_year": fy, "adjustments": statistics.list_adjustments(profile, fy)})
    ensure_statistics_on(config)
    fy = financial_year_param(request.GET)
    return json_ok({"financial_year": fy, "adjustments": statistics.list_adjustments(profile, fy)})


def _years_tab(fy):
    query = {"tab": "years", **({"fy": fy} if _FY_LABEL.match(fy or "") else {})}
    return reverse("fees_settings") + "?" + urlencode(query) + "#settings-years"


@fees_reader
@handle_fees_errors(fallback="fees_settings")
@require_safe
def statistics_grid_download(request):
    """Edit Statistics of one financial year (``?fy=``) as an Excel sheet."""
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    fy = financial_year_param(request.GET)
    return file_response(statistics_excel.export_year(profile, fy), XLSX_TYPE)


@fees_editor
@handle_fees_errors(fallback="fees_settings")
@require_POST
def statistics_grid_upload(request):
    """Load one financial year (``fy``) of Edit Statistics from an uploaded Excel sheet (``file``), Editor only.

    The months in the file replace that year's months, checked like the grid's Save (a mistake saves nothing). A column or a
    month left out of the file keeps what is saved."""
    profile, config = scope.context(request)
    fy = request.POST.get("fy") or ""
    try:
        ensure_statistics_on(config)
        fy = financial_year_param(request.POST)
        upload = request.FILES.get("file")
        data = upload.read(statistics_excel.MAX_UPLOAD_BYTES + 1) if upload is not None else b""
        found = statistics_excel.read_year(data, fy)
        saved = statistics_excel.saved_text(profile, fy)
        cells = {(fy, month): {**saved.get(month, {}), **values} for month, values in found.items()}
        count = _save_cells(profile, cells)
    except FeesError as err:
        if err.status == 404:
            raise Http404(err.message) from err
        messages.error(request, f"Nothing was uploaded. {err.message}")
    else:
        if count:
            messages.success(request, f"Edit Statistics for {fy} uploaded ({count} month{'s' if count != 1 else ''} changed).")
        else:
            messages.info(request, f"The file matches what is saved for {fy}: nothing changed.")
    return redirect(_years_tab(fy))


# ---------------------------------------------------------------------------
# PDF export through Microsoft 365 (docs/FEES_PDF_EXPORT.md): connect, callback, disconnect, test. Admin only.
# ---------------------------------------------------------------------------

#: Where the sign-in's ``state`` and PKCE verifier wait between Connect and Microsoft's callback (the Admin's session).
PDF_SESSION_KEY = "fees_pdf_sign_in"
#: A sign-in must come back within this many seconds.
PDF_SIGN_IN_SECONDS = 600


def _pdf_status():
    from fees.exports import pdf_graph

    return pdf_graph.status()


def _word_settings():
    return redirect(reverse("fees_settings") + "?tab=word")


def _pdf_redirect_uri(request):
    from django.conf import settings as django_settings

    return django_settings.MS_GRAPH_REDIRECT_URI or request.build_absolute_uri(reverse("fees_pdf_callback"))


def pdf_return_address(request):
    """``(address, problem)``: where Microsoft is asked to send the sign-in back, and what is wrong with it ("" when fine)."""
    from urllib.parse import urlsplit

    from django.urls import Resolver404, resolve

    from django.conf import settings as django_settings

    address = _pdf_redirect_uri(request)
    if not django_settings.MS_GRAPH_REDIRECT_URI:
        return address, ""     # built by the site itself from the callback route, so it is right
    parts = urlsplit(address)
    expected = "https://" + (parts.netloc or request.get_host()) + reverse("fees_pdf_callback")
    if parts.scheme != "https" or not parts.netloc:
        return address, f"MS_GRAPH_REDIRECT_URI must be a full https address, {expected}"
    try:
        match = resolve(parts.path or "/")
    except Resolver404:
        match = None
    if match is None or match.url_name not in ("fees_pdf_callback", "fees_pdf_callback_no_slash") or parts.query:
        return address, (f"MS_GRAPH_REDIRECT_URI is {address}, which is not this site's sign-in return page. Set it on Render, and the "
                         f"Redirect URI in the Microsoft app registration, to exactly {expected}")
    return address, ""


def _pdf_failed(request, message):
    """A failed Connect: the reason stays on the Settings page (Last problem) and in the log, not only in a passing message."""
    import logging

    from fees.exports import pdf_graph

    logging.getLogger("fees.pdf").warning("PDF export connect failed: %s", message)
    pdf_graph.record_connect_problem(message)
    messages.error(request, message)
    return _word_settings()


def _other_host(request):
    """The site address Microsoft sends the sign-in back to, when it is not the one this page was opened on (else None).

    The check values wait in the browser's session, which belongs to one address: Connect must start on the address Microsoft
    returns to, or the return cannot be checked.
    """
    from urllib.parse import urlsplit

    from django.conf import settings as django_settings

    configured = django_settings.MS_GRAPH_REDIRECT_URI
    if not configured:
        return None
    parts = urlsplit(configured)
    if parts.scheme != "https" or not parts.netloc or parts.netloc.lower() == request.get_host().lower():
        return None
    return f"https://{parts.netloc}"


@fees_admin
@require_safe
def pdf_connect(request):
    """Send the Admin to Microsoft to sign in (a plain link, so it is a navigation, not a form post)."""
    import time

    from fees.exports import pdf_graph

    other = _other_host(request)
    if other:
        # Opened under another address of the site: start again on the one Microsoft returns to (sign in there if needed).
        return redirect(other + reverse("fees_pdf_connect"))
    address, problem = pdf_return_address(request)
    if problem:
        return _pdf_failed(request, problem)
    try:
        url, state, verifier = pdf_graph.start_sign_in(address)
    except pdf_graph.PdfError as err:
        return _pdf_failed(request, err.message)
    request.session[PDF_SESSION_KEY] = {"state": state, "verifier": verifier, "at": time.time()}
    return redirect(url)


@fees_admin
@require_safe
def pdf_callback(request):
    """Microsoft sends the Admin back here with a code; it is checked against the session and exchanged for the sign-in."""
    import re
    import secrets
    import time

    from fees.exports import pdf_graph

    saved = request.session.get(PDF_SESSION_KEY) or {}
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    # The state is checked first: a link that did not come from our own Connect changes nothing and shows nothing it carries.
    if not saved.get("state") or not state or not secrets.compare_digest(str(saved["state"]).encode(), state.encode()):
        why = ("this browser has no Connect in progress on this address" if not saved.get("state")
               else "the answer does not match the Connect in progress")
        return _pdf_failed(request, f"The Microsoft sign-in could not be checked ({why}). Press Connect again, on {request.get_host()}.")
    request.session.pop(PDF_SESSION_KEY, None)
    if request.GET.get("error"):
        reason = re.sub(r"[^a-z_]", "", request.GET.get("error", "").lower())[:40]
        detail = re.search(r"AADSTS\d+", request.GET.get("error_description", ""))
        code_text = (reason or "refused") + (f", {detail.group(0)}" if detail else "")
        return _pdf_failed(request, f"Microsoft 365 was not connected ({code_text}). Press Connect again to retry.")
    if not code or time.time() - float(saved.get("at") or 0) > PDF_SIGN_IN_SECONDS:
        return _pdf_failed(request, "The Microsoft sign-in took too long. Press Connect again.")
    try:
        account = pdf_graph.finish_sign_in(code, str(saved.get("verifier", "")), _pdf_redirect_uri(request),
                                           request.user.get_username())
    except pdf_graph.PdfError as err:
        return _pdf_failed(request, err.message)
    messages.success(request, f"PDF export is connected to Microsoft 365{' as ' + account if account else ''}.")
    return _word_settings()


@fees_admin
@require_POST
def pdf_disconnect(request):
    from fees.exports import pdf_graph

    pdf_graph.disconnect()
    messages.success(request, "PDF export is disconnected. No PDF button is shown until an Admin connects again.")
    return _word_settings()


@fees_admin
@handle_fees_errors(fallback="fees_settings")
@require_safe
def pdf_test(request):
    """Convert this profile's newest numbered memo, so the Admin can compare the PDF with its Word file."""
    from fees.exports import pdf_graph

    profile, _settings = scope.context(request)
    memo = Memo.objects.filter(profile=profile, memo_number__isnull=False).order_by("-date", "-pk").only("pk").first()
    if memo is None:
        messages.error(request, "There is no numbered memo in this profile to test with yet.")
        return _word_settings()
    try:
        return file_response(word_template.render_memo_pdf(profile, memo.pk), PDF_TYPE)
    except (FeesError, pdf_graph.PdfError) as err:
        messages.error(request, f"The test PDF could not be made. {err.message}")
        return _word_settings()
