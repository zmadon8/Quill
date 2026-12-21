"""Gates for every Journal view: switched on, signed in, granted by an Admin, then (for most views) unlocked.

``gate`` is for the lock and set-up pages. ``journal_required`` adds the unlock check, refreshes the last-use time (the inactivity clock) and
sets ``request.journal`` to the owner's ``JournalSettings``. A request that needs data returns a redirect to the lock page, or for
``api=True`` views a JSON 401 ``{"locked": true}`` so the editor can keep the text on the device and show the lock.
"""
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache

from . import lock


def _check(request):
    """Raise 404 when the Journal is off or the Admin has not granted this user access."""
    if not getattr(settings, "JOURNAL_ENABLED", False):
        raise Http404("Journal is switched off")
    if not request.user.journal_enabled:
        raise Http404("The Journal is not enabled for this user")


def gate(view):
    @wraps(view)
    @never_cache
    @login_required
    def wrapper(request, *args, **kwargs):
        _check(request)
        return view(request, *args, **kwargs)

    return wrapper


def journal_required(view=None, *, api=False, quiet=False):
    """Decorate a view. ``quiet=True`` does not count the request as use (nothing uses it yet; kept for a future idle ping)."""

    def decorate(func):
        @wraps(func)
        @never_cache
        @login_required
        def wrapper(request, *args, **kwargs):
            _check(request)
            row = lock.get_settings(request.user)
            if row is not None and not row.passcode_enabled:  # the owner turned the passcode off: no lock screen, no timeout
                pass
            elif not lock.has_passcode(row) or not lock.is_unlocked(request, row):
                if api:
                    return JsonResponse({"locked": True, "url": reverse("journal_lock")}, status=401)
                target = reverse("journal_lock")
                if request.method == "GET":
                    target += "?" + urlencode({"next": request.get_full_path()})
                return redirect(target)
            if not quiet:
                lock.touch(request)
            request.journal = row
            return func(request, *args, **kwargs)

        return wrapper

    return decorate(view) if view is not None else decorate


def library_required(view=None, *, api=False):
    """Like ``journal_required`` and, when the Library is switched off in the journal settings, a 404 (nothing is deleted).

    There is no second passcode: the Library uses the journal's unlock.
    """

    def decorate(func):
        @wraps(func)
        def inner(request, *args, **kwargs):
            if not request.journal.library_enabled:
                raise Http404("The Library is switched off")
            return func(request, *args, **kwargs)

        return journal_required(api=api)(inner)

    return decorate(view) if view is not None else decorate


def entries_required(view=None, *, api=False):
    """Like ``journal_required`` and, when the regular entries are switched off in the journal settings, a 404 (nothing is deleted)."""

    def decorate(func):
        @wraps(func)
        def inner(request, *args, **kwargs):
            if not request.journal.entries_enabled:
                raise Http404("Entries are switched off")
            return func(request, *args, **kwargs)

        return journal_required(api=api)(inner)

    return decorate(view) if view is not None else decorate
