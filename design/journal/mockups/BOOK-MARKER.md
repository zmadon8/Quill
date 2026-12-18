# "Written in my physical journal" marker: design note

**Status: design only. Nothing is built.** It answers the request for a marker on any date that says "I wrote in my paper journal that day", which never shows in the Timeline.

Regenerate the mock-ups with `python3 design/journal/mockups/gen/bookmark.py` (standard library only, same stylesheets as `gen/reader.py`). Pages: `bookmark-calendar.html`, `bookmark-day-menu.html`, `bookmark-phone.html` (view at 390 px) and the alternative `bookmark-alt-note.html`. All dates are invented.

## What the owner sees

- **Calendar:** a small book icon at the lower left of the day. A day with only a mark is white with the icon and no dot. A day with an app entry and a mark is shaded, has the dot and the icon. A key under the grid explains the three cases.
- **Adding or removing, from the Calendar:** tap a day and a small menu opens with *Open entry* (only if the day has one), *New entry this day* and *Mark as written in my book*. On a marked day the last line reads *Written in my book* with *Remove*. On a phone the menu is a bottom sheet with large buttons.
- **Adding or removing, from an entry page:** a *Written in my book* switch inside the Details drop-down (the page's own date). Today's page gets the same switch, so you can mark today without leaving it.
- **Timeline:** never. The mark is not an entry, has no text, and the Timeline lists entries only.

## Data

One new table, `JournalBookMark`: `owner` (FK, PROTECT, like `Entry`), `mark_date` (date), `created_at`, and in the alternative `note` (CharField 60, blank). Unique on (`owner`, `mark_date`) for the simple version. Index on (`owner`, `mark_date`) comes with the unique constraint. One migration (the next number after 0011). Every query filters by `owner`, as for entries, and the marks are included in the journal's isolation tests.

**One mark per date or several?** One. The question it answers is "did I write on paper that day"; a second mark adds nothing. If the owner wants "Book 3 p. 41" and "Book 4 p. 2" on the same date, the alternative can allow a short list per date (drop the unique constraint, add `sequence`). That is a cost, so the default is one.

## Where it shows

| Place | Shows the mark? | Notes |
|---|---|---|
| Calendar | Yes | The only place the icon is drawn on a day. |
| Timeline | No | As asked. |
| Today and entry page | Yes, as the Details switch only | Not a banner; a small "Written in my book" chip beside the date could be added if the owner wants one. |
| On this day | No (proposed) | It lists entries with text. A mark-only date has nothing to read. Option: a one-line "You also wrote in your book on this date in 2025" under the list. |
| Search | No (proposed) | Search finds text. Option: a "Book days" filter on the Calendar instead. |
| Tags, Library, Bin | No | A mark has no text, tags or versions, and deleting it is a hard delete (no Bin), because there is nothing to lose. |
| Export everything (zip) | Yes | A `book-marks.md` at the top level: one line per date, newest first (with the note, in the alternative). |
| Backup (`journal-backup.json`) | Yes | A `book_marks` list of `{date, note, created}`. The restore reads it if present, so older backups still restore. |
| Print / range export (Word) | No | Ranges print entries only. |

## Removing a mark

Turn the Details switch off, or choose *Written in my book (Remove)* on the Calendar. No confirmation: it holds no text, and a mistaken removal is one tap to put back. Nothing is kept in the Bin.

## Built how

- Model, migration, a small `journal/bookmarks.py` (toggle, list for a month, list for export), two POST endpoints (`journal_bookmark_set`, `journal_bookmark_clear`) that need the unlocked journal like the other writes.
- Calendar view adds one query for the month's marks and an `is_book` flag per day; template adds the icon, key and the day menu (a small progressive-enhancement script on the Calendar page only; without JavaScript a tap still opens the day as now).
- Details panel (`_toolbar.html`): one switch row, posting to the endpoint with the page's date. Entry pages already load `journal-editor.js`, which is near its JS budget (122,880 bytes per page), so the switch must be a plain form post (no new script on entry pages) or the code must go in a separate lazy file.
- `backup.py` and `export.py` additions as in the table. `docs/JOURNAL.md` and `docs/SETTINGS.md` updated.
- Tests: toggle on and off, one mark per date, owner isolation, Timeline and search never show it, Calendar shows the icon with and without an entry, backup and export round trip, older backup without `book_marks` restores.

## Effort

About one to two days with tests for the simple version (model, calendar icon and key, Details switch, backup and export). The day menu with JavaScript and the phone bottom sheet add about half a day. The alternative (note per mark, Book list page) adds about half a day more.

## Alternative: a short note with each mark

`bookmark-alt-note.html`. Each mark can carry a short note such as "Book 3, p. 41" so the paper page can be found later. The note shows under the day on a laptop and in a Book list. Costs: one more field, a list view, and a decision on whether to allow several marks per date.

## Questions for the owner

1. One tap on a day: open the day as now, or open the small menu? The menu costs one extra tap for the common case (opening an entry). A middle route: the menu opens only on a day with no entry or on a long press / the small icon corner.
2. Do you want a note with each mark (book and page), or just the icon?
3. Should On this day mention a book date from earlier years ("You also wrote in your book on this date in 2025")?
4. Should a Calendar "Book days only" filter or a Search filter exist?
5. Should the Today page remind you ("Written in my book today?") or only show the switch in Details?
6. Can you mark a future date (a plan to write), or only today and the past?
7. Is a hard delete fine, or should removed marks go to the Bin?

## Screenshots

![Calendar with book marks](images/bookmark-calendar.png)

Calendar with marks.

![Tap-a-day menu](images/bookmark-day-menu.png)

Tap-a-day menu and the Details switch.

![Alternative with a note per mark](images/bookmark-alt-note.png)

Alternative with a short note per mark and a book list.

![Phone bottom sheet](images/bookmark-phone.png)

Phone with the bottom sheet.
