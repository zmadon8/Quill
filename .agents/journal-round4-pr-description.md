# Journal round 4

## 1. Manual backup instead of the weekly email

* The weekly emailed backup is removed: `send_journal_backups` (command and `render.yaml` cron step and comments), the email code in `journal/backup.py`, the email status text, `docs/EMAIL.md` 3b and the weekly warning in `docs/JOURNAL.md`.
* Journal > Settings > Backup and export now has **Download backup**: one zip sent only to the owner's browser, with no password and no encryption. It holds `journal-backup.json` (all entries, every version, tags, Library, journal settings; never the passcode) and a `readable/` folder of Markdown files. "Last downloaded" is shown.
* `journal_restore_backup` reads the downloaded file unchanged. **Export everything** stays as the smaller readable-only copy (no versions).
* Migration `0010_manual_backup` drops `last_backup_error` and `last_backup_notice_at`. `last_backup_at` is kept and now means "last downloaded".
* Tests: `journal/tests/test_backup.py` (contents, round trip through the restore command, owner only, Admin and no-access 404, locked redirect, no email, no cron step).

## 2. More formatting in the editor

**Toolbar.** The main bar keeps Bold, Italic, Underline, Heading, bullet list, numbered list, quote, divider and Link, and adds Align left, Align centre, Align right and Justify. An **Aa** button opens an overlay (same style as Details: Escape or an outside click closes it, Tab walks the buttons, it opens focused on the first button from the keyboard, on a phone it is as wide as the screen and scrolls inside). It holds strikethrough, highlight, text colour (default, red, amber, green, blue, grey, all suite tokens), text size (small, normal, large), superscript, subscript, checklist, indent, outdent, table (insert; add or remove a row or column; delete table) and footnote. The main bar wraps onto more lines on a phone.

**Stored Markdown (what exported `.md` files look like).**

| Feature | Stored as |
|---|---|
| Strikethrough | `~~text~~` |
| Highlight | `<mark>text</mark>` |
| Superscript, subscript | `<sup>2</sup>`, `<sub>2</sub>` |
| Colour | `<span data-color="red">text</span>` (red, amber, green, blue, grey) |
| Size | `<span data-size="large">text</span>` (small, large); with a colour: `<span data-color="blue" data-size="small">` |
| Checklist | `- [ ] open` and `- [x] done` |
| Table | GFM pipe table, first row is the header: `\| A \| B \|` then `\| --- \| --- \|` |
| Footnote | `text[^1]` and, on its own line, `[^1]: the note` |
| Alignment, indent | a line above the block: `<!-- align:center indent:2 -->` (center, right, justify; indent 1 to 3; left and 0 are not written). Applies to a paragraph, heading, list or quote. |

In an exported file opened in a Markdown viewer the tags are hidden and the text shows (tables, strikethrough, checklists and footnotes render natively; colour, size and alignment are lost, highlight is usually kept). In a plain text editor the tags are visible and every word is still there. The export `README.txt` explains each one.

**Safety.** The renderer (`journal/markdown.py`) escapes all text first, then recognises only these exact tags and values. Any other tag, attribute, style, event handler or colour or size name stays visible text. No `style` attributes are produced by the normal renderer. Links are still http, https and mailto only. Footnote numbers are 1 to 3 digits. Paste cleaning (`mdhtml.py` and `journal-md.js`) keeps only this subset; it also reads `text-align`, `line-through` and `vertical-align` from pasted styles, and turns pasted tables into pipe tables. Typed text that looks like the new syntax (`~~x~~`, `<mark>`, `| a |`, `[^1]`) is written with backslashes so it comes back as typed. A `~` is now always written as `\~` and a `|` as `\|` inside table cells.

**Where else it shows.** Search and word counts, the Word book, first lines and the Library's plain-text Copy use `textutil.plain`, which removes the tags (a table becomes tab-separated lines, a checklist item starts with a box character, a footnote reads `[1]`). The Library Copy HTML (`render(copy=True)`) uses fixed inline styles so colour, size, alignment, highlight and tables paste into Word or an email; the Library preview Copy button now carries that HTML and text from the server. The print page, the read-only view, Version history and the Library preview use the same CSS as the editor.

**Behaviour change.** `<mark>` in pasted HTML is now kept as highlight (it was dropped before); one existing test was changed to use `<font>` for its "unknown tag" case.

**Limits worth knowing.** Colour, size, highlight, alignment, indent, checklist, table and footnote edits are made directly on the editor's nodes, so they are not in the browser's Undo list (each has an opposite: Default, Normal, the same button again). Table cells hold one line (a pasted cell with several paragraphs is joined with spaces). Alignment of a list applies to the whole list. In the Word book alignment, colour and size are not carried (it writes plain text).

**Tests.** `journal/tests/test_formatting.py`: round trips for every feature, hostile input (style, onclick, unknown colours and sizes, nested and unbalanced tags, bad markers, non-digit footnote numbers, links inside new marks), pasted HTML, Copy HTML, plain text, zip export, Word book, print page, search ignoring tags, Library copy. `test_wysiwyg.py` changed one case.

**Verified here (no Django, no browser).** `ruff check --select F,E9 .`, `python -m compileall -q .`, `node --check` on both JS files. The pure-Python tests ran under a small stand-in for `django.test.SimpleTestCase` (all pass). The JS converter was run in Node with a minimal DOM stand-in: 33 Markdown cases and 22 pasted-HTML cases give the same HTML and the same Markdown as the Python code. **Not verified:** the Django-backed tests (CI), and the editor behaviour in a real browser (the Aa overlay, selection wrapping, table row and column buttons, ticking boxes, footnote insertion, Enter inside a checklist item).

## 3. Reader view (design only, not built)

* New mock-up generator `design/journal/mockups/gen/reader.py` (standard library only) and design note `design/journal/mockups/READER.md`. Nothing in the program changed.
* Option 1 "Reader column" (recommended): Focus-style narrow column with a date and time line, title, one info line, Edit and Details, Previous and Next entry, and On this day folded under the text. Alternatives: A "Book page" (centred, collapsible side info) and B "Full width with info strip".
* Pages in `design/journal/mockups/`: `reader-desktop.html`, `reader-desktop-details-open.html`, `reader-library-item.html`, `reader-phone.html`, `reader-alt-a-desktop.html`, `reader-alt-a-info-open.html`, `reader-alt-b-desktop.html`. Sample text shows alignment, highlight, a checklist, a table and a footnote.
* The mock-up `journal.css` was out of date after the formatting work, so it was refreshed from `static/css/journal.css` (mock-up extras kept at the end).

## Reader view (Option 1, Reader column)

Older entries and Library items that open read-only now show a reading column (width follows the Focus width setting): "Read-only · Press E or the button to edit" with Edit and Details, the date and time, title and one info line (entry N of M, location, tags), the formatted text, On this day folded under it, and Previous / Next entry cards. The last changed time and the version count are no longer on the page; they appear only in the Details drop-down. Separators sit only between info items that are present. On a phone, Previous / Edit / Next sit in a bar fixed to the foot of the screen with safe-area padding and room under the text. Press **E** to edit (not while typing in a field). Library items use the same layout without date, Previous / Next or On this day. Mock-ups: `design/journal/mockups/reader-*.html` (regenerate with `gen/reader.py`). Tests: `journal/tests/test_reader.py`.
