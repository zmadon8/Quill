"""Historical shim. Journal text used to be encrypted by ``EncryptedTextField``; it is now stored as plain text (docs/JOURNAL.md).

Migrations 0001 and 0002 still name ``journal.fields.EncryptedTextField``, so the name stays importable. This class does no encryption: it is
an ordinary ``TextField``. Migration 0005 turns any old encrypted rows into plain text and changes every column to ``TextField``.
Do not use this class in new code.
"""
from django.db import models


class EncryptedTextField(models.TextField):
    pass
