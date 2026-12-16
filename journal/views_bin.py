"""The Bin: deleted entries wait 30 days, then are removed for good."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import entries as svc
from .decorators import journal_required
from .models import Entry
from .textutil import first_line
from .views_common import shell


@journal_required
def bin_view(request):
    svc.purge_bin(user=request.user)  # lazy tidy-up as well as the nightly journal_purge_bin command
    rows = [{"entry": e, "line": first_line(e.body), "left": svc.days_left(e)} for e in svc.binned(request.user)]
    return render(request, "journal/bin.html", shell(request, "", "Bin", rows=rows, days=svc.BIN_DAYS))


@journal_required
@require_POST
def restore(request, pk):
    svc.restore_from_bin(svc.get_entry(request.user, pk, include_bin=True))
    messages.success(request, "Entry restored.")
    return redirect("journal_bin")


@journal_required
@require_POST
def delete_now(request, pk):
    svc.get_entry(request.user, pk, include_bin=True).delete()
    messages.success(request, "Entry deleted for good.")
    return redirect("journal_bin")


@journal_required
@require_POST
def empty(request):
    Entry.objects.filter(owner=request.user, in_bin=True).delete()
    messages.success(request, "Bin emptied.")
    return redirect("journal_bin")
