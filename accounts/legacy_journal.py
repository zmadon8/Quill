"""The Journal program was removed (its code and migrations are gone), but a database that ran it still holds its tables.

Those tables are left alone on purpose: they hold private text that no backup ever contained, so dropping them is a decision for
the owner (``python manage.py drop_journal_tables``). Until then, every table below has a database foreign key to
``accounts_user``, so deleting a user who owned a journal would fail at commit. ``owner_ids()`` lets the user purge and the
restore leave those users in place. Once the tables are dropped this module finds nothing and can itself be deleted.
"""
from django.db import connection

#: The removed app's tables that point at a user (journal 0001-0014). Child tables (versions, tag links) go with them.
OWNER_TABLES = ("journal_journalsettings", "journal_tag", "journal_entry", "journal_libraryfolder", "journal_libraryitem")
#: Every table the removed app created, children first, for ``drop_journal_tables``.
ALL_TABLES = ("journal_entryversion", "journal_entrytag", "journal_itemtag", "journal_libraryitem", "journal_libraryfolder",
              "journal_entry", "journal_tag", "journal_journalsettings")


def present_tables():
    """The removed app's tables that still exist in this database."""
    existing = set(connection.introspection.table_names())
    return [name for name in ALL_TABLES if name in existing]


def owner_ids():
    """The ids of users who own rows in a leftover journal table (an empty set when the tables are gone)."""
    present = set(present_tables())
    ids = set()
    with connection.cursor() as cursor:
        for table in OWNER_TABLES:
            if table in present:
                cursor.execute(f"SELECT DISTINCT owner_id FROM {connection.ops.quote_name(table)}")
                ids.update(row[0] for row in cursor.fetchall())
    return ids
