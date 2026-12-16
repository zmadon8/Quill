"""Read an emailed journal backup (shell only; needs JOURNAL_ENCRYPTION_KEY, or an old key in JOURNAL_ENCRYPTION_KEY_OLD).

    python manage.py journal_restore_backup journal-backup-2026-12-16.bin --list
    python manage.py journal_restore_backup FILE --output plain.json     (writes the journal as readable JSON: keep it private)
    python manage.py journal_restore_backup FILE --restore --user NAME   (puts it back into an EMPTY journal of that user)
"""
import json
from datetime import date, datetime

from cryptography.fernet import InvalidToken
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from journal import backup
from journal.models import Entry, EntryTag, EntryVersion, ItemTag, LibraryFolder, LibraryItem, Tag


def _dt(value):
    return datetime.fromisoformat(value) if value else None


def restore(data, user):
    """Create the rows of ``data`` for ``user``, who must have no entries, Library items, folders or tags. Returns the counts."""
    if Entry.objects.filter(owner=user).exists() or LibraryItem.objects.filter(owner=user).exists() \
            or LibraryFolder.objects.filter(owner=user).exists() or Tag.objects.filter(owner=user).exists():
        raise CommandError("That user's journal is not empty. Restore only into an empty journal.")
    tags, entries, folders, items = {}, {}, {}, {}
    with transaction.atomic():
        for t in data["tags"]:
            tags[t["id"]] = Tag.objects.create(owner=user, scope=t["scope"], name=t["name"])
        for e in data["entries"]:
            entries[e["id"]] = Entry.objects.create(
                owner=user, entry_date=date.fromisoformat(e["entry_date"]), sequence=e["sequence"], created_at=_dt(e["created_at"]),
                changed_at=_dt(e["changed_at"]), title=e["title"], body=e["body"], location=e["location"], in_bin=e["in_bin"],
                binned_at=_dt(e["binned_at"]))
        for r in data["entry_tags"]:
            EntryTag.objects.create(entry=entries[r["entry"]], tag=tags[r["tag"]])
        pending = list(data["folders"])
        while pending:  # parents first, whatever the ids are
            later = [f for f in pending if f["parent"] is not None and f["parent"] not in folders]
            if len(later) == len(pending):
                raise CommandError("The backup has folders that point to a missing parent.")
            for f in pending:
                if f not in later:
                    folders[f["id"]] = LibraryFolder.objects.create(owner=user, parent=folders.get(f["parent"]), name=f["name"])
            pending = later
        for i in data["items"]:
            items[i["id"]] = LibraryItem.objects.create(
                owner=user, folder=folders.get(i["folder"]), had_folder=i["had_folder"], title=i["title"], body=i["body"],
                location=i["location"], pinned=i["pinned"], created_at=_dt(i["created_at"]), changed_at=_dt(i["changed_at"]),
                in_bin=i["in_bin"], binned_at=_dt(i["binned_at"]))
        for r in data["item_tags"]:
            ItemTag.objects.create(item=items[r["item"]], tag=tags[r["tag"]])
        for v in data["versions"]:
            EntryVersion.objects.create(entry=entries.get(v["entry"]), item=items.get(v["item"]), saved_at=_dt(v["saved_at"]),
                                        title=v["title"], body=v["body"], frozen=v["frozen"])
    return backup.counts(data)


class Command(BaseCommand):
    help = "Read an emailed journal backup file (needs the encryption key): list what it holds, write it as JSON, or restore it into an empty journal."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--list", action="store_true", help="Show how many entries, items and so on the file holds.")
        parser.add_argument("--output", help="Write the whole journal, readable, as JSON to this path. Keep that file private.")
        parser.add_argument("--restore", action="store_true", help="Create the rows again for --user, whose journal must be empty.")
        parser.add_argument("--user", help="Username for --restore.")

    def handle(self, *args, **options):
        try:
            with open(options["file"], "rb") as handle:
                data = backup.read_file(handle.read())
        except OSError as exc:
            raise CommandError("Cannot open the file: %s" % exc.__class__.__name__)
        except (InvalidToken, ValueError):
            raise CommandError("This file cannot be read. It is not a journal backup, or JOURNAL_ENCRYPTION_KEY is not the key that made it.")
        if not (options["list"] or options["output"] or options["restore"]):
            options["list"] = True
        if options["list"]:
            self.stdout.write("Backup made %s: %s" % (data.get("made_at"), ", ".join("%d %s" % (n, k) for k, n in backup.counts(data).items())))
        if options["output"]:
            with open(options["output"], "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=1)
            self.stdout.write("Written to %s. It is NOT encrypted." % options["output"])
        if options["restore"]:
            if not options["user"]:
                raise CommandError("--restore needs --user USERNAME.")
            try:
                user = User.objects.get(username=options["user"])
            except User.DoesNotExist:
                raise CommandError("No such user.")
            done = restore(data, user)
            self.stdout.write(self.style.SUCCESS("Restored: " + ", ".join("%d %s" % (n, k) for k, n in done.items())))
