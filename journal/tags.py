"""Tags. Names are encrypted, so they are compared in the application (folded: case and accents ignored), never in SQL."""
from django.db import transaction
from django.db.models import Count, Q

from .models import SCOPE_JOURNAL, EntryTag, Tag
from .textutil import fold

MAX_NAME = 40
MAX_PER_ENTRY = 30


class TagError(Exception):
    """A tag change that cannot be done; the message is shown to the owner."""


def clean_name(raw):
    return " ".join((raw or "").replace(",", " ").split())[:MAX_NAME]


def owner_tags(user, scope=SCOPE_JOURNAL):
    return list(Tag.objects.filter(owner=user, scope=scope))


def find(user, name, scope=SCOPE_JOURNAL, tags=None):
    key = fold(clean_name(name))
    for tag in tags if tags is not None else owner_tags(user, scope):
        if fold(tag.name) == key:
            return tag
    return None


def with_counts(user, scope=SCOPE_JOURNAL):
    """``[(tag, number of entries not in the Bin)]`` sorted by name."""
    rows = Tag.objects.filter(owner=user, scope=scope).annotate(n=Count("entrytag", filter=Q(entrytag__entry__in_bin=False)))
    return sorted(((t, t.n) for t in rows), key=lambda pair: fold(pair[0].name))


def names_for(entry):
    return sorted((t.name for t in entry.tags.all()), key=fold)


def set_for_entry(entry, names, scope=SCOPE_JOURNAL):
    """Make ``names`` the entry's tags, creating tags that do not exist yet. Unused tags are kept (the Tags screen deletes them)."""
    wanted, seen = [], set()
    for raw in names or []:
        name = clean_name(raw)
        if name and fold(name) not in seen:
            seen.add(fold(name))
            wanted.append(name)
    wanted = wanted[:MAX_PER_ENTRY]
    existing = owner_tags(entry.owner, scope)
    chosen = []
    for name in wanted:
        tag = find(entry.owner, name, scope, tags=existing)
        if tag is None:
            tag = Tag.objects.create(owner=entry.owner, scope=scope, name=name)
            existing.append(tag)
        chosen.append(tag)
    keep = {t.pk for t in chosen}
    with transaction.atomic():
        EntryTag.objects.filter(entry=entry).exclude(tag_id__in=keep).delete()
        have = set(EntryTag.objects.filter(entry=entry).values_list("tag_id", flat=True))
        EntryTag.objects.bulk_create([EntryTag(entry=entry, tag=t) for t in chosen if t.pk not in have])


def rename(tag, new_name, scope=SCOPE_JOURNAL):
    name = clean_name(new_name)
    if not name:
        raise TagError("A tag needs a name.")
    other = find(tag.owner, name, scope)
    if other is not None and other.pk != tag.pk:
        raise TagError(f"There is already a tag called {other.name}. Use Merge to combine them.")
    tag.name = name
    tag.save(update_fields=["name"])


@transaction.atomic
def merge(source, target):
    """Move every entry of ``source`` to ``target`` and delete ``source``. Both must belong to the same owner."""
    if source.pk == target.pk or source.owner_id != target.owner_id:
        raise TagError("Choose a different tag to merge into.")
    have = set(EntryTag.objects.filter(tag=target).values_list("entry_id", flat=True))
    for link in EntryTag.objects.filter(tag=source):
        if link.entry_id in have:
            link.delete()
        else:
            link.tag = target
            link.save(update_fields=["tag"])
    source.delete()


def delete(tag):
    """Remove the tag from its entries and delete it. Entries are never deleted."""
    tag.delete()
