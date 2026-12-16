# Journal module: page mock-ups

Static pages showing the Journal module (spec of 16 Dec 2026) built with Quill's **real** stylesheets (`static/css/tokens.css`, `site.css`, `design.css`, `ledger.css`, `fees.css`, `modern.css`, `look.css` on Home) and the real header markup. The user's colour theme applies, because every colour is a suite token. **All entries, names and passcodes are invented. Nothing saves.**

- `images/` has a PNG of every page (1280 px wide) and phone views (390 px, files ending `-phone`).
- `journal.css` is the only new CSS (editor sheet, calendar grid, folder tree, lock card). Class names start with `j-`.
- `gen/build.py` rebuilds the HTML. Edit text there, never the generated `.html`.
- The dashed "Mock-up note" at the foot of each page is for the reader and is not part of the real program.

## Design decisions

1. **Shell.** Journal is a fourth program card on Home and uses the Fee Register / Investments shell: italic program name, pill tabs (Today, Timeline, Calendar, Tags, Library), then Settings gear, user badge, Search, a new **Lock** icon, Home and Sign out.
2. **Lock.** Opening the card shows the passcode screen. Lock icon locks at once. Library tab hides when the Library is off.
3. **Today** is a white writing card with a serif body (as the Diary's reading pages) and a small formatting bar. On this day sits beside it on a laptop and under it on a phone.
4. **Library** is three panes on a laptop (folders, list, preview with Copy) and one stacked column on a phone. No dates are shown.
5. **Settings** use the Fee Register layout (page list on the left, one card per group, "Only you" tag, Save per card). They are reached from the Journal gear, so the suite Settings and Admin screens never list them.
6. **Search** is one results page for Journal and Library, with a label on each result.

## Owner's decisions

- There is no separate Library password. The Library uses the same journal passcode and lock as the daily journal, and Library results appear in Search once the journal is unlocked (hidden only when the Library is switched off).
- The weekly emailed backup and the Admin lock-out are the two costly items the spec says KIRO must warn about before building.
