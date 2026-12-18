#!/usr/bin/env python3
"""Reader view mock-ups (design only, nothing here is built in the program). Run:  python3 gen/reader.py
Shows how an older entry or Library item could look when it opens read-only (Edit not pressed). Standard library only.
Edit the text here, never the generated .html. All entries and names are invented."""
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    from build import *  # noqa: F401,F403  (rebuilds the other pages, as entries.py does)
from build import page, ic, HIST, TRASH, OTD, LA, RA, COPY, EXPORT, FOLDER

# ---------------------------------------------------------------- reader-only CSS (proposed, not in static/css/journal.css)
R_CSS = '''<style>
/* Proposed reader view. Everything uses suite tokens. Class names start with "r-". */
.r-wrap { margin: 0 auto; }
.r-wrap.col { max-width: 48rem; }              /* same width as the "Narrow column" Focus setting */
.r-wrap.book { max-width: 40rem; }
.r-wrap.full { max-width: none; }               /* same as the "Full width" Focus setting */
.r-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; color: var(--muted); font-size: 13px; margin-bottom: 4px; }
.r-top .grp { display: inline-flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.r-page { background: transparent; border: 0; box-shadow: none; }
.r-date { font-family: var(--serif, Georgia, serif); font-size: 1.1rem; color: var(--muted); font-weight: 400; margin: 12px 0 2px; }
.r-title { font-family: var(--serif, Georgia, serif); font-size: 2rem; line-height: 1.2; margin: 0 0 6px; color: var(--ink); }
.r-info { display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: center; color: var(--muted); font-size: 14px; margin: 0 0 18px; padding-bottom: 14px; border-bottom: 1px solid var(--line); }
.r-info .dot::before { content: "\\00b7"; margin-right: 14px; color: var(--faint); }
.r-info a { color: var(--accent-hover); }
.r-page .j-body { font-size: 1.3rem; line-height: 1.7; min-height: 0; max-width: none; }
.r-page .j-body p, .r-page .j-body li { margin-bottom: .8rem; }
.r-nav { display: flex; justify-content: space-between; gap: 12px; margin: 28px 0 0; padding-top: 14px; border-top: 1px solid var(--line); flex-wrap: wrap; }
.r-nav a, .r-nav span.nv { display: inline-flex; flex-direction: column; gap: 2px; padding: 8px 12px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); color: var(--ink); font-size: 14px; text-decoration: none; min-width: 11rem; }
.r-nav small { color: var(--muted); font-size: 12px; }
.r-nav .next { text-align: right; align-items: flex-end; }
.r-otd { margin-top: 18px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); }
.r-otd summary { cursor: pointer; padding: 10px 14px; color: var(--ink-3); font-size: 14px; }
.r-otd .j-otd { padding: 0 14px 12px; margin: 0; }
.r-panel { position: relative; }
.r-pop { position: absolute; right: 0; top: calc(100% + 6px); z-index: 20; width: 19rem; max-width: calc(100vw - 2rem); box-sizing: border-box; background: var(--white); border: 1px solid var(--line-strong); border-radius: var(--radius); box-shadow: 0 6px 24px rgba(0,0,0,.12); padding: 14px; display: flex; flex-direction: column; gap: 8px; font-size: 14px; }
.r-pop dl { margin: 0; display: grid; grid-template-columns: 6.5rem 1fr; gap: 6px 10px; }
.r-pop dt { color: var(--muted); } .r-pop dd { margin: 0; }
.r-pop .btn { justify-content: center; }
.r-book-grid { display: grid; grid-template-columns: minmax(0, 40rem) 14rem; gap: 32px; justify-content: center; align-items: start; }
.r-side { position: sticky; top: 16px; font-size: 14px; color: var(--ink-3); border-left: 2px solid var(--line); padding-left: 14px; }
.r-side h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 14px 0 4px; }
.r-side h2:first-child { margin-top: 0; }
.r-side .btn { margin-top: 4px; }
.r-tab { display: inline-flex; align-items: center; gap: 6px; }
.r-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr)); gap: 0; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); margin: 8px 0 20px; }
.r-strip > div { padding: 8px 14px; border-right: 1px solid var(--line); font-size: 14px; min-width: 0; }
.r-strip > div:last-child { border-right: 0; }
.r-strip small { display: block; color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .06em; margin-bottom: 2px; }
.r-bar { display: none; }
.r-fold { border-top: 1px solid var(--line); margin-top: 6px; }
.r-fold summary { cursor: pointer; padding: 8px 0; color: var(--ink-3); font-size: 14px; }
.r-fold dl { margin: 0 0 8px; display: grid; grid-template-columns: 6rem 1fr; gap: 4px 10px; font-size: 14px; }
.r-fold dt { color: var(--muted); } .r-fold dd { margin: 0; }
@media (max-width: 899px) {
  .r-book-grid { grid-template-columns: minmax(0, 1fr); }
  .r-side { position: static; border-left: 0; padding-left: 0; border-top: 1px solid var(--line); padding-top: 12px; }
  .r-title { font-size: 1.6rem; }
  .r-page .j-body { font-size: 1.15rem; line-height: 1.65; }
  .r-nav a, .r-nav span.nv { min-width: 0; flex: 1 1 8rem; }
  .r-bar { display: flex; position: sticky; bottom: 0; gap: 8px; padding: 8px 0; background: var(--paper); border-top: 1px solid var(--line); margin-top: 16px; }
  .r-bar .btn { flex: 1 1 0; justify-content: center; min-height: 44px; }
  .r-strip > div { border-right: 0; border-bottom: 1px solid var(--line); }
  .r-pop { position: static; width: auto; margin-top: 8px; box-shadow: none; }
}
</style>'''

# ---------------------------------------------------------------- sample text, showing the new formatting
CHECK = '<li data-check="1">Finish the note on limitation</li><li data-check="1">Send it before 11 a.m.</li><li data-check="0">Call the clerk about the <mark class="j-hl">listing date</mark></li><li data-check="0">Collect the framed print</li>'
TABLE = '<table><thead><tr><th>Matter</th><th>Next date</th><th>Court</th></tr></thead><tbody><tr><td>Rao v. Menon</td><td>9 Jan</td><td>Court 12</td></tr><tr><td>Estate of Pillai</td><td>21 Jan</td><td>Court 4</td></tr></tbody></table>'
BODY = f'''<p data-align="center"><b>Notes for Wednesday</b></p>
<p data-align="justify">Long day in chambers. The conference with the junior ran over, so the draft for tomorrow still needed one more read. The submissions on limitation are now <mark class="j-hl">much tighter</mark>, and the order of the authorities finally makes sense to me.<sup data-fnref="1">1</sup></p>
<p>Things to carry into tomorrow:</p>
<ul>{CHECK}</ul>
{TABLE}
<blockquote>&ldquo;Neither a borrower nor a lender be&rdquo;. Dad quoted this at dinner and then borrowed my pen.</blockquote>
<p data-align="right"><i>Marine Drive, 9:15 pm</i></p>
<p data-fndef="1">The judgment is in the red folder, tab 3. Page references are to the certified copy.</p>'''
BODY_LIB = f'''<p data-align="justify">Pending the hearing and final disposal of the petition, this Court may be pleased to grant <mark class="j-hl">interim relief</mark> in terms of prayer (a) above.<sup data-fnref="1">1</sup></p>
<p>Before filing, check:</p>
<ul><li data-check="1">Prayer (a) matches the cause title</li><li data-check="0">Annexure list is complete</li></ul>
{TABLE.replace("Matter", "Prayer").replace("Next date", "Relief").replace("Court", "Status").replace("Rao v. Menon", "(a)").replace("Estate of Pillai", "(b)").replace("9 Jan", "Interim").replace("21 Jan", "Final").replace("Court 12", "Drafted").replace("Court 4", "To draft")}
<p data-align="center"><b>PRAYER</b></p>
<p data-fndef="1">Cite the Supreme Court order of 2019 if the bench asks.</p>'''

TAGS = '<span class="j-tag">family</span><span class="j-tag">walk</span><span class="j-tag">chambers</span>'
EDIT = ic("M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4", 16)
INFO = ic("M12 11v5.5M12 7.8v.2M3.5 12a8.5 8.5 0 1 0 17 0 8.5 8.5 0 0 0-17 0", 16)
CHEV = ic("M6 9l6 6 6-6", 14)

def edit_btn(extra=""):
    return f'<span class="btn primary sm" style="background:var(--accent);color:var(--paper);border-color:var(--accent)" {extra}>{EDIT}&nbsp;Edit</span>'

def details_btn(open_=False):
    return f'<span class="btn q sm r-tab" aria-expanded="{"true" if open_ else "false"}">{INFO}&nbsp;Details&nbsp;{CHEV}</span>'

DETAILS_POP = f'''<div class="r-pop" role="dialog" aria-label="Details"><dl>
<dt>Created</dt><dd>Tue 15 Dec 2026, 7:42 pm</dd><dt>Last changed</dt><dd>Tue 15 Dec 2026, 9:15 pm</dd><dt>Length</dt><dd>214 words</dd>
<dt>Versions</dt><dd>14 saved</dd><dt>Location</dt><dd>Marine Drive, Mumbai</dd><dt>Tags</dt><dd>family, walk, chambers</dd></dl>
<span class="btn q sm">{HIST}&nbsp;Version history (14)</span><span class="btn q sm">{EXPORT}&nbsp;Export this entry</span><span class="btn q sm">{TRASH}&nbsp;Move to Bin</span></div>'''

PREV = f'<a href="#"><small>{LA}&nbsp;Previous entry</small>Mon 14 Dec 2026</a>'
NEXT = f'<a href="#" class="next"><small>Next entry&nbsp;{RA}</small>Wed 16 Dec 2026</a>'
NAV_BAR = f'<nav class="r-nav" aria-label="Other entries">{PREV}{NEXT}</nav>'
OTD_FOLD = '<details class="r-otd"><summary>On this day: 3 earlier entries (2025, 2023, 2020)</summary>' + OTD.replace('<h2>On this day</h2>', '') + '</details>'

# ---------------------------------------------------------------- 1. recommended: reader-desktop (Option 1, "Reader column")
def top(open_=False, library=False):
    left = '<span class="grp"><span>Read-only</span><span aria-hidden="true">&middot;</span><span>Press <span class="j-kbd">E</span> or the button to edit</span></span>'
    return f'<div class="r-top">{left}<span class="grp r-panel">{edit_btn()}{details_btn(open_)}{DETAILS_POP if open_ else ""}</span></div>'

def reader(open_=False):
    return f'''<div class="r-wrap col"><article class="j-sheet r-page" aria-label="Entry for Tuesday 15 December 2026" data-readonly="1">
  {top(open_)}
  <h1 class="r-date">Tuesday, 15 December 2026 &middot; 7:42 pm</h1>
  <h2 class="r-title">Long day in chambers</h2>
  <p class="r-info"><span>Entry 2 of 3 today</span><span class="dot">Marine Drive, Mumbai</span><span class="dot">{TAGS}</span><span class="dot">Changed 9:15 pm</span><span class="dot">14 versions</span></p>
  <div class="j-body j-read">{BODY}</div>
  {OTD_FOLD}
  {NAV_BAR}
</article></div>'''

page("reader-desktop.html", "Reader view", "Timeline", reader(), extra_head=R_CSS,
     note="Proposed reader view (Option 1, Reader column) for an older entry opened read-only. Same width as Focus mode's Narrow column setting, large serif text, and one quiet info line under the title. Edit and Details sit top right; Previous and Next entry sit under the text; On this day folds away. Not built.")
page("reader-desktop-details-open.html", "Reader view, Details open", "Timeline", reader(open_=True), extra_head=R_CSS,
     note="The same page with Details open: created and changed times, word count, version count with Version history, location, tags, export and Bin. Nothing on the page moves when it opens. Not built.")

# ---------------------------------------------------------------- 2. Library item
def library_item():
    return f'''<div class="r-wrap col"><article class="j-sheet r-page" aria-label="Library item" data-readonly="1">
  <div class="r-top"><span class="grp"><span>Library</span><span aria-hidden="true">&rsaquo;</span><span>Pleadings</span></span>
    <span class="grp r-panel"><span class="btn q sm">{COPY}&nbsp;Copy</span>{edit_btn()}{details_btn()}</span></div>
  <h2 class="r-title" style="margin-top:12px">Prayer clause: interim relief</h2>
  <p class="r-info"><span>{FOLDER}</span><span>Pleadings</span><span class="dot"><span class="j-tag">prayer</span><span class="j-tag">interim</span></span><span class="dot">Changed 14 Dec 2026</span><span class="dot">6 versions</span></p>
  <div class="j-body j-read">{BODY_LIB}</div>
  <nav class="r-nav" aria-label="Other items in this folder"><a href="#"><small>{LA}&nbsp;Previous in Pleadings</small>Written statement: limitation</a><a href="#" class="next"><small>Next in Pleadings&nbsp;{RA}</small>Affidavit of service</a></nav>
</article></div>'''

page("reader-library-item.html", "Reader view, Library item", "Library", library_item(), extra_head=R_CSS,
     note="A Library item in the same reader view. No date line (Library items have none); the folder and tags take its place, and Copy sits beside Edit. Previous and Next move through the folder. Not built.")

# ---------------------------------------------------------------- 3. phone
def phone():
    return f'''<div class="r-wrap col"><article class="j-sheet r-page" aria-label="Entry for Tuesday 15 December 2026" data-readonly="1">
  <h1 class="r-date">Tue 15 Dec 2026 &middot; 7:42 pm</h1>
  <h2 class="r-title">Long day in chambers</h2>
  <p class="r-info"><span>Entry 2 of 3 today</span><span class="dot">Marine Drive, Mumbai</span></p>
  <details class="r-fold" open><summary>Details</summary><dl><dt>Tags</dt><dd>{TAGS}</dd><dt>Changed</dt><dd>9:15 pm</dd><dt>Versions</dt><dd>14 &middot; <a href="#">Version history</a></dd><dt>On this day</dt><dd>3 earlier entries &middot; <a href="#">Show</a></dd></dl></details>
  <div class="j-body j-read">{BODY}</div>
  <div class="r-bar" role="toolbar" aria-label="Entry actions"><span class="btn q sm">{LA}&nbsp;Prev</span>{edit_btn()}<span class="btn q sm">Next&nbsp;{RA}</span></div>
</article></div>'''

page("reader-phone.html", "Reader view, phone", "Timeline", phone(), extra_head=R_CSS,
     note="Phone layout (view at 390 px wide). Date, title and one info line first; the rest of the info is in a Details fold that is open here so it can be seen (closed by default). Previous, Edit and Next stay in a bar at the foot of the screen. Not built.")

# ---------------------------------------------------------------- Alternative A: book page, collapsible side info
SIDE_INFO = f'''<aside class="r-side" aria-label="Entry info"><h2>Location</h2>Marine Drive, Mumbai
<h2>Tags</h2>{TAGS}
<h2>Written</h2>Tue 15 Dec 2026, 7:42 pm<br>Changed 9:15 pm<br>214 words
<h2>Versions</h2>14 saved<br><span class="btn q sm">{HIST}&nbsp;History</span>
<h2>On this day</h2>3 earlier entries<br><a href="#">2025</a> &middot; <a href="#">2023</a> &middot; <a href="#">2020</a>
<h2>Entry</h2>2 of 3 today<br><span class="btn q sm">{EXPORT}&nbsp;Export</span> <span class="btn q sm">{TRASH}&nbsp;Bin</span></aside>'''

def alt_a(side_open):
    toggle = f'<span class="btn q sm r-tab" aria-expanded="{"true" if side_open else "false"}">{INFO}&nbsp;{"Hide info" if side_open else "Info"}</span>'
    inner = f'''<article class="j-sheet r-page" aria-label="Entry for Tuesday 15 December 2026" data-readonly="1">
  <div class="r-top"><span class="grp"><a href="#">{LA}&nbsp;Previous</a><span aria-hidden="true">&middot;</span><a href="#">Next&nbsp;{RA}</a></span><span class="grp">{toggle}{edit_btn()}</span></div>
  <h1 class="r-date" style="text-align:center;margin-top:28px">Tuesday, 15 December 2026</h1>
  <p class="r-info" style="justify-content:center;border-bottom:0;margin-bottom:6px"><span>7:42 pm</span><span class="dot">Entry 2 of 3</span><span class="dot">Marine Drive</span><span class="dot">14 versions</span></p>
  <h2 class="r-title" style="text-align:center;margin:8px 0 22px">Long day in chambers</h2>
  <div class="j-body j-read">{BODY}</div>
  <p style="text-align:center;color:var(--faint);letter-spacing:.4em;margin:28px 0 0" aria-hidden="true">&middot; &middot; &middot;</p>
</article>'''
    if side_open:
        return f'<div class="r-book-grid"><div>{inner}</div>{SIDE_INFO}</div>'
    return f'<div class="r-wrap book">{inner}</div>'

page("reader-alt-a-desktop.html", "Reader view, Alternative A", "Timeline", alt_a(False), extra_head=R_CSS,
     note="Alternative A, Book page. A centred column (40rem) with the date, a slim info line and the title centred above the text. Everything else is behind Info, which opens a side column (next page). Calmest of the three, but Location, Tags and On this day are one click away.")
page("reader-alt-a-info-open.html", "Reader view, Alternative A, Info open", "Timeline", alt_a(True), extra_head=R_CSS,
     note="Alternative A with Info open: a sticky side column holds location, tags, times, versions, On this day, entry position and export. On a phone the column drops below the text.")

# ---------------------------------------------------------------- Alternative B: full width with info strip
def alt_b():
    strip = f'''<div class="r-strip" role="group" aria-label="Entry info">
  <div><small>Written</small>Tue 15 Dec 2026, 7:42 pm</div><div><small>Changed</small>9:15 pm &middot; 214 words</div>
  <div><small>Location</small>Marine Drive, Mumbai</div><div><small>Tags</small>{TAGS}</div>
  <div><small>Entry</small>2 of 3 today</div><div><small>Versions</small>14 &middot; <a href="#">History</a></div>
  <div><small>On this day</small>3 earlier &middot; <a href="#">Show</a></div></div>'''
    return f'''<div class="r-wrap full"><article class="j-sheet r-page" aria-label="Entry for Tuesday 15 December 2026" data-readonly="1">
  <div class="r-top"><span class="grp"><a href="#">{LA}&nbsp;Previous entry</a><span aria-hidden="true">&middot;</span><a href="#">Next entry&nbsp;{RA}</a></span><span class="grp r-panel">{edit_btn()}{details_btn()}</span></div>
  <h1 class="r-date">Tuesday, 15 December 2026</h1>
  <h2 class="r-title">Long day in chambers</h2>
  {strip}
  <div class="j-body j-read">{BODY}</div>
</article></div>'''

page("reader-alt-b-desktop.html", "Reader view, Alternative B", "Timeline", alt_b(), extra_head=R_CSS,
     note="Alternative B, Full width with info strip. Same width as the editor (matches Focus mode's Full width setting) and every fact is visible at once in a strip under the title. Nothing is hidden, but it keeps more on screen than a reader view needs, and long lines are harder to read.")

print("Produced: reader-desktop.html, reader-desktop-details-open.html, reader-library-item.html, reader-phone.html, "
      "reader-alt-a-desktop.html, reader-alt-a-info-open.html, reader-alt-b-desktop.html")
