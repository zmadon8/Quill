#!/usr/bin/env python3
"""Add / edit states of a journal entry. Run after build.py:  python3 gen/entries.py"""
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    from build import *  # noqa: F401,F403  (rebuilds the other pages)
from build import page, toolbar, ic, HIST, TRASH, OTD, BODY_TODAY, LOCK_L

def meta(date="16 Dec 2026", loc="Marine Drive, Mumbai", locpop="", entry="Entry 1 of 1", tags=None, tagpop="", new_btn=True):
    tags = tags if tags is not None else '<span class="j-tag">family <b aria-hidden="true">&times;</b></span><span class="j-tag">walk <b aria-hidden="true">&times;</b></span>'
    locfield = f'<span class="j-field grow">{loc}</span>' if loc else '<span class="j-field grow" style="color:var(--faint)">Where were you? (optional)</span>'
    return f'''<div class="j-meta">
    <label>Date <span class="j-field">{date}</span></label>
    <label class="j-rel">Location {locfield}{locpop}</label>
    <span class="j-tag" style="border-style:dashed">{entry}</span>{'<span class="btn q sm">New entry today</span>' if new_btn else ''}
  </div>
  <div class="j-meta j-rel" style="margin-top:-12px;border-top:0;padding-top:0"><label style="flex:1 1 auto">Tags {tags}</label>{tagpop}</div>'''

def sheet(datehead, state, title, body, metahtml, tb="", foot=""):
    return f'''<article class="j-sheet" aria-label="Entry">
  <div class="j-sheet-head"><h1 class="j-date">{datehead}</h1>{state}</div>
  {metahtml}
  {title}
  {tb}
  <div class="j-body">{body}</div>
  {foot}
</article>'''

EMPTY_TITLE = '<div class="j-title j-empty">Title (optional)</div>'
FOOT = f'<div class="j-foot"><span>Started 7:42 pm &middot; last changed 9:15 pm &middot; 214 words</span><span style="display:inline-flex;gap:8px"><span class="btn q sm">{HIST}&nbsp;Version history</span><span class="btn q sm">{TRASH}&nbsp;Move to Bin</span></span></div>'
SIDE = f'<aside class="j-side">{OTD}</aside>'

# 1. Blank Today, nothing typed yet
blank = sheet("Wednesday, 16 December 2026", '<span class="j-state new">Not saved yet. Saves when you start typing</span>',
              EMPTY_TITLE, '<p class="j-placeholder"><span class="j-caret"></span>Start writing&hellip;</p>',
              meta(loc="", tags='<span class="j-field" style="border-style:dashed;color:var(--faint)">add tag&hellip;</span>', entry="New entry", new_btn=False), toolbar())
page("entry-blank.html", "New entry (blank)", "Today", f'<div class="j-cols">{blank}<aside class="j-side"><div class="j-note">No entry exists for today, so none has been made. The first keystroke creates it, which keeps empty entries out of the Timeline.</div>{OTD}</aside></div>',
     note="What Today looks like on a day with no entry yet. The cursor is already in the body. The Version history and Bin buttons are absent until the entry exists.")

# 2. Typing: Saving...
typing = sheet("Wednesday, 16 December 2026", '<span class="j-state saving">Saving&hellip;</span>', EMPTY_TITLE,
               '<p>Long day in chambers. The conference with the junior ran over, so the draft for tomorrow still needs one more read<span class="j-caret"></span></p>',
               meta(loc="", tags='<span class="j-field" style="border-style:dashed;color:var(--faint)">add tag&hellip;</span>', entry="Entry 1 of 1"), toolbar(),
               '<div class="j-foot"><span>Started 7:42 pm &middot; 24 words</span><span></span></div>')
page("entry-typing.html", "Typing", "Today", f'<div class="j-cols">{typing}{SIDE}</div>',
     note="About one second after the last keystroke the text is saved and the dot goes from amber (Saving&hellip;) to green (Saved). The entry now exists, so Version history and Bin appear.")

# 3. Tag suggestions
tagpop = '<div class="j-pop" style="left:3.5rem;top:calc(100% - 4px)"><div class="opt on"><span>fam<b>ily</b></span><small>41</small></div><div class="opt"><span>fam<b>ine</b> relief</span><small>2</small></div><div class="opt"><span>Create tag &ldquo;fam&rdquo;</span><small>new</small></div></div>'
tagshtml = '<span class="j-tag">walk <b aria-hidden="true">&times;</b></span><span class="j-field" style="border-color:var(--ink);box-shadow:0 0 0 1px var(--ink)">fam<span class="j-caret" style="height:1em"></span></span>'
tg = sheet("Wednesday, 16 December 2026", '<span class="j-state">Saved</span>', '<div class="j-title">Long day in chambers</div>', BODY_TODAY, meta(tags=tagshtml, tagpop=tagpop), toolbar(), FOOT)
page("entry-tags.html", "Adding a tag", "Today", f'<div class="j-cols">{tg}{SIDE}</div>',
     note="Typing in the tag box lists existing tags (with counts) so spelling stays the same. Enter or comma adds the tag; the last line makes a new one.")

# 4. Location suggestions
locpop = '<div class="j-pop" style="left:4.2rem;top:calc(100% - 2px)"><div class="opt on"><span><b>Mar</b>ine Drive, Mumbai</span><small>9 times</small></div><div class="opt"><span><b>Mar</b>ol, Andheri</span><small>1</small></div></div>'
lg = sheet("Wednesday, 16 December 2026", '<span class="j-state">Saved</span>', '<div class="j-title">Long day in chambers</div>', BODY_TODAY,
           meta(loc="Mar", locpop=locpop), toolbar(), FOOT)
page("entry-location.html", "Adding a location", "Today", f'<div class="j-cols">{lg}{SIDE}</div>',
     note="Location is plain text with suggestions from earlier entries. No map, GPS or detection. The Library uses the same box.")

# 5. Link popover
linkbody = BODY_TODAY.replace("Collect the framed print from <a href=\"#\">the shop on Hornby Road</a>", 'Collect the framed print from <span class="j-sel">the shop on Hornby Road</span>')
linkpop = '<div class="j-pop link" style="left:12rem;top:31.5rem"><label>Web address<span class="j-field" style="min-height:36px">https://example.com/hornby-road-framers</span></label><label>Text<span class="j-field" style="min-height:36px">the shop on Hornby Road</span></label><div style="display:flex;gap:8px"><span class="btn primary sm" style="background:var(--accent);color:var(--paper);border-color:var(--accent)">Add link</span><span class="btn q sm">Cancel</span></div><p class="muted" style="margin:8px 0 0;font-size:12px">Opens in a new tab. Nothing is fetched from the address, so the journal stays text only.</p></div>'
lk = sheet("Wednesday, 16 December 2026", '<span class="j-state">Saved</span>', '<div class="j-title">Long day in chambers</div>', linkbody, meta(), toolbar(pressed=("Link",)), FOOT)
page("entry-link.html", "Adding a link", "Today", f'<div class="j-cols"><div class="j-rel">{lk}{linkpop}</div>{SIDE}</div>',
     note="Select text, then the link button (or paste a web address over the selection). Pasting an address with nothing selected inserts it as a link.")

# 6. Choose a date for a new entry (Cmd+N)
def mini():
    dows = "".join(f'<div class="dow">{d}</div>' for d in "MTWTFSS")
    cells = '<span class="out">30</span>'
    has = {1, 3, 4, 6, 7, 9, 11, 13, 14, 15, 16}
    for d in range(1, 32):
        c = "sel" if d == 10 else ("has" if d in has else "")
        cells += f'<span class="{c}">{d}</span>'
    cells += '<span class="out">1</span><span class="out">2</span><span class="out">3</span>'
    return f'<div class="j-mini">{dows}{cells}</div>'
modal = f'''<div class="j-scrim"><div class="j-modal" role="dialog" aria-label="New entry for a date"><h2>New entry for a date</h2>
<p class="muted" style="margin:0;font-size:.95rem">Pick a day. Shaded days already have an entry.</p>
<div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px"><span class="btn q sm">{ic("M15 6l-6 6 6 6", 16)}</span><b>December 2026</b><span class="btn q sm">{ic("M9 6l6 6-6 6", 16)}</span></div>
{mini()}
<div class="setting-row" style="margin:0 0 12px"><label style="font-size:13px;color:var(--muted)">Or type a date <span class="j-field" style="display:flex;margin-top:4px">10 Dec 2026</span></label></div>
<div style="display:flex;gap:8px;justify-content:flex-end"><span class="btn q">Cancel</span><span class="btn primary" style="background:var(--accent);color:var(--paper);border-color:var(--accent)">Open 10 December</span></div>
<p class="muted" style="margin:12px 0 0;font-size:12px">Shortcut: <span class="j-kbd">Cmd+N</span>. A day with no entry opens a blank one; nothing is saved until you type.</p></div></div>'''
base = f'<div class="j-cols">{blank}{SIDE}</div>'
page("entry-new-date.html", "New entry for a date", "Today", f'<div class="j-rel">{base}{modal}</div>',
     note="Cmd+N and the Calendar button both open this. A date with an entry opens it; an empty date opens a blank one.")

# 7. Second entry on the same day
tabs = '<nav class="j-entry-tabs" aria-label="Entries today"><a href="#">Entry 1 &middot; 7:42 pm</a><a class="on" href="#" aria-current="page">Entry 2 &middot; 10:05 pm</a><a href="#">+ New entry</a></nav>'
sec = sheet("Wednesday, 16 December 2026", '<span class="j-state saving">Saving&hellip;</span>', '<div class="j-title">Before bed</div>',
            '<p>Rereading the day. Not much to add except that the sea looked better from the car window than from the pavement<span class="j-caret"></span></p>',
            meta(entry="Entry 2 of 2", tags='<span class="j-tag">walk <b>&times;</b></span>', new_btn=False), toolbar(),
            f'<div class="j-foot"><span>Started 10:05 pm &middot; 21 words</span><span class="btn q sm">{TRASH}&nbsp;Move to Bin</span></div>')
page("entry-second.html", "Second entry today", "Today", f'<div class="j-cols"><div>{tabs}<div style="margin-top:12px">{sec}</div></div>{SIDE}</div>',
     note="New entry today adds a second entry for the same date, each with its own time stamp. The Timeline lists both under 16 Dec.")

# 8. Move to Bin
confirm = f'''<div class="j-scrim"><div class="j-modal" role="alertdialog" aria-label="Move to Bin"><h2>Move this entry to the Bin?</h2>
<p style="margin:8px 0 0">Wednesday, 16 December 2026 &middot; <i>Long day in chambers</i></p>
<p class="muted" style="margin:8px 0 16px;font-size:.95rem">It stays in the Bin for 30 days and can be restored from there. After that it is removed for good.</p>
<div style="display:flex;gap:8px;justify-content:flex-end"><span class="btn q">Cancel</span><span class="btn dng" style="background:#991B1B;border-color:#991B1B;color:var(--paper)">Move to Bin</span></div></div></div>'''
dl = sheet("Wednesday, 16 December 2026", '<span class="j-state">Saved</span>', '<div class="j-title">Long day in chambers</div>', BODY_TODAY, meta(), toolbar(), FOOT)
page("entry-delete.html", "Move to Bin", "Today", f'<div class="j-rel"><div class="j-cols">{dl}{SIDE}</div>{confirm}</div>',
     note="Deleting always asks first and names the entry. The Bin page (bin.png) is where it can be restored.")

print("entries built")
