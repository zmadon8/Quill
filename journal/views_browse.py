"""Timeline, Calendar and Tags."""
import calendar as pycalendar
import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import entries as svc
from . import tags as tag_service
from .decorators import entries_required
from .models import SCOPE_JOURNAL, Entry, Tag
from .textutil import first_line
from .views_common import parse_date, shell

PAGE = 60


def _row(entry):
    return {"entry": entry, "title": entry.title, "line": first_line(entry.body), "tag_names": tag_service.names_for(entry)}


def _get_tag(request, pk):
    return get_object_or_404(Tag, pk=pk, owner=request.user, scope=SCOPE_JOURNAL)


def _int(text, default=None):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


@entries_required
def timeline(request):
    user = request.user
    year = _int(request.GET.get("year"))
    tag = Tag.objects.filter(pk=_int(request.GET.get("tag"), 0), owner=user, scope=SCOPE_JOURNAL).first()
    offset = max(0, _int(request.GET.get("offset"), 0))
    qs = Entry.objects.filter(owner=user, in_bin=False).prefetch_related("tags")
    if year:
        qs = qs.filter(entry_date__year=year)
    if tag:
        qs = qs.filter(entrytag__tag=tag)
    total = qs.count()
    page = list(qs.order_by("-entry_date", "sequence")[offset:offset + PAGE])
    counts = svc.month_counts(user, tag=tag, year=year)
    months = []
    for entry in page:
        key = (entry.entry_date.year, entry.entry_date.month)
        if not months or months[-1]["key"] != key:
            months.append({"key": key, "label": f"{pycalendar.month_name[key[1]]} {key[0]}", "count": counts.get(key, 0), "rows": []})
        months[-1]["rows"].append(_row(entry))
    keep = {k: v for k, v in (("year", year), ("tag", tag.pk if tag else None)) if v}
    more = f"{reverse('journal_timeline')}?{urlencode({**keep, 'offset': offset + PAGE})}" if offset + PAGE < total else ""
    context = shell(
        request, "timeline", "Timeline", months=months, total=total, shown=offset + len(page), years=svc.years(user), year=year, tag=tag,
        all_tags=[t for t, _n in tag_service.with_counts(user)], more_url=more, bin_count=Entry.objects.filter(owner=user, in_bin=True).count(),
    )
    return render(request, "journal/timeline.html", context)


@entries_required
def calendar_view(request):
    user = request.user
    go = parse_date(request.GET.get("go"))
    if go:
        return redirect("journal_day", day=go)
    today = svc.today()
    year = _int(request.GET.get("y"), today.year)
    month = _int(request.GET.get("m"), today.month)
    if not (1 <= month <= 12 and 1900 <= year <= 2200):
        year, month = today.year, today.month
    first = datetime.date(year, month, 1)
    weeks = list(pycalendar.Calendar(0).itermonthdates(year, month))
    lo, hi = weeks[0], weeks[-1]
    # The Calendar shows only titles: the day's first entry's title (or the owner's text for an untitled one, or nothing), plus "+N" for the others.
    untitled = request.journal.calendar_untitled_text
    firsts, counts = {}, {}
    for entry in Entry.objects.filter(owner=user, in_bin=False, entry_date__gte=lo, entry_date__lte=hi).order_by("entry_date", "sequence").only("entry_date", "title"):
        counts[entry.entry_date] = counts.get(entry.entry_date, 0) + 1
        firsts.setdefault(entry.entry_date, entry.title.strip() or untitled)
    days = [{"date": d, "out": d.month != month, "has": d in counts, "today": d == today, "preview": firsts.get(d, ""), "extra": counts.get(d, 1) - 1} for d in weeks]
    prev = (first - datetime.timedelta(days=1)).replace(day=1)
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    in_month = sum(1 for d in days if d["has"] and not d["out"])
    context = shell(
        request, "calendar", "Calendar", days=days, month_label=f"{pycalendar.month_name[month]} {year}", year=year, month=month,
        prev=prev, next=nxt, this_month=(year == today.year and month == today.month), in_month=in_month,
        year_choices=sorted({*svc.years(user), today.year, year}, reverse=True), today=today,
        dow=[pycalendar.day_abbr[i] for i in range(7)],
    )
    return render(request, "journal/calendar.html", context)


@entries_required
def tags_view(request):
    user = request.user
    counted = tag_service.with_counts(user)
    chosen = next((t for t, _n in counted if str(t.pk) == request.GET.get("tag", "")), None)
    rows = []
    if chosen:
        qs = Entry.objects.filter(owner=user, in_bin=False, entrytag__tag=chosen).prefetch_related("tags").order_by("-entry_date", "sequence")
        rows = [_row(e) for e in qs]
    context = shell(
        request, "tags", "Tags", counted=counted, chosen=chosen, rows=rows, confirm_delete=bool(chosen and request.GET.get("delete")),
        others=[t for t, _n in counted if chosen and t.pk != chosen.pk],
    )
    return render(request, "journal/tags.html", context)


def _back(tag=None):
    return redirect(f"{reverse('journal_tags')}?tag={tag.pk}" if tag else reverse("journal_tags"))


@entries_required
@require_POST
def tag_rename(request, pk):
    tag = _get_tag(request, pk)
    try:
        tag_service.rename(tag, request.POST.get("name", ""))
        messages.success(request, "Tag renamed.")
    except tag_service.TagError as exc:
        messages.error(request, str(exc))
    return _back(tag)


@entries_required
@require_POST
def tag_merge(request, pk):
    tag = _get_tag(request, pk)
    target = get_object_or_404(Tag, pk=_int(request.POST.get("into"), 0), owner=request.user, scope=SCOPE_JOURNAL)
    try:
        tag_service.merge(tag, target)
        messages.success(request, "Tags merged.")
    except tag_service.TagError as exc:
        messages.error(request, str(exc))
        return _back(tag)
    return _back(target)


@entries_required
@require_POST
def tag_delete(request, pk):
    tag = _get_tag(request, pk)
    tag_service.delete(tag)
    messages.success(request, "Tag deleted. No entry was deleted.")
    return _back()
