"""System check: journal models must never be in a generic Admin data tool (backup registry, profile model lists)."""
from django.core.checks import Error, register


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
