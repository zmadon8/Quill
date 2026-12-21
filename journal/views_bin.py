"""The Bin: deleted entries and Library items wait 30 days, then are removed for good."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import entries as svc
from . import library
from .decorators import journal_required
from .models import Entry, LibraryItem
from .textutil import first_line
from .views_common import shell


@journal_required
def bin_view(request):
    svc.purge_bin(user=request.user)  # lazy tidy-up as well as the nightly journal_purge_bin command
    rows = []
    if request.journal.entries_enabled:  # switched-off entries keep their Bin out of sight too
        rows = [{"entry": e, "line": first_line(e.body), "left": svc.days_left(e), "when": e.binned_at} for e in svc.binned(request.user)]
    if request.journal.library_enabled:  # a switched-off Library keeps its items (and its Bin) out of sight
        rows += [{"item": i, "line": first_line(i.body), "left": svc.days_left(i), "when": i.binned_at} for i in library.binned(request.user)]
    rows.sort(key=lambda r: r["when"], reverse=True)
    return render(request, "journal/bin.html", shell(request, "", "Bin", rows=rows, days=svc.BIN_DAYS))


@journal_required
@require_POST
def restore(request, pk):
    _entries_on(request)
    svc.restore_from_bin(svc.get_entry(request.user, pk, include_bin=True))
    messages.success(request, "Entry restored.")
    return redirect("journal_bin")


@journal_required
@require_POST
def delete_now(request, pk):
    _entries_on(request)
    svc.get_entry(request.user, pk, include_bin=True).delete()
    messages.success(request, "Entry deleted for good.")
    return redirect("journal_bin")


def _entries_on(request):
    if not request.journal.entries_enabled:
        raise Http404("Entries are switched off")


def _library_item(request, pk):
    if not request.journal.library_enabled:
        raise Http404("The Library is switched off")
    item = library.get_item(request.user, pk, include_bin=True)
    if not item.in_bin:
        raise Http404("Not in the Bin")
    return item


@journal_required
@require_POST
def restore_item(request, pk):
    library.restore_from_bin(_library_item(request, pk))
    messages.success(request, "Item restored.")
    return redirect("journal_bin")


@journal_required
@require_POST
def delete_item(request, pk):
    _library_item(request, pk).delete()
    messages.success(request, "Item deleted for good.")
    return redirect("journal_bin")


@journal_required
@require_POST
def empty(request):
    if request.journal.entries_enabled:
        Entry.objects.filter(owner=request.user, in_bin=True).delete()
    if request.journal.library_enabled:
        LibraryItem.objects.filter(owner=request.user, in_bin=True).delete()
    messages.success(request, "Bin emptied.")
    return redirect("journal_bin")
