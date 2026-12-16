#!/usr/bin/env python3
"""Builds the Journal mock-up pages (standard library only):  python3 gen/build.py
Edit the page text here, never the generated .html. All entries, names and passcodes are invented."""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent
CSS = "../../../static/css/"

# ---- icons (same 24px, 1.8 stroke style as templates/icons/*) ----
def ic(path, size=20):
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" aria-hidden="true" focusable="false">'
            f'<path d="{path}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')

GEAR = ('<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="3" fill="none" stroke="currentColor" stroke-width="1.8"/>'
        '<circle cx="12" cy="12" r="6.5" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>')
SEARCH = ('<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6" fill="none" stroke="currentColor" stroke-width="1.8"/>'
          '<path d="M15 15l5.5 5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>')
HOME = ic("M3 11.5L12 4l9 7.5M5.5 10v10h13V10M10 20v-6h4v6", 22)
LOGOUT = ic("M14 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h8M10 12h10.5M17 8.5l3.5 3.5-3.5 3.5")
LOCK = ic("M6.5 11h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM8.5 11V8a3.5 3.5 0 0 1 7 0v3")
LOCK_L = ic("M6.5 11h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM8.5 11V8a3.5 3.5 0 0 1 7 0v3", 28)
FOLDER = ic("M3.5 7.5V18a1 1 0 0 0 1 1h15a1 1 0 0 0 1-1V9.5a1 1 0 0 0-1-1H12l-2-2.5H4.5a1 1 0 0 0-1 1z", 18)
COPY = ic("M9 9h10v11H9zM5 15V4.5h10", 18)
HIST = ic("M4 12a8 8 0 1 0 2.4-5.7M4 4v4.5h4.5M12 7.5V12l3 2", 18)
TRASH = ic("M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5", 18)
PIN = ic("M9 4h6l-1 6 3 3H7l3-3zM12 13v7", 16)
EXPORT = ic("M12 4v11M7 10.5l5 5 5-5M5 20h14", 18)

CH = lambda d: ic(d, 14)
DN = CH("M6 9l6 6 6-6"); RT = CH("M9 6l6 6-6 6"); LA = ic("M15 6l-6 6 6 6", 16); RA = ic("M9 6l6 6-6 6", 16); SEP = ic("M9 6l6 6-6 6", 12)
LOOK_CSS = '<link rel="stylesheet" href="../../../static/css/look.css">'
NAV = [("today.html", "Today"), ("timeline.html", "Timeline"), ("calendar.html", "Calendar"),
       ("tags.html", "Tags"), ("library.html", "Library")]


def header(on, program="Journal", library=True, nav=True, search_open=False, lock_label="Lock"):
    links = ""
    if nav:
        for href, name in NAV:
            if name == "Library" and not library:
                continue
            cls = ' class="on" aria-current="page"' if name == on else ""
            links += f'<a href="{href}"{cls}>{name}</a>\n'
    return f'''<header class="site-header" id="site-header">
  <div class="brand-row"><span class="brand"><a href="today.html" title="Journal">{program}</a></span></div>
  <nav class="program-nav" aria-label="Main">
    <span class="nav-links">{links}</span>
    <div class="header-end">
      <a class="home-button gear-button" href="settings.html" title="Settings" aria-label="Settings">{GEAR}</a>
      <a class="who" href="#" title="Ziyad: my settings"><span class="who-badge" aria-hidden="true">ZM</span>Ziyad</a>
      <button type="button" class="icon-tool search-toggle" aria-label="Search" title="Search (Cmd+G)">{SEARCH}</button>
      {'<button type="button" class="icon-tool j-lock-btn" aria-label="Lock the journal now" title="Lock the journal now">' + LOCK + '</button>' if nav else ''}
      <a class="home-button" href="home.html" title="Home (Cmd+H)" aria-label="Home">{HOME}</a>
      <form class="inline"><button type="button" class="link nav-icon signout-button" aria-label="Sign out" title="Sign out">{LOGOUT}</button></form>
    </div>
  </nav>
</header>'''


def search_bar(q="", open_=False):
    if not open_:
        return ""
    return f'''<div class="search-pop" id="search-pop"><form class="fees-search-form" role="search" onsubmit="return false">
<label class="visually-hidden" for="search-pop-q">Search the journal and library</label>
<input type="search" id="search-pop-q" name="q" value="{q}" placeholder="Search the journal and library&hellip;">
<button type="button" class="primary">Search</button></form></div>'''


def page(fname, title, on, body, note="", width="w-6xl", library=True, nav=True, search_open=False, q="", extra_head="", look=False, program="Journal"):
    notehtml = f'<p class="j-mocknote"><b>Mock-up note.</b> {note}</p>' if note else ""
    html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Journal (mock-up)</title>
<link rel="stylesheet" href="{CSS}tokens.css"><link rel="stylesheet" href="{CSS}site.css"><link rel="stylesheet" href="{CSS}design.css">
<link rel="stylesheet" href="{CSS}ledger.css"><link rel="stylesheet" href="{CSS}fees.css"><link rel="stylesheet" href="{CSS}modern.css">
{LOOK_CSS if look else ""}<link rel="stylesheet" href="{CSS}ledger-settings.css"><link rel="stylesheet" href="{CSS}settings.css"><link rel="stylesheet" href="journal.css">{extra_head}</head>
<body class="{"look" if look else "ledger " + width}">
<div class="page">
{header(on, program=program, library=library, nav=nav)}
{search_bar(q, search_open)}
<main id="main">
{body}
{notehtml}
</main></div></body></html>'''
    (OUT / fname).write_text(html, encoding="utf-8")


def toolbar(pressed=()):
    def b(label, key=None, style=""):
        p = ' aria-pressed="true"' if key in pressed else ' aria-pressed="false"'
        return f'<span class="j-tb" style="{style}"{p} title="{key or label}">{label}</span>'
    sep = '<span class="j-tb sep"></span>'
    return ('<div class="j-toolbar" role="toolbar" aria-label="Formatting">'
            + b("B", "Bold", "font-weight:700") + b("I", "Italic", "font-style:italic") + b("U", "Underline", "text-decoration:underline") + sep
            + b("H", "Heading", "font-family:var(--font-serif)") + b("&bull;", "Bullet list") + b("1.", "Numbered list") + b("&ldquo;", "Quote") + b("&mdash;", "Divider line") + sep
            + b(ic("M10 14a4 4 0 0 0 5.66 0l3.17-3.17a4 4 0 0 0-5.66-5.66L11.6 6.7M14 10a4 4 0 0 0-5.66 0l-3.17 3.17a4 4 0 0 0 5.66 5.66l1.57-1.53", 18), "Link")
            + '<span style="flex:1"></span>' + b("Focus", "Focus mode", "font-size:13px") + '</div>')


# ============================================================ HOME (entry screen)
home_body = '''
<div class="launcher home-dash">
  <h1 class="visually-hidden">Programs</h1>
  <div class="home-welcome"><div class="home-welcome-row"><p class="home-greeting">Good evening, Ziyad</p></div><p class="muted">Wednesday, 16 December 2026</p></div>
  <div class="program-cards">
    <section class="program-card"><span class="program-icon icon-book" aria-hidden="true"></span><a class="program-link" href="#">Case Law Diary</a>
      <dl class="program-stats"><div><dt>Subjects</dt><dd>38</dd></div><div><dt>Items</dt><dd>4,212</dd></div></dl></section>
    <section class="program-card"><span class="program-icon icon-receipt" aria-hidden="true"></span><a class="program-link" href="#">Fee Register</a>
      <dl class="program-stats"><div><dt>Unpaid memos</dt><dd>11</dd></div><div><dt>Due this month</dt><dd>&#8377; 2,40,000</dd></div></dl></section>
    <section class="program-card"><span class="program-icon icon-chart" aria-hidden="true"></span><a class="program-link" href="#">Investments</a>
      <dl class="program-stats"><div><dt>Holdings</dt><dd>16</dd></div></dl></section>
    <section class="program-card" style="outline:2px solid var(--accent);outline-offset:3px"><span class="program-icon" aria-hidden="true" style="color:var(--accent);display:grid;place-items:center">__PEN__</span><a class="program-link" href="lock.html">Journal</a>
      <dl class="program-stats"><div><dt>Status</dt><dd>Locked</dd></div></dl>
      <p class="muted" style="margin:0;font-size:13px">Opens with your journal passcode.</p></section>
  </div>
</div>'''.replace("__PEN__", ic("M4 20l1-4L16.5 4.5a2 2 0 0 1 3 3L8 19zM14.5 6.5l3 3", 22))
page("home.html", "Home", "", home_body, nav=False, look=True, program="Home",
     note="The only change to an existing screen: a fourth program card, built with the same <code>program-card</code> markup as the other three. The outline marks the new card. Its figures stay minimal (just Locked or Unlocked) so nothing from the journal shows before the passcode.")

# ============================================================ LOCK
def lock_body(error=False, wait=False, filled=4):
    dots = "".join(f'<i class="{"f" if i < filled else ""}"></i>' for i in range(6))
    msg = ""
    if wait:
        msg = '<div class="form-errors" role="alert" style="text-align:left;padding-left:16px;margin-top:16px">Too many wrong passcodes. Try again in 4 min 38 s.</div>'
    elif error:
        msg = '<div class="form-errors" role="alert" style="text-align:left;padding-left:16px;margin-top:16px">That passcode is not right. 3 tries left before a five-minute wait.</div>'
    return f'''<div class="j-lock"><div class="j-card">
  <div class="j-lock-icon">{LOCK_L}</div>
  <h1 style="font-size:1.6rem">Journal</h1>
  <p class="muted" style="margin:6px 0 0">Enter your journal passcode to open it.<br>Signed in as Ziyad.</p>
  <div class="j-pass" aria-hidden="true">{dots}</div>
  <form onsubmit="return false" style="display:flex;flex-direction:column;gap:12px">
    <input type="password" aria-label="Journal passcode" value="" placeholder="Passcode" style="text-align:center;letter-spacing:.3em;width:100%"{' disabled' if wait else ''}>
    <button type="button" class="primary"{' disabled' if wait else ''}>Open journal</button>
  </form>{msg}
  <p class="muted" style="font-size:13px;margin:16px 0 0">Locks again after 10 minutes of no use, and when this tab closes.</p>
</div></div>'''
page("lock.html", "Passcode", "", lock_body(), nav=False, width="w-3xl",
     note="Shown after the normal login, every time the journal is closed or times out. The dots show how many characters have been typed (four of six here); the passcode may be any length.")
page("lock-wrong.html", "Passcode (wrong)", "", lock_body(error=True, filled=0), nav=False, width="w-3xl",
     note="After a wrong passcode. After five wrong attempts the box is disabled for five minutes (next page).")
page("lock-wait.html", "Passcode (wait)", "", lock_body(wait=True, filled=0), nav=False, width="w-3xl", note="The five-minute wait after five wrong attempts.")

# ============================================================ TODAY
BODY_TODAY = '''<p>Long day in chambers. The conference with the junior ran over, so the draft for tomorrow still needs one more read.</p>
<p>Three things to carry into tomorrow:</p>
<ul><li>Finish the note on limitation, then send it before 11 a.m.</li><li>Call the clerk about the <b>listing date</b>.</li><li>Collect the framed print from <a href="#">the shop on Hornby Road</a>.</li></ul>
<blockquote>&ldquo;Neither a borrower nor a lender be&rdquo;. Dad quoted this at dinner and then borrowed my pen.</blockquote>
<p>Walked home along Marine Drive instead of taking the taxi. The sea was flat and the lights on the Queen&rsquo;s Necklace were already on<span class="j-caret"></span></p>'''

OTD = '''<div class="j-card"><h2>On this day</h2>
<ul class="j-otd">
<li><b>16 Dec 2025</b><span>Quiet Tuesday. Reading judgments all morning, then the first cold evening of the year. Soup for dinner.</span><span class="j-tag" style="margin-top:6px">reading</span></li>
<li><b>16 Dec 2023</b><span>Drove to Alibag with the family. Stopped for vada pav on the way back and argued about the route.</span><span class="j-tag" style="margin-top:6px">family</span><span class="j-tag" style="margin-top:6px">travel</span></li>
<li><b>16 Dec 2020</b><span>First day of working from the study. The new chair arrived and is already a mistake.</span></li>
</ul></div>'''

def today_body(focus=False, offline=False, history=False):
    state = '<span class="j-state offline">Saved on this device, will sync</span>' if offline else '<span class="j-state">Saved</span>'
    tags = '<span class="j-tag">family <b aria-hidden="true">&times;</b></span><span class="j-tag">walk <b aria-hidden="true">&times;</b></span><span class="j-field" style="border-style:dashed;color:var(--faint)">add tag&hellip;</span>'
    sheet = f'''<article class="j-sheet" aria-label="Entry for Wednesday 16 December 2026">
  <div class="j-sheet-head"><h1 class="j-date">Wednesday, 16 December 2026</h1>{state}</div>
  <div class="j-meta">
    <label>Date <span class="j-field">16 Dec 2026</span></label>
    <label>Location <span class="j-field grow">Marine Drive, Mumbai</span></label>
    <span class="j-tag" style="border-style:dashed">Entry 1 of 1</span>
    <span class="btn q sm">New entry today</span>
  </div>
  <div class="j-meta" style="margin-top:-12px;border-top:0;padding-top:0"><label style="flex:1 1 auto">Tags {tags}</label></div>
  <div class="j-title j-empty">Title (optional)</div>
  {toolbar(pressed=("Bold",) if False else ())}
  <div class="j-body" contenteditable="false">{BODY_TODAY}</div>
  <div class="j-foot"><span>Started 7:42 pm &middot; last changed 9:15 pm &middot; 214 words</span>
    <span style="display:inline-flex;gap:8px"><span class="btn q sm">{HIST}&nbsp;Version history</span><span class="btn q sm">{TRASH}&nbsp;Move to Bin</span></span></div>
</article>'''
    if history:
        side = '''<aside class="j-side"><div class="j-card"><h2>Version history</h2>
<p class="muted" style="margin:0 0 8px;font-size:13px">Earlier saved versions of this entry. Restoring adds a new version; nothing is deleted.</p>
<ul class="j-ver"><li class="on"><span>Now (current)</span><small>9:15 pm</small></li><li><span>Version 14</span><small>9:02 pm</small></li><li><span>Version 13</span><small>8:41 pm</small></li><li><span>Version 12</span><small>8:20 pm</small></li><li><span>Version 11</span><small>8:19 pm</small></li><li><span>Version 10</span><small>7:58 pm</small></li><li><span class="muted">&hellip; 30 most recent kept</span><small></small></li></ul>
<div style="display:flex;gap:8px;margin-top:12px"><span class="btn primary sm" style="background:var(--accent);color:var(--paper);border-color:var(--accent)">Restore this version</span><span class="btn q sm">Close</span></div></div>
<div class="j-note">You are viewing <b>Version 13</b> (8:41 pm). The text on the left is read-only until you restore it or close this panel.</div></aside>'''
    else:
        side = f'<aside class="j-side">{OTD}</aside>'
    if focus:
        return f'''<div style="max-width:46rem;margin:0 auto"><div style="display:flex;justify-content:space-between;color:var(--muted);font-size:13px"><span>Focus mode</span><span>Press <span class="j-kbd">Esc</span> to leave</span></div>
<article class="j-sheet" style="border-color:transparent;box-shadow:none;background:transparent"><p class="j-date" style="color:var(--muted);font-size:1.1rem">Wednesday, 16 December 2026</p><div class="j-body" style="font-size:1.3rem;min-height:30rem">{BODY_TODAY}</div></article></div>'''
    return f'<div class="j-cols">{sheet}{side}</div>'

page("today.html", "Today", "Today", today_body(),
     note="Opens straight here after the passcode, with the cursor at the end of the text. <b>Saved</b> turns to <b>Saving&hellip;</b> after a keystroke. On this day is hidden when there are none. The entry is created on the first keystroke, never on opening.")
page("today-offline.html", "Today (offline)", "Today", today_body(offline=True), note="Connection lost: the text is kept in the browser and retried when the network returns.")
page("today-history.html", "Version history", "Today", today_body(history=True), note="Version history replaces the On this day card; selecting a version shows its text in the sheet.")
page("today-focus.html", "Focus mode", "Today", today_body(focus=True), note="Focus mode hides the header, toolbar and side cards. In the real program the header also hides; it is kept here so the shell is recognisable.")

# ============================================================ TIMELINE
def row(day, wd, title, snip, tags, search=None):
    t = "".join(f'<span class="j-tag">{x}</span>' for x in tags)
    return f'<a class="j-row" href="today.html"><span class="d"><b>{day}</b>{wd}</span><span class="t">{title}<small>{snip}</small></span><span class="tags">{t}</span></a>'

timeline_body = f'''
<div class="page-head"><h1>Timeline</h1><div class="page-actions"><span class="btn q">{TRASH}&nbsp;Bin (2)</span><span class="btn primary">New entry</span></div></div>
<div class="filters" role="group" aria-label="Filter"><label>Year <select><option>All years</option><option selected>2026</option></select></label><label>Tag <select><option>Any tag</option></select></label><span class="muted push">173 entries</span></div>
<div class="j-month">December 2026<small>12 entries</small></div>
<div class="j-list">
{row("16 Dec","Wed","Long day in chambers","Three things to carry into tomorrow: finish the note on limitation&hellip;",["family","walk"])}
{row("15 Dec","Tue","","Rain again. Worked from home, then dal and rice with Mum on the phone.",["home"])}
{row("13 Dec","Sun","Sunday lunch","Everyone at Aunt Meera&rsquo;s. The cousins have grown up and I have not.",["family"])}
{row("11 Dec","Fri","","Finished the book at last. The ending was worth the middle.",["reading"])}
{row("9 Dec","Wed","Early start","Up at five for the flight to Delhi. Coffee at the gate and a long wait.",["travel"])}
</div>
<div class="j-month">November 2026<small>29 entries</small></div>
<div class="j-list">
{row("30 Nov","Mon","","Last day of the month. Tidied the study and finally sorted the shelf of old files.",["home"])}
{row("27 Nov","Fri","Diwali week, quiet","Lamps on the balcony. The neighbours&rsquo; fireworks went on until one.",["family","festival"])}
{row("21 Nov","Sat","","Morning swim, then a long lunch. I should do this more often.",["health"])}
</div>
<div class="pager"><span class="pager-status">Showing 8 of 173 entries</span><span class="btn q sm">Older entries</span></div>'''
page("timeline.html", "Timeline", "Timeline", timeline_body,
     note="Newest first, grouped by month. Each row: date, first line (or title), tags. Library items never appear here.")

# ============================================================ CALENDAR
def calendar_body():
    has = {1: "Rain, a quiet start to the month.", 3: "", 4: "Court all day.", 6: "", 7: "", 9: "Early start, flight to Delhi.", 11: "Finished the book.", 13: "Sunday lunch at Aunt Meera&rsquo;s.", 14: "", 15: "Rain again.", 16: "Long day in chambers."}
    cells = ""
    # December 2026 starts on a Tuesday; week starts Monday
    cells += '<div class="j-day out">30</div>'  # Mon 30 Nov
    for d in range(1, 32):
        cls = "j-day"
        extra = ""
        if d in has:
            cls += " has"
            extra = '<span class="dot"></span>' + (f"<small>{has[d]}</small>" if has[d] else "")
        if d == 16:
            cls += " today"
        cells += f'<div class="{cls}">{d}{extra}</div>'
    for d in range(1, 4):
        cells += f'<div class="j-day out">{d}</div>'
    dows = "".join(f'<div class="dow">{d}</div>' for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
    return f'''<div class="page-head"><h1>Calendar</h1><div class="page-actions"><span class="btn q">Jump to date&hellip;</span><span class="btn primary">New entry for a date</span></div></div>
<div class="j-cal"><div class="j-cal-head"><span class="btn q sm" aria-label="Previous month">{LA}</span>
<h2>December 2026</h2>
<span style="display:flex;gap:8px;align-items:center"><label style="flex-direction:row;align-items:center">Year <select><option>2026</option><option>2025</option><option>2024</option></select></label><span class="btn q sm">Today</span><span class="btn q sm" aria-label="Next month">{RA}</span></span></div>
<div class="j-grid">{dows}{cells}</div>
<p class="muted" style="margin:12px 0 0;font-size:13px">Shaded days have an entry. Tap a day to open it; tap an empty day to start one. 11 entries this month.</p></div>'''
page("calendar.html", "Calendar", "Calendar", calendar_body(),
     note="On a phone the preview lines inside each day are dropped and only the shading and dot remain (see calendar-phone.png).")

# ============================================================ SEARCH
def hit(h):
    return f'<mark class="j-hit">{h}</mark>'
search_body = f'''
<div class="page-head"><h1>Search</h1><span class="muted">Press <span class="j-kbd">Cmd+G</span> anywhere in the journal</span></div>
<form class="filters" onsubmit="return false" role="search">
  <label style="flex:1 1 auto;min-width:14rem">Words<input type="search" value="listing date" style="width:100%"></label>
  <label>Tag<select><option>Any tag</option></select></label>
  <label>Location<input type="text" placeholder="Any location" value="" style="width:11rem"></label>
  <label>From<input type="text" value="1 Jan 2025" style="width:9rem"></label>
  <label>To<input type="text" value="16 Dec 2026" style="width:9rem"></label>
  <span class="btn primary">Search</span>
</form>
<p class="muted" style="margin:0">5 results for <b>listing date</b> in Journal and Library. Case, accents and punctuation are ignored.</p>
<div class="j-list">
<a class="j-row" href="today.html"><span class="d"><b>16 Dec 2026</b>Wed &middot; <span class="j-badge jr">Journal</span></span><span class="t">Long day in chambers<small>&hellip;Call the clerk about the {hit("listing date")}. Collect the framed print&hellip;</small></span><span class="tags"><span class="j-tag">family</span></span></a>
<a class="j-row" href="today.html"><span class="d"><b>2 Oct 2026</b>Fri &middot; <span class="j-badge jr">Journal</span></span><span class="t">&nbsp;<small>&hellip;the {hit("listing date")} moved twice and I stopped keeping track&hellip;</small></span><span class="tags"></span></a>
<a class="j-row" href="library-item.html"><span class="d"><b>Library</b><span class="j-badge lib">Library</span></span><span class="t">Request to the registry for an early hearing<small>Letters / Registry &middot; &hellip;respectfully request that the {hit("listing date")} be advanced&hellip;</small></span><span class="tags"><span class="j-tag">letters</span></span></a>
<a class="j-row" href="library-item.html"><span class="d"><b>Library</b><span class="j-badge lib">Library</span></span><span class="t">Hearing day checklist<small>Checklists &middot; &hellip;confirm {hit("listing date")} and courtroom the evening before&hellip;</small></span><span class="tags"><span class="j-tag">checklist</span></span></a>
<a class="j-row" href="today.html"><span class="d"><b>14 Mar 2025</b>Fri &middot; <span class="j-badge jr">Journal</span></span><span class="t">&nbsp;<small>&hellip;no {hit("listing date")} yet. Spent the afternoon at the library instead&hellip;</small></span><span class="tags"><span class="j-tag">reading</span></span></a>
</div>'''
page("search.html", "Search", "", search_body, search_open=False,
     note="One Search for both Journal and Library; each result carries a label. Matched words are highlighted here and again in the opened entry. Library results appear once the journal is unlocked and are hidden only when the Library is switched off.")

# ============================================================ TAGS
tags = [("family", 41), ("home", 38), ("reading", 27), ("travel", 19), ("walk", 17), ("health", 14), ("festival", 9), ("court", 8), ("friends", 6), ("ideas", 4)]
chips = "".join(f'<a class="j-tag{" on" if n == "family" else ""}" href="#">{n} <span class="count">{c}</span></a>' for n, c in tags)
tags_body = f'''
<div class="page-head"><h1>Tags</h1><div class="page-actions"><span class="btn q">Rename</span><span class="btn q">Merge&hellip;</span><span class="btn q">Delete</span></div></div>
<div class="chips" style="gap:8px">{chips}</div>
<h2 style="margin-top:8px">family <span class="muted" style="font-size:1rem;font-family:var(--font-sans)">&middot; 41 entries</span></h2>
<div class="j-list">
{row("16 Dec","Wed","Long day in chambers","Three things to carry into tomorrow&hellip;",["family","walk"])}
{row("13 Dec","Sun","Sunday lunch","Everyone at Aunt Meera&rsquo;s. The cousins have grown up&hellip;",["family"])}
{row("27 Nov","Fri","Diwali week, quiet","Lamps on the balcony. The neighbours&rsquo; fireworks&hellip;",["family","festival"])}
</div>
<div class="j-note">Rename, Merge and Delete act on the chosen tag. Deleting a tag removes it from its entries and never deletes an entry. The Library keeps its own tag list unless Settings says to share one.</div>'''
page("tags.html", "Tags", "Tags", tags_body, note="A tag is picked from the list, then its entries show beneath it. The list is the journal's; the Library has its own unless shared in Settings.")

# ============================================================ LIBRARY
def tree(selected="Pleadings"):
    def f(name, n, kids="", on=False, open_=False):
        arrow = DN if open_ else RT
        return f'<li><a href="#"{" class=on" if on else ""}><span class="j-fold">{arrow}</span><span class="j-fold">{FOLDER}</span>{name}<span class="n">{n}</span></a>{kids}</li>'
    inner = f'<ul>{f("Prayers", 5, on=selected=="Prayers")}{f("Written statements", 7, on=selected=="Written statements")}</ul>'
    return f'''<ul class="j-tree">
<li><a href="#"><span class="j-fold">{RT}</span><span class="j-fold">{PIN}</span>Pinned<span class="n">3</span></a></li>
<li><a href="#" class=""><span class="j-fold"></span><span class="j-fold">{FOLDER}</span>All items<span class="n">46</span></a></li>
{f("Pleadings", 18, inner, on=selected=="Pleadings", open_=True)}
{f("Letters", 9)}{f("Checklists", 6)}{f("Quotations", 8)}{f("Personal", 5)}
</ul>'''

def lib_row(title, snip, folder, tags, pinned=False, on=False):
    pin = f'<span class="j-pin">{PIN}</span>' if pinned else ""
    t = "".join(f'<span class="j-tag">{x}</span>' for x in tags)
    st = ' style="background:var(--accent-tint)"' if on else ""
    return f'<a class="j-row" href="library-item.html" style="grid-template-columns:minmax(0,1fr) auto"{st}><span class="t">{pin}{title}<small>{folder} &middot; {snip}</small></span><span class="tags">{t}</span></a>'

lib_body = f'''
<div class="page-head"><h1>Library</h1><div class="page-actions"><span class="btn q">New folder</span><span class="btn primary">New item</span></div></div>
<div class="j-cols j-lib">
  <aside class="j-card" aria-label="Folders"><h2>Folders</h2>{tree()}
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:12px"><span class="btn q sm">Rename</span><span class="btn q sm">Move</span><span class="btn q sm">Delete</span></div></aside>
  <section>
    <form class="filters" onsubmit="return false" style="margin-bottom:12px"><label style="flex:1 1 auto;min-width:14rem">Search the Library<input type="search" placeholder="Title, text or tag" style="width:100%"></label>
      <label>Location<select><option>Any location</option></select></label>
      <label>Sort<select><option>Title</option><option>Last changed</option></select></label></form>
    <div class="j-crumbs">Library {SEP} Pleadings</div>
    <div class="j-list">
      {lib_row("Prayer clause: interim relief", "Pending the hearing and final disposal of the petition, this Court may be pleased to&hellip;", "Pleadings", ["prayer"], pinned=True, on=True)}
      {lib_row("Standard verification paragraph", "I, the petitioner above named, do hereby verify that the contents of paragraphs&hellip;", "Pleadings", ["verification"], pinned=True)}
      {lib_row("Jurisdiction paragraph", "This Hon&rsquo;ble Court has territorial jurisdiction because the cause of action arose&hellip;", "Pleadings", ["jurisdiction"])}
      {lib_row("Liberty to apply", "Liberty to apply is reserved to either party on three days&rsquo; notice&hellip;", "Pleadings / Prayers", ["prayer"])}
      {lib_row("Affidavit opening lines", "I, the deponent above named, being an adult Indian inhabitant of Mumbai&hellip;", "Pleadings / Written statements", [])}
    </div>
  </section>
  <aside class="j-card" aria-label="Preview"><div class="j-crumbs">Pleadings</div>
    <h2 style="font-size:1.25rem !important">Prayer clause: interim relief</h2>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0"><span class="j-tag">prayer</span><span class="j-tag">{ic("M12 21s-6-5.2-6-10a6 6 0 0 1 12 0c0 4.8-6 10-6 10z", 14)} Bombay High Court</span></div>
    <div class="j-preview"><p>Pending the hearing and final disposal of the petition, this Court may be pleased to grant interim relief in terms of prayer (a) above.</p><p>In the alternative, this Court may be pleased to direct that status quo be maintained.</p></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px"><span class="btn primary sm" style="background:var(--accent);color:var(--paper);border-color:var(--accent)">{COPY}&nbsp;Copy</span><span class="btn q sm">Edit</span><span class="btn q sm">{PIN}&nbsp;Unpin</span></div>
    <p class="muted" style="font-size:13px;margin:12px 0 0">No date is shown. Changed 2 days ago &middot; 4 versions.</p></aside>
</div>'''
page("library.html", "Library", "Library", lib_body,
     note="Three panes on a laptop (folders, list, preview). On a phone they become one pane at a time. Pinned items stay on top; sorting is by title or last changed, and no date is shown. Folders nest to any depth.")

# Library item (editor)
item_body = f'''
<div class="page-head"><h1 class="visually-hidden">Library item</h1><span class="breadcrumb"><a href="library.html">{LA} Library</a></span><span class="j-state">Saved</span></div>
<div class="j-cols">
<article class="j-sheet">
  <div class="j-crumbs">Library {SEP} Pleadings</div>
  <div class="j-title" style="margin-top:4px">Prayer clause: interim relief</div>
  <div class="j-meta"><label>Folder <span class="j-field">Pleadings {DN}</span></label><label>Location <span class="j-field grow">Bombay High Court</span></label><label class="j-switch"><input type="checkbox" checked> Pinned</label></div>
  <div class="j-meta" style="margin-top:-12px;border-top:0;padding-top:0"><label style="flex:1 1 auto">Tags <span class="j-tag">prayer <b>&times;</b></span><span class="j-field" style="border-style:dashed;color:var(--faint)">add tag&hellip;</span></label></div>
  {toolbar()}
  <div class="j-body" style="min-height:10rem"><p>Pending the hearing and final disposal of the petition, this Court may be pleased to grant interim relief in terms of prayer (a) above.</p><p>In the alternative, this Court may be pleased to direct that status quo be maintained<span class="j-caret"></span></p></div>
  <div class="j-foot"><span>Created 3 Feb 2026 &middot; last changed 14 Dec 2026</span><span style="display:inline-flex;gap:8px"><span class="btn primary sm" style="background:var(--accent);color:var(--paper);border-color:var(--accent)">{COPY}&nbsp;Copy</span><span class="btn q sm">{HIST}&nbsp;Version history</span><span class="btn q sm">{TRASH}&nbsp;Move to Bin</span></span></div>
</article>
<aside class="j-side"><div class="j-card"><h2>Copy</h2><p class="muted" style="margin:0 0 8px;font-size:.95rem">One tap copies the text with its formatting, ready to paste into Word or an email.</p><span class="j-copied">&#10003; Copied to the clipboard</span></div>
<div class="j-note">The Library is separate from the daily journal: this item has no date and never shows in the Timeline, Calendar or On this day.</div></aside>
</div>'''
page("library-item.html", "Library item", "Library", item_body, note="Same editor, autosave and version history as a journal entry. The Copy button also sits in the list preview so it is one tap from the list.")

# ============================================================ BIN
bin_body = '''
<div class="page-head"><h1>Bin</h1><div class="page-actions"><span class="btn q">Empty Bin now</span></div></div>
<p class="muted" style="margin:0">Deleted entries and Library items stay here for 30 days, then are removed for good.</p>
<div class="j-list">
<div class="j-row" style="grid-template-columns:7.5rem minmax(0,1fr) auto"><span class="d"><b>3 Dec 2026</b>Entry</span><span class="t">&nbsp;<small>Started a note about the garden and then abandoned it&hellip;</small></span><span class="actions"><span class="muted" style="margin-right:8px">27 days left</span><span class="btn q sm">Restore</span></span></div>
<div class="j-row" style="grid-template-columns:7.5rem minmax(0,1fr) auto"><span class="d"><b>Library</b>Item</span><span class="t">Old cover letter template<small>Letters</small></span><span class="actions"><span class="muted" style="margin-right:8px">12 days left</span><span class="btn q sm">Restore</span></span></div>
</div>'''
page("bin.html", "Bin", "Timeline", bin_body, note="Reached from Timeline (Bin button). Restoring puts the item back where it was.")

# ============================================================ SETTINGS
def setting(label, who, help_, control=""):
    return f'<div class="setting-row"><label>{label}</label><span class="who-tag">{who}</span>{control}<span class="setting-help">{help_}</span></div>'

def switch(label, who, help_, on=True):
    return f'<div class="setting-row"><label><input type="checkbox"{" checked" if on else ""}> {label}</label><span class="who-tag">{who}</span><span class="setting-help">{help_}</span></div>'

def settings_nav(on):
    items = [("settings.html", "Journal"), ("settings-lock.html", "Passcode and lock"), ("settings-library.html", "Library"), ("settings-backup.html", "Backup and export")]
    a = "".join(f'<a href="{h}"{" class=on aria-current=page" if n == on else ""}>{n}</a>' for h, n in items)
    return f'<nav class="settings-nav" aria-label="Journal settings">{a}</nav>'

def settings_page(fname, on, cards, note):
    body = f'<h1 class="visually-hidden">Journal settings</h1><div class="settings-layout">{settings_nav(on)}<div class="settings-panels">{cards}</div></div>'
    page(fname, "Settings", "", body, width="w-4xl", note=note)

settings_page("settings.html", "Journal", f'''
<p class="setting-help">These belong to you alone. Nobody else, including an Admin, can see them.</p>
<section class="card settings-card"><h2>Opening</h2>
<h3 class="small-caps">Start</h3>
{setting("Opening screen", "Only you", "Where the journal opens after the passcode.", '<select><option selected>Today</option><option>Timeline</option><option>Calendar</option></select>')}
{switch("Show On this day under the editor", "Only you", "Entries from the same date in earlier years. Hidden when there are none.")}
{switch("Start a second entry with a time stamp", "Only you", "Off: one entry per day, and New entry today is hidden in the editor.", on=True)}
<div class="section-actions"><button type="button" class="primary">Save</button></div></section>
<section class="card settings-card"><h2>Writing</h2>
{switch("Save automatically after a pause of one second", "Only you", "Always on. Shown here so the behaviour is not a surprise.", on=True)}
{setting("Versions kept for each entry", "Only you", "At least the last 30 are always kept.", '<select><option>30</option><option selected>50</option><option>100</option></select>')}
<div class="section-actions"><button type="button" class="primary">Save</button></div></section>''',
 "A Settings page in the same layout as the Fee Register: a list of pages on the left, one card per group, a Save in each card, a \"who\" tag on each row. Journal settings are reached from the Journal gear, not from the suite Settings, so an Admin cannot see them.")

settings_page("settings-lock.html", "Passcode and lock", f'''
<section class="card settings-card"><h2>Lock</h2>
{setting("Lock after", "Only you", "The journal and the Library lock again after this much time without typing or tapping. They also lock when the browser tab is closed.", '<select><option>5 minutes</option><option selected>10 minutes</option><option>30 minutes</option><option>1 hour</option></select>')}
<div class="section-actions"><button type="button" class="primary">Save</button></div></section>
<section class="card settings-card"><h2>Journal passcode</h2>
<p class="setting-help">Stored only as a hash. It only guards the screens, so forgetting it can never lose the journal. Nobody, including an Admin, can see or reset it.</p>
<div class="grid-3"><div class="setting-row"><label>Current passcode<input type="password"></label></div><div class="setting-row"><label>New passcode<input type="password"></label></div><div class="setting-row"><label>New passcode again<input type="password"></label></div></div>
<div class="section-actions"><button type="button" class="primary">Change passcode</button></div></section>''',
 "Passcode change asks for the current passcode first. Five wrong attempts cause a five-minute wait.")

settings_page("settings-library.html", "Library", f'''
<section class="card settings-card"><h2>Library</h2>
{switch("Use the Library", "Only you", "Off: the Library screen, its menu entry and its results in Search are hidden. Nothing is deleted. Backup and Export still include it.", on=True)}
<h3 class="small-caps">Tags</h3>
{setting("Library tags", "Only you", "Separate: the Library has its own tag list. Shared: it uses the journal's list. Switching to Shared adds the Library's tags to it by name; switching back keeps every tag where it is used.", '<div class="j-seg"><span class="on">Separate</span><span>Shared with the journal</span></div>')}
<div class="section-actions"><button type="button" class="primary">Save</button></div></section>''',
 "The two Library controls from section 8 of the spec: the on/off switch and separate or shared tags. The Library uses the journal passcode and lock.")

settings_page("settings-backup.html", "Backup and export", f'''
<section class="card settings-card"><h2>Backup</h2>
<p class="setting-help">A copy of every entry and Library item is emailed to <b>ziyad@example.com</b> every Sunday as an ordinary zip file. <b>It has no password and is not encrypted: anyone who can read that mailbox can read your journal.</b></p>
<div class="setting-row"><span class="setting-label">Last backup</span><span class="who-tag">Only you</span><span>Sunday 13 Dec 2026, 2:00 am &middot; 173 entries, 46 Library items &middot; sent</span></div>
{switch("Send the weekly backup", "Only you", "Every Sunday at 2 am (IST).", on=True)}
<div class="section-actions"><button type="button" class="primary">Back up now and email it</button></div></section>
<section class="card settings-card"><h2>Export everything</h2>
<p class="setting-help">One zip you can read without this program: a Markdown file for each entry (named like 2026-12-16.md, tags at the top), and a Library folder with a file for each item inside its own sub-folder. Works while the Library is switched off.</p>
<div class="section-actions"><button type="button" class="primary">{EXPORT}&nbsp;Download the zip</button></div>
<h3 class="small-caps" style="margin-top:20px">A date range as a book</h3>
<div class="grid-3"><div class="setting-row"><label>From<input type="text" value="1 Jan 2026"></label></div><div class="setting-row"><label>To<input type="text" value="31 Dec 2026"></label></div>
<div class="setting-row"><label>Format<select><option>Word (.docx)</option><option>PDF</option></select></label></div></div>
<div class="section-actions"><button type="button" class="secondary">Make the file</button></div></section>''',
 "The exit route. Backup and Export are never affected by the Library switch.")

print("built", len(list(OUT.glob("*.html"))), "pages")
