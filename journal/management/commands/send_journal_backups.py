"""Email each journal owner an encrypted backup when the last one is a week old. Run nightly (render.yaml); it limits itself to weekly.

Always ends with exit status 0 so the nightly job is never harmed: problems are written on Journal > Settings > Backup and export
and tried again the next night. See docs/JOURNAL.md ("Weekly emailed backup")."""
from django.conf import settings
from django.core.management.base import BaseCommand

from journal import backup
from mailer import services as mail_services


class Command(BaseCommand):
    help = "Email the weekly encrypted journal backup to each journal owner whose last backup is 7 days old or more."

    def handle(self, *args, **options):
        if not getattr(settings, "JOURNAL_ENABLED", False):
            self.stdout.write("The Journal is switched off (JOURNAL_ENABLED); no journal backup sent.")
            return
        if not mail_services.is_configured():
            self.stdout.write("Email is not set up on this server; no journal backup sent.")
            return
        try:
            results = backup.run_due()
        except Exception as exc:
            self.stdout.write("Journal backup stopped: %s" % exc.__class__.__name__)
            return
        if not results:
            self.stdout.write("No journal backup is due.")
        for name, ok, message in results:
            self.stdout.write("%s: %s %s" % (name, "OK" if ok else "NOT SENT:", message))
