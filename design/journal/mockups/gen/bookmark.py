#!/usr/bin/env python3
"""Mock-ups for a "written in my physical journal" marker (design only, nothing here is built). Run:  python3 gen/bookmark.py
Produces bookmark-calendar.html, bookmark-day-menu.html, bookmark-phone.html and bookmark-alt-note.html. Standard library only.
Same stylesheets and page shell as gen/reader.py (via build.page). Edit the text here, never the generated .html. All entries are invented."""
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    from build import *  # noqa: F401,F403
from build import page, ic, LA, RA

BOOK = ic("M5 4.5h10.5a2.5 2.5 0 0 1 2.5 2.5v13H7.5A2.5 2.5 0 0 1 5 17.5zM5 17.5A2.5 2.5 0 0 1 7.5 15H18", 13)
BOOK_L = ic("M5 4.5h10.5a2.5 2.5 0 0 1 2.5 2.5v13H7.5A2.5 2.5 0 0 1 5 17.5zM5 17.5A2.5 2.5 0 0 1 7.5 15H18", 18)
CHECK = ic("M5 12.5l4.5 4.5L19 7.5", 16)

B_CSS = '''<style>
/* Proposed book marker. Suite tokens only. Class names start with "b-". */
.b-ico { position: absolute; left: 7px; bottom: 6px; display: inline-flex; color: var(--ink-3); }
.b-ico svg { display: block; }
.j-day.book:not(.has) { background: var(--white); }
.b-note { position: absolute; left: 24px; bottom: 5px; right: 6px; font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.b-legend { display: flex; flex-wrap: wrap; gap: 8px 20px; align-items: center; margin: 12px 0 0; font-size: 13px; color: var(--muted); }
.b-legend .sw { display: inline-block; width: 14px; height: 14px; border: 1px solid var(--line); border-radius: 3px; vertical-align: -2px; margin-right: 6px; background: var(--white); }
.b-legend .sw.has { background: var(--accent-tint); border-color: var(--accent-soft); }
.b-menu { position: absolute; z-index: 20; width: 15.5rem; background: var(--white); border: 1px solid var(--line-strong); border-radius: var(--radius); box-shadow: 0 6px 24px rgba(0,0,0,.14); padding: 4px; font-size: .95rem; }
.b-menu .hd { padding: 6px 10px 4px; color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .06em; }
.b-menu .opt { display: flex; align-items: center; gap: 8px; padding: 7px 10px; border-radius: var(--radius-sm, 4px); color: var(--ink-2); }
.b-menu .opt:hover, .b-menu .opt.on { background: var(--accent-tint); color: var(--accent-hover); }
.b-menu .opt small { margin-left: auto; color: var(--faint); }
.b-menu hr { border: 0; border-top: 1px solid var(--line); margin: 4px 0; }
.b-cal-wrap { position: relative; }
.b-details { width: 19rem; max-width: 100%; background: var(--white); border: 1px solid var(--line-strong); border-radius: var(--radius); box-shadow: 0 6px 24px rgba(0,0,0,.14); padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; font-size: .95rem; }
.b-details .row { display: flex; align-items: center; gap: 10px; }
.b-details .muted { color: var(--muted); font-size: 13px; }
.b-toggle { display: inline-block; width: 34px; height: 20px; border-radius: 10px; background: var(--line-strong); position: relative; flex: none; }
.b-toggle::after { content: ""; position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%; background: var(--white); }
.b-toggle.on { background: var(--accent); } .b-toggle.on::after { left: 16px; }
.b-pill { display: inline-flex; align-items: center; gap: 6px; padding: 1px 10px; border: 1px solid var(--line-strong); border-radius: 999px; background: var(--card); color: var(--ink-3); font-size: 13px; }
.b-pill.on { border-color: var(--accent); background: var(--accent-tint); color: var(--accent-hover); }
.b-two { display: grid; grid-template-columns: minmax(0, 1fr) 20rem; gap: 24px; align-items: start; }
.b-field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--muted); }
.b-field span.in { border: 1px solid var(--line-strong); border-radius: var(--radius); padding: 5px 10px; background: var(--white); color: var(--ink); font-size: 1rem; }
.b-list { margin: 0; padding: 0; list-style: none; font-size: .95rem; }
.b-list li { display: flex; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line); align-items: baseline; }
.b-list li:first-child { border-top: 0; }
.b-list b { min-width: 8rem; font-weight: 600; } .b-list span { color: var(--muted); }
.b-phone { max-width: 390px; margin: 0 auto; }
.b-phone .j-grid { gap: 3px; }
.b-phone .j-day { min-height: 3.4rem; padding: 4px 6px; } .b-phone .j-day small { display: none; }
.b-phone .j-cal-head { flex-wrap: wrap; gap: 8px; }
.b-sheet { position: fixed; left: 0; right: 0; bottom: 0; z-index: 40; background: var(--white); border-top: 1px solid var(--line-strong); border-radius: 14px 14px 0 0; box-shadow: 0 -6px 24px rgba(0,0,0,.16); padding: 14px 16px calc(14px + env(safe-area-inset-bottom, 0px)); display: flex; flex-direction: column; gap: 6px; }
.b-sheet .hd { color: var(--muted); font-size: 13px; margin-bottom: 2px; }
.b-sheet .btn { justify-content: flex-start; min-height: 44px; }
@media (max-width: 899px) { .b-two { grid-template-columns: minmax(0, 1fr); } .j-day small { display: none; } }
</style>'''

# December 2026 starts on a Tuesday; the grid starts on Monday.
TITLES = {1: "Rain, a quiet start", 4: "Court all day", 9: "Flight to Delhi", 11: "Finished the book", 15: "Rain again", 16: "Long day in chambers"}
BOOKS = {2: "", 5: "", 9: "", 11: "", 13: "", 18: "", 20: ""}   # day -> optional note
NOTES = {2: "Book 3, p. 40", 5: "Book 3, p. 41", 9: "Book 3, p. 42", 11: "Book 3, p. 43", 13: "Book 3, p. 44", 18: "Book 4, p. 1", 20: "Book 4, p. 2"}

def calendar_cells(with_notes=False, small=True, picked=None, menu_for=None):
    cells = '<div class="j-day out">30</div>'
    for d in range(1, 32):
        cls = "j-day"
        extra = ""
        if d in TITLES:
            cls += " has"
            extra += '<span class="dot"></span>' + (f"<small>{TITLES[d]}</small>" if small else "")
        if d in BOOKS:
            cls += " book"
            extra += f'<span class="b-ico" title="Written in my book">{BOOK}</span>'
            if with_notes and NOTES.get(d) and small:
                extra += f'<span class="b-note">{NOTES[d]}</span>'
        if d == 16:
            cls += " today"
        if picked == d:
            cls += " sel"
        cells += f'<div class="{cls}">{d}{extra}</div>'
    for d in range(1, 4):
        cells += f'<div class="j-day out">{d}</div>'
    return cells

DOWS = "".join(f'<div class="dow">{d}</div>' for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
HEAD = f'''<div class="page-head"><h1>Calendar</h1><div class="page-actions"><span class="btn q">Jump to date&hellip;</span><span class="btn primary">New entry for a date</span></div></div>'''
CAL_HEAD = f'''<div class="j-cal-head"><span class="btn q sm" aria-label="Previous month">{LA}</span><h2>December 2026</h2>
<span style="display:flex;gap:8px;align-items:center"><select aria-label="Year"><option>2026</option><option>2025</option></select><span class="btn q sm">Today</span><span class="btn q sm" aria-label="Next month">{RA}</span></span></div>'''
LEGEND = f'''<div class="b-legend" role="group" aria-label="Key"><span><span class="sw has"></span>Entry in this app</span><span><span class="b-ico" style="position:static;vertical-align:-2px">{BOOK}</span>&nbsp;Written in my book</span><span><span class="sw has"></span><span class="b-ico" style="position:static;vertical-align:-2px">{BOOK}</span>&nbsp;Both</span></div>'''

# ---------------------------------------------------------------- 1. Calendar with marks
page("bookmark-calendar.html", "Calendar with book marks", "Calendar", f'''{HEAD}
<div class="j-cal">{CAL_HEAD}<div class="j-grid">{DOWS}{calendar_cells()}</div>{LEGEND}
<p class="muted" style="margin:12px 0 0;font-size:13px">Shaded days have an entry in the app (title shown). A small book means you wrote that day in your physical journal. 6 entries and 7 book days this month.</p></div>''',
     extra_head=B_CSS,
     note="Proposed. The 9th and the 11th have both an app entry and a book mark; the 2nd, 5th, 13th, 18th and 20th have only a book mark (white day, small book at the lower left, no dot). The mark never appears in the Timeline, On this day or the entry lists. Calendar titles are the round 5 behaviour (titles only).")

# ---------------------------------------------------------------- 2. How to add and remove: Calendar menu + Details toggle
menu = f'''<div class="b-menu" style="left:38%;top:9.6rem" role="menu" aria-label="Thursday, 17 December 2026"><div class="hd">Thursday 17 December</div>
<span class="opt" role="menuitem">Open entry<small>1 entry</small></span><span class="opt" role="menuitem">New entry this day</span><hr>
<span class="opt on" role="menuitem">{BOOK_L}&nbsp;Mark as written in my book</span></div>'''
menu2 = f'''<div class="b-menu" style="left:8%;top:9.6rem;position:static;margin-top:10px;width:15.5rem" role="menu" aria-label="Wednesday, 9 December 2026"><div class="hd">Wednesday 9 December</div>
<span class="opt" role="menuitem">Open entry<small>1 entry</small></span><span class="opt" role="menuitem">New entry this day</span><hr>
<span class="opt on" role="menuitem">{CHECK}&nbsp;Written in my book<small>Remove</small></span></div>'''
details = f'''<div class="b-details" role="dialog" aria-label="Details"><div class="row"><span class="b-toggle on" role="switch" aria-checked="true" aria-label="Written in my book"></span><b>Written in my book</b></div>
<span class="muted">Marks this date on the Calendar. It is not an entry and never shows in the Timeline.</span><hr style="border:0;border-top:1px solid var(--line);margin:0">
<span class="muted">Created Tue 15 Dec 2026, 7:42 pm &middot; 214 words</span><span class="btn q sm">Version history (14)</span><span class="btn q sm">Move to Bin</span></div>'''
page("bookmark-day-menu.html", "Adding and removing a book mark", "Calendar", f'''{HEAD}
<div class="b-two"><div class="j-cal b-cal-wrap">{CAL_HEAD}<div class="j-grid">{DOWS}{calendar_cells(picked=17)}</div>{menu}{LEGEND}</div>
<div><h2 style="font-size:1.05rem;margin:0 0 8px">On a marked day</h2>{menu2}<h2 style="font-size:1.05rem;margin:24px 0 8px">On the entry page: Details</h2>{details}</div></div>''',
     extra_head=B_CSS,
     note="Proposed. Two ways in. (1) Calendar: tap a day and a small menu opens with Open entry, New entry this day and Mark as written in my book (on a marked day the same line reads Written in my book with Remove). With no entry that day, Open entry is not offered. (2) Today and entry pages: a Written in my book switch inside the Details drop-down, for the date of that page. Taking the mark off is the same switch or menu line; it asks nothing because nothing else is lost. Tapping a day still opens the day directly if you turn the menu off, if the owner prefers one tap to open (see the questions in BOOK-MARKER.md).")

# ---------------------------------------------------------------- 3. Phone
SHEET = f'''<div class="b-sheet" role="dialog" aria-label="Thursday, 17 December 2026"><div class="hd">Thursday 17 December 2026</div>
<span class="btn q">Open entry</span><span class="btn q">New entry this day</span><span class="btn q">{BOOK_L}&nbsp;Mark as written in my book</span></div>'''
page("bookmark-phone.html", "Book marks, phone", "Calendar", f'''<div class="b-phone">{HEAD.replace('<span class="btn q">Jump to date&hellip;</span>', '')}
<div class="j-cal">{CAL_HEAD}<div class="j-grid">{DOWS}{calendar_cells(small=False, picked=17)}</div>{LEGEND}</div>{SHEET}</div>''',
     extra_head=B_CSS,
     note="Proposed phone layout (view at 390 px wide). Titles are dropped in the day cells on a phone as today, so the book icon and the shading carry the meaning. A tap on a day opens a bottom sheet with large buttons.")

# ---------------------------------------------------------------- 4. Alternative: a short note with each mark
alt_menu = f'''<div class="b-menu" style="position:static;width:21rem;max-width:100%" role="dialog" aria-label="Written in my book"><div class="hd">Thursday 17 December</div>
<span class="opt" role="menuitem">Open entry<small>1 entry</small></span><span class="opt" role="menuitem">New entry this day</span><hr>
<div style="padding:6px 10px 8px;display:flex;flex-direction:column;gap:6px"><b style="display:flex;gap:8px;align-items:center">{BOOK_L}&nbsp;Written in my book</b>
<label class="b-field">Where in the book (optional)<span class="in">Book 3, p. 41</span></label>
<div style="display:flex;gap:8px;justify-content:flex-end"><span class="btn q sm">Remove mark</span><span class="btn primary sm">Save</span></div></div></div>'''
listing = '<ul class="b-list">' + "".join(f'<li><b>{d} Dec 2026</b><span>{NOTES[d]}</span></li>' for d in sorted(NOTES)) + '</ul>'
page("bookmark-alt-note.html", "Book marks with a short note", "Calendar", f'''{HEAD}
<div class="b-two"><div class="j-cal">{CAL_HEAD}<div class="j-grid">{DOWS}{calendar_cells(with_notes=True, picked=17)}</div>{LEGEND}</div>
<div><h2 style="font-size:1.05rem;margin:0 0 8px">Tap a day</h2>{alt_menu}<h2 style="font-size:1.05rem;margin:24px 0 8px">Book list (Settings or Search)</h2>{listing}</div></div>''',
     extra_head=B_CSS,
     note="Alternative. Each mark can carry a short note (up to 60 characters) such as the book number and page, so the paper journal can be found again. The note shows under the day on a laptop and in a Book list (one line per marked date, newest first). It costs one more field and a small list page; the simple version in bookmark-calendar.html has none.")

print("Produced: bookmark-calendar.html, bookmark-day-menu.html, bookmark-phone.html, bookmark-alt-note.html")
