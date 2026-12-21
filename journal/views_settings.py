"""Journal settings: opening screen, lock timeout and the passcode. Reached from the Journal gear, never from the suite Settings."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from . import lock
from .decorators import journal_required
from .models import ALIGN_CHOICES, CALENDAR_TEXT_MAX, FOCUS_WIDTH_CHOICES, OPEN_LIBRARY, OPENING_CHOICES, TIMEOUT_CHOICES
from .views_common import shell


def _settings_nav(active):
    items = [("journal", "Journal", "journal_settings"), ("lock", "Passcode and lock", "journal_settings_lock"),
             ("library", "Library", "journal_settings_library"), ("export", "Backup and export", "journal_settings_export")]
    return [{"name": name, "url": reverse(url), "on": key == active} for key, name, url in items]


def _opening_choices(row):
    """Library is offered as the opening screen only while the Library is switched on."""
    if not row.entries_enabled:  # only the Library is left to open
        return [(value, label) for value, label in OPENING_CHOICES if value == OPEN_LIBRARY]
    return [(value, label) for value, label in OPENING_CHOICES if value != OPEN_LIBRARY or row.library_enabled]


@journal_required
def settings_page(request):
    row = request.journal
    if request.method == "POST":
        if request.POST.get("entries_enabled") in ("0", "1"):  # the form always sends 0, then 1 when ticked
            wanted = request.POST.get("entries_enabled") == "1"
            if wanted == row.entries_enabled:
                pass
            elif not wanted and not row.library_enabled:
                messages.error(request, "Turn the Library on first. The journal needs the entries or the Library.")
            else:
                row.entries_enabled = wanted
                row.save(update_fields=["entries_enabled"])
                messages.success(request, "Saved.")
        choice = request.POST.get("opening_screen", "")
        if choice in dict(_opening_choices(row)):
            row.opening_screen = choice
            row.save(update_fields=["opening_screen"])
            messages.success(request, "Saved.")
        if request.POST.get("show_on_this_day") in ("0", "1"):  # the form always sends 0, then 1 when ticked
            row.show_on_this_day = request.POST.get("show_on_this_day") == "1"
            row.save(update_fields=["show_on_this_day"])
            messages.success(request, "Saved.")
        if request.POST.get("open_older_read_only") in ("0", "1"):
            row.open_older_read_only = request.POST.get("open_older_read_only") == "1"
            row.save(update_fields=["open_older_read_only"])
            messages.success(request, "Saved.")
        if request.POST.get("thin_versions") in ("0", "1"):
            row.thin_versions = request.POST.get("thin_versions") == "1"
            row.save(update_fields=["thin_versions"])
            messages.success(request, "Saved.")
        if request.POST.get("focus_width") in dict(FOCUS_WIDTH_CHOICES):
            row.focus_width = request.POST["focus_width"]
            row.save(update_fields=["focus_width"])
            messages.success(request, "Saved.")
        if request.POST.get("default_align") in dict(ALIGN_CHOICES):
            row.default_align = request.POST["default_align"]
            row.save(update_fields=["default_align"])
            messages.success(request, "Saved.")
        if "calendar_untitled_text" in request.POST:  # omitted: unchanged. Blank is allowed (the Calendar then shows nothing for an untitled entry).
            row.calendar_untitled_text = " ".join(request.POST["calendar_untitled_text"].split())[:CALENDAR_TEXT_MAX]
            row.save(update_fields=["calendar_untitled_text"])
            messages.success(request, "Saved.")
        return redirect("journal_settings")
    return render(request, "journal/settings.html", shell(
        request, "", "Journal settings", jn_sub=_settings_nav("journal"), choices=_opening_choices(row), current=row.opening_screen,
        show_on_this_day=row.show_on_this_day, open_older_read_only=row.open_older_read_only, thin_versions=row.thin_versions,
        entries_enabled=row.entries_enabled, focus_widths=FOCUS_WIDTH_CHOICES, align_choices=ALIGN_CHOICES, default_align=row.default_align, focus_width=row.focus_width, calendar_untitled_text=row.calendar_untitled_text, calendar_text_max=CALENDAR_TEXT_MAX))


@journal_required
def lock_settings(request):
    row = request.journal
    errors = []
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "off" and row.passcode_enabled:
            result, row = lock.check_passcode(request.user, request.POST.get("current", ""))
            if result == lock.WAITING:
                errors.append("Too many wrong passcodes. Try again in %d min %02d s." % divmod(lock.wait_remaining(row), 60))
            elif result == lock.WRONG:
                errors.append("The current passcode is not right.")
            else:
                lock.disable_passcode(row)
                messages.success(request, "Passcode turned off. The journal opens without it.")
                return redirect("journal_settings_lock")
        elif action == "on" and not row.passcode_enabled:
            problem = lock.validate_new_passcode(request.POST.get("new", ""), request.POST.get("again", ""))
            if problem:
                errors.append(problem)
            else:
                lock.set_passcode(request.user, request.POST["new"])
                lock.unlock(request)
                messages.success(request, "Passcode turned on.")
                return redirect("journal_settings_lock")
        elif not row.passcode_enabled:
            errors.append("The passcode is off. Turn it on first.")
        elif action == "timeout":
            try:
                minutes = int(request.POST.get("lock_timeout_minutes", ""))
            except ValueError:
                minutes = 0
            if minutes in dict(TIMEOUT_CHOICES):
                row.lock_timeout_minutes = minutes
                row.save(update_fields=["lock_timeout_minutes"])
                messages.success(request, "Saved.")
                return redirect("journal_settings_lock")
            errors.append("Choose one of the times in the list.")
        else:
            problem = lock.validate_new_passcode(request.POST.get("new", ""), request.POST.get("again", ""))
            result, row = lock.check_passcode(request.user, request.POST.get("current", ""))
            if result == lock.WAITING:
                errors.append("Too many wrong passcodes. Try again in %d min %02d s." % divmod(lock.wait_remaining(row), 60))
            elif result == lock.WRONG:
                errors.append("The current passcode is not right.")
            elif problem:
                errors.append(problem)
            else:
                lock.set_passcode(request.user, request.POST["new"])
                messages.success(request, "Passcode changed.")
                return redirect("journal_settings_lock")
    row = lock.get_settings(request.user)
    return render(request, "journal/settings_lock.html", shell(
        request, "", "Journal settings", jn_sub=_settings_nav("lock"), timeouts=TIMEOUT_CHOICES, current=row.lock_timeout_minutes, passcode_enabled=row.passcode_enabled, errors=errors, min_length=lock.MIN_LENGTH))
