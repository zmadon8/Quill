"""Fee Register landing, Dashboard and the dashboard KPI endpoint (design section 5).

Thin views: they read through ``fees.services`` and hand the result to a template. No view bumps
``data_version``; the services do that when they write.
"""
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from fees import scope
from fees.services import dashboard_panels
from fees.decorators import fees_editor, fees_reader, handle_fees_errors
from fees.pages import TAB_URL_NAMES, dashboard_on, json_ok, overdue_on, render_page, written_off_on
from fees.services import dashboard, memo_lists, prefs
from fees.services import settings as settings_service


def selected_kpis(config):
    """The KPI ids to show, in the saved order; every KPI when none is saved."""
    return dashboard.selected_kpi_ids(config)


def _kpi_rows(values, chosen, projected=None):
    """One row per chosen box; a "This Year" total also carries its projected figure for the year (None when there is none)."""
    projected = projected or {}
    rows = []
    for kpi in chosen:
        value = values.get(kpi, 0)
        rows.append(
            {
                "id": kpi,
                "label": dashboard.KPI_LABELS[kpi],
                "value": value,
                "money": dashboard.kpi_kind(kpi) == "money",
                "projected": projected.get(kpi),
            }
        )
    return rows


#: The default Dashboard (nobody chose boxes): these figures large, then one table of the period figures, then the rest.
HEADLINE_KPIS = ("billed_this_month", "received_this_month", "total_outstanding", "memos_awaiting_payment")
PERIOD_ROWS = (("Billed", "billed"), ("Received", "received"), ("Memos", "memos"), ("Appearances", "appearances"),
               ("Conferences", "conferences"), ("Drafts (documents)", "drafts"))
PERIOD_COLUMNS = (("This month", "this_month"), ("This year", "this_year"), ("Last 30 days", "last30"))


def _kpi_layout(rows, explicit):
    """How the boxes are laid out. A saved choice keeps its boxes in its own order (``{"boxes": rows}``). The default keeps
    every figure but groups them: ``headline`` boxes, a ``table`` of metric rows by period columns, and the ``other`` boxes."""
    if explicit:
        return {"boxes": rows}
    by_id = {row["id"]: row for row in rows}
    headline = [by_id[k] for k in HEADLINE_KPIS if k in by_id]
    placed = {row["id"] for row in headline}
    table = []
    for label, stem in PERIOD_ROWS:
        cells = [by_id.get(f"{stem}_{suffix}") for _heading, suffix in PERIOD_COLUMNS]
        if any(cells):
            table.append({"label": label, "cells": cells})
            placed.update(cell["id"] for cell in cells if cell)
    other = [row for row in rows if row["id"] not in placed]
    return {"headline": headline, "table": table, "columns": [heading for heading, _suffix in PERIOD_COLUMNS], "other": other}


@fees_reader
@require_safe
def landing(request):
    """``/fees/``: open the user's chosen first page (the ``default_tab`` setting)."""
    profile, settings = scope.context(request)
    tab = prefs.personal_default_tab(profile, request.user, settings) if profile is not None else ""
    if tab == "dashboard" and not dashboard_on(settings):
        tab = "memos"  # the Dashboard is switched off: open Memos instead of a page that is not there
    name = TAB_URL_NAMES.get(tab, "fees_memos")
    return redirect(name)


def _dashboard_off(request):
    """With the Dashboard switched off its address opens the person's first page instead (never a loop: the landing
    page does not send anyone to a switched-off Dashboard)."""
    _profile, settings = scope.context(request)
    return None if dashboard_on(settings) else redirect("fees_landing")


@fees_reader
@handle_fees_errors()
@require_safe
def dashboard_page(request):
    off = _dashboard_off(request)
    if off is not None:
        return off
    profile, _settings = scope.context(request)
    config = settings_service.for_user(settings_service.get_settings(profile), request.user)
    kpis = dashboard.get_dashboard_kpis(profile, settings=config)
    chosen = selected_kpis(config)
    if not overdue_on(config):
        chosen = [k for k in chosen if k != "amount_overdue"]  # no Overdue box when Overdue is off
    if not written_off_on(config):
        chosen = [k for k in chosen if k != "written_off_total"]  # no Written Off box when Written off memos is off
    shown = {k: kpis[k] for k in chosen if k in kpis}
    panels = dashboard_panels.get_panels(profile, chart=request.GET.get("chart", "billed"))
    rows = _kpi_rows(kpis, chosen, dashboard.projected_kpis(profile, shown) if config.get("statistics_enabled", True) else {})
    explicit = any(k.strip() in dashboard.KPI_GROUPS for k in str(config.get("dashboard_kpis") or "").split(","))
    return render_page(
        request,
        "fees/dashboard.html",
        {
            "kpi_rows": rows,
            "kpi_layout": _kpi_layout(rows, explicit),
            "kpis_enabled": bool(config.get("statistics_enabled", True)),
            "recent_matters": memo_lists.list_recent_matters(profile),
            "panels": panels,
            "chart_empty": not any(m.get("amount") or m.get("extra") for m in panels.get("months", [])),
            "money_unit": config.get("money_unit", "full"),
            "today_counts": config.get("working_today_elapsed", True),
        },
    )


def _tick_state(request, kpi, chosen):
    """Whether the Dashboard boxes tick for ``kpi`` is ticked: as saved, or all / none after the All and None buttons."""
    tick = request.GET.get("tick")
    if tick in ("all", "none"):
        return tick == "all"
    return kpi in chosen


def kpi_choice_context(request, config):
    """What the Dashboard boxes choice on Settings > Years And Statistics shows: every box in its group (ticked or not), and the order.

    Moved from the Dashboard's own Customise panel (owner round 2026-12): the choice is a setting, so it is on the Settings page.
    """
    chosen = selected_kpis(config)
    if not overdue_on(config):
        chosen = [k for k in chosen if k != "amount_overdue"]
    if not written_off_on(config):
        chosen = [k for k in chosen if k != "written_off_total"]
    return {
        "kpi_groups": [
            {
                "title": title,
                "items": [{"id": kpi, "label": dashboard.KPI_LABELS[kpi], "on": _tick_state(request, kpi, chosen)} for kpi in ids
                          if (kpi != "amount_overdue" or overdue_on(config)) and (kpi != "written_off_total" or written_off_on(config))],
            }
            for title, ids in dashboard.KPI_DISPLAY_GROUPS
        ],
        "kpi_order": [{"id": kpi, "label": dashboard.KPI_LABELS[kpi], "first": i == 0, "last": i == len(chosen) - 1} for i, kpi in enumerate(chosen)],
        "kpi_order_value": ",".join(chosen),
    }


@fees_editor
@handle_fees_errors()
@require_POST
def save_kpis(request):
    """Save which boxes the Dashboard shows and in what order. Nothing ticked means all of them.

    The arrow buttons work without JavaScript: they submit the form with ``move=<id>:up|down``.
    """
    profile, _settings = scope.context(request)
    tick = request.POST.get("select")
    if tick in ("all", "none"):  # the All and None buttons: show the boxes again all ticked or all clear, save nothing
        return redirect(reverse("fees_settings") + "?tab=years&tick=" + tick + "#dashboard-boxes")
    chosen = dashboard.order_kpis(
        request.POST.getlist("kpi"),
        [k for k in request.POST.get("order", "").split(",") if k],
        request.POST.get("move", ""),
    )
    settings_service.update_settings(profile, {"dashboard_kpis": ",".join(chosen)})
    if request.POST.get("move"):
        return redirect(reverse("fees_settings") + "?tab=years#dashboard-boxes")
    messages.success(request, "Dashboard boxes saved.")
    return redirect(reverse("fees_settings") + "?tab=years#dashboard-boxes")


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def kpi_json(request):
    """JSON: every KPI and the saved selection."""
    profile, _settings = scope.context(request)
    config = settings_service.for_user(settings_service.get_settings(profile), request.user)
    values = dashboard.get_dashboard_kpis(profile, settings=config)
    return json_ok({"kpis": values, "selected": selected_kpis(config), "enabled": bool(config["statistics_enabled"])})


def kpis(request):
    """``dashboard/kpis/``: GET is the JSON for any role, POST saves the selection (Editor)."""
    if request.method == "POST":
        return save_kpis(request)
    return kpi_json(request)
