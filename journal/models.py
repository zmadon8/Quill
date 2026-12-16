"""Journal tables. Every row carries ``owner`` and every query in the app filters on it (journal/access.py).

Privacy choices (docs/DESIGN.md D264):
* Text the owner writes (title, body, location, tag names, version text) is stored encrypted (``EncryptedTextField``).
* Dates, time stamps, flags and counts are stored plainly because the calendar, timeline and Bin need them to work without decrypting
  everything. They show that an entry exists on a day, never what it says.
* ``owner`` is PROTECT: deleting a user must never silently delete their journal (accounts/user_trash.py skips such users).
* Library (undated entries) is added by a later migration as ``LibraryFolder`` and ``LibraryItem``. ``Tag.scope`` and the Library switches on
  ``JournalSettings`` are already here so that needs no change to these tables except a nullable ``item`` link on ``EntryVersion``.
"""
from django.conf import settings
from django.db import models

from .fields import EncryptedTextField

SCOPE_JOURNAL = "journal"
SCOPE_LIBRARY = "library"

OPEN_TODAY = "today"
OPEN_TIMELINE = "timeline"
OPEN_CALENDAR = "calendar"
OPENING_CHOICES = [(OPEN_TODAY, "Today"), (OPEN_TIMELINE, "Timeline"), (OPEN_CALENDAR, "Calendar")]
TIMEOUT_CHOICES = [(1, "1 minute"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes"), (30, "30 minutes"), (60, "1 hour")]


class JournalSettings(models.Model):
    """One row per journal owner. A user with no row has not set a passcode yet (the first visit sets it)."""

    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="journal_settings")
    opening_screen = models.CharField(max_length=10, choices=OPENING_CHOICES, default=OPEN_TODAY)
    lock_timeout_minutes = models.PositiveSmallIntegerField(default=10)
    library_enabled = models.BooleanField(default=True)
    library_tags_shared = models.BooleanField(default=False)
    passcode_hash = models.CharField(max_length=255, blank=True, default="")
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Journal settings #{self.pk}"


class Tag(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    scope = models.CharField(max_length=10, default=SCOPE_JOURNAL)
    # Encrypted, so uniqueness (ignoring case and accents) is checked in the application after decrypting (journal/tags.py).
    name = EncryptedTextField()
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
    title = EncryptedTextField(blank=True, default="")
    body = EncryptedTextField(blank=True, default="")
    location = EncryptedTextField(blank=True, default="")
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


class EntryVersion(models.Model):
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="versions")
    saved_at = models.DateTimeField()
    title = EncryptedTextField(blank=True, default="")
    body = EncryptedTextField(blank=True, default="")
    #: True for a version made by a restore. Later typing starts a new version instead of changing a restored one.
    frozen = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["entry", "saved_at"], name="journal_version_entry_saved")]
        ordering = ["-saved_at", "-id"]
