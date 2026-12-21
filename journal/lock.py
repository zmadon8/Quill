"""The Journal's passcode and lock.

State lives in two places:
* the database (``JournalSettings``): the passcode hash, the wrong-attempt counter and ``locked_until`` (the five-minute wait), so the wait
  cannot be skipped by clearing cookies or signing in again;
* the Django session: when the journal was unlocked and when it was last used. The lock timeout is enforced on every journal request here
  (server side); journal.js also locks the page at once when the timeout passes, and locks the session when a journal page loads in a tab that has no
  unlock flag (a new tab, or after a tab was closed). That second rule is browser-side only: the server does not learn that a tab closed, so
  until the timeout passes or a page loads and runs the script, a request to the server is still answered.

Nobody can read the passcode, an Admin included, and an Admin cannot reset it. The owner can reset it from the lock page by typing their
Quill login password (``reset_with_login_password``). It is a Django password hash (``make_password``).
"""
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from .models import JournalSettings

MAX_WRONG = 5
WAIT = timedelta(minutes=5)
MIN_LENGTH = 4
SESSION_UNLOCKED = "journal_unlocked_at"
SESSION_ACTIVE = "journal_last_active"

OK = "ok"
WRONG = "wrong"
WAITING = "waiting"


def get_settings(user):
    return JournalSettings.objects.filter(owner=user).first()


def has_passcode(row):
    return bool(row and row.passcode_hash)


def validate_new_passcode(code, again):
    if len(code or "") < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters for the passcode."
    if code != again:
        return "The two passcodes are not the same."
    return ""


def set_passcode(user, code):
    """Create or update the owner's row with a new passcode. Resets the wrong-attempt count and any wait."""
    row, _ = JournalSettings.objects.get_or_create(owner=user)
    row.passcode_hash = make_password(code)
    row.passcode_enabled = True  # setting a passcode (also from the command line) switches the lock back on
    row.failed_attempts = 0
    row.locked_until = None
    row.save(update_fields=["passcode_hash", "passcode_enabled", "failed_attempts", "locked_until"])
    return row


def disable_passcode(row):
    """Switch the passcode and lock off. The stored hash and the wrong-attempt counters are cleared; entries are untouched."""
    row.passcode_enabled = False
    row.passcode_hash = ""
    row.failed_attempts = 0
    row.locked_until = None
    row.save(update_fields=["passcode_enabled", "passcode_hash", "failed_attempts", "locked_until"])


def wait_remaining(row, now=None):
    """Seconds left of the five-minute wait, or 0."""
    now = now or timezone.now()
    if row is not None and row.locked_until and row.locked_until > now:
        return int((row.locked_until - now).total_seconds()) + 1
    return 0


def tries_left(row):
    return max(0, MAX_WRONG - (row.failed_attempts if row else 0))


def check_passcode(user, code):
    """Test a typed passcode for ``user`` and keep the counters. Returns ``(result, row)``.

    ``WAITING``: a wait is running; the code is not even looked at. ``WRONG``: counted, and the fifth wrong one starts the wait.
    ``OK``: the counter and the wait are cleared. The row is read under a lock so two quick guesses cannot both be counted as the first.
    """
    now = timezone.now()
    with transaction.atomic():
        row = JournalSettings.objects.select_for_update().get(owner=user)
        if wait_remaining(row, now):
            return WAITING, row
        if row.passcode_hash and check_password(code or "", row.passcode_hash):
            if row.failed_attempts or row.locked_until:
                row.failed_attempts = 0
                row.locked_until = None
                row.save(update_fields=["failed_attempts", "locked_until"])
            return OK, row
        row.failed_attempts += 1
        if row.failed_attempts >= MAX_WRONG:
            row.failed_attempts = 0
            row.locked_until = now + WAIT
        row.save(update_fields=["failed_attempts", "locked_until"])
        return (WAITING if row.locked_until else WRONG), row


def reset_with_login_password(user, password, code):
    """Check ``user``'s Quill login password and, when right, set the new passcode (entries are untouched). Returns ``(result, row)``.

    The wrong-attempt counter and the five-minute wait are the same ones the passcode uses: five wrong login passwords in a row start the
    five-minute wait, and while it runs the password is not looked at. Sharing them means no second guessing route around the limit.
    ``OK`` clears the counter and the wait and replaces the passcode hash.
    """
    now = timezone.now()
    with transaction.atomic():
        row = JournalSettings.objects.select_for_update().get(owner=user)
        if wait_remaining(row, now):
            return WAITING, row
        if user.check_password(password or ""):
            row.passcode_hash = make_password(code)
            row.failed_attempts = 0
            row.locked_until = None
            row.save(update_fields=["passcode_hash", "failed_attempts", "locked_until"])
            return OK, row
        row.failed_attempts += 1
        if row.failed_attempts >= MAX_WRONG:
            row.failed_attempts = 0
            row.locked_until = now + WAIT
        row.save(update_fields=["failed_attempts", "locked_until"])
        return (WAITING if row.locked_until else WRONG), row


def unlock(request):
    stamp = timezone.now().timestamp()
    request.session[SESSION_UNLOCKED] = stamp
    request.session[SESSION_ACTIVE] = stamp


def lock(request):
    request.session.pop(SESSION_UNLOCKED, None)
    request.session.pop(SESSION_ACTIVE, None)


def touch(request):
    request.session[SESSION_ACTIVE] = timezone.now().timestamp()


def is_unlocked(request, row):
    """True when the session was unlocked and the last journal request was within the owner's timeout. A stale session is locked on the spot."""
    unlocked = request.session.get(SESSION_UNLOCKED)
    active = request.session.get(SESSION_ACTIVE)
    if unlocked is None or active is None or row is None:
        return False
    timeout = max(1, row.lock_timeout_minutes) * 60
    if timezone.now().timestamp() - float(active) > timeout:
        lock(request)
        return False
    return True


def state_label(request, user):
    """'Open' or 'Locked' for Home. Never touches the session's activity time and never reads entries."""
    row = get_settings(user)
    unlocked = request.session.get(SESSION_UNLOCKED)
    active = request.session.get(SESSION_ACTIVE)
    if row is not None and not row.passcode_enabled:
        return "Open"
    if row is None or unlocked is None or active is None:
        return "Locked"
    return "Open" if timezone.now().timestamp() - float(active) <= max(1, row.lock_timeout_minutes) * 60 else "Locked"
