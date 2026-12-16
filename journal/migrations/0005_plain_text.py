"""Journal text is stored as plain text. Converts rows written by the old encrypted field, then changes every column to ``TextField``.

The old Fernet code is inlined here (journal/crypto.py is gone). Keys are read from the environment variables the old setup used:
``JOURNAL_ENCRYPTION_KEY`` and ``JOURNAL_ENCRYPTION_KEY_OLD`` (comma separated), plus the development key derived from the secret key
(what developer mode and tests used when no key was set). With no rows nothing is needed and nothing is read. If rows exist and none of
those keys opens them, the migration stops with an error and changes nothing (the data step and the column changes run in one transaction
where the database allows it), so no text is corrupted or lost. Set the key as it was, run ``migrate`` again, and after that the key can go.
"""
import base64
import hashlib
import os

from django.conf import settings
from django.db import migrations, models

# (model, text columns) for every table that held encrypted text.
COLUMNS = (
    ("tag", ("name",)),
    ("entry", ("title", "body", "location")),
    ("libraryfolder", ("name",)),
    ("libraryitem", ("title", "body", "location")),
    ("entryversion", ("title", "body")),
)


def _keys():
    keys = []
    first = os.environ.get("JOURNAL_ENCRYPTION_KEY", "").strip()
    if first:
        keys.append(first)
    keys += [k.strip() for k in os.environ.get("JOURNAL_ENCRYPTION_KEY_OLD", "").split(",") if k.strip()]
    digest = hashlib.sha256(b"quill-journal-dev-key:" + settings.SECRET_KEY.encode()).digest()
    keys.append(base64.urlsafe_b64encode(digest).decode())
    return keys


def decrypt_rows(apps, schema_editor):
    models_and_columns = [(apps.get_model("journal", name), columns) for name, columns in COLUMNS]
    if not any(model.objects.exists() for model, _columns in models_and_columns):
        return  # nothing was ever written: nothing to convert, no key needed
    try:
        from cryptography.fernet import Fernet, InvalidToken, MultiFernet
    except ImportError as exc:
        raise RuntimeError("Journal migration 0005 needs the 'cryptography' package to read the old encrypted text. Install it and run migrate again.") from exc
    try:
        fernet = MultiFernet([Fernet(k.encode()) for k in _keys()])
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "Journal migration 0005 cannot read JOURNAL_ENCRYPTION_KEY or JOURNAL_ENCRYPTION_KEY_OLD (not valid URL-safe base64 of 32 bytes). "
            "Set the key the journal was written with, then run migrate again. Nothing has been changed."
        ) from exc
    for model, columns in models_and_columns:
        for row in model.objects.all().iterator():
            changes = {}
            for column in columns:
                token = getattr(row, column)
                if token is None:
                    continue
                try:
                    changes[column] = fernet.decrypt(token.encode("ascii")).decode("utf-8")
                except (InvalidToken, UnicodeError) as exc:
                    raise RuntimeError(
                        "Journal migration 0005 could not read old encrypted text (%s.%s, id %s). The JOURNAL_ENCRYPTION_KEY (and "
                        "JOURNAL_ENCRYPTION_KEY_OLD) set now are not the keys that wrote it. Set the original key and run migrate again. "
                        "Nothing has been changed." % (model.__name__, column, row.pk)
                    ) from exc
            if changes:
                model.objects.filter(pk=row.pk).update(**changes)


def keep_plain(apps, schema_editor):
    """Reverse: the text stays plain (it is not encrypted again). The columns go back to the shim field, which is a plain ``TextField``."""


def _alter(model, column, **kwargs):
    return migrations.AlterField(model_name=model, name=column, field=models.TextField(**kwargs))


class Migration(migrations.Migration):
    dependencies = [("journal", "0004_backup_status")]

    operations = [
        migrations.RunPython(decrypt_rows, keep_plain),
        _alter("tag", "name"),
        _alter("entry", "title", blank=True, default=""),
        _alter("entry", "body", blank=True, default=""),
        _alter("entry", "location", blank=True, default=""),
        _alter("libraryfolder", "name"),
        _alter("libraryitem", "title", blank=True, default=""),
        _alter("libraryitem", "body", blank=True, default=""),
        _alter("libraryitem", "location", blank=True, default=""),
        _alter("entryversion", "title", blank=True, default=""),
        _alter("entryversion", "body", blank=True, default=""),
    ]
