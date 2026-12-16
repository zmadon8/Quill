"""Remove journal entries that have been in the Bin for 30 days. Run nightly (render.yaml); the Bin page also does it for its owner.

It does not check JOURNAL_ENABLED: removing entries that are already 30 days in the Bin is housekeeping the owner was told about, and it
reads no text (see ``entries.purge_bin``), so it keeps running while the web pages are switched off."""
from django.core.management.base import BaseCommand

from journal import entries


class Command(BaseCommand):
    help = "Permanently delete journal entries that have been in the Bin for 30 days or more."

    def handle(self, *args, **options):
        count = entries.purge_bin()
        self.stdout.write(f"Journal Bin: {count} entr{'y' if count == 1 else 'ies'} removed.")
