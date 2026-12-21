"""Journal tables. Every row carries ``owner`` and every query in the app filters on it (see journal/entries.py, library.py, tags.py and search.py).

Privacy choices (docs/DESIGN.md D264):
* Text the owner writes (title, body, location, tag names, version text) is stored as plain text. Anyone with database access can read it;
  the rule that an Admin cannot reach it is an application rule (docs/JOURNAL.md, "WARNING: Admin restriction").
* Dates, time stamps, flags and counts are ordinary columns, so the calendar, timeline and Bin work in the database.
* ``owner`` is PROTECT: deleting a user must never silently delete their journal (accounts/user_trash.py skips such users).
* Library (undated items) is ``LibraryFolder`` and ``LibraryItem`` (migration 0002). Versions reuse ``EntryVersion`` through a nullable ``item`` link.
  Library tags are ``Tag`` rows with ``scope="library"``; tags shared with the journal use ``scope="journal"`` (journal/library.py).
"""
from django.conf import settings
from django.db import models


SCOPE_JOURNAL = "journal"
SCOPE_LIBRARY = "library"

OPEN_TODAY = "today"
OPEN_TIMELINE = "timeline"
OPEN_CALENDAR = "calendar"
OPEN_LIBRARY = "library"
OPEN_TODAY_FOCUS = "todayfocus"  # Today with Focus mode already on (10 characters: the column is max_length=10)
OPENING_CHOICES = [(OPEN_TODAY, "Today"), (OPEN_TODAY_FOCUS, "Today, in Focus mode"), (OPEN_TIMELINE, "Timeline"), (OPEN_CALENDAR, "Calendar"), (OPEN_LIBRARY, "Library")]
TIMEOUT_CHOICES = [(1, "1 minute"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes"), (30, "30 minutes"), (60, "1 hour")]


FOCUS_FULL = "full"
FOCUS_NARROW = "narrow"
FOCUS_WIDTH_CHOICES = [(FOCUS_FULL, "Full width (same as the editor)"), (FOCUS_NARROW, "Narrow column (48rem, centred)")]


CALENDAR_TEXT_MAX = 40

ALIGN_LEFT = "left"
ALIGN_JUSTIFY = "justify"
ALIGN_CHOICES = [(ALIGN_LEFT, "Left aligned"), (ALIGN_JUSTIFY, "Justified")]


class JournalSettings(models.Model):
    """One row per journal owner. A user with no row has not set a passcode yet (the first visit sets it)."""

    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="journal_settings")
    opening_screen = models.CharField(max_length=10, choices=OPENING_CHOICES, default=OPEN_TODAY)
    lock_timeout_minutes = models.PositiveSmallIntegerField(default=10)
    library_enabled = models.BooleanField(default=True)
    #: Off: the journal opens without a passcode or lock (the stored hash is cleared). Turning it on asks for a new passcode.
    passcode_enabled = models.BooleanField(default=True)
    #: Off: the dated entries (Today, Timeline, Calendar, Tags) are hidden and only the Library is left. Nothing is deleted. Never off with the Library.
    entries_enabled = models.BooleanField(default=True)
    show_on_this_day = models.BooleanField(default=True)
    open_older_read_only = models.BooleanField(default=True)
    thin_versions = models.BooleanField(default=True)
    focus_width = models.CharField(max_length=6, choices=FOCUS_WIDTH_CHOICES, default=FOCUS_FULL)
    #: How a new entry or Library item starts: its first paragraph (and so the ones after it) is left aligned or justified.
    default_align = models.CharField(max_length=7, choices=ALIGN_CHOICES, default=ALIGN_LEFT)
    library_tags_shared = models.BooleanField(default=False)
    #: Shown in the Calendar for a day's first entry when it has no title. Blank: nothing is shown.
    calendar_untitled_text = models.CharField(max_length=CALENDAR_TEXT_MAX, blank=True, default="")
    passcode_hash = models.CharField(max_length=255, blank=True, default="")
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    #: When the owner last pressed Download backup (journal/backup.py).
    last_backup_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Journal settings #{self.pk}"


class Tag(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    scope = models.CharField(max_length=10, default=SCOPE_JOURNAL)
    # Uniqueness ignoring case and accents is checked in the application (journal/tags.py), which works the same on SQLite and PostgreSQL.
    name = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "scope"], name="journal_tag_owner_scope")]


class Entry(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    entry_date = models.DateField()
    #: 1 for the day's first entry; a "new entry" the same day gets the next number. It also orders the day's entries.
    sequence = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField()
    changed_at = models.DateTimeField()
    title = models.TextField(blank=True, default="")
    body = models.TextField(blank=True, default="")
    location = models.TextField(blank=True, default="")
    in_bin = models.BooleanField(default=False)
    binned_at = models.DateTimeField(null=True, blank=True)
    tags = models.ManyToManyField(Tag, through="EntryTag", related_name="entries")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "entry_date", "sequence"], name="journal_entry_one_per_slot")]
        indexes = [
            models.Index(fields=["owner", "entry_date"], name="journal_entry_owner_date"),
            models.Index(fields=["owner", "in_bin"], name="journal_entry_owner_bin"),
        ]
        ordering = ["-entry_date", "sequence"]


class EntryTag(models.Model):
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["entry", "tag"], name="journal_entrytag_unique")]


class LibraryFolder(models.Model):
    """A Library folder. Folders nest through ``parent``; deleting one removes its sub-folders and sends their items to the Bin."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    name = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class LibraryItem(models.Model):
    """An undated Library item (a clause, letter, checklist). It never shows in the Timeline, Calendar or On this day."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    #: Set to NULL when the folder is deleted. ``had_folder`` then tells a restore from the Bin to recreate a "Restored" folder.
    folder = models.ForeignKey(LibraryFolder, null=True, blank=True, on_delete=models.SET_NULL, related_name="items")
    had_folder = models.BooleanField(default=False)
    title = models.TextField(blank=True, default="")
    body = models.TextField(blank=True, default="")
    location = models.TextField(blank=True, default="")
    pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField()
    changed_at = models.DateTimeField()
    in_bin = models.BooleanField(default=False)
    binned_at = models.DateTimeField(null=True, blank=True)
    tags = models.ManyToManyField(Tag, through="ItemTag", related_name="items")

    class Meta:
        indexes = [models.Index(fields=["owner", "in_bin"], name="journal_item_owner_bin")]


class ItemTag(models.Model):
    item = models.ForeignKey(LibraryItem, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "tag"], name="journal_itemtag_unique")]


class EntryVersion(models.Model):
    """A saved version of a journal entry or (``item`` set, ``entry`` empty) of a Library item."""

    entry = models.ForeignKey(Entry, null=True, blank=True, on_delete=models.CASCADE, related_name="versions")
    item = models.ForeignKey(LibraryItem, null=True, blank=True, on_delete=models.CASCADE, related_name="versions")
    saved_at = models.DateTimeField()
    title = models.TextField(blank=True, default="")
    body = models.TextField(blank=True, default="")
    #: True for a version made by a restore. Later typing starts a new version instead of changing a restored one.
    frozen = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["entry", "saved_at"], name="journal_version_entry_saved"),
            models.Index(fields=["item", "saved_at"], name="journal_version_item_saved"),
        ]
        ordering = ["-saved_at", "-id"]
