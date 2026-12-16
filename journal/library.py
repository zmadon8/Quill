"""The Library: undated items (clauses, letters, checklists) kept in nested folders, apart from the daily journal.

Every function takes the owner and filters on it. The Library sits behind the journal's own passcode and lock and asks for nothing more.
Two switches live on ``JournalSettings``: ``library_enabled`` (off hides the screen, menu row, URLs and Search results, deleting nothing) and
``library_tags_shared`` (the Library uses the journal's tag list instead of its own).
"""
from dataclasses import dataclass, field

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from . import entries as entry_svc
from . import tags as tag_service
from .models import SCOPE_JOURNAL, SCOPE_LIBRARY, LibraryFolder, LibraryItem
from .search import words as search_words
from .textutil import fold, plain, strip_controls

MAX_FOLDER_NAME = 80
RESTORED_NAME = "Restored"
SORT_TITLE = "title"
SORT_CHANGED = "changed"
SORTS = [(SORT_TITLE, "Title"), (SORT_CHANGED, "Last changed")]
SNIPPET = 160


class LibraryError(Exception):
    """A folder change that cannot be done; the message is shown to the owner."""


def tag_scope(row):
    """Which tag list the Library uses: the journal's when shared, else its own."""
    return SCOPE_JOURNAL if row.library_tags_shared else SCOPE_LIBRARY


# ---- Switches

@transaction.atomic
def set_options(row, enabled, shared):
    """Apply the two Library switches. Changing tag sharing copies tags by name (journal/tags.py); nothing is deleted either way."""
    if bool(shared) != row.library_tags_shared:
        if shared:
            tag_service.copy_library_tags_to_journal(row.owner)
        else:
            tag_service.copy_journal_tags_to_library(row.owner)
    row.library_enabled = bool(enabled)
    row.library_tags_shared = bool(shared)
    row.save(update_fields=["library_enabled", "library_tags_shared"])


# ---- Folders

def clean_folder_name(raw):
    return " ".join(strip_controls(raw).split())[:MAX_FOLDER_NAME]


def get_folder(user, pk):
    try:
        return LibraryFolder.objects.get(owner=user, pk=pk)
    except (LibraryFolder.DoesNotExist, ValueError, TypeError):
        raise Http404("No such folder") from None


def folders(user):
    return list(LibraryFolder.objects.filter(owner=user))


def _children_map(rows):
    kids = {}
    for f in rows:
        kids.setdefault(f.parent_id, []).append(f)
    for group in kids.values():
        group.sort(key=lambda f: fold(f.name))
    return kids


def descendant_ids(user, folder):
    """The folder's own id and the ids of every folder below it."""
    kids = _children_map(folders(user))
    out, stack = [], [folder.pk]
    while stack:
        pk = stack.pop()
        out.append(pk)
        stack.extend(f.pk for f in kids.get(pk, []))
    return out


def tree(user):
    """Folders as a nested list ``[{folder, count, children}]`` sorted by name. ``count`` is the items in it and below it (not in the Bin)."""
    rows = folders(user)
    kids = _children_map(rows)
    own = {}
    for folder_id in LibraryItem.objects.filter(owner=user, in_bin=False, folder__isnull=False).values_list("folder_id", flat=True):
        own[folder_id] = own.get(folder_id, 0) + 1

    def build(parent_id):
        out = []
        for f in kids.get(parent_id, []):
            children = build(f.pk)
            out.append({"folder": f, "children": children, "count": own.get(f.pk, 0) + sum(c["count"] for c in children)})
        return out

    return build(None)


def flat_folders(user):
    """``[(folder, "Parent / Child")]`` in tree order, for folder pickers."""
    out = []

    def walk(nodes, prefix):
        for node in nodes:
            label = prefix + node["folder"].name
            out.append((node["folder"], label))
            walk(node["children"], label + " / ")

    walk(tree(user), "")
    return out


def folder_path(folder, lookup=None):
    """``Pleadings / Prayers`` for a folder (or "" for None)."""
    names = []
    while folder is not None:
        names.append(folder.name)
        folder = (lookup or {}).get(folder.parent_id) if lookup is not None else folder.parent
    return " / ".join(reversed(names))


def _sibling_clash(user, parent_id, name, ignore_pk=None):
    key = fold(name)
    for f in LibraryFolder.objects.filter(owner=user, parent_id=parent_id):
        if f.pk != ignore_pk and fold(f.name) == key:
            return True
    return False


def create_folder(user, name, parent=None):
    name = clean_folder_name(name)
    if not name:
        raise LibraryError("A folder needs a name.")
    if _sibling_clash(user, parent.pk if parent else None, name):
        raise LibraryError(f"There is already a folder called {name} here.")
    return LibraryFolder.objects.create(owner=user, parent=parent, name=name)


def rename_folder(folder, name):
    name = clean_folder_name(name)
    if not name:
        raise LibraryError("A folder needs a name.")
    if _sibling_clash(folder.owner, folder.parent_id, name, ignore_pk=folder.pk):
        raise LibraryError(f"There is already a folder called {name} here.")
    folder.name = name
    folder.save(update_fields=["name"])


def move_folder(folder, parent):
    """Move ``folder`` under ``parent`` (None: top level). A folder cannot go into itself or anything below it."""
    if parent is not None:
        if parent.owner_id != folder.owner_id:
            raise Http404("No such folder")
        if parent.pk in descendant_ids(folder.owner, folder):
            raise LibraryError("A folder cannot be moved into itself or into a folder inside it.")
    if _sibling_clash(folder.owner, parent.pk if parent else None, folder.name, ignore_pk=folder.pk):
        raise LibraryError(f"There is already a folder called {folder.name} there.")
    folder.parent = parent
    folder.save(update_fields=["parent"])


def folder_contents(user, folder):
    """``(items, sub_folders)``: the items not in the Bin at any depth below the folder (itself included), and the folders below it."""
    ids = descendant_ids(user, folder)
    return list(LibraryItem.objects.filter(owner=user, in_bin=False, folder_id__in=ids)), len(ids) - 1


@transaction.atomic
def delete_folder(folder, now=None):
    """Send every item in the folder and below to the Bin, then remove the folder and its sub-folders. Returns the number of items binned."""
    user = folder.owner
    now = now or timezone.now()
    ids = descendant_ids(user, folder)
    binned = LibraryItem.objects.filter(owner=user, in_bin=False, folder_id__in=ids).update(in_bin=True, binned_at=now, had_folder=True)
    # Items already in the Bin from these folders are restored into "Restored" later: remember they had a folder.
    LibraryItem.objects.filter(owner=user, in_bin=True, folder_id__in=ids).update(had_folder=True)
    LibraryFolder.objects.filter(owner=user, pk=folder.pk).delete()  # sub-folders go with it (CASCADE); items keep no folder (SET_NULL)
    return binned


# ---- Items

def get_item(user, pk, include_bin=False):
    try:
        qs = LibraryItem.objects.filter(owner=user, pk=int(pk))  # a non-numeric or list id is a 404, not a 500
        if not include_bin:
            qs = qs.filter(in_bin=False)
        return qs.get()
    except (LibraryItem.DoesNotExist, ValueError, TypeError):
        raise Http404("No such item") from None


def save_item(user, data, item=None, scope=SCOPE_LIBRARY, now=None, base_ms=None):
    """Create or update a Library item from autosave data (``title``, ``body``, ``location``, ``folder`` id or "", ``pinned``, ``tags``).

    Returns ``(item, created)``. Like entries, the row is created by the first save. A folder id that is not the owner's is a 404.
    A stale save (``base_ms`` older than the stored item, see ``entries.check_base``) changes nothing: the sender's text is kept as a frozen
    version and ``entries.Conflict`` is raised.
    """
    now = now or timezone.now()
    try:
        return _save_item(user, data, item, scope, now, base_ms)
    except entry_svc.Conflict as conflict:
        entry_svc.keep_copy(conflict.entry, entry_svc.clean(data), now)  # after the rolled-back transaction, so it is not undone
        raise


def _save_item(user, data, item, scope, now, base_ms):
    fields = entry_svc.clean(data)
    folder = None
    if data.get("folder"):
        folder = get_folder(user, data["folder"])
    created = item is None
    with transaction.atomic():
        if not created:
            item = entry_svc.lock_row(item)
            entry_svc.check_base(item, base_ms, fields)
        if created:
            item = LibraryItem(owner=user, folder=folder, had_folder=folder is not None, created_at=now, changed_at=now,
                               pinned=bool(data.get("pinned")), **fields)
            item.save()
            entry_svc._record_version(item, now)
        else:
            changed = False
            text_changed = fields["title"] != item.title or fields["body"] != item.body
            for name, value in fields.items():
                if getattr(item, name) != value:
                    setattr(item, name, value)
                    changed = True
            if "folder" in data and (folder.pk if folder else None) != item.folder_id:
                item.folder = folder
                item.had_folder = folder is not None
                changed = True
            if "pinned" in data and bool(data["pinned"]) != item.pinned:
                item.pinned = bool(data["pinned"])
                changed = True
            if changed:
                item.changed_at = now
                item.save()
            if text_changed:
                entry_svc._record_version(item, now)
        if data.get("tags") is not None:
            tag_service.set_for_item(item, data["tags"], scope)
    return item, created


def set_pinned(item, pinned):
    item.pinned = bool(pinned)
    item.save(update_fields=["pinned"])


def move_to_bin(item, now=None):
    item.in_bin = True
    item.binned_at = now or timezone.now()
    item.had_folder = item.folder_id is not None or item.had_folder
    item.save(update_fields=["in_bin", "binned_at", "had_folder"])


@transaction.atomic
def restore_from_bin(item):
    """Take an item out of the Bin. Its folder is gone? A top-level folder called Restored is used (made when missing)."""
    if item.folder_id is None and item.had_folder:
        user = item.owner
        top = [f for f in LibraryFolder.objects.filter(owner=user, parent__isnull=True) if fold(f.name) == fold(RESTORED_NAME)]
        item.folder = top[0] if top else LibraryFolder.objects.create(owner=user, parent=None, name=RESTORED_NAME)
    item.in_bin = False
    item.binned_at = None
    item.save(update_fields=["in_bin", "binned_at", "folder"])


def binned(user):
    return list(LibraryItem.objects.filter(owner=user, in_bin=True).order_by("-binned_at"))


def counts(user):
    """``(all items, pinned items)`` not in the Bin."""
    qs = LibraryItem.objects.filter(owner=user, in_bin=False)
    return qs.count(), qs.filter(pinned=True).count()


# ---- Listing and search

@dataclass
class LibraryHit:
    item: LibraryItem
    line: str = ""
    tag_names: list = field(default_factory=list)
    path: str = ""


def _line(item, words):
    """The first line of the title or body holding a query word (trimmed), else the first line of the body."""
    lines = [item.title, *plain(item.body).splitlines()]
    for raw in lines:
        text = " ".join(raw.split())
        if not text:
            continue
        folded = fold(text)
        if len(folded) != len(text):
            folded = text.lower()
        spots = [folded.find(w) for w in words if folded.find(w) >= 0]
        if spots or not words:
            start = min(spots) if spots else 0
            if len(text) <= SNIPPET:
                return text
            a = max(0, start - SNIPPET // 3)
            piece = text[a:a + SNIPPET].strip()
            return ("\u2026" if a else "") + piece + ("\u2026" if a + SNIPPET < len(text) else "")
    return ""


def search_items(user, scope, query="", location="", folder=None, pinned_only=False, sort=SORT_TITLE, tag_name="", limit=300):
    """Library items not in the Bin as ``LibraryHit`` objects: pinned first, then by title (or last changed, newest first).

    Words in ``query`` must all appear in the title, body or a tag name, ignoring case and accents. Matched here in the application, for the
    owner's rows only. ``folder`` limits to that folder and everything below it.
    """
    qs = LibraryItem.objects.filter(owner=user, in_bin=False).select_related("folder").prefetch_related("tags")
    if folder is not None:
        qs = qs.filter(folder_id__in=descendant_ids(user, folder))
    if pinned_only:
        qs = qs.filter(pinned=True)
    lookup = {f.pk: f for f in folders(user)}
    words = search_words(query)
    place = fold(" ".join((location or "").split()))
    wanted = fold(tag_name)
    out = []
    for item in qs:
        names = tag_service.names_for_item(item, scope)
        if place and place not in fold(item.location):
            continue
        if wanted and wanted not in {fold(n) for n in names}:
            continue
        if words:
            haystack = fold(" ".join([item.title, plain(item.body), *names]))
            if not all(w in haystack for w in words):
                continue
        out.append(LibraryHit(item=item, line=_line(item, words), tag_names=names,
                              path=folder_path(lookup.get(item.folder_id), lookup) if item.folder_id else ""))
    if sort == SORT_CHANGED:
        out.sort(key=lambda h: h.item.changed_at, reverse=True)
    else:
        out.sort(key=lambda h: (fold(h.item.title) or "\uffff", fold(plain(h.item.body))))
    out.sort(key=lambda h: not h.item.pinned)  # stable: pinned first, the chosen order kept inside each group
    return out[:limit]

