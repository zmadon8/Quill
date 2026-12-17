"""Thin out old journal versions by the rule in ``journal.entries.plan_thinning``. Run nightly (render.yaml).

Like ``journal_purge_bin`` it ignores JOURNAL_ENABLED: it reads no journal text (only ids, times and the frozen flag) and removes only
versions the owner was told about. Owners who switched off "Thin out old versions automatically" are skipped."""
from django.core.management.base import BaseCommand

from journal import entries


class Command(BaseCommand):
    help = "Remove old journal versions by the thinning rule (every version for 7 days, then one a day, week, month)."

    def handle(self, *args, **options):
        count = entries.thin_all()
        self.stdout.write(f"Journal versions: {count} thinned out.")
