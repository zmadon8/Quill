"""System check: warn when the Journal runs on the development key or has no usable key."""
from django.conf import settings
from django.core.checks import Error, Warning, register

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


def journal_labels_in_generic_tools():
    """Labels of journal models found in a generic data tool (the backup registry or a program's profile models). Must be empty."""
    from accounts import programs
    from backups import registry

    labels = list(registry.BACKUP_MODELS)
    for labels_of_program in registry.PROGRAM_PROFILE_MODELS.values():
        labels.extend(labels_of_program)
    for program in programs.PROGRAMS.values():
        labels.extend(program.profile_models())
    return sorted({label for label in labels if str(label).lower().startswith("journal.")})


@register()
def journal_not_in_generic_tools(app_configs, **kwargs):
    """Admin restriction: fail ``manage.py check`` (so the build and the tests) if a journal model is added to the backup registry or to a
    program's profile models, where Admin backup, restore, clear and purge would then reach private journal text. See docs/JOURNAL.md."""
    found = journal_labels_in_generic_tools()
    if not found:
        return []
    return [Error("Journal models must never be in the backup registry or a profile model list: " + ", ".join(found),
                  hint="Journal text is private to its owner (docs/JOURNAL.md, WARNING: Admin restriction). Remove them.", id="journal.E001")]
