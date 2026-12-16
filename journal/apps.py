"""The Journal app: a private daily journal, one per user, behind its own passcode.

The Journal is not profile based, so it is deliberately NOT in ``accounts.programs.PROGRAMS``: the Profiles and Users screens, the profile
switch, the profile purge and clear, and the backup registry therefore never see it. Home shows its card from ``diary.views.home`` directly.
"""
from django.apps import AppConfig


class JournalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "journal"
    verbose_name = "Journal"

    def ready(self):
        from . import checks  # noqa: F401  (registers the system check)
