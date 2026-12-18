# Journal: notes for the owner

The Journal is a private daily journal at `/journal/`, one per user, behind its own passcode. It has a day-by-day editor with autosave and version history, Timeline, Calendar, Tags, Search, a Bin that keeps things 30 days, and a Library of undated notes in folders (it sits behind the same passcode; there is no separate Library password). Settings are reached from the gear inside the Journal. Journal > Settings > Journal holds the opening screen and a tick box, **Show On this day on Today** (on by default, per person): off hides the On this day list and the editor uses the full width. A second tick box, **Open older entries read-only** (on by default, per person), makes entries from earlier days and existing Library items open for reading with an Edit button; today's entry and new entries open ready to type. A third tick box, **Thin out old versions automatically** (on by default, per person), keeps the version history small (see How version history works). A fourth setting, **Focus mode width** (per person), chooses Full width (the same width as the editor card, the default) or Narrow column (a centred column no wider than 48rem) for Focus mode on entries and Library items. Text is stored as plain text in the database (see the warnings). A user can use the Journal only after an Admin ticks **Can use the Journal** for them (Settings > Users & Profiles > Users, add or edit). Design: docs/DESIGN.md D264 and D265. Running it: docs/MAINTENANCE.md 13a. Email: docs/EMAIL.md 3b.

Read the warnings first.

## Backup (manual download)

There is no emailed or scheduled backup. On Journal > Settings > Backup and export, **Download backup** makes one zip and sends it only to your own browser (owner only, and only while the Journal is unlocked).

* **What is in it.** `journal-backup.json` (every entry, every earlier version, tags, Library folders and items, and the journal settings; never the passcode) and a `readable/` folder with each entry and Library item as a Markdown file. The settings page shows when you last downloaded one.
* **No password, no encryption.** It is an ordinary zip. Anyone who gets the file can read your journal. Keep it somewhere only you can read, and do not email it to yourself unless that mailbox is private.
* **It is on you to do it.** Nothing reminds you. Download one now and then.
* **Putting it back is a technician's job.** In a server shell: `python manage.py journal_restore_backup FILE --list`, `--output`, or `--restore --user NAME` (into an empty journal only).
* **Export everything** is the smaller readable copy (Markdown files only, no earlier versions). Download backup is the file to keep for restoring.

## WARNING: Admin restriction

You asked that an Admin cannot read anyone's journal. This is a rule in the application's screens and tools. **It is not cryptographic.** The database and its backups hold the journal as readable text, so anyone with database access or a Render shell can read every journal. Read both halves.

**What it does**

* **Screens.** Every `/journal/` page needs the owner's own login and the owner's own journal passcode, and every query is limited to the signed-in owner. An Admin, an Editor, a Reader and a signed-out visitor get a login or lock redirect, or a 404, for every journal URL. Even an Admin with their own journal gets a 404 for another person's entry, tag, Library item or folder.
* **Access.** A journal exists only for a user whose Admin ticked **Can use the Journal** (off for everyone by default). The tick is the Admin's only control: it shows or hides the Journal for that person. Unticking keeps everything written; ticking again brings it back. The Admin never sees any content. An Admin who is also ticked sees only their own journal.
* **Passcode.** The Users screen has no journal passcode field. An Admin cannot see, set or reset another person's passcode, and resetting a user's account password does not change it. No Admin tool can see or reset a passcode. You can reset your own from the lock screen (see Forgot passcode below).
* **Audited generic tools, each checked and tested** (`journal/tests/test_isolation.py`):
  * Backups page, backup files, downloads and restore: the backup registry never lists a journal model, and a startup check (`journal.E001`, run by `manage.py check`) fails if one is added. A backup file holds no journal table and no journal text.
  * Restore: it used to delete every user and reload them. A user who owns a journal is now kept (the journal link is PROTECT), so a restore neither fails nor deletes a journal. The restore of a user who is in the file overwrites that row.
  * Profile purge and Clear a profile: they only touch registered profile models, and the journal is not one.
  * Users screen: deleting a user is a soft delete. The nightly removal of old deleted users skips anyone who owns a journal, so the journal is never destroyed by an Admin delete. Removing such an account for good needs the journal dealt with by a technician.
  * Profiles screen, Find a setting, Home figures, suite search: none lists journal data or settings. Home shows the Journal card with its name and Open or Locked only.
  * Fees, Investments and Diary exports and backups use their own model lists and never read journal tables.
  * Django admin is not installed.

**What it cannot do**

* Anyone with database access or a Render shell can read all journal text, because it is stored as plain text and the database copies and backups Render keeps hold it as readable text. The passcode only guards the screens; it is not used to scramble anything.
* The Admin restriction is an application rule, not cryptography. A change to the code, or a person with server access, can bypass it.
* The downloaded backup is a readable zip with no password: whoever gets the file can read the journal.
* Search is a plain search in the application over your own rows; nothing is indexed or encrypted.
* **Forgot passcode?** The lock screen links to a page where you type your Quill login password and a new passcode twice. If the password is right, the passcode is replaced, every entry is kept, any wait is cleared and the journal opens. Only you can do this, for your own journal. Wrong login passwords use the same limit as the passcode: five wrong ones in a row start a five-minute wait (the counter is shared with passcode tries, so there is no second route around it).
* **Trade-off:** because your login password can reset the passcode, anyone who knows your login password can open your journal. The passcode guards the screens against someone at an open device; it does not protect against someone who has your password. An Admin has no passcode tool, but an Admin who resets your account password could then use it, so treat a password reset by an Admin as a reason to change the passcode too.
* **Renaming.** An Admin can change the Journal's name on Settings > Display > Names, like the other programs. The name is the same for every user, is used on the Home card, the journal header, page titles, the lock and passcode reset screens, Journal settings and the weekly backup email, and is kept in the site backup with the other names. Only the name is stored; nothing about anyone's journal appears on that page. Addresses (`/journal/`) and code keep their internal names.
* Whoever has a server shell can set a new passcode for you with `journal_set_passcode USERNAME` (entries are kept). That is how a forgotten passcode is fixed. It does not reveal the old passcode or any text.
* An Admin can delete or disable your account (the journal itself stays), and can see that you have a journal, because your user is listed.
* The restriction is only as good as the code. It is the most delicate part of the Journal, which is why it is a separate change that can be reverted alone.

**Rules for future work**

* Every new generic export, backup, listing, search or report must exclude journal models. Never add a journal model to `backups/registry.py` or a program's profile models.
* A new journal model must be added to `ALLOWED_MODELS` in `journal/tests/test_isolation.py` on purpose, which is the reminder to extend the tests.
* `python manage.py test journal` (the isolation tests) and `python manage.py check` must stay green.

**To turn it off:** this change adds a system check, tests and a restore fix. Reverting it is possible but the tests are then no longer there to protect you. The commits are "fix: a backup restore no longer fails or deletes a user who owns a Journal", "test: Journal Admin restriction guard tests..." and "docs: Journal Admin restriction warning".

## How version history works

Each entry (and each Library item) keeps earlier versions of its title and body. The rules, from `journal/entries.py` (`_record_version`, `restore_version`, `keep_copy`):

* **What counts as a new version.** Only a change to the title or the body. Changing the location, the tags or the date does not make a version. Saving the same text again does not either.
* **Typing in one sitting is one version.** If the entry's latest version is not frozen and was saved less than 5 minutes ago (`VERSION_GAP`), the autosave updates that version in place and moves its time forward. Once 5 minutes pass between two saves, the next change starts a new version, so a long session leaves one version per pause of 5 minutes or more.
* **Frozen versions are never overwritten.** A Restore (Version history > Restore) puts the old text back as a new frozen version. A save refused because another device saved first (the stale save) keeps the refused text as a frozen version. Later typing does not merge into a frozen version; it starts a new one.
* **How many are kept.** The newest 100 per entry (`MAX_VERSIONS`). When a new version is added, older ones beyond 100 are deleted for good. Older versions are also thinned out and can be deleted by hand (see Version history: space, thinning and deleting below).
* Library items use the same rules.

## Test coverage

`journal/tests/`: `test_access` (the Admin's tick, blocked URLs, revoke keeps data), `test_plain_text` (plain columns, the 0005 migration step), `test_lock` (passcode, five-try wait, timeout, `journal_set_passcode`), `test_entries` (autosave, versions, Bin, days), `test_versions` (thinning and deleting versions), `test_editor_page` (Details menu, read-only mode), `test_search_tags` (search, tags), `test_markdown` (the renderer escapes everything), `test_wysiwyg` (the rich text editor: Markdown round trips and pasted HTML cleaned to the subset), `test_formatting` (alignment, colour, size, checklists, tables, footnotes: round trips, hostile input, export, search, Copy), `test_library` (folders, items, switches, Library search), `test_export_settings` (zip, range book, settings), `test_backup` (weekly email, restore command), `test_privacy` (no text on Home, in logs or in the clear columns) and `test_isolation` (Admin and other users, generic Admin tools).

## Known limits

* Search matches your own rows in the application (case and accents ignored), so it slows as the journal grows into many thousands of entries. A date range or tag narrows it.
* The text copy kept on the device for offline autosave is plain text (`localStorage`, keys `journal.draft.*`) until the server confirms it. It is removed after a successful save, and it is deliberately kept when the journal locks before the save went through, because it may be the only copy. On a shared or lost device, text that was not yet saved stays readable in that browser until it syncs. Use Journal on your own devices, and open the entry once online to clear it.
* **Locking when the tab closes is done by the page, not the server.** `journal.js` locks the session when a journal page loads in a tab that has no unlock flag (a new tab, or after a tab was closed). The server does not learn that a tab closed. Until the inactivity time passes, or a page loads and its script runs, the server still answers requests from the same browser session, and a reopened page is sent with its text before the script locks it. The inactivity timeout and the Lock button are enforced by the server. A full server-side rule would need a per-tab token and a lock check on every page, which was judged too heavy for a single-owner journal.
* **Two devices.** Autosave sends the revision it last saw. If the stored entry or Library item is newer (the other device saved), the save is refused (HTTP 409), nothing stored is changed, and the refused text is kept as a frozen version in Version history. The page then shows "Changed on another device" with a button to reload. Merging the two texts is by hand from Version history. A script or old page that sends no revision still overwrites. Two tabs that both create the first entry of a day at the same moment can still collide on the one-entry-per-day rule; one gets an error and retries.
* Only a user whose Admin has ticked "Can use the Journal" can start or open a journal (Settings > Users & Profiles > Users, add or edit). Without the tick there is no Home card or link and every `/journal/` address says not found. Turning the tick off hides and blocks the Journal but keeps everything written; ticking it again brings it back. The weekly backup mail skips a user without the tick. The Admin sees only the tick, never any content.
* The Bin purge command: `journal_purge_bin` still runs while `JOURNAL_ENABLED` is off, because it only removes rows already 30 days in the Bin and reads no text.
* Nothing in the journal is encrypted: text, dates, time stamps, counts and the Bin flag are all ordinary database columns.
* The date range PDF is the browser's print page, not a generated PDF file.
* Library tags have no rename or merge screen of their own.

**Details menu.** A Details button at the right end of the toolbar opens an overlay panel (it does not move the page) with the Saving/Saved line, Started, last changed and word count, Version history and Move to Bin (a Library item keeps a visible Copy button). A dot on the button means the last save failed or the text is only kept on this device; hard failures also show a red band above the toolbar. Escape or a click outside closes it. The text box is about 20 lines tall and grows with its text (the page scrolls). Hooks: `data-j-details`, `data-j-details-panel`, `data-j-alert`, `data-j-edit`, `data-readonly` on the article.

**Version history: space, thinning and deleting.** Every version is a full copy of the title and body as text, about 6 bytes per word, so a 500-word entry is about 3 KB per version. With the 5-minute rule (typing within 5 minutes of the last version changes that version) a typical entry ends a sitting with a handful of versions. Estimates, at 3 KB a version:

| Case | Versions | Space |
|---|---|---|
| One entry a day for a year, about 4 versions each, no thinning | 365 x 4 = 1,460 | about 4.3 MB |
| The same with thinning (an entry's versions older than a week collapse to the last one of its day; the last 7 days keep all 4) | 358 x 1 + 7 x 4 = 386 | about 1.1 MB |
| One entry or Library item edited every day for a year, 4 versions a day, thinned | about 116 (28 for the last week, 23 daily, 48 weekly, 12 monthly) | about 350 KB |
| Same, never thinned (capped at 100 versions) | 100 | about 300 KB |
| Worst case at the cap: 100 versions of a maximum-size text (200,000 characters) | 100 | about 20 MB for that one entry |

The cap of 100 versions per entry (`MAX_VERSIONS`) always applies. Settings > Backup and export shows how many versions you hold and about how many KB of text they use.

*Thinning rule* (constants `KEEP_ALL_DAYS`, `DAILY_UNTIL_DAYS`, `WEEKLY_UNTIL_DAYS` in `journal/entries.py`): every version from the last 7 days is kept; from 7 to 30 days old at most one per day (the last of that day); from 30 days to a year one per week (the last of the week); older than a year one per month. A version made by Restore, or kept from a refused stale save (frozen), and the newest version are never thinned. It runs after each new version and nightly (`journal_thin_versions`, for Entries and Library items). The setting **Thin out old versions automatically** (Journal settings, on by default, per owner) turns it off; the cap still applies.

*Deleting.* On a Version history page, "Delete this version" removes the one shown (a frozen version can be deleted this way), and "Delete old versions" removes those older than 30 days, 90 days or 1 year (frozen versions are kept), or all but the current text (frozen versions included). Each asks first and shows how many will go. The current text is never deleted. It works the same for Library items. Only the owner can do it; another user gets a 404.

**Editor (WYSIWYG).** The text box shows real bold, italic, underline, headings, lists, quotes, dividers and links, but the stored value is still Markdown (`**bold**`, `*italic*`, `<u>underline</u>`), so exports, backups, Version history and search are unchanged. `static/js/journal-md.js` converts between the box and Markdown; `journal/mdhtml.py` is the Python reference for the same rules and `journal/markdown.py` renders the Markdown. Pasted or dropped content is cleaned to that subset (no images, fonts, colours, styles or scripts; links only http, https or mailto). A backslash before `\ * [ ] < # > + - . ) ~ |` makes that character plain text; the editor writes these so typed asterisks and the like are never read as formatting. Page hooks: `data-j-body` (the editable box), `data-j-md` (hidden textarea with the Markdown, which autosave, drafts and Copy read), `data-j-state`, `data-j-read`, `data-changed`, `data-draft-key`.

**More formatting.** The main bar keeps Bold, Italic, Underline, Heading, bullet list, numbered list, quote, divider and Link, and adds Align left, centre, right and Justify. An "Aa" button opens an overlay (like Details; Escape or a click outside closes it; it fits a phone) with strikethrough, highlight, text colour (red, amber, green, blue, grey or default, all suite tokens), text size (small, normal, large), superscript, subscript, indent and outdent, checklist (tick by clicking the box or Ctrl+Enter), table (insert, add or remove a row or column, delete) and footnote. Stored as Markdown with a small allowlist: `~~strike~~`, `<mark>`, `<sup>`, `<sub>`, `<span data-color="red">`, `<span data-size="large">` (both attributes together: colour first), `- [ ]` and `- [x]`, GFM pipe tables (first row is the header), `[^1]` with `[^1]: note`, and a line `<!-- align:center indent:2 -->` above a paragraph, heading, list or quote (alignment center, right or justify; indent 1 to 3; left is the default and is not written). The renderer (`journal/markdown.py`) and both converters read only those exact tags and values; anything else (other attributes, styles, event handlers, unknown colours or sizes) stays visible text. Plain text (`textutil.plain`: search, word count, the Word book, first lines and the Library's plain Copy) drops the marks; a table becomes tab-separated lines and a checklist item starts with a box character. The Library Copy button's HTML (`render(copy=True)`) uses fixed inline styles so colours, tables and highlight survive pasting into Word or an email. Colour, size, highlight, alignment, indent, checklist, table and footnote edits are made on the editor's own nodes and are not in the browser's Undo list (each has an opposite button). Tests: `journal/tests/test_formatting.py`.
