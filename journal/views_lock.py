"""The lock page (set a passcode on the first visit, then open the journal) and Lock now."""
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import lock
from .decorators import gate, journal_required
from .home import name as journal_name
from .models import OPEN_CALENDAR, OPEN_LIBRARY, OPEN_TIMELINE, OPEN_TODAY_FOCUS


def _next_url(request):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target.startswith("/journal/") and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return target
    return ""


def _page(request, row, setting_up, error="", wait=0, status=200):
    context = {
        "page_title_text": "", "setting_up": setting_up, "error": error, "wait_seconds": wait, "wait_min": wait // 60, "wait_sec": wait % 60, "next": _next_url(request),
        "timeout": (row.lock_timeout_minutes if row else 10), "min_length": lock.MIN_LENGTH, "on_lock_page": True,
    }
    return render(request, "journal/lock.html", context, status=status)


@journal_required
def landing(request):
    row = request.journal
    if not row.entries_enabled:  # only the Library is left
        return redirect("journal_library")
    target = {OPEN_TIMELINE: "journal_timeline", OPEN_CALENDAR: "journal_calendar"}.get(row.opening_screen, "journal_today")
    if row.opening_screen == OPEN_LIBRARY and row.library_enabled:  # a switched-off Library opens Today instead
        target = "journal_library"
    if row.opening_screen == OPEN_TODAY_FOCUS:  # only this redirect asks for Focus; the Today tab opens normally
        return redirect(reverse("journal_today") + "?focus=1")
    return redirect(target)


@gate
def lock_page(request):
    row = lock.get_settings(request.user)
    if row is not None and not row.passcode_enabled:  # passcode switched off: nothing to unlock
        return redirect("journal_landing")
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
    row = lock.get_settings(request.user)
    if row is not None and not row.passcode_enabled:
        return JsonResponse({"locked": False}) if request.headers.get("x-requested-with") == "fetch" or request.content_type == "application/json" else redirect("journal_landing")
    lock.lock(request)
    if request.headers.get("x-requested-with") == "fetch" or request.content_type == "application/json":
        return JsonResponse({"locked": True})
    return redirect("journal_lock")


@gate
def lock_reset(request):
    """Forgot passcode: the signed-in owner types their Quill login password and a new passcode twice. Never available to an Admin for someone else."""
    row = lock.get_settings(request.user)
    if row is not None and not row.passcode_enabled:
        return redirect("journal_landing")
    if not lock.has_passcode(row):  # no journal started yet: nothing to reset, same 404 as an unstarted journal elsewhere
        raise Http404("No journal passcode to reset")
    context = {"page_title_text": "", "on_lock_page": True, "min_length": lock.MIN_LENGTH, "error": "", "wait_seconds": lock.wait_remaining(row)}
    context["wait_min"], context["wait_sec"] = divmod(context["wait_seconds"], 60)
    if request.method != "POST":
        if context["wait_seconds"]:
            context["error"] = "Too many wrong attempts."
        return render(request, "journal/lock_reset.html", context)
    code, again = request.POST.get("passcode", ""), request.POST.get("passcode_again", "")
    problem = lock.validate_new_passcode(code, again)
    if problem:
        context["error"] = problem
        return render(request, "journal/lock_reset.html", context)
    result, row = lock.reset_with_login_password(request.user, request.POST.get("login_password", ""), code)
    if result == lock.OK:
        lock.unlock(request)
        messages.success(request, "Your %s passcode was changed. Every entry was kept." % journal_name())
        return redirect("journal_landing")
    if result == lock.WAITING:
        context["error"] = "Too many wrong attempts."
        context["wait_seconds"] = lock.wait_remaining(row)
        context["wait_min"], context["wait_sec"] = divmod(context["wait_seconds"], 60)
        return render(request, "journal/lock_reset.html", context)
    left = lock.tries_left(row)
    context["error"] = "That is not your Quill password. %d %s left before a five-minute wait." % (left, "try" if left == 1 else "tries")
    return render(request, "journal/lock_reset.html", context)
