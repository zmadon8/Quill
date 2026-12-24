"""Memo pages: the list, drafts, one memo, the new, edit and based-on forms, and the memo write actions."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods, require_safe, require_POST

from fees import forms, scope
from fees.decorators import fees_editor, fees_read_write, fees_reader, handle_fees_errors
from fees.errors import FeesError
from fees.pages import drafts_on, int_or_none, json_ok, memo_filters, page_number, render_page, written_off_on
from fees.models import Group
from fees.services import clients as clients_service
from fees.services import firms as firms_service
from fees.services import filter_options, fy_options, history, matters, memo_fees, memo_lists, memo_mail, memo_numbers, memos, payments, prefs
from fees.services.fees_in_words import fees_in_words
from fees.services import settings as settings_service
from fees.services import word_template
from fees.services.financial_year import current_financial_year

#: Every input name on the memo form (used to show back what the user typed after a failed save).
FORM_FIELDS = (
    ("date", "matter_id", "custom_memo_number")
    + forms.MEMO_TEXT_FIELDS
    + forms.MEMO_COUNT_FIELDS
    + forms.MEMO_RATE_FIELDS
    + forms.MEMO_CUSTOM_FIELDS
    + ("new_firm_name", "new_matter_name", "new_matter_short_name", "new_group_id", "new_client_id", "new_client_new")
)

#: The Email Partner / Email Contact buttons of the memo form: "save, then open the email" -> which button the memo page then runs.
MAIL_ACTIONS = {"save_mail_partner": "partner", "save_mail_contact": "contact"}

#: The picker's value (``firm`` / ``matter`` in the link, ``firm_id`` / ``matter_id`` in the post) meaning "create it with this memo".
NEW = "new"


def _list_page(request, draft_mode, template):
    profile, settings = scope.context(request)
    current = current_financial_year()
    filters = memo_filters(request.GET, current)
    options = filter_options.memo_options(profile, filters, draft_mode)
    if "fy" not in request.GET:
        # No year in the link: the current year, or the newest year with rows when the current year has none; All Years when
        # Settings > Years and statistics says the Memos page opens on All Years.
        chosen = None if getattr(settings, "memos_default_all_years", False) else filter_options.default_year(options["years"], current)
        if chosen != filters.get("financial_year"):
            filters = {k: v for k, v in filters.items() if k != "financial_year"}
            if chosen:
                filters["financial_year"] = chosen
            options = filter_options.memo_options(profile, filters, draft_mode)
    page_items, meta, totals = memo_lists.list_page(
        profile, filters, draft_mode,
        page_number(request.GET), memo_lists.page_size_for(prefs.personal_items_per_page(profile, request.user, settings)),
    )
    return render_page(
        request,
        template,
        {
            "items": page_items,
            "meta": meta,
            "totals": totals,
            "filters": filters,
            "firm_choices": options["firms"],
            "partner_choices": options["partners"],
            "matter_choices": options["matters"],
            "client_choices": options["clients"],
            "no_client_choice": options["no_client"],
            # Without a script "View Filters" reloads the page with the filter window already open.
            "filters_open": request.GET.get("filters") == "open",
            "fy_options": fy_options.financial_year_options(
                profile, settings.memos_start_year, filters.get("financial_year"), only_years=options["years"]
            ),
            "money_unit": settings.money_unit,
            "query_string": _without_page(request, filters),
            "max_allocations": payments.MAX_ALLOCATIONS,
        },
    )


def _without_page(request, filters):
    """The query string for the pager and the Export link; the financial year shown is carried even when defaulted."""
    query = request.GET.copy()
    query.pop("page", None)
    query.pop("filters", None)
    if "fy" not in query and filters.get("financial_year"):
        query["fy"] = filters["financial_year"]
    return query.urlencode()


@fees_reader
@handle_fees_errors()
@require_safe
def memo_list(request):
    return _list_page(request, "exclude_drafts", "fees/memos.html")


@fees_reader
@handle_fees_errors()
@require_safe
def draft_list(request):
    _profile, config = scope.context(request)
    if not drafts_on(config):
        return redirect("fees_memos")   # Draft memos are switched off for this profile (Settings > Memos)
    return _list_page(request, "drafts_only", "fees/drafts.html")


@fees_reader
@handle_fees_errors()
@require_safe
def memo_detail(request, memo_id):
    profile, settings = scope.context(request)
    memo = memos.get_memo(profile, memo_id)
    pdf = pdf_on(request)
    return render_page(
        request,
        "fees/memo_detail.html",
        {
            "memo": memo,
            "payments": payments.list_payments_for_memo(profile, memo_id),
            "money_unit": settings.money_unit,
            "pdf_on": pdf,
            **_mail_context(request, memo, settings, pdf),
            # Only the newest automatic number of a year can be given back by Delete.
            "can_reuse_number": not memo["is_draft"] and memo_numbers.is_latest_number(profile, memo["financial_year"], memo["seq"]),
        },
    )


@fees_reader
@handle_fees_errors(json=True)
@require_POST
def memo_mail_log(request, memo_id):
    """History line for an Email Partner / Email Contact button that was used (``kind`` = partner or contact; ``pdf`` = 1 when the PDF
    was downloaded with it). Any role may call it. It records that the email draft was opened; the site cannot know whether it was sent."""
    profile, config = scope.context(request)
    memo = memos.get_memo(profile, memo_id)   # another profile's memo is a 404
    kind = request.POST.get("kind", "")
    button = next((b for b in memo_mail.recipients(memo, config) if b["kind"] == kind), None)
    if button is None:
        raise FeesError("INVALID_MAIL", "This memo has no such email button.", status=422)
    who = button["nickname"] or button["email"]
    summary = f"Opened an email draft to the {kind} ({who}) for memo {memo['memo_number'] or '(draft)'}" + (", with the PDF downloaded" if request.POST.get("pdf") == "1" else "")
    history.record(profile, "email", "memo", memo_id, summary)
    return json_ok()


def _matter_groups(profile, firm_id):
    """The matters of one firm for the picker as ``[{"name": group name, "matters": [...]}]`` (active matters only)."""
    if not firm_id:
        return []
    groups = {}
    for matter in matters.list_matters(profile, firm_id=firm_id, status_filter="active"):
        groups.setdefault(matter.group.name if matter.group_id else "No partner", []).append(matter)
    return [{"name": name, "matters": rows} for name, rows in groups.items()]


def _picker(profile, matter_id="", firm_id=""):
    """What the single Firm then Matter picker shows. The matter chosen (posted again or linked as ``?matter=``) fixes the firm. Archived
    firms and matters are never listed or chosen. A matter that is not this profile's is ignored. ``ready`` is True once a firm and a
    matter are picked (a new firm, or a new matter in a firm, counts); until then the memo form is not shown."""
    new_firm = str(firm_id) == NEW
    chosen = None
    if new_firm:
        firm_id = ""
    elif str(matter_id).isdigit():
        chosen = matters.list_matters(profile).filter(pk=int(matter_id)).first()
        if chosen is not None and chosen.is_archived:
            chosen = None
    if chosen is not None:
        firm_id = chosen.firm_id
    firm_id = int(firm_id) if str(firm_id).isdigit() else None
    firm_rows = [f for f in firms_service.list_firms(profile, status_filter="all") if f.status != "archived"]
    if firm_id not in {f.pk for f in firm_rows}:
        firm_id = None
    if chosen is not None and chosen.firm_id != firm_id:
        chosen = None
    new_matter = new_firm or (str(matter_id) == NEW and firm_id is not None)
    return {
        "new_firm": new_firm,
        "new_matter": new_matter,
        "partners": list(Group.objects.filter(profile=profile, firm_id=firm_id).order_by("name")) if firm_id else [],
        "clients": clients_service.choices_for_firm(profile, firm_id),
        "chosen": chosen,
        "firm_id": firm_id,
        "firms": firm_rows,
        "matter_groups": _matter_groups(profile, firm_id),
        "ready": new_matter or chosen is not None,
    }


def _settings_text_defaults(profile):
    """The Settings defaults of the text boxes a matter can fill, as ``{field name: text}`` (only non-empty ones)."""
    blank = forms.blank_memo_form(settings_service.get_settings(profile))
    return {name: blank[name] for name in forms.MEMO_TEXT_FIELDS if blank.get(name)}


def _autofilled(profile, form, chosen):
    """Names of the text boxes whose value is still exactly what the Settings defaults and the chosen matter put there (computed here, so
    the page knows after a failed save which boxes were filled for you and which the user typed). Space separated, for the picker script."""
    expected = forms.blank_memo_form(settings_service.get_settings(profile))
    if chosen is not None:
        expected = forms.apply_matter_defaults(expected, chosen)
    return " ".join(n for n in forms.MEMO_TEXT_FIELDS if form.get(n) and form.get(n) == expected.get(n))


def _form_page(request, form, memo=None, based_on=None, errors=None, status=200):
    profile, _settings = scope.context(request)
    pdf = pdf_on(request)
    picker = None
    if memo is None:
        # After a failed save the firm comes back in the POST (hidden firm_id), not the query.
        firm = request.GET.get("firm") or request.POST.get("firm_id", "")
        picker = _picker(profile, form.get("matter_id", ""), firm)
        if based_on is not None:
            picker["ready"] = True   # a memo based on another already has its matter
        elif not picker["ready"] and str(form.get("matter_id", "")).isdigit():
            form = {**form, "matter_id": ""}   # an archived or missing matter is not a pick: choose again
        picker["autofilled"] = _autofilled(profile, form, picker["chosen"])
    return render_page(
        request,
        "fees/memo_form.html",
        {
            "form": form,
            "memo": memo,
            "based_on": based_on,
            "picker": picker,
            "party_types": settings_service.party_types(profile),
            "has_signature": word_template.has_signature(profile),
            "pdf_on": pdf,
            **(_mail_context(request, memo, _settings, pdf) if memo is not None else {}),
            "errors": errors or [],
        },
        status=status,
    )


def _failed(request, err, form, memo=None, based_on=None):
    """Show the form again with the error and what the user typed. A missing record is still a 404."""
    if err.status == 404:
        raise Http404(err.message)
    return _form_page(request, form, memo=memo, based_on=based_on, errors=[err.message], status=err.status)


def _saved(request, memo):
    messages.success(request, "Draft saved." if memo.is_draft else f"Memo {memo.memo_number} saved.")
    response = redirect("fees_memo_detail", memo_id=memo.pk)
    action = request.POST.get("action")
    if action in MAIL_ACTIONS:
        response["Location"] += "?mail=" + MAIL_ACTIONS[action]   # ... or the email: the memo page opens the draft (and the PDF)
    elif action == "save_export" and not memo.is_draft:
        response["Location"] += "?export=word"  # the memo page starts the Word download
    elif action == "save_export_pdf" and not memo.is_draft:
        response["Location"] += "?export=pdf"   # ... or the PDF
    return response


def pdf_on(request):
    """Whether this user gets a PDF button: they have not switched it off (My settings) and PDF export is connected."""
    if not getattr(request.user, "pdf_export", True):
        return False
    from fees.exports import pdf_graph

    return pdf_graph.available()


def _mail_context(request, memo, config, pdf_available):
    """``{"mail": ...}`` for a saved memo's page and form: its Email Partner / Email Contact buttons (Settings > Email).

    ``mail["auto"]`` is the button to run on arrival: a memo form's "Email Partner" / "Email Contact" saves, then lands on the memo
    page with ``?mail=partner`` (or ``contact``); it only counts when that memo has that button. ``pdf_available`` is ``pdf_on(request)``."""
    mail = memo_mail.mail_buttons(memo, config, pdf_available=pdf_available)
    wanted = request.GET.get("mail", "")
    mail["auto"] = wanted if any(b["kind"] == wanted for b in mail["buttons"]) else ""
    return {"mail": mail}


def _new_matter(profile, post, data, firm_id):
    """Creates the matter a new memo asks for (the memo form's addressee, cause title, Brief and party boxes become its defaults) in the
    firm ``firm_id``, and gives it the chosen partner and client. Runs inside ``_create``'s transaction."""
    defaults = {name: data[name] for name in matters.MEMO_DEFAULT_FIELDS if name in data}
    defaults["addressee_use_firm_name"] = False
    if "new_matter_short_name" in post:
        defaults["short_name"] = post.get("new_matter_short_name", "")
    group_id = int_or_none(post.get("new_group_id")) or matters.NO_PARTNER
    client = clients_service.resolve(profile, firm_id, int_or_none(post.get("new_client_id")), post.get("new_client_new", ""))
    # None when the Name box is removed in Settings: the service works the name out from the parties.
    matter = matters.create_matter(profile, firm_id, group_id, post.get("new_matter_name") if "new_matter_name" in post else None, **defaults)
    clients_service.set_matter_client(profile, matter, client)
    return matter


def _create(request, based_on=None):
    profile, _settings = scope.context(request)
    form = forms.echo_memo_form(request.POST, FORM_FIELDS)
    try:
        data = forms.memo_data_from_post(request.POST)
        firm_raw = (request.POST.get("firm_id") or "").strip()
        new_firm = firm_raw == NEW
        new_matter = new_firm or (request.POST.get("matter_id") or "").strip() == NEW
        if data["matter_id"] is None and not new_matter:
            raise FeesError("INVALID_MEMO", "Choose a firm and a matter before saving a memo.")
        is_draft = request.POST.get("action") == "draft"
        if is_draft and not drafts_on(_settings):
            raise FeesError("INVALID_MEMO", "Draft memos are switched off for this profile (Settings > Memos).")
        if is_draft:
            data["date"] = None   # a draft carries no date: it gets one when the memo is finalised
        with transaction.atomic():   # a new firm and matter are kept only together with the memo
            if new_matter:
                if new_firm:
                    firm = firms_service.create_firm(profile, request.POST.get("new_firm_name", ""))
                    firm_id = firm.pk
                else:
                    firm = firms_service.list_firms(profile).filter(pk=int(firm_raw) if firm_raw.isdigit() else -1).first()
                    if firm is None:
                        raise FeesError("INVALID_MEMO", "Choose a firm.")
                    if firm.status == "archived":
                        raise FeesError("INVALID_MEMO", "A new matter cannot be added to an archived firm.")
                    firm_id = firm.pk
                if not (data.get("addressee_line1") or "").strip():
                    data["addressee_line1"] = firm.name   # left blank: the memo and the new matter are addressed to the firm (D261)
                try:
                    data["matter_id"] = _new_matter(profile, request.POST, data, firm_id).pk
                except FeesError as err:
                    if err.status != 404:
                        raise
                    # A partner or client chosen in the New Matter boxes that is not in this firm is a bad entry, not a missing page.
                    raise FeesError(err.code, err.message, err.details, status=422) from err
            elif firm_raw and not matters.list_matters(profile, firm_id=int(firm_raw) if firm_raw.isdigit() else -1).filter(pk=data["matter_id"]).exists():
                raise FeesError("INVALID_MEMO", "That matter does not belong to the chosen firm.")
            memo = memos.create_memo(profile, data, is_draft=is_draft)
    except FeesError as err:
        return _failed(request, err, form, based_on=based_on)
    return _saved(request, memo)


@fees_read_write
@handle_fees_errors()
@require_http_methods(["GET", "HEAD", "POST"])
def memo_new(request):
    if request.method == "POST":
        return _create(request)
    profile, _settings = scope.context(request)
    config = settings_service.get_settings(profile)
    form = forms.blank_memo_form(config)
    matter_id = request.GET.get("matter", "").strip()
    firm_id = request.GET.get("firm", "").strip()
    if firm_id == NEW or matter_id == NEW:
        form["matter_id"] = NEW   # no JavaScript: the picker's button asked for a new firm and / or a new matter
        if firm_id.isdigit():
            firm = firms_service.list_firms(profile).filter(pk=int(firm_id)).first()
            if firm is not None:
                form["addressee_line1"] = firm.name   # a new matter in this firm starts addressed to the firm (D261)
    elif matter_id.isdigit():
        matter = matters.get_matter(profile, int(matter_id))
        if matter.is_archived:
            return _form_page(request, form)   # archived matters are not offered: choose a firm and matter first
        # The picker's own form sends the firm and the matter it last showed: a matter of another firm is left out (the firm was just changed).
        if not firm_id.isdigit() or int(firm_id) == matter.firm_id:
            form = forms.apply_matter_defaults(form, matter)
    return _form_page(request, form)


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def memo_picker(request):
    """JSON for the New Memo picker: the active firms and, for ``firm=ID``, that firm's active matters by group."""
    profile, _settings = scope.context(request)
    picker = _picker(profile, "", request.GET.get("firm", ""))
    return json_ok({
        "firm_id": picker["firm_id"],
        "firms": [{"id": f.pk, "name": f.name} for f in picker["firms"]],
        "partners": [{"id": g.pk, "name": g.name} for g in picker["partners"]],
        "clients": picker["clients"],
        "groups": [
            {"name": g["name"], "matters": [{"id": m.pk, "name": m.name} for m in g["matters"]]}
            for g in picker["matter_groups"]
        ],
    })


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def memo_matter_defaults(request):
    """JSON: the memo defaults of one matter (``?matter=ID``) as ``{field name: text}``, only the fields the matter fills. Reads only."""
    profile, _settings = scope.context(request)
    matter_id = request.GET.get("matter", "").strip()
    if not matter_id.isdigit():
        raise FeesError("INVALID_MEMO", "Choose a matter.")
    matter = matters.get_matter(profile, int(matter_id))   # another profile's matter is a 404
    values = forms.apply_matter_defaults({}, matter)
    values.pop("matter_id", None)
    return json_ok({"matter_id": matter.pk, "firm_id": matter.firm_id, "archived": matter.is_archived, "fields": values, "fallback": _settings_text_defaults(profile)})


@fees_read_write
@handle_fees_errors()
@require_http_methods(["GET", "HEAD", "POST"])
def memo_edit(request, memo_id):
    profile, _settings = scope.context(request)
    detail = memos.get_memo(profile, memo_id)
    if request.method == "GET":
        form = forms.memo_form_from_detail(detail)
        if detail["is_draft"] and not form["date"]:
            form["date"] = forms._today_iso()   # a draft has no date; finalising it starts from today
        return _form_page(request, form, memo=detail)
    form = forms.echo_memo_form(request.POST, FORM_FIELDS)
    try:
        data = forms.memo_data_from_post(request.POST)
        data["matter_id"] = detail["matter_id"]  # a memo never changes matter
        if detail["is_draft"] and (request.POST.get("action") == "draft" or request.POST.get("action") in MAIL_ACTIONS):
            data["date"] = None   # saved as a draft again: the date is removed (an Email button on a draft saves it as a draft, never numbers it)
        if detail["is_draft"] and request.POST.get("action") in ("save", "save_export", "save_export_pdf"):
            # "Save memo" on a draft: check it as a finished memo first, then save and number it together.
            memos.validate_memo_input(data, is_draft=False)
            with transaction.atomic():
                memos.update_memo(profile, memo_id, data)
                memo = memos.finalize_draft(profile, memo_id, data.get("custom_memo_number") or None)
        else:
            memo = memos.update_memo(profile, memo_id, data)
    except FeesError as err:
        return _failed(request, err, form, memo=detail)
    return _saved(request, memo)


@fees_read_write
@handle_fees_errors()
@require_http_methods(["GET", "HEAD", "POST"])
def memo_based_on(request, memo_id):
    profile, _settings = scope.context(request)
    if request.method == "POST":
        memos.get_memo(profile, memo_id)  # another profile's memo is a 404
        return _create(request, based_on=memo_id)
    source = memos.create_based_on(profile, memo_id)
    form = forms.memo_form_from_detail(source)
    form["date"] = forms._today_iso()   # a new memo, so today's date
    return _form_page(request, form, based_on=memo_id)


def _move_page(request, memo, errors=None, status=200):
    """The move confirmation page: a matter picker grouped by firm, active matters other than the current one."""
    profile, _settings = scope.context(request)
    by_firm = {}
    for matter in matters.list_matters(profile, status_filter="active"):
        if matter.pk != memo["matter_id"]:
            by_firm.setdefault(matter.firm.name, []).append(matter)
    groups = [{"firm": name, "matters": by_firm[name]} for name in sorted(by_firm, key=str.lower)]
    return render_page(
        request,
        "fees/memo_move.html",
        {"memo": memo, "firm_groups": groups, "errors": errors or []},
        status=status,
    )


@fees_editor
@handle_fees_errors()
@require_http_methods(["GET", "HEAD", "POST"])
def memo_move(request, memo_id):
    """Move a memo to another active matter. The number, payments and totals do not change."""
    profile, _settings = scope.context(request)
    memo = memos.get_memo(profile, memo_id)  # another profile's memo is a 404
    if request.method != "POST":
        return _move_page(request, memo)
    target = (request.POST.get("matter_id") or "").strip()
    try:
        if not target.isdigit():
            raise FeesError("INVALID_MEMO", "Choose the matter to move this memo to.")
        moved = memos.move_memo(profile, memo_id, int(target))
    except FeesError as err:
        if err.status == 404:
            raise Http404(err.message) from err
        return _move_page(request, memo, errors=[err.message], status=err.status)
    messages.success(request, f"Memo {moved.memo_number or '(draft)'} moved.")
    return redirect("fees_memo_detail", memo_id=memo_id)


@fees_editor
@handle_fees_errors()
@require_POST
def memo_delete(request, memo_id):
    profile, _settings = scope.context(request)
    memos.get_memo(profile, memo_id)  # another profile's memo is a 404 before the confirm check
    if request.POST.get("confirm") != "1":
        messages.error(request, "Tick the box to confirm that you want to delete this memo.")
        return redirect("fees_memo_detail", memo_id=memo_id)
    reuse = request.POST.get("reuse_number") == "1"
    memos.delete_memo(profile, memo_id, release_number=reuse)
    messages.success(request, "Memo deleted. Its number will be used by the next memo." if reuse else "Memo deleted.")
    return redirect("fees_memos")


@fees_editor
@handle_fees_errors()
@require_POST
def memo_write_off(request, memo_id):
    profile, config = scope.context(request)
    if not written_off_on(config):
        raise FeesError("INVALID_MEMO", "Written off memos is switched off in Settings.")
    written_off = request.POST.get("written_off") == "1"
    memos.set_memo_written_off(profile, memo_id, written_off)
    messages.success(request, "Memo written off." if written_off else "Write-off removed.")
    return redirect("fees_memo_detail", memo_id=memo_id)


@fees_editor
@handle_fees_errors()
@require_POST
def memo_finalise(request, memo_id):
    profile, _settings = scope.context(request)
    memo = memos.finalize_draft(profile, memo_id, (request.POST.get("custom_memo_number") or "").strip() or None)
    messages.success(request, f"Memo {memo.memo_number} numbered.")
    return redirect("fees_memo_detail", memo_id=memo_id)


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def preview_number(request):
    """JSON: the number the next memo of a date would get. Reads only; nothing is reserved."""
    profile, _settings = scope.context(request)
    date = forms.parse_date(request.GET.get("date")) or current_financial_year()
    return json_ok({"number": memos.preview_number(profile, date)})


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def preview_totals(request):
    """JSON: the fees a memo form would save, worked out by the one fee rule, and the total in words.

    Reads only. The form's JavaScript shows this as a preview; the save always recomputes on the server.
    """
    data = {}
    for name in forms.MEMO_COUNT_FIELDS:
        data[name] = forms.parse_int(request.GET.get(name), name.replace("_", " ").capitalize())
    for name in forms.MEMO_RATE_FIELDS:
        data[name] = forms.parse_decimal(request.GET.get(name), name.replace("_", " ").capitalize()) or 0
    for name in forms.MEMO_CUSTOM_FIELDS:
        data[name] = forms.parse_decimal(request.GET.get(name), name.replace("_", " ").capitalize())
    fees = memo_fees.resolve_memo_fees(data)
    return json_ok(
        {
            "fees_appearances": fees.fees_appearances,
            "fees_conferences": fees.fees_conferences,
            "fees_misc": fees.fees_misc,
            "total_fees": fees.total_fees,
            "words": fees_in_words(max(fees.total_fees, 0)),
        }
    )
