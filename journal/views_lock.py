"""The lock page (set a passcode on the first visit, then open the journal) and Lock now."""
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import lock
from .decorators import gate, journal_required
from .models import OPEN_CALENDAR, OPEN_LIBRARY, OPEN_TIMELINE


def _next_url(request):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target.startswith("/journal/") and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return target
    return ""


def _page(request, row, setting_up, error="", wait=0, status=200):
    context = {
        "page_title_text": "Journal", "setting_up": setting_up, "error": error, "wait_seconds": wait, "wait_min": wait // 60, "wait_sec": wait % 60, "next": _next_url(request),
        "timeout": (row.lock_timeout_minutes if row else 10), "min_length": lock.MIN_LENGTH, "on_lock_page": True,
    }
    return render(request, "journal/lock.html", context, status=status)


@journal_required
def landing(request):
    row = request.journal
    target = {OPEN_TIMELINE: "journal_timeline", OPEN_CALENDAR: "journal_calendar"}.get(row.opening_screen, "journal_today")
    if row.opening_screen == OPEN_LIBRARY and row.library_enabled:  # a switched-off Library opens Today instead
        target = "journal_library"
    return redirect(target)


@gate
def lock_page(request):
    row = lock.get_settings(request.user)
    setting_up = not lock.has_passcode(row)
    destination = _next_url(request) or reverse("journal_landing")
    if request.method != "POST":
        if not setting_up and lock.wait_remaining(row):
            return _page(request, row, False, "Too many wrong passcodes.", lock.wait_remaining(row))
        if not setting_up and lock.is_unlocked(request, row):
            return redirect(destination)
        return _page(request, row, setting_up)
    if setting_up:
        code, again = request.POST.get("passcode", ""), request.POST.get("passcode_again", "")
        problem = lock.validate_new_passcode(code, again)
        if problem:
            return _page(request, row, True, problem)
        lock.set_passcode(request.user, code)
        lock.unlock(request)
        return redirect(destination)
    result, row = lock.check_passcode(request.user, request.POST.get("passcode", ""))
    if result == lock.OK:
        lock.unlock(request)
        return redirect(destination)
    if result == lock.WAITING:
        return _page(request, row, False, "Too many wrong passcodes.", lock.wait_remaining(row))
    left = lock.tries_left(row)
    return _page(request, row, False, "That passcode is not right. %d %s left before a five-minute wait." % (left, "try" if left == 1 else "tries"))


@gate
@require_POST
def lock_now(request):
    lock.lock(request)
    if request.headers.get("x-requested-with") == "fetch" or request.content_type == "application/json":
        return JsonResponse({"locked": True})
    return redirect("journal_lock")
