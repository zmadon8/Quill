from cryptography.fernet import Fernet
from django.db import connection
from django.test import SimpleTestCase, override_settings

from journal import crypto
from journal.models import Entry, EntryVersion, Tag
from journal.tests.base import JTestCase

SECRET = "the quick brown fox 4711"


class CryptoRoundTrip(SimpleTestCase):
    def test_round_trip_and_random_token(self):
        a, b = crypto.encrypt(SECRET), crypto.encrypt(SECRET)
        self.assertNotIn(SECRET, a)
        self.assertNotEqual(a, b)
        self.assertEqual(crypto.decrypt(a), SECRET)

    def test_unicode(self):
        self.assertEqual(crypto.decrypt(crypto.encrypt("Caf\u00e9 \u0928\u092e\u0938\u094d\u0924\u0947")), "Caf\u00e9 \u0928\u092e\u0938\u094d\u0924\u0947")

    def test_key_rotation_reads_old_text(self):
        old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        with override_settings(JOURNAL_ENCRYPTION_KEY=old, JOURNAL_ENCRYPTION_KEY_OLD=[]):
            token = crypto.encrypt(SECRET)
        with override_settings(JOURNAL_ENCRYPTION_KEY=new, JOURNAL_ENCRYPTION_KEY_OLD=[old]):
            self.assertEqual(crypto.decrypt(token), SECRET)
        with override_settings(JOURNAL_ENCRYPTION_KEY=new, JOURNAL_ENCRYPTION_KEY_OLD=[]):
            with self.assertRaises(Exception):
                crypto.decrypt(token)

    def test_no_key_in_production_refuses(self):
        with override_settings(JOURNAL_ENCRYPTION_KEY="", JOURNAL_ALLOW_DEV_KEY=False):
            with self.assertRaises(crypto.JournalKeyMissing):
                crypto.encrypt("x")
            self.assertTrue(crypto.key_problem())

    def test_bad_key_refuses(self):
        with override_settings(JOURNAL_ENCRYPTION_KEY="not-a-key"):
            self.assertTrue(crypto.key_problem())

    def test_dev_key_is_flagged(self):
        with override_settings(JOURNAL_ENCRYPTION_KEY="", JOURNAL_ALLOW_DEV_KEY=True):
            self.assertTrue(crypto.using_dev_key())
            self.assertEqual(crypto.decrypt(crypto.encrypt("x")), "x")


class NothingInPlaintext(JTestCase):
    def test_raw_columns_hold_no_plaintext(self):
        entry = self.make_entry(title=SECRET + " title", body=SECRET + " body", tags=[SECRET + " tag"], location=SECRET + " place")
        entry.body = SECRET + " body 2"
        entry.save()
        with connection.cursor() as cur:
            cur.execute("SELECT title, body, location FROM journal_entry")
            rows = cur.fetchall()
            cur.execute("SELECT title, body FROM journal_entryversion")
            rows += cur.fetchall()
            cur.execute("SELECT name FROM journal_tag")
            rows += cur.fetchall()
        self.assertTrue(rows)
        for row in rows:
            for value in row:
                self.assertNotIn("quick", value)
                self.assertNotIn("brown", value)
        self.assertEqual(Entry.objects.get(pk=entry.pk).title, SECRET + " title")
        self.assertEqual(Tag.objects.get().name, SECRET + " tag")
        self.assertTrue(EntryVersion.objects.exists())

    def test_database_cannot_be_searched_on_text(self):
        with self.assertRaises(TypeError):
            list(Entry.objects.filter(body__icontains="x"))
