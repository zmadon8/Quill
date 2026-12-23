"""Drop the tables left behind by the removed Journal program. This deletes every journal entry for good.

No site backup ever held journal text, so nothing can bring it back. Export anything worth keeping first (with an older
release, Journal > Settings > Download backup). Without ``--yes`` the command only lists what it would drop.
"""
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from accounts import legacy_journal


class Command(BaseCommand):
    help = "Drop the removed Journal program's tables (irreversible). Without --yes, only lists them."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Really drop the tables.")

    def handle(self, *args, yes=False, **options):
        tables = legacy_journal.present_tables()
        if not tables:
            self.stdout.write("No Journal tables are left. Nothing to do.")
            return
        self.stdout.write("Journal tables in this database: " + ", ".join(tables))
        if not yes:
            self.stdout.write("Nothing dropped. Run again with --yes to drop them for good.")
            return
        cascade = " CASCADE" if connection.vendor == "postgresql" else ""
        with transaction.atomic(), connection.cursor() as cursor:
            for table in tables:
                cursor.execute(f"DROP TABLE IF EXISTS {connection.ops.quote_name(table)}{cascade}")
            # Forget the removed app's migrations, so a later app called "journal" would start clean.
            cursor.execute("DELETE FROM django_migrations WHERE app = %s", ["journal"])
        self.stdout.write(self.style.SUCCESS(f"Dropped {len(tables)} Journal tables."))
