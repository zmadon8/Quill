"""Journal text is plain text in the database, and migration 0005 converts rows written by the old encrypted field."""
import importlib
import os
from datetime import date
from unittest import mock

from django.apps import apps as django_apps
from django.db import connection, models

from journal.fields import EncryptedTextField
from journal.models import Entry, EntryVersion, Tag
from journal.tests.base import JTestCase

SECRET = "the quick brown fox 4711"
migration = importlib.import_module("journal.migrations.0005_plain_text")


class PlainStorage(JTestCase):
    def test_columns_hold_the_text_as_written(self):
        entry = self.make_entry(title=SECRET + " title", body=SECRET + " body", tags=[SECRET + " tag"], location=SECRET + " place")
        with connection.cursor() as cur:
            cur.execute("SELECT title, body, location FROM journal_entry WHERE id = %s", [entry.pk])
            self.assertEqual(cur.fetchone(), (SECRET + " title", SECRET + " body", SECRET + " place"))
        self.assertEqual(Tag.objects.get().name, SECRET + " tag")
        self.assertTrue(EntryVersion.objects.filter(body=SECRET + " body").exists())

    def test_every_text_column_is_a_plain_text_field(self):
        for model, columns in migration.COLUMNS:
            for column in columns:
                field = django_apps.get_model("journal", model)._meta.get_field(column)
                self.assertIs(type(field), models.TextField, f"{model}.{column}")

    def test_the_historical_field_does_no_encryption(self):
        self.assertTrue(issubclass(EncryptedTextField, models.TextField))
        self.assertFalse(hasattr(EncryptedTextField, "from_db_value"))
        self.assertEqual(EncryptedTextField().get_prep_value("abc"), "abc")

    def test_database_search_finds_text_ignoring_case_and_accents(self):
        self.make_entry(title="Caf\u00e9 notes", body="Some BODY")
        from journal import search

        self.assertEqual(len(search.run(self.user, "CAFE")), 1)
        self.assertEqual(len(search.run(self.user, "body")), 1)
        self.assertEqual(search.run(self.user, "absent"), [])


class Migration0005(JTestCase):
    def tokens(self, text, key):
        from cryptography.fernet import Fernet

        return Fernet(key.encode()).encrypt(text.encode()).decode()

    def test_no_rows_needs_no_key_and_does_nothing(self):
        Entry.objects.all().delete()
        Tag.objects.all().delete()
        with mock.patch.dict(os.environ, {}, clear=False):
            migration.decrypt_rows(django_apps, None)

    def test_old_encrypted_rows_become_plain_with_the_key(self):
        from cryptography.fernet import Fernet

        key = Fernet.generate_key().decode()
        entry = self.make_entry(day=date(2026, 3, 1), title="x", body="y")
        Entry.objects.filter(pk=entry.pk).update(title=self.tokens("Old title", key), body=self.tokens("Old body", key),
                                                 location=self.tokens("", key))
        # svc.save also wrote a plain first version; the old encrypted field encrypted every row, so give the version a token too
        for version in EntryVersion.objects.filter(entry=entry):
            EntryVersion.objects.filter(pk=version.pk).update(title=self.tokens("Old title", key), body=self.tokens("Old body", key))
        with mock.patch.dict(os.environ, {"JOURNAL_ENCRYPTION_KEY": key}):
            migration.decrypt_rows(django_apps, None)
        entry.refresh_from_db()
        self.assertEqual((entry.title, entry.body, entry.location), ("Old title", "Old body", ""))

    def test_rows_with_a_missing_or_wrong_key_stop_with_an_error_and_lose_nothing(self):
        from cryptography.fernet import Fernet

        entry = self.make_entry(day=date(2026, 3, 1), title="x", body="y")
        token = self.tokens("Old body", Fernet.generate_key().decode())
        Entry.objects.filter(pk=entry.pk).update(body=token)
        with mock.patch.dict(os.environ, {"JOURNAL_ENCRYPTION_KEY": ""}):
            with self.assertRaises(RuntimeError):
                migration.decrypt_rows(django_apps, None)
        with connection.cursor() as cur:
            cur.execute("SELECT body FROM journal_entry WHERE id = %s", [entry.pk])
            self.assertEqual(cur.fetchone()[0], token)
