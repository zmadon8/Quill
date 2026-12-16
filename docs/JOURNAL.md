# Journal: notes for the owner

The Journal is a private daily journal at `/journal/`, one per user, behind its own passcode. It has a day-by-day editor with autosave and version history, Timeline, Calendar, Tags, Search, a Bin that keeps things 30 days, and a Library of undated notes in folders (it sits behind the same passcode; there is no separate Library password). Settings are reached from the gear inside the Journal. Text is encrypted in the database with `JOURNAL_ENCRYPTION_KEY`. Design: docs/DESIGN.md D264 and D265. Running it: docs/MAINTENANCE.md 13a. Email: docs/EMAIL.md 3b.

Read the two warnings first.

## WARNING: Weekly emailed backup

You asked for a weekly encrypted backup of the journal, emailed to your own address, and a Back Up Now button. This is the costly part of the Journal, so it was built separately (one change that can be removed on its own) and you should know what it brings before you switch it on.

**What it adds**

* **A new scheduled step.** The nightly job on Render now also runs `send_journal_backups`. It sends at most once a week per journal. It cannot stop the other nightly tasks: any problem is written down and tried again the next night.
* **Email must work.** The server needs the email settings (`EMAIL_HOST` and the rest, docs/EMAIL.md) and your account needs an email address. Without them nothing is sent, and Settings says so.
* **The file grows as you write.** The backup holds every entry, every earlier version of every entry, and the Library. Over the years it gets large. Above 15 MB it is no longer attached (mail providers refuse big attachments). You then get a short notice each week and must use **Export everything** instead. Past that point the weekly backup is no longer a backup.
* **Failures.** If a send fails, the reason is shown on Journal > Settings > Backup and export and the next night tries again. Nothing warns you outside that screen, so look at it now and then.
* **The key.** The file is encrypted with `JOURNAL_ENCRYPTION_KEY`. Without that key the file cannot be read by anyone. Keep a copy of the key outside Render and outside GitHub (docs/MAINTENANCE.md, section 13a). If you change the key, put the old one in `JOURNAL_ENCRYPTION_KEY_OLD` so older files still open.
* **Your email provider holds a copy.** The attachment is encrypted, so the provider cannot read it, but an encrypted copy of your whole journal sits in your mailbox and on the provider's servers until you delete it. The email says only how many entries there are.
* **Reading a backup is a technician's job.** It needs a server shell: `python manage.py journal_restore_backup FILE --list`, `--output`, or `--restore --user NAME` (into an empty journal only). Export everything is the version you can read with no program at all.

**To turn it off:** remove `python manage.py send_journal_backups ...` from the cron `startCommand` in `render.yaml`, or revert the commit "feat: Journal weekly emailed backup".

## WARNING: Admin restriction

You asked that an Admin cannot read anyone's journal. This is a restriction on the app's screens and tools. It is not a guarantee against someone who controls the server. Read both halves.

**What it does**

* **Screens.** Every `/journal/` page needs the owner's own login and the owner's own journal passcode, and every query is limited to the signed-in owner. An Admin, an Editor, a Reader and a signed-out visitor get a login or lock redirect, or a 404, for every journal URL. Even an Admin with their own journal gets a 404 for another person's entry, tag, Library item or folder.
* **Passcode.** The Users screen has no journal field. An Admin cannot see, set or reset another person's passcode, and resetting a user's account password does not change it. No Admin tool can recover a lost passcode.
* **Audited generic tools, each checked and tested** (`journal/tests/test_isolation.py`):
  * Backups page, backup files, downloads, emailed backups and restore: the backup registry never lists a journal model, and a startup check (`journal.E001`, run by `manage.py check`) fails if one is added. A backup file holds no journal table and no journal text.
  * Restore: it used to delete every user and reload them. A user who owns a journal is now kept (the journal link is PROTECT), so a restore neither fails nor deletes a journal. The restore of a user who is in the file overwrites that row.
  * Profile purge and Clear a profile: they only touch registered profile models, and the journal is not one.
  * Users screen: deleting a user is a soft delete. The nightly removal of old deleted users skips anyone who owns a journal, so the journal is never destroyed by an Admin delete. Removing such an account for good needs the journal dealt with by a technician.
  * Profiles screen, Find a setting, Home figures, suite search: none lists journal data or settings. Home shows the Journal card with its name and Open or Locked only.
  * Fees, Investments and Diary exports and backups use their own model lists and never read journal tables.
  * Django admin is not installed.

**What it cannot do**

* An Admin, or whoever runs the server, with database or shell access and the server key (`JOURNAL_ENCRYPTION_KEY`) can still decrypt the text. The text is encrypted in the database with that key, not with your passcode. The passcode only protects the screens.
* Someone with a database copy but not the key sees only unreadable text, plus dates, counts and ownership (which are not encrypted).
* Whoever has a server shell can set a new passcode for you with `journal_set_passcode USERNAME` (entries are kept). That is how a forgotten passcode is fixed. It does not reveal the old passcode or any text.
* An Admin can delete or disable your account (the journal itself stays), and can see that you have a journal, because your user is listed.
* The restriction is only as good as the code. It is the most delicate part of the Journal, which is why it is a separate change that can be reverted alone.

**Rules for future work**

* Every new generic export, backup, listing, search or report must exclude journal models. Never add a journal model to `backups/registry.py` or a program's profile models.
* A new journal model must be added to `ALLOWED_MODELS` in `journal/tests/test_isolation.py` on purpose, which is the reminder to extend the tests.
* `python manage.py test journal` (the isolation tests) and `python manage.py check` must stay green.

**To turn it off:** this change adds a system check, tests and a restore fix. Reverting it is possible but the tests are then no longer there to protect you. The commits are "fix: a backup restore no longer fails or deletes a user who owns a Journal", "test: Journal Admin restriction guard tests..." and "docs: Journal Admin restriction warning".

## Test coverage

`journal/tests/`: `test_crypto` (encrypted columns, key rotation, missing key), `test_lock` (passcode, five-try wait, timeout, `journal_set_passcode`), `test_entries` (autosave, versions, Bin, days), `test_search_tags` (search, tags), `test_markdown` (the renderer escapes everything), `test_library` (folders, items, switches, Library search), `test_export_settings` (zip, range book, settings), `test_backup` (weekly email, restore command), `test_privacy` (no text on Home, in logs or in the clear columns) and `test_isolation` (Admin and other users, generic Admin tools).

## Known limits

* Search decrypts the owner's rows in the application, so it slows as the journal grows into many thousands of entries. A date range or tag narrows it.
* The text copy kept on the device for offline autosave is plain text (`localStorage`, keys `journal.draft.*`) until the server confirms it. It is removed after a successful save, and it is deliberately kept when the journal locks before the save went through, because it may be the only copy. On a shared or lost device, text that was not yet saved stays readable in that browser until it syncs. Use Journal on your own devices, and open the entry once online to clear it.
* **Locking when the tab closes is done by the page, not the server.** `journal.js` locks the session when a journal page loads in a tab that has no unlock flag (a new tab, or after a tab was closed). The server does not learn that a tab closed. Until the inactivity time passes, or a page loads and its script runs, the server still answers requests from the same browser session, and a reopened page is sent with its text before the script locks it. The inactivity timeout and the Lock button are enforced by the server. A full server-side rule would need a per-tab token and a lock check on every page, which was judged too heavy for a single-owner journal.
* **Two devices.** Autosave sends the revision it last saw. If the stored entry or Library item is newer (the other device saved), the save is refused (HTTP 409), nothing stored is changed, and the refused text is kept as a frozen version in Version history. The page then shows "Changed on another device" with a button to reload. Merging the two texts is by hand from Version history. A script or old page that sends no revision still overwrites. Two tabs that both create the first entry of a day at the same moment can still collide on the one-entry-per-day rule; one gets an error and retries.
* Only a user whose Admin has ticked "Can use the Journal" can start or open a journal (Settings > Users & Profiles > Users, add or edit). Without the tick there is no Home card or link and every `/journal/` address says not found. Turning the tick off hides and blocks the Journal but keeps everything written; ticking it again brings it back. The weekly backup mail skips a user without the tick. The Admin sees only the tick, never any content.
* The weekly backup mail and Bin purge commands: `send_journal_backups` does nothing while `JOURNAL_ENABLED` is off. `journal_purge_bin` still runs, because it only removes rows already 30 days in the Bin and reads no text.
* Dates, time stamps, counts and the Bin flag are not encrypted.
* The date range PDF is the browser's print page, not a generated PDF file.
* Library tags have no rename or merge screen of their own.
