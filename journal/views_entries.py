"""Today, an entry by date or id, a new or second entry, autosave, version history, Bin confirmation and the suggestion lists."""
import json

from django.contrib import messages
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import date as date_filter
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import entries as svc
from .models import Entry
from . import markdown, search, tags
from .decorators import entries_required, journal_required
from .textutil import first_line, fold, word_count
from .views_common import conflict_response, parse_base, parse_date, shell


def _neighbour(user, entry, newer):
    """The owner's nearest older (or newer) entry by date, then sequence, then id. Bin entries and other people's are never returned."""
    before, order = ("gt", ("entry_date", "sequence", "id")) if newer else ("lt", ("-entry_date", "-sequence", "-id"))
    d, s, i = f"entry_date__{before}", f"sequence__{before}", f"id__{before}"
    found = Entry.objects.filter(owner=user, in_bin=False).filter(
        Q(**{d: entry.entry_date}) | Q(entry_date=entry.entry_date, **{s: entry.sequence}) | Q(entry_date=entry.entry_date, sequence=entry.sequence, **{i: entry.pk})
    ).order_by(*order).first()
    if found is not None:
        found.first = first_line(found.body, 90)
    return found


def _editor(request, entry, day, new=False, focus_on=False):
    """Render the editor for ``entry`` (None: nothing stored yet, the first keystroke creates it) on ``day``."""
    user = request.user
    same_day = svc.entries_on(user, day)
    if entry is not None:
        position = next((i for i, e in enumerate(same_day, 1) if e.pk == entry.pk), 1)
        total = len(same_day)
    elif new:
        position = total = len(same_day) + 1
    else:
        position = total = 1
    query = (request.GET.get("q") or "").strip()
    # Older entries open for reading (Edit switches in place) when the owner's setting is on; today's, new and blank days open ready to type.
    read_only = bool(entry is not None and day != svc.today() and request.journal.open_older_read_only)
    context = shell(
        request, "today" if day == svc.today() else "", f"{day:%A}, {day.day} {day:%B %Y}", jn_focus_on=focus_on,
        entry=entry, day=day, is_new=new, same_day=same_day, position=position, total=total,
        tag_names=tags.names_for(entry) if entry else [], on_this_day=svc.on_this_day(user, day) if request.journal.show_on_this_day else [],
        read_html=markdown.render(entry.body, search.words(query)) if (entry and (query or read_only)) else "", query=query, read_only=read_only,
        body_html=markdown.render(entry.body) if entry else "",
        words=word_count(entry.body) if entry else 0, is_today=(day == svc.today()),
        changed_ms=int(entry.changed_at.timestamp() * 1000) if entry else 0,
        version_count=entry.versions.count() if entry else 0,
        default_align=request.journal.default_align if entry is None else "",
        draft_key=("entry:%s" % entry.pk) if entry else ("new:%s:%s" % (day.isoformat(), "second" if new else "first")),
    )
    if read_only:
        context.update(older_entry=_neighbour(user, entry, False), newer_entry=_neighbour(user, entry, True))
    for other in context["on_this_day"]:
        other.first = first_line(other.body, 120)
        other.tag_names = tags.names_for(other)
    return render(request, "journal/entry.html", context)


@entries_required
def today_view(request):
    day = svc.today()
    found = svc.entries_on(request.user, day)
    return _editor(request, found[0] if found else None, day, focus_on=request.GET.get("focus") == "1")


@entries_required
def day_view(request, day):
    found = svc.entries_on(request.user, day)
    return _editor(request, found[0] if found else None, day)


@entries_required
def entry_view(request, pk):
    entry = svc.get_entry(request.user, pk)
    return _editor(request, entry, entry.entry_date)


@entries_required
def new_page(request):
    """Command+N: choose the date for a new entry."""
    return render(request, "journal/new.html", shell(request, "", "New entry", today=svc.today()))


@entries_required
def new_start(request):
    day = parse_date(request.GET.get("date"), svc.today())
    if svc.entries_on(request.user, day):
        return redirect(f"{reverse('journal_second')}?date={day.isoformat()}")
    return redirect("journal_day", day=day)


@entries_required
def second_view(request):
    day = parse_date(request.GET.get("date"), svc.today())
    return _editor(request, None, day, new=True)


def _json(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


@entries_required(api=True)
@require_POST
def autosave(request):
    """Save from the editor. The row is created by the first save (never by opening the page)."""
    data = _json(request)
    if data is None:
        return JsonResponse({"error": "Bad request"}, status=400)
    day = parse_date(data.get("date"))
    if day is None:
        return JsonResponse({"error": "Choose a valid date."}, status=400)
    entry = None
    if data.get("id"):
        try:
            entry = svc.get_entry(request.user, int(data["id"]))
        except (ValueError, TypeError):
            raise Http404("No such entry") from None
    names = data.get("tags")
    if names is not None and not (isinstance(names, list) and all(isinstance(n, str) for n in names)):
        return JsonResponse({"error": "Bad tags"}, status=400)
    payload = {"title": str(data.get("title") or ""), "body": str(data.get("body") or ""), "location": str(data.get("location") or ""), "tags": names}
    base, base_ok = parse_base(data)
    if not base_ok:
        return JsonResponse({"error": "Bad request"}, status=400)
    try:
        saved, created = svc.save(request.user, payload, entry=entry, day=day, new=bool(data.get("new")) and entry is None, base_ms=base)
    except svc.Conflict as conflict:
        return conflict_response(conflict.entry)
    return JsonResponse({
        "id": saved.pk, "created": created, "url": reverse("journal_entry", args=[saved.pk]),
        "date": saved.entry_date.isoformat(), "saved_at": timezone.localtime(saved.changed_at).strftime("%-I:%M %p").lower(),
        "changed_ms": svc.changed_ms(saved),
    })


@entries_required
def versions_view(request, pk):
    entry = svc.get_entry(request.user, pk)
    items = svc.versions(entry)
    chosen = None
    if request.GET.get("v"):
        chosen = next((v for v in items if str(v.pk) == request.GET["v"]), None)
        if chosen is None:
            raise Http404("No such version")
    chosen = chosen or (items[0] if items else None)
    context = shell(
        request, "", "Version history", entry=entry, versions=items, chosen=chosen, is_latest=(chosen is not None and items and chosen.pk == items[0].pk),
        html=markdown.render(chosen.body) if chosen else "", tag_names=tags.names_for(entry),
    )
    return render(request, "journal/versions.html", context)


@entries_required
@require_POST
def version_restore(request, pk, version_pk):
    entry = svc.get_entry(request.user, pk)
    version = get_object_or_404(entry.versions, pk=version_pk)
    svc.restore_version(entry, version)
    return redirect("journal_entry", pk=entry.pk)


def _versions_confirm(request, obj, back, heading, text, count, label, action, hidden=None):
    return render(request, "journal/versions_confirm.html", shell(
        request, "", heading, back=back, heading=heading, text=text, count=count, label=label, action=action, hidden=hidden or {}))


@entries_required
def version_delete(request, pk, version_pk):
    """Delete one old version (never the current text). GET asks first; POST deletes."""
    entry = svc.get_entry(request.user, pk)
    version = get_object_or_404(entry.versions, pk=version_pk)
    back = reverse("journal_versions", args=[entry.pk])
    if request.method == "POST":
        svc.delete_version(entry, version)
        messages.success(request, "Version deleted.")
        return redirect(back)
    if version.pk == svc.versions(entry)[0].pk:
        raise Http404("No such version")
    return _versions_confirm(request, entry, back, "Delete this version?", "Saved %s. The current text is not touched." % date_filter(timezone.localtime(version.saved_at), "j M Y, g:i a"),
                             1, "Delete version", reverse("journal_version_delete", args=[entry.pk, version.pk]))


@entries_required
def versions_delete_older(request, pk):
    """Delete the versions older than 30 days, 90 days or a year, or all but the current one. GET shows the count; POST deletes."""
    entry = svc.get_entry(request.user, pk)
    choice = request.POST.get("older") or request.GET.get("older", "")
    qs = svc.older_versions(entry, choice)  # a bad choice is a 404
    back = reverse("journal_versions", args=[entry.pk])
    if request.method == "POST":
        count = svc.delete_older(entry, choice)
        messages.success(request, "%d version%s deleted." % (count, "" if count == 1 else "s"))
        return redirect(back)
    return _versions_confirm(request, entry, back, "Delete old versions?", svc.older_text(choice), qs.count(), "Delete versions",
                             reverse("journal_versions_delete_older", args=[entry.pk]), {"older": choice})


@entries_required
def bin_confirm(request, pk):
    entry = svc.get_entry(request.user, pk)
    if request.method == "POST":
        svc.move_to_bin(entry)
        return redirect("journal_bin")
    return render(request, "journal/bin_confirm.html", shell(request, "", "Move to Bin", entry=entry))


@entries_required(api=True)
@require_GET
def suggest_tags(request):
    prefix = fold(request.GET.get("q", ""))
    names = sorted((t.name for t in tags.owner_tags(request.user) if prefix in fold(t.name)), key=fold)
    return JsonResponse({"tags": names[:12]})


@journal_required(api=True)
@require_GET
def suggest_locations(request):
    return JsonResponse({"locations": search.locations(request.user, request.GET.get("q", ""), library=request.journal.library_enabled)})



@journal_required(api=True)
@require_POST
def ping(request):
    """Counts as use (the decorator refreshes the last-use time). The page calls it now and then while the owner reads or scrolls."""
    return JsonResponse({"ok": True})
