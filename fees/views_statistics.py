"""Statistics: the period table, the pivot, saved views, the year-end page and the statistics exports."""
import re
from urllib.parse import urlencode

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from fees import scope
from fees.decorators import fees_editor, fees_read_write, fees_reader, handle_fees_errors
from fees.errors import FeesError
from fees.models import Memo
from fees.exports import tax_summary, xlsx
from fees.pages import TEXT_TYPE, XLSX_TYPE, file_response, flag, int_or_none, json_ok, render_page
from fees.services import filter_options, firms, fy_options, prefs, statistics
from fees.services.financial_year import current_financial_year
from fees.services.heavy import heavy_operation
from fees.services.statistics.periods import total_of
from fees.services.statistics.projection import PROJECTED_MEASURES, project_months
from fees.projection_charts import running_total_svg, year_columns_svg

_FY_RE = re.compile(r"^\d{4}-\d{2}$")
_GRANULARITIES = ("month", "quarter", "financialYear")
#: What the Show By drop-down calls each choice (the values stay the same in addresses and saved views).
GRANULARITY_LABELS = {"month": "Month", "quarter": "Quarter", "financialYear": "Financial Year"}
_OPTION_FLAGS = (
    "pro_rate_current_month",
    "exclude_future_months",
    "exclude_current_month",
)


_TABS = ("standard", "explore")
#: Fiscal-year order of the calendar months (April first).
FY_MONTHS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)
MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
MEASURES = (
    ("billed", "Amount Billed"),
    ("received", "Amount Received"),
    ("receivedPlusTds", "Received + TDS"),
    ("appearances", "Appearances"),
    ("conferences", "Conferences"),
    ("drafts", "Drafts"),
    ("memos", "Memos (count)"),
    ("matters", "Matters (distinct)"),
    ("mattersNew", "Matters (new)"),
    ("appearancesPerWeek", "Appearances / Week (time rows)"),
    ("feesPerWeek", "Fees / Week (time rows)"),
)
ROW_DIMS = (
    ("month", "Month"),
    ("quarter", "Quarter"),
    ("financialYear", "Financial Year"),
    ("calendarMonth", "Calendar Month (across years)"),
    ("firm", "Firm"),
    ("partner", "Partner"),
    ("client", "Client"),
    ("matter", "Matter"),
)
COL_DIMS = (
    ("none", "None (single column)"),
    ("financialYear", "Financial Year"),
    ("calendarMonth", "Calendar Month"),
)
#: The added figures of the Edit Statistics grid (working days are on the Working Days page, D262).
_ADJUSTMENT_COUNTS = ("extra_appearances", "extra_conferences", "extra_drafts", "extra_recovered")
#: Added figures that are money (a decimal box, shown as money), with their own column name.
_ADJUSTMENT_MONEY_ADDS = {"extra_recovered": "Add amount recovered"}
_ADJUSTMENT_OVERRIDES = (
    "override_appearances", "override_conferences", "override_drafts",
    "override_billed", "override_received", "override_received_plus_tds",
)


def ensure_statistics_on(config):
    """Raise ``STATISTICS_DISABLED`` (409) when the user has Statistics switched off (owner decision 3).

    Nothing in the statistics engine runs when it is off, so every Statistics page, data, explore, saved
    view, adjustment and export view calls this first. ``config`` is the settings from ``scope.context``.
    """
    if config is not None and not config.statistics_enabled:
        raise FeesError("STATISTICS_DISABLED")


def is_page_post(request):
    """True when a form on the Statistics page posted (it wants a redirect back, not JSON)."""
    return request.POST.get("return_to") in ("statistics", "settings")


def page_post(request, action, done, _to="fees_statistics", _fragment="", **query):
    """Run ``action`` for a page form: flash ``done`` or its error and go back to the page ``_to``
    (the Statistics page unless told otherwise; ``_fragment`` such as ``#settings-years`` is added last)."""
    query = {k: v for k, v in query.items() if not k.endswith("fy") or v == "" or _FY_RE.match(v)}
    try:
        action()
        messages.success(request, done)
    except FeesError as err:
        if err.status == 404:
            raise Http404(err.message) from err
        messages.error(request, err.message)
    return redirect(reverse(_to) + "?" + urlencode(query) + _fragment)


def financial_year_param(query, key="fy", default=True):
    """A financial year label from the query string (``YYYY-YY``); the current one when absent."""
    text = (query.get(key) or "").strip()
    if not text:
        return current_financial_year() if default else None
    if not _FY_RE.match(text):
        raise FeesError("INVALID_FINANCIAL_YEAR", "A financial year looks like 2026-27.")
    return text


def period_inputs(query, granularity):
    """``(fy, fy_field, options)`` for the period table (D254). Show By Month or Quarter needs one year (the current one when
    none is given) and ``fy_field`` is that year. Show By Financial Year shows every year, or only the chosen one and later
    ones (``min_financial_year``), and ``fy_field`` is "" for every year; ``fy`` is then still the current year for the
    links that need one."""
    options = stat_options(query)
    fy = financial_year_param(query)
    if granularity != "financialYear":
        return fy, fy, options
    chosen = financial_year_param(query, default=False) or ""
    if chosen:
        options["min_financial_year"] = max(chosen, options.get("min_financial_year") or chosen)
    return fy, chosen, options


def granularity_param(query):
    text = (query.get("granularity") or "month").strip()
    if text not in _GRANULARITIES:
        raise FeesError("INVALID_GRANULARITY", "Choose month, quarter or financialYear.")
    return text


def stat_options(query):
    """The period-engine options present in the query string."""
    options = {}
    for key in _OPTION_FLAGS:
        if key in query:
            options[key] = flag(query.get(key))
    minimum = (query.get("min_financial_year") or "").strip()
    if minimum:
        if not _FY_RE.match(minimum):
            raise FeesError("INVALID_FINANCIAL_YEAR", "A financial year looks like 2026-27.")
        options["min_financial_year"] = minimum
    return options


#: The Standard table's rows: the export rows, then the working days (entered for the period, and completed up to today).
STANDARD_ROWS = xlsx.STAT_METRIC_ROWS + (
    ("working_days_entered", "Working Days", False),
    ("days_completed", "Working Days Completed", False),
)


def _table(stats):
    """The rows of the period table: one per metric, one value per period."""
    rows = []
    for key, label, is_money in xlsx.STAT_METRIC_ROWS:
        rows.append(
            {"label": label, "money": is_money, "cells": [period.get(key) for period in stats["periods"]]}
        )
    return rows


def _display_table(stats):
    """The period table for the page: like ``_table`` but with the working-days rows and a Total for every metric. The Total adds up
    the counts and amounts, and works out the rates (% Recovered, Fees / Day, the per-week figures) from those totals by the same
    formulas as each period. A figure entered by hand looks like any other (owner round 2026-11). The JSON endpoint keeps using ``_table``."""
    periods = stats["periods"]
    totals = total_of(periods) if periods else {}
    rows = []
    for key, label, is_money in STANDARD_ROWS:
        cells = [{"value": period.get(key), "current": bool(period.get("is_current_month"))} for period in periods]
        total = totals.get(key)
        rows.append({"key": key, "label": label, "money": is_money, "cells": cells, "total": total})
    return rows


def metric_choices(visible):
    """Every metric of the Standard table as ``{"key", "label", "on"}`` for the Metrics box; all on when the user has not chosen."""
    return [{"key": key, "label": label, "on": visible is None or key in visible} for key, label, _money in STANDARD_ROWS]


def _shown(key, value):
    """A stored replacement as the grid shows it: the appearance, conference and draft counts are kept as decimals in the database
    (3.00), but they are whole numbers, so they show (and are sent back) as 3."""
    if value is not None and key in ("override_appearances", "override_conferences", "override_drafts") and value == value.to_integral_value():
        return int(value)
    return value


def _added(key, value):
    """An added figure as the grid shows it: the added amount recovered without ".00" when whole, blank when 0 (0 is the default)."""
    if key in _ADJUSTMENT_MONEY_ADDS:
        if not value:
            return ""
        return int(value) if value == value.to_integral_value() else value
    return value


def adjustment_rows(profile, fy, saved=None):
    """Twelve month rows in financial-year order, each with the saved adjustment values (blank when none).

    ``saved`` may be the year's adjustments already read (``{month: row}``), to save the query."""
    if saved is None:
        saved = {row["month"]: row for row in statistics.list_adjustments(profile, fy)}
    rows = []
    for month in FY_MONTHS:
        row = saved.get(month) or {}
        rows.append(
            {
                "month": month,
                "name": MONTH_NAMES[month - 1],
                "counts": [
                    {"key": key, "label": _ADJUSTMENT_MONEY_ADDS.get(key) or key.replace("_", " ").capitalize(),
                     "value": _added(key, row.get(key, 0)), "money": key in _ADJUSTMENT_MONEY_ADDS}
                    for key in _ADJUSTMENT_COUNTS
                ],
                "overrides": [
                    {"key": key, "label": key[len("override_"):].replace("_", " ").capitalize(), "value": _shown(key, row.get(key))}
                    for key in _ADJUSTMENT_OVERRIDES
                ],
            }
        )
    return rows


def build_projection(profile, mode, measure, options, unit, stats=None, from_fy=None, to_fy=None):
    """The Projected Totals chart of ``measure`` (a key of ``PROJECTED_MEASURES``) for the current financial year.

    ``mode`` "month": the running total, April to March, solid so far and dashed to 31 March. ``mode`` "year": one column a
    financial year (``from_fy`` to ``to_fy`` when given), the current one stacked. ``stats`` may be the period statistics
    already worked out for the same mode, to save the queries. Returns ``{chart, plan, money, label, note}``: ``chart`` is
    None (and ``note`` says why) before any working day of the year is completed.
    """
    current = current_financial_year()
    label, money = next((lab, m) for k, lab, m in PROJECTED_MEASURES if k == measure)
    result = {"chart": None, "plan": None, "money": money, "label": label, "note": "", "fy": current, "mode": mode}
    reusable = stats is not None and stats.get("financial_year") == current and not options.get("exclude_current_month")
    options = {k: v for k, v in options.items() if k != "exclude_current_month"}
    if mode == "month" and reusable:
        months = stats
    else:
        months = statistics.get_period_statistics(profile, "month", current, options)
    periods = months["periods"]
    plan = project_months([p[measure] for p in periods], [(p["working_days"], p["days_completed"]) for p in periods], money)
    if plan is None:
        result["note"] = (f"No working days are entered for {current} up to today, so nothing can be projected. "
                          "Enter them in Settings, Start Years & Statistics.")
        return result
    if mode == "month":
        now = next((i for i, p in enumerate(periods) if p.get("is_current_month")), 11)
        chart = running_total_svg([p["label"] for p in periods], plan, now, label, money, unit)
    else:
        if stats is None or stats.get("granularity") != "financialYear":
            stats = statistics.get_period_statistics(profile, "financialYear", None, options)
        rows = [p for p in reversed(stats["periods"])
                if (not from_fy or p["key"] >= from_fy) and (not to_fy or p["key"] <= to_fy)]
        years = [(p["label"], p[measure], plan["projected"] if p["key"] == current else None) for p in rows]
        if all(p["key"] != current for p in rows) and (not to_fy or current <= to_fy) and (not from_fy or current >= from_fy):
            years.append((current, plan["so_far"], plan["projected"]))
        chart = year_columns_svg(years, label, money, unit)
    result.update(chart=chart, plan=plan)
    return result


def projection_context(profile, granularity, fy, stats, options, query, unit):
    """Projected Totals on the Standard tab: Show By Month (the current year) draws the running total, Show By Financial Year
    the stacked year columns; anything else gets a short note instead of a chart."""
    current = current_financial_year()
    measure = _choice(query, "chart", [(k, label) for k, label, _money in PROJECTED_MEASURES], "amount_billed")
    context = {
        "projection_fy": current,
        "projection_measures": [(k, lab) for k, lab, _m in PROJECTED_MEASURES],
        "projection_measure": measure,
    }
    if granularity == "quarter" or (granularity == "month" and fy != current):
        context["projection"] = {"chart": None, "note": f"Show By Month for {current}, or By Financial Year, to see the projected totals."}
        return context
    context["projection"] = build_projection(profile, "month" if granularity == "month" else "year", measure, options, unit, stats)
    return context


#: Explore's "Show As" choices: the table, a chart of it, or the Projected Totals of the chosen measure.
EXPLORE_VIEWS = (
    ("table", "Table"),
    ("bar", "Bars (Grouped)"),
    ("stacked", "Bars (Stacked)"),
    ("line", "Line"),
    ("projected", "Projected Totals"),
)
#: Explore measure -> the period key Projected Totals uses (the measures that can be projected).
EXPLORE_PROJECTED = {
    "billed": "amount_billed",
    "received": "amount_received",
    "receivedPlusTds": "amount_received_plus_tds",
    "appearances": "num_appearances",
    "conferences": "num_conferences",
    "drafts": "num_drafts",
}


def explore_projection(profile, chosen, unit):
    """Projected Totals for Explore's choices, or a note saying which choices it needs."""
    if chosen["measure"] not in EXPLORE_PROJECTED:
        return {"chart": None, "note": "Projected Totals are for Amount Billed, Amount Received, Received + TDS, Appearances, "
                                        "Conferences and Drafts. Choose one of those as the Measure."}
    if chosen["row_dim"] not in ("month", "financialYear"):
        return {"chart": None, "note": "Projected Totals need Rows by Month or by Financial Year."}
    if chosen["firm_id"]:
        return {"chart": None, "note": "Projected Totals are for the whole Fee Register: choose All Firms."}
    mode = "month" if chosen["row_dim"] == "month" else "year"
    return build_projection(profile, mode, EXPLORE_PROJECTED[chosen["measure"]], {}, unit,
                            from_fy=chosen["from_fy"] or None, to_fy=chosen["to_fy"] or None)


def _choice(query, key, choices, default):
    value = (query.get(key) or default).strip()
    return value if value in dict(choices) else default


def _explore_context(profile, query, unit="full"):
    """The Explore tab: the chosen pivot settings, the pivot as table rows, and the saved views with their links."""
    chosen = {
        "measure": _choice(query, "measure", MEASURES, "billed"),
        "row_dim": _choice(query, "row_dim", ROW_DIMS, "financialYear"),
        "col_dim": _choice(query, "col_dim", COL_DIMS, "none"),
        # Opening Explore (no From Financial Year in the address) starts at the present financial year; choosing
        # "Earliest" sends an empty value, which means no lower limit.
        "from_fy": (financial_year_param(query, "from_fy", default=False) or "") if "from_fy" in query
        else current_financial_year(),
        "to_fy": financial_year_param(query, "to_fy", default=False) or "",
        "firm_id": int_or_none(query.get("firm_id")),
        "view": _choice(query, "view", EXPLORE_VIEWS, "table"),
    }
    req = {key: chosen[key] for key in ("measure", "row_dim", "col_dim")}
    for key in ("from_fy", "to_fy", "firm_id"):
        if chosen[key]:
            req[key] = chosen[key]
    options = filter_options.explore_options(profile, chosen)
    context = {"chosen": chosen, "firm_choices": options["firms"], "explore_years": options["years"],
               "pivot": None, "pivot_error": ""}
    try:
        pivot = statistics.get_pivot(profile, req)
    except FeesError as err:
        if err.status == 404:
            raise
        context["pivot_error"] = err.message
        return context
    columns = pivot["columns"]
    rows = [
        {"label": row["label"], "values": [row["cells"].get(col["key"]) for col in columns], "total": row["total"]}
        for row in pivot["rows"]
    ]
    context["pivot"] = {
        "money": pivot["money"],
        "columns": columns,
        "rows": rows,
        "totals": [pivot["column_totals"].get(col["key"]) for col in columns],
        "grand_total": pivot["grand_total"],
        "adjusted": pivot.get("adjusted", False),
        "adjustments_left_out": pivot.get("adjustments_left_out", False),
    }
    if chosen["view"] == "projected":
        context["projection"] = explore_projection(profile, chosen, unit)
    context["chart_data"] = {
        "money": pivot["money"],
        "columns": [col["label"] for col in columns],
        "rows": [{"label": row["label"], "values": row["values"]} for row in rows],
    }
    return context


def saved_view_query(view):
    """The Explore link that opens a saved view."""
    query = {"tab": "explore", "measure": view["measure"], "row_dim": view["row_dim"], "col_dim": view["col_dim"],
             # Always sent, so a view saved with "Earliest" stays Earliest (no value now means the present year).
             "from_fy": view.get("from_fy") or ""}
    for key in ("to_fy", "firm_id"):
        if view.get(key):
            query[key] = view[key]
    return urlencode(query)


@fees_reader
@handle_fees_errors()
@require_safe
def statistics_page(request):
    profile, config = scope.context(request)
    if config is not None and not config.statistics_enabled:
        return render_page(request, "fees/statistics.html", {"stats_off": True})
    tab = _choice(request.GET, "tab", [(t, t) for t in _TABS], "standard")
    granularity = granularity_param(request.GET)
    fy, fy_field, options = period_inputs(request.GET, granularity)
    context = {
        "tab": tab,
        "granularity": granularity,
        "fy": fy,
        "fy_field": fy_field,
        "fy_all_label": "All years" if granularity == "financialYear" else "",
        "granularities": _GRANULARITIES,
        "granularity_choices": [(g, GRANULARITY_LABELS[g]) for g in _GRANULARITIES],
        "money_unit": config.money_unit,
        "months": MONTH_NAMES,
        "fy_options": fy_options.financial_year_options(profile, config.initial_financial_year, fy),
        # Draft memos are counted as issued today (D251); the page says so when there are any.
        "draft_memo_count": Memo.objects.filter(profile=profile, is_draft=True).count(),
    }
    if tab == "standard":
        stats = statistics.get_period_statistics(
            profile, granularity, None if granularity == "financialYear" else fy, options
        )
        visible = prefs.get_metrics(profile, request.user)
        table = _display_table(stats)
        context.update({
            "stats": stats,
            "table": table if visible is None else [row for row in table if row["key"] in visible] or table,
            "metric_choices": metric_choices(visible),
        })
        context.update(projection_context(profile, granularity, fy, stats, options, request.GET,
                                          config.money_unit))
    else:
        context.update(_explore_context(profile, request.GET, config.money_unit))
        context["explore_views"] = EXPLORE_VIEWS
        context["fy_options"] = fy_options.financial_year_options(
            profile, config.initial_financial_year, (context["chosen"]["from_fy"], context["chosen"]["to_fy"]),
            only_years=context["explore_years"],
        )
        context.update(
            measures=MEASURES, row_dims=ROW_DIMS, col_dims=COL_DIMS,
            saved_views=[dict(v, query=saved_view_query(v)) for v in statistics.list_saved_views(profile)],
        )
    return render_page(request, "fees/statistics.html", context)


@fees_reader
@handle_fees_errors()
@require_http_methods(["GET", "HEAD", "POST"])
def save_metrics(request):
    """Save which metric rows the signed-in user's Standard table shows (any role: it is their own display choice, not fee data).
    Nothing ticked shows every metric. A GET just goes back to the Standard tab."""
    profile, _config = scope.context(request)
    query = {"tab": "standard"}
    if request.method == "POST":
        known = {key for key, _label, _money in STANDARD_ROWS}
        prefs.set_metrics(profile, request.user, [k for k in request.POST.getlist("metric") if k in known])
        messages.success(request, "Metrics saved.")
        granularity = request.POST.get("granularity", "")
        year = (request.POST.get("fy") or "").strip()
        if granularity in _GRANULARITIES:
            query["granularity"] = granularity
        if _FY_RE.match(year):
            query["fy"] = year
    return redirect(reverse("fees_statistics") + "?" + urlencode(query))


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def data(request):
    """JSON: the period table."""
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    granularity = granularity_param(request.GET)
    fy, _fy_field, options = period_inputs(request.GET, granularity)
    stats = statistics.get_period_statistics(
        profile, granularity, None if granularity == "financialYear" else fy, options
    )
    return json_ok({"statistics": stats, "rows": _table(stats)})


@fees_reader
@handle_fees_errors(json=True)
@require_safe
def explore(request):
    """JSON: a pivot of one measure over a row dimension and an optional column dimension."""
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    query = request.GET
    req = {
        "measure": (query.get("measure") or "billed").strip(),
        "row_dim": (query.get("row_dim") or "financialYear").strip(),
        "col_dim": (query.get("col_dim") or "none").strip(),
    }
    firm_id = int_or_none(query.get("firm_id"))
    if firm_id is not None:
        req["firm_id"] = firm_id
    for key in ("from_fy", "to_fy"):
        value = financial_year_param(query, key, default=False)
        if value:
            req[key] = value
    return json_ok({"pivot": statistics.get_pivot(profile, req)})


@fees_read_write
@handle_fees_errors(json=True)
@require_http_methods(["GET", "HEAD", "POST"])
def saved_views(request):
    """JSON: the saved pivot views (GET); save a new one (POST, Editor)."""
    profile, config = scope.context(request)
    if request.method == "POST":
        post = request.POST

        def save():
            ensure_statistics_on(config)
            view_input = {
                "name": post.get("name", ""),
                "measure": (post.get("measure") or "").strip(),
                "row_dim": (post.get("row_dim") or "").strip(),
                "col_dim": (post.get("col_dim") or "").strip(),
            }
            for key in ("from_fy", "to_fy"):
                view_input[key] = financial_year_param(post, key, default=False) or ""
            firm_id = int_or_none(post.get("firm_id"))
            if firm_id is not None:
                firms.get_firm(profile, firm_id)  # another profile's firm is a 404
                view_input["firm_id"] = firm_id
            statistics.save_saved_view(profile, view_input)

        if is_page_post(request):
            back = {"tab": "explore"}
            for key in ("measure", "row_dim", "col_dim", "from_fy", "to_fy", "firm_id"):
                if post.get(key):
                    back[key] = post.get(key)
            return page_post(request, save, "View saved.", **back)
        save()
        return json_ok({"views": statistics.list_saved_views(profile)}, status=201)
    ensure_statistics_on(config)
    return json_ok({"views": statistics.list_saved_views(profile)})


@fees_editor
@handle_fees_errors(json=True)
@require_POST
def saved_view_delete(request, view_id):
    profile, config = scope.context(request)

    def delete():
        ensure_statistics_on(config)
        return statistics.delete_saved_view(profile, view_id)

    if is_page_post(request):
        return page_post(request, delete, "View deleted.", tab="explore")
    return json_ok({"views": delete()})


@fees_reader
@handle_fees_errors()
@require_safe
def year_end(request):
    profile, config = scope.context(request)
    if config is not None and not config.statistics_enabled:
        return render_page(request, "fees/statistics.html", {"stats_off": True})
    fy = financial_year_param(request.GET)
    summary = statistics.get_year_end_summary(profile, fy, stat_options(request.GET))
    return render_page(request, "fees/year_end.html", {"fy": fy, "summary": summary})


@fees_reader
@handle_fees_errors()
@require_safe
def explain(request):
    """Explain Statistics: the formula and meaning of every metric (a fixed page, no figures, no queries beyond the page's own)."""
    _profile, config = scope.context(request)
    if config is not None and not config.statistics_enabled:
        return render_page(request, "fees/statistics.html", {"stats_off": True})
    return render_page(request, "fees/statistics_explain.html", {"tab": "standard"})


@fees_reader
@handle_fees_errors()
@require_safe
def export_statistics(request):
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    granularity = granularity_param(request.GET)
    fy, _fy_field, options = period_inputs(request.GET, granularity)
    result = xlsx.export_statistics(
        profile, granularity, None if granularity == "financialYear" else fy, options
    )
    return file_response(result, XLSX_TYPE)


@fees_reader
@handle_fees_errors()
@require_safe
def export_annual(request):
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    fy = financial_year_param(request.GET)
    with heavy_operation("annual_export"):
        result = xlsx.export_annual_summary(profile, fy, stat_options(request.GET))
    return file_response(result, XLSX_TYPE)


@fees_reader
@handle_fees_errors()
@require_safe
def export_tax_summary(request):
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    fy = financial_year_param(request.GET)
    return file_response(tax_summary.export_tax_summary(profile, fy, stat_options(request.GET)), TEXT_TYPE)
