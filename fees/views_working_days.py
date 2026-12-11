"""Working Days (D262): the working days of each month of a financial year, typed as a number or ticked on a calendar, and the
"today counts as elapsed" switch shown on the Dashboard."""
import calendar
import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from fees import forms, scope
from fees.decorators import fees_editor, fees_read_write, handle_fees_errors
from fees.errors import FeesError
from fees.pages import render_page
from fees.services import fy_options
from fees.services import settings as settings_service
from fees.services.financial_year import current_financial_year
from fees.services.statistics.adjustments import list_working_days, save_working_days
from fees.services.statistics.periods import FY_MONTH_ORDER, ticked_elapsed
from fees.views_statistics import MONTH_NAMES, ensure_statistics_on, financial_year_param

#: Monday first, as the calendar grid is laid out.
WEEKDAY_LABELS = (("Mon", "Monday"), ("Tue", "Tuesday"), ("Wed", "Wednesday"), ("Thu", "Thursday"), ("Fri", "Friday"),
                  ("Sat", "Saturday"), ("Sun", "Sunday"))
NUMBER, CALENDAR = "number", "calendar"


def _year_of(fy, month):
    start = int(fy[:4])
    return start if month >= 4 else start + 1


def _months(fy, saved, today, today_counts):
    """The twelve months of ``fy`` for the page, April to March: mode, typed number, ticked days, calendar weeks and days gone by."""
    out = []
    for month in FY_MONTH_ORDER:
        year = _year_of(fy, month)
        row = saved.get(month) or {}
        dates = row.get("working_dates")
        ticked = set(dates or ())
        weeks = []
        for week in calendar.Calendar(firstweekday=0).monthdayscalendar(year, month):
            weeks.append([
                None if day == 0 else {"day": day, "checked": day in ticked, "weekday": index,
                                       "label": datetime.date(year, month, day).strftime("%A ") + f"{day} {MONTH_NAMES[month - 1]} {year}"}
                for index, day in enumerate(week)
            ])
        number = row.get("working_days", 0) or 0
        out.append({
            "month": month,
            "name": MONTH_NAMES[month - 1],
            "year": year,
            "mode": CALENDAR if dates is not None else NUMBER,
            "working_days": number,
            "ticked": len(ticked),
            "elapsed": ticked_elapsed(sorted(ticked), year, month, today, today_counts) if dates is not None else None,
            "weeks": weeks,
            "is_current": (year, month) == (today.year, today.month),
        })
    return out


def _posted_months(post, fy, saved):
    """``{month: (working days, ticked days or None)}`` for the months whose posted values differ from what is saved. Every month is
    read first, so a mistake anywhere raises before anything is saved."""
    changed = {}
    for month in FY_MONTH_ORDER:
        if f"mode__{month}" not in post:
            continue
        name = f"{MONTH_NAMES[month - 1]} {_year_of(fy, month)}"
        mode = post.get(f"mode__{month}")
        row = saved.get(month) or {}
        if mode == CALENDAR:
            last = calendar.monthrange(_year_of(fy, month), month)[1]
            days = set()
            for text in post.getlist(f"day__{month}"):
                if not str(text).isdigit() or not 1 <= int(text) <= last:
                    raise FeesError("INVALID_NUMBER", f"{name}: {text} is not a day of the month.")
                days.add(int(text))
            dates = sorted(days)
            if row.get("working_dates") != dates:
                changed[month] = (len(dates), dates)
        elif mode == NUMBER:
            try:
                number = forms.parse_int(post.get(f"working_days__{month}"), "Working days")
            except FeesError as err:
                raise FeesError(err.code, f"{name}: {err.message}") from err
            if number > calendar.monthrange(_year_of(fy, month), month)[1]:
                raise FeesError("INVALID_NUMBER", f"{name}: Working days cannot be more than the days in the month.")
            if row.get("working_dates") is not None or (row.get("working_days") or 0) != number:
                changed[month] = (number, None)
        else:
            raise FeesError("INVALID_NUMBER", f"{name}: choose Number or Calendar.")
    return changed


def next_financial_year(today=None):
    """The financial year after the current one (on 11 December 2026: 2027-28), so its working days can be set ahead (D263)."""
    start = int(current_financial_year(today)[:4]) + 1
    return f"{start}-{(start + 1) % 100:02d}"


def _page_url(fy):
    return reverse("fees_working_days") + "?" + urlencode({"fy": fy})


@fees_read_write
@handle_fees_errors(fallback="fees_dashboard")
@require_http_methods(["GET", "HEAD", "POST"])
def working_days(request):
    """The Working Days page of one financial year (``?fy=``, the current one by default); its Save is for an Editor."""
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    if request.method == "POST":
        fy = financial_year_param(request.POST)
        try:
            changed = _posted_months(request.POST, fy, list_working_days(profile, fy))
        except FeesError as err:
            messages.error(request, f"Nothing was saved. {err.message}")
        else:
            save_working_days(profile, fy, changed)
            if changed:
                messages.success(request, f"Working days for {fy} saved ({len(changed)} month{'s' if len(changed) != 1 else ''} changed).")
            else:
                messages.info(request, "No changes to save.")
        return redirect(_page_url(fy))
    fy = financial_year_param(request.GET)
    settings = settings_service.get_settings(profile)
    today = datetime.date.today()
    upcoming = next_financial_year(today)
    return render_page(
        request,
        "fees/working_days.html",
        {
            "fy": fy,
            # The next financial year is always offered, so its working days can be entered before it starts (D263).
            "fy_options": fy_options.financial_year_options(profile, settings["initial_financial_year"], [fy, upcoming]),
            "next_fy": upcoming,
            "months": _months(fy, list_working_days(profile, fy), today, settings["working_today_elapsed"]),
            "weekdays": WEEKDAY_LABELS,
            "today_counts": settings["working_today_elapsed"],
            "is_current_year": fy == current_financial_year(),
        },
    )


@fees_editor
@handle_fees_errors(fallback="fees_dashboard")
@require_POST
def working_days_today(request):
    """The Dashboard tick box: whether today counts as elapsed for months whose working days are ticked (Editor)."""
    profile, config = scope.context(request)
    ensure_statistics_on(config)
    on = request.POST.getlist("today_elapsed")[-1:] == ["1"]
    settings_service.update_settings(profile, {"working_today_elapsed": on})
    messages.success(request, "Today now counts as elapsed." if on else "Today no longer counts as elapsed.")
    return redirect(reverse("fees_dashboard") + "#working-days")
