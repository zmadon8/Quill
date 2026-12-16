"""A text field whose value is encrypted before it reaches the database and decrypted when read.

Nothing can be searched or ordered in SQL on such a column (by design: no plaintext search index). Lookups other than
``isnull`` are refused so no one writes a query that silently compares ciphertext.
"""
from django.db import models

from . import crypto


class EncryptedTextField(models.TextField):
    description = "Text stored encrypted (Fernet)"

    def from_db_value(self, value, expression, connection):
        if value is None:
            return None
        return crypto.decrypt(value)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return None
        return crypto.encrypt(value)

    def get_lookup(self, lookup_name):
        if lookup_name in ("isnull",):
            return super().get_lookup(lookup_name)
        raise TypeError(f"Encrypted field {self.name!r} cannot be searched in the database (lookup {lookup_name!r}).")
