"""Encryption of journal text at rest (Fernet from ``cryptography``).

The key comes from the environment (``JOURNAL_ENCRYPTION_KEY``), never from the passcode, so a forgotten passcode cannot lose the journal.
``JOURNAL_ENCRYPTION_KEY_OLD`` (comma separated) lists earlier keys: new text is written with the first key and any listed key can read,
which is how a key is rotated (``journal_reencrypt`` is not needed to keep reading; rewriting rows with the new key happens as entries are saved).

With no key set: developer mode and tests (``settings.JOURNAL_ALLOW_DEV_KEY``) use a key derived from DJANGO_SECRET_KEY and the journal
shows a warning (``DEV_KEY_WARNING``); production raises ``JournalKeyMissing``, which the views turn into a plain-language page.
Nothing here ever falls back silently in production.
"""
import base64
import hashlib

from django.conf import settings

DEV_KEY_WARNING = "The Journal is using a development key derived from DJANGO_SECRET_KEY. Set JOURNAL_ENCRYPTION_KEY before real use."


class JournalKeyMissing(Exception):
    """No usable encryption key is configured, so the journal must not open."""


def _dev_key():
    digest = hashlib.sha256(b"quill-journal-dev-key:" + settings.SECRET_KEY.encode()).digest()
    return base64.urlsafe_b64encode(digest)


def using_dev_key():
    return not getattr(settings, "JOURNAL_ENCRYPTION_KEY", "")


def key_problem():
    """A plain-language reason the configured keys cannot be used, or "" when they can."""
    try:
        _fernet()
    except JournalKeyMissing as exc:
        return str(exc)
    return ""


def _keys():
    key = getattr(settings, "JOURNAL_ENCRYPTION_KEY", "")
    old = list(getattr(settings, "JOURNAL_ENCRYPTION_KEY_OLD", []) or [])
    if key:
        return [key, *old]
    if getattr(settings, "JOURNAL_ALLOW_DEV_KEY", False):
        return [_dev_key().decode(), *old]
    raise JournalKeyMissing(
        "The Journal has no encryption key. Ask the person who runs the site to set JOURNAL_ENCRYPTION_KEY. "
        "Your entries are safe and will open again once it is set."
    )


def _fernet():
    from cryptography.fernet import Fernet, MultiFernet

    try:
        return MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in _keys()])
    except (ValueError, TypeError) as exc:
        raise JournalKeyMissing(
            "The Journal's encryption key is not valid (it must be 32 bytes, URL-safe base64). Ask the person who runs the site to correct JOURNAL_ENCRYPTION_KEY."
        ) from exc


def encrypt(text):
    """Text to an ASCII token. The token is different every time (Fernet adds a random IV and a time stamp)."""
    return _fernet().encrypt((text or "").encode("utf-8")).decode("ascii")


def decrypt(token):
    """The text for a token made by ``encrypt`` with the current or an old key. Raises ``cryptography.fernet.InvalidToken`` for anything else."""
    return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
