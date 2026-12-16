"""Tags. Names are compared in the application (folded: case and accents ignored), so the result is the same on SQLite and PostgreSQL."""
from django.db import transaction
from django.db.models import Count, Q

from .models import SCOPE_JOURNAL, SCOPE_LIBRARY, EntryTag, ItemTag, Tag
from .textutil import fold, strip_controls

MAX_NAME = 40
MAX_PER_ENTRY = 30


class TagError(Exception):
    """A tag change that cannot be done; the message is shown to the owner."""


def clean_name(raw):
    return " ".join(strip_controls(raw).replace(",", " ").split())[:MAX_NAME]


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


def _set_links(obj, names, scope, link_model, field):
    wanted, seen = [], set()
    for raw in names or []:
        name = clean_name(raw)
        if name and fold(name) not in seen:
            seen.add(fold(name))
            wanted.append(name)
    wanted = wanted[:MAX_PER_ENTRY]
    existing = owner_tags(obj.owner, scope)
    chosen = []
    for name in wanted:
        tag = find(obj.owner, name, scope, tags=existing)
        if tag is None:
            tag = Tag.objects.create(owner=obj.owner, scope=scope, name=name)
            existing.append(tag)
        chosen.append(tag)
    keep = {t.pk for t in chosen}
    with transaction.atomic():
        link_model.objects.filter(**{field: obj}).filter(tag__scope=scope).exclude(tag_id__in=keep).delete()
        have = set(link_model.objects.filter(**{field: obj}).values_list("tag_id", flat=True))
        link_model.objects.bulk_create([link_model(**{field: obj}, tag=t) for t in chosen if t.pk not in have])


def set_for_entry(entry, names, scope=SCOPE_JOURNAL):
    """Make ``names`` the entry's tags, creating tags that do not exist yet. Unused tags are kept (the Tags screen deletes them)."""
    _set_links(entry, names, scope, EntryTag, "entry")


def set_for_item(item, names, scope):
    """Same for a Library item. ``scope`` is the Library's own list or the journal's (journal/library.py ``tag_scope``). Links to tags of the
    other scope (kept by a switch between separate and shared) are left alone."""
    _set_links(item, names, scope, ItemTag, "item")


def names_for_item(item, scope):
    return sorted((t.name for t in item.tags.all() if t.scope == scope), key=fold)


def _copy_links(user, source_scope, target_scope):
    """For every Library link to a tag of ``source_scope``, add a link to the same-named tag of ``target_scope`` (created when missing).

    Names match ignoring case and accents, so no duplicate tag is made. Nothing is removed or renamed: the old tags and links stay.
    """
    target = owner_tags(user, target_scope)
    made = {}
    links = ItemTag.objects.filter(item__owner=user, tag__owner=user, tag__scope=source_scope).select_related("tag")
    for link in links:
        key = fold(clean_name(link.tag.name))
        if not key:
            continue
        tag = made.get(key) or find(user, link.tag.name, target_scope, tags=target)
        if tag is None:
            tag = Tag.objects.create(owner=user, scope=target_scope, name=clean_name(link.tag.name))
            target.append(tag)
        made[key] = tag
        ItemTag.objects.get_or_create(item_id=link.item_id, tag=tag)


def copy_library_tags_to_journal(user):
    """Switching to shared: Library tags join the journal's list by name; every item keeps its tags."""
    with transaction.atomic():
        _copy_links(user, SCOPE_LIBRARY, SCOPE_JOURNAL)
        # Library tags no item uses yet (made by hand earlier) join the list too.
        target = owner_tags(user)
        for tag in owner_tags(user, SCOPE_LIBRARY):
            if find(user, tag.name, SCOPE_JOURNAL, tags=target) is None and clean_name(tag.name):
                target.append(Tag.objects.create(owner=user, scope=SCOPE_JOURNAL, name=clean_name(tag.name)))


def copy_journal_tags_to_library(user):
    """Switching back to separate: tags the Library items use while shared stay on those items and also join the Library's own list."""
    with transaction.atomic():
        _copy_links(user, SCOPE_JOURNAL, SCOPE_LIBRARY)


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
    have_items = set(ItemTag.objects.filter(tag=target).values_list("item_id", flat=True))
    for link in ItemTag.objects.filter(tag=source):  # Library items that use a shared tag keep it through a merge
        if link.item_id in have_items:
            link.delete()
        else:
            link.tag = target
            link.save(update_fields=["tag"])
    source.delete()


def delete(tag):
    """Remove the tag from its entries and delete it. Entries are never deleted."""
    tag.delete()
