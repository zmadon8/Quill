# Reader view: design options

**Status: Option 1 (Reader column) is chosen and built, with one change by the owner: the last changed time and the version count are not on the page; they appear only in the Details drop-down.** Options A and B are kept for reference only. It answers the request for a more reader-friendly view of an older entry or Library item when it opens read-only (Settings > "Open older entries read-only", with an Edit button), more like Focus mode, while still showing all the relevant information.

Regenerate with `python3 design/journal/mockups/gen/reader.py` (standard library only). The pages use the real suite stylesheets and `journal.css` in this folder. That copy had fallen behind `static/css/journal.css` after the formatting work (no alignment, highlight, checklist, table or footnote rules), so it was refreshed from the real file, keeping only the mock-up extras (`.j-foot`, `.j-mocknote`) at the end. Each sample page shows centre, right and justified text, highlight, a checklist, a small table and a footnote. Each page has the dashed Mock-up note.

## What the reader view must show

Date and time stamps (written, last changed), title, tags, location, "Entry N of M" for that day, On this day (when enabled), version count with Version history, Previous and Next entry, Edit, Details.

## Options

| Option | Layout | Shows at once | Behind a click |
|---|---|---|---|
| **1. Reader column** (chosen) | Centred 48rem column (the Focus "Narrow column" width), large serif text, date and time line, title, one quiet info line, then the text. | Date and time, title, entry N of M, location, tags | Details (created and last changed time, words, version count with Version history, Move to Bin, save state), On this day (a fold under the text) |
| **A. Book page** | Narrower 40rem column, centred date, info line and title. | Date, time, entry N of M, location, version count, title | Info button opens a sticky side column with everything else, including On this day |
| **B. Full width, info strip** | Full editor width (the Focus "Full width" setting) with a strip of labelled cells under the title. | Every fact, including On this day count, with no clicks | Nothing hidden, but long lines and a busier top |

All three keep Edit and Previous / Next entry within reach, and Edit stays one button (the text can still be clicked to edit, as now).

## Decision

Option 1 was chosen. The owner's change: remove the "Changed" time and the version count from the main page; they are shown only in Details. The info line also no longer starts with a stray "·": separators sit only between items that are present (CSS `.r-info > * + *::before`). On a phone the Previous / Edit / Next bar is fixed to the foot of the screen with safe-area padding, and the page keeps room under the text so the bar never covers it.

Built in `templates/journal/entry.html` and `library_item.html` (reader header, On this day fold, Previous / Next, bottom bar, all marked `r-only` and shown only while the sheet has `data-readonly`), `_toolbar.html` (hint), `static/css/journal.css` (`r-` rules), `static/js/journal.js` (the E key) and `journal/views_entries.py` (`_neighbour`). Library items have no Previous / Next, entry N of M or On this day. Tests: `journal/tests/test_reader.py`.

## Original recommendation

Option 1. It reads like Focus mode does today, hides nothing important (the info line is the facts people look at; the rest is one click in Details), and it follows the existing Focus width setting: Narrow gives the column shown, Full width simply removes the 48rem cap. A reads best but puts Location, Tags and On this day behind a click on every visit. B loses the reading feel.

## What it would take to build (Option 1)

* `templates/journal/entry.html` and `library_item.html`: when `read_only` is true and Edit has not been pressed, render a reader layout (date and time line, title as a heading, info line, text) instead of the editing fields. Edit swaps back to the editor with `enterEdit` in `static/js/journal.js`, which already toggles `data-j-read`.
* `static/css/journal.css`: about 40 lines of `r-` rules (see the style block in `gen/reader.py`), reusing the Focus width class `j-focus-narrow`. No new setting.
* Views: pass Previous and Next entry (by date and time), created time and version count to the entry template; the Library item needs Previous and Next in its folder. About one query each.
* Tests: read-only render shows title, tags, location, "Entry N of M", version count and both links; Edit still opens the editor.
* Phone: the Previous, Edit and Next bar and a Details fold; a small amount of CSS only.
* Size: roughly a day of work plus tests. Option A adds a sticky side column; B is the simplest to build.

## Files (all in `design/journal/mockups/`)

* `reader-desktop.html` (Option 1)
* `reader-desktop-details-open.html` (Option 1, Details open)
* `reader-library-item.html` (Option 1, Library item)
* `reader-phone.html` (Option 1, phone, view at 390 px)
* `reader-alt-a-desktop.html` (A, Info closed)
* `reader-alt-a-info-open.html` (A, Info open)
* `reader-alt-b-desktop.html` (B)

## Screenshots

Rendered from the HTML pages above. Images are in `images/`.

### Option 1: Reader column (chosen)

![Option 1, desktop](images/reader-desktop.png)

Desktop view with the centred column, date and time line, title, info line and text.

![Option 1, details open](images/reader-desktop-details-open.png)

The same page with Details open (created time, words, Version history, export, Bin).

![Option 1, Library item](images/reader-library-item.png)

A Library item in the same reader layout, with Previous and Next in its folder.

![Option 1, phone](images/reader-phone.png)

Phone view at 390 px with the Previous, Edit and Next bar and a Details fold.

### Option A: Book page

![Option A, desktop](images/reader-alt-a-desktop.png)

Narrow centred page with the Info button closed.

![Option A, info open](images/reader-alt-a-info-open.png)

The same page with the sticky Info side column open.

### Option B: Full width with info strip

![Option B, desktop](images/reader-alt-b-desktop.png)

Full editor width with a strip of labelled cells showing every fact under the title.
