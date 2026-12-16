"""Remove journal entries that have been in the Bin for 30 days. Run nightly (render.yaml); the Bin page also does it for its owner."""
from django.core.management.base import BaseCommand

from journal import entries


class Command(BaseCommand):
    help = "Permanently delete journal entries that have been in the Bin for 30 days or more."

    def handle(self, *args, **options):
        count = entries.purge_bin()
        self.stdout.write(f"Journal Bin: {count} entr{'y' if count == 1 else 'ies'} removed.")
