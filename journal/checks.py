"""System check: warn when the Journal runs on the development key or has no usable key."""
from django.conf import settings
from django.core.checks import Warning, register

from . import crypto


@register()
def journal_key_check(app_configs, **kwargs):
    if not getattr(settings, "JOURNAL_ENABLED", False):
        return []
    problem = crypto.key_problem()
    if problem:
        # A warning, not an error: a missing key must not stop migrate or the build. The Journal itself refuses to open (journal/decorators.py).
        return [Warning(problem, id="journal.W002", hint="Set JOURNAL_ENCRYPTION_KEY, or switch the Journal off with JOURNAL_ENABLED=0.")]
    if crypto.using_dev_key():
        return [Warning(crypto.DEV_KEY_WARNING, id="journal.W001")]
    return []
