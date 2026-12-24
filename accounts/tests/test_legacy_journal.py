"""The removed Journal's leftover tables: owners are found, kept by the restore and the purge, and the tables can be dropped."""
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase

from accounts import legacy_journal


class LegacyJournalTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("writer", password="x-Long-pass-123")
        self.other = get_user_model().objects.create_user("other", password="x-Long-pass-123")
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE journal_entry (id integer PRIMARY KEY, owner_id integer NOT NULL)")
            cursor.execute("CREATE TABLE journal_entryversion (id integer PRIMARY KEY)")
            cursor.execute("INSERT INTO journal_entry (id, owner_id) VALUES (1, %s)", [self.owner.pk])

    def tearDown(self):
        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS journal_entry")
            cursor.execute("DROP TABLE IF EXISTS journal_entryversion")

    def test_owners_of_leftover_rows_are_found(self):
        self.assertEqual(legacy_journal.present_tables(), ["journal_entryversion", "journal_entry"])
        self.assertEqual(legacy_journal.owner_ids(), {self.owner.pk})

    def test_the_drop_command_lists_first_and_drops_only_with_yes(self):
        out = StringIO()
        call_command("drop_journal_tables", stdout=out)
        self.assertIn("Nothing dropped", out.getvalue())
        self.assertEqual(len(legacy_journal.present_tables()), 2)
        call_command("drop_journal_tables", "--yes", stdout=StringIO())
        self.assertEqual(legacy_journal.present_tables(), [])
        self.assertEqual(legacy_journal.owner_ids(), set())

    def test_no_tables_means_nobody_is_kept(self):
        self.tearDown()
        self.assertEqual(legacy_journal.owner_ids(), set())
