# Settings reference

Every setting in the suite, where you change it, where it is stored and who it affects. Checked against the models,
forms and templates (see "How this was checked" at the end). The "Who" column uses the same tags as the screens:

- **Only you**: stored per user. Nobody else sees a change.
- **Everyone in this profile**: stored per profile. Every user of that profile sees it.
- **Everyone**: suite-wide. Every user of the whole site sees it.
- **This browser**: kept in the browser (localStorage). Not on the server, not shared between devices.
- **Server**: set in the server environment (Render, or a local shell). Needs a restart or deploy to change.

## 0. The Settings tabs

Every setting is on one of these tabs of Settings (click your name at the top right, or **Settings** on Home). The same tab
strip is across the top of every settings page, in the Home shell and inside each program. The pages or sections of a tab are listed down the left, as on Backup, and the page (with any text that explains it) fills the right-hand column; explanatory text is never placed above the two columns. The header's gear button, just left of the user's initials, opens Start Screens from the Home pages and the program's own Settings tab from inside a program. A setting appears on exactly one
page. The Fee Register Opening page and Items per page are personal only (no profile-wide fallback).

| Tab | Pages | What it holds | Who sees it |
| --- | --- | --- | --- |
| Users & Profiles | Users, Profiles, Profile Access | Users & Profiles > Users (accounts, roles, access), Profiles (add, rename, delete, restore, clear, Offline link), Profile Access | Admin |
| Account and Profile View | Account, Profile View | Email, letters in the header badge, Change my password; the profiles I can use in each program (and switching) | Everyone |
| Backup | Saved backups, Email backups (`?tab=email`) | Backups, restore, the email schedule | Admin |
| Display | My Display, My Home Page, Names | My Display: justify text, commas while typing numbers, colour theme. My Home Page: Home card figures, Home page extras. Names: the names of the site, Home and the programs (Admin) | Everyone; Names Admin |
| Start Screens | When I open the site, one section per program | Open after login (`landing_program`), Case Law Diary opening page and Subject, Fee Register Opening page, Investments start page | Everyone, a program's section only if the user can open it |
| Case Law Diary | Reading, My Number Formats, Data | View whole subject, Hyperlinks on citations (this browser), My number formats and date in file names and Remove citation hyphen (Only you), Export file name, Word import, Offline link | A user with a Case Law Diary profile |
| Fee Register | Memos, Payments, Word Documents, Email, Years And Statistics, Display, Data | Every profile setting, plus My items per page (Only you, in Display) | A user with a Fee Register profile |
| Investments | General, Brokers, Display, Insights, Indices | Every profile setting, and in General the site-wide lookup switch (Admin) | A user with an Investments profile |

The Investments **Catalogue** (the shared catalogue, Price history and Price sources) is a page of Investments itself, not a
settings tab. Its old addresses under `/investments/settings/` redirect (308) to `/investments/catalogue/...`.

## 1. The short answer: per user versus per profile

**Per user (Settings, tag "Only you")**

| Setting | Where |
| --- | --- |
| Email, letters in the header badge | Settings > Account and Profile View |
| Password | Settings > Account and Profile View (Change my password) |
| Justify text | Settings > Display |
| Open after login (program) | Settings > Display > Start Screens |
| Case Law Diary opening page, Subject to open | Settings > Display > Start Screens |
| Case Law Diary number formats (Topic, Sub-topic, Section, Item, several citations) | Settings > Case Law Diary > My Number Formats |
| Date in Word file names | Settings > Case Law Diary > My Number Formats |
| Fee Register Opening page | Settings > Display > Start Screens |
| Fee Register Items per page | Settings > Fee Register > Display |
| Fee Register Display switches (Feebook paid-together line, Statistics and Dashboard, Memo PDF button, Word button name) | Settings > Fee Register > Display (Mine) |
| Investments start page | Settings > Display > Start Screens |
| Investments period for returns | The **Period** drop-down under the cards on Investments > Overview |
| Remove the hyphen before the citation | Settings > Case Law Diary > My Number Formats |
| Column widths of every table in the suite (Fee Register tables also keep hidden columns) | Dragged on the tables themselves |

**Decision: the diary number formats stay per user.** They are `diary.UserSettings` fields, one row per user. They are
shown in one place only, Settings > Case Law Diary > My Number Formats, tagged Only you. They follow you into every Case Law Diary
profile you use. They change how numbers are shown (on screen and in the Word export), never the stored data. They
are in a section of their own on the diary Settings tab, apart from the shared ones.

**Per profile (each program's Settings tab, tag "Everyone in this profile")**

| Program | What |
| --- | --- |
| Case Law Diary | View whole subject, Export file name, Offline link |
| Fee Register | Every setting on Fee Register > Settings sections 1 to 5 (memo defaults, payments, Word documents and template, start years, statistics, display and figures) |

**Suite-wide (Settings > Display > Names, tag "Everyone")**: the names of Home and each program. (There is no Words or Logo choice: every header bar shows words, except the fixed icons for the user badge, Search, Home and Sign out, and Home is always shown.)

**Server only**: the environment variables in section 6.

## 2. Accounts (`accounts` app)

### 2.1 `accounts.User` (per user)

| Field | Setting | Page and section | Stored | Who |
| --- | --- | --- | --- | --- |
| `username` | Username | Users & Profiles > Users (edit, create) | Per user | Admin sets; used by that user |
| `email` | Email | Settings > Account and Profile View; also Users & Profiles > Users | Per user | Only you |
| `password` | Password | Settings > Account and Profile View > Change my password | Per user | Only you |
| `is_active` | Account active | Users & Profiles > Users (edit) | Per user | Admin sets |
| `is_superuser` | Admin | Users & Profiles > Users (edit) | Per user | Admin sets |
| `landing_program` | Open after login | Settings > Display > Start Screens (Users & Profiles > Users edits it for another user as "Open after login") | Per user | Only you |
| `justify_text` | Justify text | Settings > Display | Per user | Only you |
| `group_digits` | Add commas while typing numbers: on (default), every number box in every program regroups what you type in Indian grouping (12,34,567.50) and keeps the caret in place. Off: numbers stay as typed. Commas you type are accepted either way | Settings > Display > My Display | Per user | Only you |
| `home_show_figures` | Show figures on the Home page: on (default). Off: the Home cards show only the program names, and the details below the cards are left out. The figures you picked are kept | Settings > Display > My Home Page | Per user | Only you |
| `short_thousands`, `short_lac`, `short_crore` | Letters for shortened numbers: the letters after a shortened figure from 1,000 (default k), 1,00,000 (lac) and 1,00,00,000 (cr), in the Fee Register (Figures: short), Investments (Short) and the Home cards, on screen and in the charts' axis labels. Blank keeps the standard letters. Up to 12 characters: letters, spaces, a dot or a hyphen. Replaces the per-profile `FeesSettings.money_suffix_*` boxes, which were saved but never applied (the columns stay for the Excel backup file) | Settings > Display > My Display | Per user | Only you |
| `word_button_long` | Name the memo's Word button Save & Download: on, the Word button on a Fee Register memo and the Word button at the foot of the memo form read Save & Download; off (default), Word. Only the words change | Settings > Fee Register > Display | Per user | Only you |
| `colour_theme` | Colour theme: Oxblood (default), Royal Blue, Navy, Violet, Plum or Teal. Changes the accent (buttons, current tab, links) on every page; status colours and exports never change | Settings > Display; an Admin on the user's edit screen | Per user | Only you |
| `header_initials` | Letters in the header badge: up to 3, shown upper-case in the round badge at the top right. Blank: the first letters of your first and last name | Settings > Account and Profile View | Per user | Only you |
| `remove_citation_hyphen` | Remove the hyphen before the citation: on, the Case Law Diary on screen leaves out the " - " between an Item's text and its inline citations (default off). The Word export and offline copy keep the hyphen. The ";" between several inline citations is always gone | Settings > Case Law Diary > My Number Formats | Per user | Only you |
| `citation_style` | Citations: **Plain** (a hyphen after the Item's text, then each citation and its comment as text, numbered (a), (b) when there are two or more) or **Bubbles** (default; each citation and its comment in a bubble that runs on from the text and breaks across lines with open ends; several citations in a line each start with an (a), (b) tag). Screen only; the Word export and offline copy are unchanged | Settings > Case Law Diary > My Number Formats | Per user | Only you |
| `number_citation_lines` | Number citations on separate lines (default on): for the bubble style, the (a), (b) beside citations shown one per line. The plain style always numbers them | Settings > Case Law Diary > My Number Formats | Per user | Only you |
| `subjects_crumb_opens_page` | Subjects in the path opens the Subjects page (default off): off, clicking Subjects in the path under the header on a Subject or Topic page opens a table of contents of every Subject (the side panel on a wide screen, the Contents drawer on a phone); on, it goes to the Subjects page. Without JavaScript it always goes to the Subjects page | Settings > Case Law Diary > My Number Formats | Per user | Only you |
| `citation_full_size` | Citations as large as the Item's text (default off): citations and their comments at 17px, the size of the Item's text, instead of 14px, in every citation style. Screen only | Settings > Case Law Diary > My Number Formats | Per user | Only you |
| `investments_period` | Investments period for returns: 1M, 3M, 6M, 1Y, 3Y, 5Y or All (default). The period behind Gain, Portfolio XIRR, index XIRR and Alpha on the Investments Overview cards and Portfolio XIRR on Home. A period longer than the history uses the whole history | Investments > Overview, **Period** drop-down under the cards | Per user | Only you |
| `my_money` (Short or Full) | Investments number display: the Short / Full choice applies to every number, units included. Short shows 1,000 and more units as k, lac or cr (1.56 k, 15.6 lac, 1.2 cr), Full the exact Indian-grouped quantity. The units decimals choice (Settings > Investments > Display) still fixes the decimals of a Full quantity and of a Short quantity below 1,000 | Settings > Investments > Display, and the Short / Full buttons on every Investments page | Per user | Only you |
| `rule_a_fall_enabled`, `rule_a_rise_enabled`, `rule_a_window_enabled`, `rule_b_loss_enabled`, `rule_b_gain_enabled`, `guardrails_enabled`, `maturity_enabled`, `source_problems_enabled` | Alert switches: one per kind (fall in a day, rise in a day, fall over several days, below cost, above cost, guardrails, maturity dates, source-problem notice). All on to begin with; a switched-off kind does not appear on the Alerts page, the red dot, Home or the alert email. The levels (`rule_a_fall_pct`, `rule_a_rise_pct`, `rule_a_window_days`, `rule_a_window_fall_pct`, `rule_b_loss_pct`, `rule_b_gain_pct`, `maturity_alert_days`) sit beside them. Insights are separate (Settings > Insights) | Investments > Alerts > Alert settings | Per profile | Everyone in this profile |
| `investments_start_page` | Investments start page: Overview (default), Holdings, Transactions, Reports, Alerts or Catalogue. A page you have hidden falls back to the first page that is shown | Settings > Display > Start Screens | Per user | Only you |
| `home_metrics` | Home card figures: up to 3 per program (Case Law Diary, Fee Register, Investments) shown on that program's card on Home, in the order listed. Diary: Subjects, Items, Flagged, Items not flagged, Items per subject. Fees: Memos this year, Outstanding, Financial year, Memos issued, Payments recorded. Investments: Value, XIRR, Alerts, Invested, Gain (read from the cache only, so they show a dash until the Overview has been opened). More than 3 is refused; none ticked keeps the usual three (Subjects, Items, Flagged / Memos this year, Outstanding, Financial year / Value, XIRR, Alerts) | Settings > Display | Per user | Only you |
| `home_details` | Home page extras: any items of the Fee Register Dashboard (its boxes, Billed by month, Who owes the most, Recently billed matters) and of the Investments Overview (its boxes, the Over time table, Allocation) shown below the cards on Home, in catalogue order, for programs you can open. No limit. The Investments items are read from the cache only and show "Open the Overview once to fill this in" until the Overview has been opened; the value chart and insights are not offered. None ticked: nothing extra | Settings > Display | Per user | Only you |
| `can_see_active` | Can See Who Is Active (shows the Active Now and Earlier Today panel on Home; an Admin always sees it) | Users & Profiles > Users (edit, create) | Per user | Admin sets |
| `last_seen_at` | When the user was last seen (no more than once a minute; feeds the Active Now panel) | No page; written as you browse | Per user, automatic | Nobody |
| `last_diary_path` | The last page I viewed (used when the diary opening page is "The last page I viewed") | No page; written as you browse the diary | Per user, automatic | Only you |
| `deleted_at`, `deleted_by_name`, `was_active` | Bookkeeping for a deleted (trashed) user and Restore | Users & Profiles > Users (Trash, Restore) | Per user, automatic | Admin |

### 2.2 `accounts.Profile` (per profile)

| Field | Setting | Page and section | Stored | Who |
| --- | --- | --- | --- | --- |
| `program` | Which program the profile belongs to | Users & Profiles > Profiles (add) | Per profile | Admin sets |
| `name` | Profile name | Users & Profiles > Profiles (add, rename) | Per profile | Admin sets |
| `display_name` | Home Page Name (the profile's name on the Home page and in the browser tab) | Users & Profiles > Profiles (only place) | Per profile | Everyone in this profile |
| `header_name` | Header Name (a shorter name for the program header; pointing at it shows the Home Page Name; blank uses the Home Page Name) | Users & Profiles > Profiles (only place) | Per profile | Everyone in this profile |
| `reading_all_mode` | View whole subject (Yes means the whole Subject, No means only that Topic or Sub-topic) | Case Law Diary > Settings > Reading | Per profile | Everyone in this profile |
| `export_name` | Export file name (start of every exported Word file name) | Case Law Diary > Settings > Data (Editors only) | Per profile | Everyone in this profile |
| `deleted_at`, `deleted_by` | Bookkeeping for a deleted profile and Restore | Users & Profiles > Profiles (Trash, Restore) | Per profile, automatic | Admin |
| `created_at`, `updated_at` | Bookkeeping | None | Per profile, automatic | n/a |

Related, not fields of `Profile`:

| Model | Setting | Page and section | Stored | Who |
| --- | --- | --- | --- | --- |
| `accounts.ProfileMembership` (`role`, `suspended`) | Role (Admin, Editor, Reader or No access) of a user in a profile | Users & Profiles > Users (edit, create: one role picker per profile) | Per user per profile | Admin sets |
| `accounts.OfflineLink` (`enabled`, `token`, copy fields) | Offline link on and off, new link | Case Law Diary > Settings > Data > Manage the Offline link (Admin only) | Per profile | Everyone in this profile |

### 2.3 `accounts.SuiteName` (suite-wide)

One row per key (`key`, `display_name`). Nothing is per user or per profile.

| Row key | Setting | Page and section | Stored | Who |
| --- | --- | --- | --- | --- |
| `home` | Name of the Home page | Settings > Display > Names | Suite-wide | Everyone |
| `diary` | Name of the Case Law Diary | Settings > Display > Names | Suite-wide | Everyone |
| `fees` | Name of the Fee Register (field offered only while the program is switched on) | Settings > Display > Names | Suite-wide | Everyone |

## 3. Case Law Diary (`diary` app)

### 3.1 `diary.UserSettings` (per user, one row per user)

All shown on **Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens** (`profile_settings?tab=numbers` and `my_settings?tab=start`), tag **Only you**.

| Field | Setting | Page and section | Stored | Who |
| --- | --- | --- | --- | --- |
| `opening_page` | Opening page (Subjects, Global Search, The last page I viewed, A chosen Subject) | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens | Per user | Only you |
| `opening_subject` | Subject to open (used only when the opening page is A chosen Subject) | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens | Per user | Only you |
| `topic_format` | Number format of Topics | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens > Number formats > Headings | Per user | Only you |
| `subtopic_format` | Number format of Sub-topics | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens > Number formats > Headings | Per user | Only you |
| `section_format` | Number format of Sections | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens > Number formats > Sections and Items | Per user | Only you |
| `item_format` | Number format of Items | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens > Number formats > Sections and Items | Per user | Only you |
| `multi_citation_format` | Number format of the citations of an Item with several, when they follow its text in a line (Citations in a line) | Settings > Case Law Diary > My Number Formats > Items with several citations | Per user | Only you |
| `multi_citation_lines_format` | The same, when each citation is on its own line (Citations on separate lines; migration `diary/0025` starts it as a copy of `multi_citation_format`). Which one applies depends on the Item's own layout (`Item.citation_layout`) | Settings > Case Law Diary > My Number Formats > Items with several citations | Per user | Only you |
| `export_date_format` | Date in Word file names (and on the front page) | Settings > Case Law Diary > My Number Formats / Settings > Display > Start Screens | Per user | Only you |

### 3.2 Case Law Diary > Settings (the tab that holds the per-profile settings)

Sections Reading and Data (`profile_settings?tab=reading|data`). Editors and Admins change them; Readers see values
as text and have no Save buttons (a Reader POST gets 403).

| Section | Setting | Stored in | Stored | Who |
| --- | --- | --- | --- | --- |
| Reading | View whole subject | `Profile.reading_all_mode` | Per profile | Everyone in this profile |
| Reading | Hyperlinks on citations (tick box, no Save) | `localStorage` `quill.links` | This browser | Only you |
| Data | Export file name | `Profile.export_name` (saved by `export_settings`, Editors only) | Per profile | Everyone in this profile |
| Data | Word export (link to the Export page) | No setting | n/a | n/a |
| Data | Import from Word (link, Admin only) | No setting | n/a | n/a |
| Data | Offline link (link to manage it, Admin only) | `OfflineLink` | Per profile | Everyone in this profile |

## 4. Fee Register (`fees` app)

### 4.1 `fees.FeesSettings` (per profile, one row per profile)

Changed on **Fee Register > Settings** (`fees_settings?tab=<section>`), each section with its own Save. Everything
below is tagged **Everyone in this profile**. Readers see the page read-only (a Reader POST gets 403). The exceptions
are noted: Opening page and Items per page are personal only (section 4.2).

| Field | Setting | Section | Stored | Who |
| --- | --- | --- | --- | --- |
| `default_fees_per_appearance` | Fees / appearance (default fee) | Memos > Default fees | Per profile | Everyone in this profile |
| `default_fees_per_conference` | Fees / conference | Memos > Default fees | Per profile | Everyone in this profile |
| `default_fees_misc_drafting` | Misc / draft | Memos > Default fees | Per profile | Everyone in this profile |
| `default_lines_enabled` | Not a setting any more: no screen shows it. It stays only because the desktop backup file still has the column (a restore reads it, the Excel backup writes it) | None | Per profile, automatic | n/a |
| `draft_memos_enabled` | Draft memos: on (default) lets a memo be saved as a draft and shows the Memos and Draft Memos tabs; off hides the tabs and the Save as Draft button and sends the Drafts address back to Memos. Refused while the profile has a draft memo. Not in the Excel backup file (the site backup carries it) | Memos > Draft memos | Per profile | Everyone in this profile |
| `hide_matter_name` | Remove Name from the matter form (default off). A matter saved with no name is named "Plaintiff v. Defendant" (the name is worked out when saved, and follows the party names while the Name box is removed). Not in the Excel backup file (the site backup carries it) | Memos > Matter form | Per profile | Everyone in this profile |
| `hide_matter_short_name` | Remove Short name from the matter form (default off). Saved short names are kept and still used on exports. Not in the Excel backup file (the site backup carries it) | Memos > Matter form | Per profile | Everyone in this profile |
| `default_court_name` | Caption (default court name) | Memos > Memo text defaults | Per profile | Everyone in this profile |
| `memo_default_name` | Name on memos | Memos > Memo text defaults | Per profile | Everyone in this profile |
| `memo_default_designation` | Designation | Memos > Memo text defaults | Per profile | Everyone in this profile |
| `memo_default_pan` | PAN | Memos > Memo text defaults | Per profile | Everyone in this profile |
| `plaintiff_types` | Plaintiff types | Memos > Party types | Per profile | Everyone in this profile |
| `defendant_types` | Defendant types | Memos > Party types | Per profile | Everyone in this profile |
| `memo_default_address` | Address | Memos > Memo text defaults | Per profile | Everyone in this profile |
| `memo_default_bank_details` | Bank details | Memos > Memo text defaults | Per profile | Everyone in this profile |
| `memo_signature_default` | Add the signature to new memos (offered only when a signature image is uploaded) | Memos | Per profile | Everyone in this profile |
| `default_tds_rate` | Default TDS rate (%) | Payments | Per profile | Everyone in this profile |
| `default_payment_amount` | Prefill amount received | Payments | Per profile | Everyone in this profile |
| `payment_memo_order` | Memos on the payment form: Newest first (default) or Oldest first, by Memo No. | Payments | Per profile | Everyone in this profile |
| `working_today_elapsed` | Count today as elapsed: for a month whose working days are ticked on the Working Days calendar, whether today is one of the days gone by (default on) | Dashboard, bottom (Working days) | Per profile | Everyone in this profile |
| `default_bank_account` | Bank account on a new payment (None, or one of the profile's bank accounts; only shown while Show bank is on; cleared if the account is removed; the Excel backup carries it by name) | Payments | Per profile | Everyone in this profile |
| `default_payment_mode` | Mode on a new payment (None, or one of the Modes of payment) | Payments | Per profile | Everyone in this profile |
| `overdue_days` | Overdue after (days) | Payments | Per profile | Everyone in this profile. At 0, overdue is off: no "View Overdue Memos Only" filter, Overdue legend key or Amount Overdue dashboard box shows anywhere |
| `written_off_enabled` | Written off memos (off: no Write Off or Remove The Write-off button, no "Include Written Off Memos" tick, no Written Off legend key, dashboard box or Year End line; a memo written off before counts as unpaid and outstanding again. Nothing is deleted: turn it on to see the write-offs again) | Payments | Per profile | Everyone in this profile |
| `hide_payment_when_paid` | Hide the payment box when a memo is paid | Payments | Per profile | Everyone in this profile |
| `show_status_dots` | Show status markers | Payments | Per profile | Everyone in this profile |
| `show_bank` | Show bank (off: no Bank filter or column on Feebook, no Bank account box on a payment, no Bank column in the Feebook export, no Bank accounts list; recorded banks are kept) | Payments | Per profile | Everyone in this profile |
| `email_method` | Email buttons: **Email draft only** (default) opens a mail draft; **Email draft and PDF** first downloads the memo's PDF (to attach by hand), then opens the draft. A draft memo has no PDF, so it only opens the draft. Not in the Excel backup file (the site backup carries it) | Email | Per profile | Everyone in this profile |
| `email_recipients` | Who the buttons are for: Partner and Contact (each one with an email address; default), or Contact only when the matter has both (a matter with only a Partner still gets the Partner's button). Not in the Excel backup file (the site backup carries it) | Email | Per profile | Everyone in this profile |
| `email_subject` | Subject of the email, one line, at most 200 characters; tags `{nickname}`, `{matter}`, `{memo_number}`. Not in the Excel backup file (the site backup carries it) | Email | Per profile | Everyone in this profile |
| `email_body` | Body of the email, plain text, at most 1200 characters (mail programs cut a longer link); same tags. Not in the Excel backup file (the site backup carries it) | Email | Per profile | Everyone in this profile |
| `export_owner_name` | Owner name in file names | Word documents | Per profile | Everyone in this profile |
| `memo_filename_pattern` | File name pattern of every Word memo | Word documents | Per profile | Everyone in this profile |
| `initial_financial_year` | Statistics start year | Years and statistics | Per profile | Everyone in this profile |
| `memos_start_year` | Memos start year | Years and statistics | Per profile | Everyone in this profile |
| `memos_default_all_years` | Memos page opens on All Years (default off: the current year, or the latest year that has memos). Applies to Memos and Draft Memos. Not in the Excel backup file (the site backup carries it) | Years and statistics | Per profile | Everyone in this profile |
| `feebook_start_year` | Feebook start year | Years and statistics | Per profile | Everyone in this profile |
| `User.statistics_enabled` | Statistics and Dashboard on or off, one switch for both pages and the Dashboard figures (off: neither is in the header or Home; the Dashboard address and an Opening page of Dashboard open Memos). Moved from the profile to the user (owner round 2026-11); `FeesSettings.statistics_enabled` is no longer read | Settings > Fee Register > Display | Only you | You |
| `dashboard_kpis` | Dashboard boxes: which boxes the Dashboard shows, and in what order (moved from the Dashboard's Customise panel, owner round 2026-12) | Settings > Fee Register > Years And Statistics > Dashboard boxes (Editors) | Per profile | Everyone in this profile |
| `money_unit` | Figures (full, thousands, lacs, crores) | Display | Per profile | Everyone in this profile |
| `list_default_filter` | Firms and matters: show by default (All or Active only) | Display | Per profile | Everyone in this profile |
| `money_suffix_thousands`, `money_suffix_lac`, `money_suffix_crore` | Not shown any more: each person chooses the letters on Settings > Display > My Display (see `short_thousands` in section 2.1). The columns stay only for the Excel backup file | None | Per profile, automatic | n/a |
| `data_version` | Counter that invalidates the statistics cache | None; automatic | Per profile | n/a |
| `profile`, `created_at`, `updated_at` | Owner and bookkeeping | None | Per profile | n/a |

The addresses the Email buttons write to are not settings but data: a Partner's **nickname** and **email** (`Group.nickname`,
`Group.email`, on the Partner's page under Edit Partner) and a matter's **Contact nickname** and **Contact email**
(`Matter.contact_nickname`, `Matter.contact_email`, on the matter form). All four are optional and are carried by the site
backup, not by the Excel backup file (that file keeps the desktop layout, so an Excel restore leaves them blank).

Related per-profile items on the same page: Bank accounts (`BankAccount`, section Payments), the Word template and
signature image (`WordTemplate`, section Word documents), Edit Statistics (`PeriodAdjustment`, Years and statistics), and the
Excel backup download (Data). Data also holds restore, import and Clear All Data, **Admin only**,
in a red box. The Excel backup carries the profile values above (the WebSettings sheet), so `FeesSettings` fields
and that sheet stay in step.

### 4.2 `fees.FeesUserPrefs` (per user and profile)

One row per (profile, user, key), a JSON `data` object. Interface state, not fee data, so saving one never changes
`data_version`. A Reader may save their own.

| Key | Setting | Page and section | Stored | Who |
| --- | --- | --- | --- | --- |
| `settings` | `{"default_tab", "items_per_page"}`: your Opening page and Items per page. Resolution: your value, else Memos and 50. Clearing a box removes your value | Settings > Fee Register > Display / Settings > Display > Start Screens | Per user per profile | Only you |
| `stats-metrics` | `{"visible": [metric keys]}`: the rows of the Statistics > Standard table you chose to see (for example `num_appearances`, `amount_billed`). Resolution: your list, else every metric. Saving with none ticked removes your value | Statistics > Standard > Metrics | Per user per profile | Only you |
| `col-widths:<table-id>` (for example `col-widths:memos`) | Column widths in pixels (40 to 1200, at most 60 columns) | Drag a column edge on a Fee Register table | Per user per profile | Only you |

The `settings` and `stats-metrics` keys cannot be written through the column-width endpoint (it accepts only `col-widths:` keys); the Metrics box posts to `fees_statistics_metrics`, open to any Fee Register role because it is only your own display choice.

**Where column widths are stored (every table is resizable).** One shared script, `static/js/resizable-columns.js`, draws the drag handles on every table that has a `data-table-id` (drag, or focus a handle and use the Left and Right arrow keys; double-click returns that column to its natural width). What differs is only where the numbers are kept:

| Part | Stored | Why |
| --- | --- | --- |
| Fee Register tables | On the server, per user per profile (`col-widths:<table-id>` above), with `quill.fees.widths.<id>` in the browser as a fallback | The Fee Register is per profile and per user, and you use it from several machines |
| Home, Settings, Admin (Users, Profiles, Backups), the diary (History, My edits, conflicts, Clear preview) | In this browser only (`quill.cols.<id>` in section 5) | Admin and diary tables are layout preferences of one screen; no server table or migration is needed, and the keys the diary and Backups already used keep working |

Sorting Users & Profiles > Users and Profiles is not a stored setting: it is the `?sort=` part of the address (`?sort=name`, `?sort=-name`), so a sorted view can be bookmarked.

## 5. Settings kept in the browser (localStorage)

Per browser and device, never on the server, never shared. Clearing site data resets them.

| Key | Setting | Where you change it | Who |
| --- | --- | --- | --- |
| `quill.links` | Links on or off (the "Hyperlinks on citations" tick box switches citation Links; value `on` or `off`) | Settings > Case Law Diary > Reading, "Hyperlinks on citations" tick box (takes effect at once, no Save) | This browser |
| `quill.cols.<id>` | Column widths of every table outside the Fee Register (Admin Users, Profiles and Backups, the diary's History and the rest; the key is the table's `data-table-id`; a list of pixel widths, one per heading; Reset Column Widths button) | Drag a column edge | This browser |
| `quill.fees.widths.<id>` | Fee Register column widths, a fallback copy if saving to the server fails | Drag a column edge | This browser |
| `quill.fees.hide.<key>` | Fee Register hidden columns | Columns menu above a table | This browser |
| `quill.panelwidth` | Width of the Contents side panel | Drag the panel edge | This browser |
| `quill.nav` | The page history behind the Back and Forward buttons (up to 50 pages) | Automatic | This browser |
| `quill.search.toggles`, `quill.search.group`, `quill.search.history.*` | Search ticks (History, Group by Subject, Citations, Flags, Headers) and recent searches | Search page | This browser |
| `quill.places`, `quill.keep` | Page position kept while a page reloads (expires after 10 minutes) | Automatic | This browser |

## 6. Server settings (environment, not changeable in the app)

Read in `config/settings.py` unless noted. Values below are the defaults.

| Variable | Meaning | Default | Who |
| --- | --- | --- | --- |
| `BACKUP_KEEP_COUNT` | Only the newest N backups are kept, of every kind. Never below 1 | 30 | Server |
| `BACKUP_STALE_HOURS` | Hours after which the "backup is stale" warning shows | 36 | Server |
| `DB_DISK_LIMIT_MB` | Size of the database disk in MB (the `diskSizeGB` in `render.yaml` times 1024). Only Settings > Backup > Storage Used reads it, to show free space; 0 or unset hides free space | 0 (`render.yaml`: 1024) | Server |
| `FEES_ENABLED` | `1` switches the Fee Register on. When unset it is on only for DEBUG, `DJANGO_ALLOW_SQLITE` or tests | Off in production | Server |
| `REMEMBER_ME_DAYS` | Length of a "Remember me" sign-in | 30 | Server |
| `PASSWORD_RESET_TIMEOUT` | Seconds a password reset link works | 3600 | Server |
| `PROFILE_RETENTION_DAYS`, `USER_RETENTION_DAYS`, `HISTORY_RETENTION_DAYS` | Days before deleted profiles, deleted users and old history are purged (each at least 1). History here is the edit history of the diary, the Fee Register (`fees.FeesHistory`) and Investments (`investments.InvestmentHistory`) (D248) | 30 | Server |
| `MAX_BACKUP_UPLOAD_MB` | Largest backup file accepted for restore | 30 | Server |
| `OFFSITE_BACKUP_RETENTION_DAYS` | Days off-site copies are kept (at least 30) | 90 | Server |
| `OFFSITE_BACKUP_ENDPOINT`, `_BUCKET`, `_ACCESS_KEY_ID`, `_SECRET_ACCESS_KEY`, `_REGION`, `_PREFIX` | Optional off-site copy of backups; off until configured (`backups/storage.py`) | Unset | Server |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_SSL`, `EMAIL_USE_TLS`, `EMAIL_TIMEOUT`, `DEFAULT_FROM_EMAIL` | Outgoing mail for password resets and emailed backups | Unset (port 587, TLS) | Server |
| `SITE_NAME` | Default name of the whole website (emails: From name, subjects, password reset; browser tab of shared pages). Admins > Appearance > **Site name** overrides it; "Case Law Diary" is only the diary program | Madon.co.in | Server |
| `EMAIL_BACKUP_MAX_MB` | Starting size limit for split backup emails (then set on Settings > Backup > Email backups) | 15 | Server |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOW_SQLITE`, `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `RENDER_EXTERNAL_HOSTNAME`, `DATABASE_URL` | Core Django and hosting settings | Required in production | Server |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD` | First Admin, read by `create_first_admin` | Unset | Server |
| `FEES_USER_PASSWORD` | Password read by `create_fees_user` | Unset | Server |

Never put real values for secrets in the repository.

The email backup schedule is one more suite-wide group, not an environment value: `mailer.EmailBackupSchedule`
(`enabled`, `recipients`, for each of `data`, `word`, `html`, `excel` an `_enabled`, `_frequency`, `_weekday`,
`_day_of_month` and `_last_sent_at`, then `include_review`, `split_emails`, `max_attachment_mb`, the send log and
`owner`, the Admin whose My settings formats the emailed Word and HTML files use). It is changed on **Settings > Backup > Email
backups** (Admin only) and applies to **Everyone**.

## 7. Routes moved or redirected

| URL name | Before | Now |
| --- | --- | --- |
| `my_edits` | My edits page | Permanent redirect (301, query kept) to `diary_history` (`/caselaw/history/`). The page is History in the diary menu |
| `diary_history`, `fees_history`, `investments_history` | History tab of each program | `/caselaw/history/` (`?mine=1` for My edits only), `/fees/history/`, `/investments/history/`. Last 100 actions in the open profile with the user who made them. Any role may read; Restore is Editor-only. No setting controls them |
| `backup_email` | Email Backups page | GET redirects (302) to `backup_list?tab=email`. Its POST still saves, sends and tests the schedule |
| `export_settings` | Export file name and date, any member | POST only; Editors only; saves the export file name and redirects to `profile_settings?tab=data`. The date format moved to Case Law Diary > Settings > My Number Formats. It still accepts `export_date_format` from old clients (blank leaves it) |
| `profile_settings` | Redirect to My settings | The Case Law Diary Settings tab (`?tab=reading`, `numbers` or `data`); POST saves Reading, Editors and Admins only |
| `my_settings` | One page with sections Account, Display, Case Law Diary, Fee Register | Three pages, `?tab=account` (default), `display`, `start`. A GET of `?tab=diary`, `numbers`, `fees` or `investments` redirects to that program's Settings page. A POST names the section it saves (`account`, `display`, `start`, `diary`, `fees`, `investments`); the program sections are shown on the program's page but saved here. A POST naming no tab keeps the old save-everything behaviour |
| `user_list`, `profile_list`, `admin_profile_access`, `settings`, `backup_list` | The Admins group | Same routes, now pages of the Users & Profiles, Display (`settings` is its Names page) and Backup tabs. The Admins header item is gone |
| `investments_admin_catalogue`, `investments_admin_prices`, `investments_admin_upload`, `investments_admin_price_history` | `/investments/settings/catalogue/` and so on | `/investments/catalogue/`, `.../catalogue/price-sources/`, `.../catalogue/price-upload/`, `.../catalogue/price-history/`. The old addresses answer 308 and keep the query |
| `backup_list` | Backups only | Two sections: Saved backups, and Email backups (`?tab=email`) |
| `fees_settings` | Tabs | Sections `?tab=memos|payments|word|years|display|data`; a POST honours the posted tab |
| `import_word` | Admin > Import tab | Same route, now linked from Case Law Diary > Settings > Data (Admin only) |
| Admin Page Names | Page Names | Called Names, a page of the Display tab (same route `settings`) |

## 9. Redundant, unused or overlapping settings (owner round 2026-11)

The owner accepted the suggested clean-up ("Go with your suggestions for the redundant settings and options"). This section records what was done. Old backups (JSON and Excel) that carry a removed key still restore; the key is ignored or mapped as noted.

**Removed**

| Removed | What happens now |
| --- | --- |
| `diary.UserSettings.export_custom_name`, `time_zone` (diary 0024) | Exports always use India time and the program name; nothing to set |
| `Profile.reading_all_default` (accounts 0035) | Profiles on the "remember" mode with the box unticked were made `always_off`; the rest stay on "remember". "Remember" stays as a choice; a browser with no remembered view gets the whole Subject. Old JSON backups are converted the same way |
| `FeesSettings.default_additional_details_left`, `default_additional_details_right` (fees 0007) | Never used by the memo form. The Excel backup still writes the two desktop columns, empty; restore ignores them |
| `FeesSettings.default_tab`, `items_per_page` (fees 0008) | Opening page and Items per page are personal only (`FeesUserPrefs`). The migration copied each profile's non-standard value to members with no value of their own |
| `FeesSettings.dashboard_enabled`, `dashboard_kpis_enabled` (fees 0008) | Merged into `statistics_enabled` (on only if all three were on) |
| `InvestmentSettings.hidden_pages` and the Investments Pages tab (investments 0021) | Hiding a page is no longer offered |
| `landing_program` and `colour_theme` on the Admin user form | The model fields stay; users set them on Start Screens and Display |
| Editing `display_name` and `header_name` on Case Law Diary > Settings > Reading | Only Users & Profiles > Profiles edits them |

Removed in an earlier round: `User.header_style` and `User.show_home_button` (migration 0033), and the Investments **Starting number display** that appeared on both Settings > General and Settings > Display (now only on Display).

**Kept, with the reason**

| Setting | Why it stays |
| --- | --- |
| `Profile.display_name` and `header_name` | Different jobs: the full Home page name and a shorter header name (which falls back to the first). One edit place each |
| `Profile.export_name` | Edited on the Export page; used in file names |
| `FeesSettings.show_status_dots`, `hide_payment_when_paid` | They do different things (the status legend strip; the Payment button on paid memos), so they do not overlap |
| `Profile.reading_all_mode` choice "remember" | Still the default and used by many profiles |

## 8a. Find a setting (search within Settings)

Every settings page shows a **Find a setting** box at the right of the Settings tab strip. It opens `/settings/find/` (`settings_search`, any signed-in user), which lists every setting the user may see (one row each: name, what it does, where it is, who it affects, a link to its page), grouped by tab, and narrows as you type (`static/js/settings-find.js`; without JavaScript the box submits `?q=` and the server filters). An Admin also sees the server settings (environment variables) at the end. The list is the hand-kept table in `accounts/settings_catalogue.py`; **when you add, rename or remove a setting, change that table too**, and every `url_name` in it must be a real URL name.

## 8. How this was checked

Each row was compared by search with: the field lists of `accounts/models.py`, `diary/models.py`, `fees/models.py`
and `mailer/models.py`; the `fields` of `accounts/forms.py`, `diary/forms.py`, `fees/forms.py` and `mailer/forms.py`;
`templates/accounts/my_settings.html`, `my_display.html`, `my_start.html`, `templates/diary/settings.html`, `templates/fees/settings.html`;
`accounts/suite.py`; `fees/services/prefs.py`; the `localStorage` calls in `static/js`; `config/settings.py`; and the
route table in `*/urls.py`. Rendering and the Django tests were not run in the sandbox that wrote this file; CI runs
them.

Note: the filters on Memos, Drafts and Feebook are not saved settings. Only the Financial Year stays on the bar; Firm, Partner, Matter, Client, Bank, Unpaid Only and Unaccounted Only are in the window opened by View Filters, and Reset Filters opens the page with no filters at all. With no `fy` in the link the three lists open on the current year if it has rows, else the newest year with rows, else All years.

## Corporate actions: log automatically or approve (Settings > Investments > General)

`InvestmentSettings.corporate_auto` (JSON, per profile, everyone in the profile) holds one choice for each of **Dividends**, **Stock splits**,
**Bonus shares**, **Demergers** and **Other corporate actions**: **Ask me to approve** (the default, how it always worked) or **Log automatically**.

- Splits and bonuses: when one is recorded (found by a price update, or entered), when the profile makes a purchase that puts the action after its
  first purchase, and when the choice is saved, the profile's response is set to applied with the program adding the units. Nothing to click.
- Demergers and other actions: applied automatically too, but a demerger with no new company or cost percentage stays pending, and so does
  any action whose applying would leave a later sale without its units. Applying a demerger (by hand or automatically) also enters the new
  company's shares for you, from the ratio, at a cost of 0, for each portfolio and broker that held the parent; editing the demerger on the
  Corporate actions page (Edit) replaces the ones the program made. A cost percentage of 0 is allowed. "The new shares keep the parent shares'
  purchase dates" is off unless switched on for that action.
- Dividends: for each portfolio and broker that held units the day before the ex-date, a dividend dated the ex-date for units x amount per unit
  is added (note "Logged automatically ..."), for reports in the last 60 days only, once per reported dividend (a deleted one is not added again),
  not where a dividend was already recorded around then, and not for foreign investments. They are ordinary dividends: edit or delete them.
  With the choice on Ask, reported dividends stay suggestions and reminders.
- Actions the profile marked not applicable are never changed.

## Alternative investment interest and manual values

An alternative investment can carry an interest rate and an interest type (add investment form). Simple interest values each lot as `cost * (1 + rate * days / 365)`; compound interest (the default, the earlier behaviour) as `cost * (1 + rate) ^ (days / 365)`, each lot growing from its date. A value saved on the investment page (Save value) corrects the value on that date. With a rate set, the latest manual value on or before the date becomes a new base that keeps growing at the rate from its date, and lots bought after it earn interest from their own dates. Without a rate the latest value is used (held or averaged between entries, per Settings); with a rate set the held or averaged choice does not apply, because the value grows at the rate from the latest entry. Before the first manual value the interest applies to every lot. The rate, type and maturity date are set when the investment is added and can be changed later in Your details on the investment page (alternative investments only; an Editor may). Each change is written to the permanent catalogue history and the figures are refreshed. Holdings, the value chart and XIRR share one helper (`investments/valuation.py`, `alt_or_interest_value`).

## Searching the NSE and AMFI lists when adding an investment

The Add investment page (Admins and Editors alike) searches two stored lists as you type: NSE's list of listed equities (`NseSecurity`, from `EQUITY_L.csv`) and AMFI's scheme list (`AmfiScheme`, from `NAVAll.txt`). Both are shared, not backed up, and refreshed at most once a week by the nightly price job; a failed refresh is listed on Price sources and never stops the job. If a list is empty when someone searches, it is fetched once then. Choosing a result fills the name, code (NSE: `SYMBOL.NS`; AMFI: the scheme code) and ISIN, and saving stores only that investment. An investment already in the catalogue is offered instead of a copy. Without JavaScript the plain Search button still works.

**Switch (Settings > Investments > General, Admin only, site-wide).** "Search the NSE and AMFI lists when adding an investment" is on by default. It is stored once for the whole site in the `SourceSetting` row `lookup` (`fetch_mode` `off` when switched off; no row means on), read through `instrument_search.lookup_enabled()`. Off: the Buy and Opening balance Investment box (Held off) searches only investments already in Quill, the Add investment page shows no picker (plain Search and manual entry remain), `holdings/add/search/` answers 403 "Lookup is switched off", the nightly job does not download the NSE list or the AMFI scheme list, and the first-search download does not happen. AMFI NAV price fetching for funds is a separate fetch and is unaffected. Who: Admin.

**List status and Refresh lists now (same place, Admin only).** Under the switch, a small table shows for the NSE and AMFI lists the number of entries, when each was last refreshed and the last error (kept for 30 days, cleared by a successful refresh). "Refresh lists now" clears the 15-minute retry pause after a failed first-search download, then downloads both lists at once (each download has its own 60 second timeout) and shows a toast per list. It does nothing while the lookup is switched off. A non-Admin cannot see or use it. Who: Admin.

The NSE address is the environment setting `INVESTMENTS_NSE_LIST_URL` (default `https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv`); the AMFI address is `INVESTMENTS_AMFI_URL`.

## Data source formats (Catalogue > Price sources > Data source formats, Admin only, site-wide)

How the program reads each external file or answer is data, not code, so an Admin can follow a change an exchange or service makes without waiting for a release. The page lists every source with its last run and whether the last read failed, and each has an edit page with **Save**, **Reset to default** and **Test this format**. Stored in `DataSourceFormat` (one row per source, only the keys that differ from the built-in format; investments 0027). Sources: NSE bhavcopy (`nse_eq`), BSE bhavcopy (`bse_eq`), NSE index closes (`nse_idx`), AMFI NAVAll.txt (`amfi`), mfapi.in (`mfapi`), NSE EQUITY_L.csv (`nse_list`), Yahoo (`yahoo`), the price history upload (`price_import`) and the statement and holdings import (`statement_import`).

**What can be changed.** The address (with the placeholders `{yyyy} {yy} {mm} {dd} {ymd} {dmy} {MON} {Mon}` for the date, and for one source `{code}`, `{symbol}`, `{exchange}`, `{start}`, `{key}`, `{p1}`, `{p2}`, `{q}`; any other braces are refused); the delimiter (one character, or `\t` for a tab); the header row (0 is the first line); for each column the list of heading names it may have (comma-separated; the first name found wins; case, extra spaces, underscores and a byte-order mark are ignored); AMFI's field positions (a negative number counts from the end of the line); date formats (`%Y-%m-%d`, `%d-%b-%Y` and the like); the NSE series kept; and for JSON answers the dotted path to each field (a number is a list position, for example `indicators.quote.0.close`). The address set in the environment (`INVESTMENTS_AMFI_URL`, `INVESTMENTS_NSE_LIST_URL`, `INVESTMENTS_BHAV_*`) still applies until an Admin saves an address here, which then wins.

**Which hosts.** An address must use the source's built-in host (a different path on it is fine). Another host needs the server owner to list it in the environment setting `INVESTMENTS_EXTRA_SOURCE_HOSTS` (comma-separated); an Admin page cannot change it. The server never fetches an address that is, or resolves to, a private, loopback or link-local network, nor follows a redirect to one.

**What cannot.** A new file structure (nested, binary or several sheets), a different way of signing in, Yahoo's split and dividend events, and anything that would run code. Values are checked on saving: unknown settings, wrong types, over-long text, addresses that are not `http://` or `https://`, and unlisted placeholders are refused.

**Test this format** reads a sample with the values as typed (saved or not) and shows the first rows or the error. The sample is an uploaded file, or a download through the program's own HTTP client with the date and symbol filled in and an 8 MB cap (bhavcopy tries up to four earlier weekdays). Nothing is stored: no price, no list and no run record.

**A failed read is never silent.** If a file has none of the expected columns, or none of its rows can be read, the fetch records the failure on the source's run (Price sources > Recent runs) and the Alerts page shows a notice, with a link for an Admin to the format, until a later run reads the file. A scheme or share that is simply absent from a good file is not a format problem and is reported as before. The two import columns lists are used by the Upload price history page and the statement import; a file with renamed headings is accepted once the names are added, and a refused file says which columns it lacked and which headings it had.

## Price history pruning (Investments > Settings > Price history, Admin only, site-wide)

Stored in `PriceHistorySettings` (one row, suite-wide because prices are shared; investments 0003, defaults changed by 0029). **Pruning is automatic and on by default**: `prune_live` and `prune_archive` default on and `years_kept` defaults to 5. Each night, after a good backup (`prune_prices` is the last link of the cron chain), daily prices older than `years_kept` years are thinned to the last stored trading day of each month, for every investment and index. Pinned prices are never removed, and an investment with a missing required pin is left alone. An Admin can change the years (minimum 2) or switch pruning off on that page; no archive download or tick is needed to turn it on. Prices are fetched for the whole available history from the earliest purchase (not limited to 10 years); the old part is then thinned by the nightly step.

## Portfolio owner name removed

`Portfolio.owner_name` (the "Owner" box on Settings > General > Portfolios) was removed (investments 0034). It was only stored and shown on that page; no calculation, filter, report, export, alert, search, history entry or backup logic used it. Old JSON backups that carry `owner_name` still restore: the key is dropped on restore (`backups.services._drop_removed_portfolio_owner`). The Fee Register's `export_owner_name` is a different setting and is unchanged.

## Stop the Index line at 0 (Settings > Investments > General)

`InvestmentSettings.index_line_floor_zero` (per profile, everyone in the profile; default off). The Index line on the Overview, Holdings and
investment charts ("Same money in the index") buys index units with each purchase and sells them with each sale. When the sales add up to more
than was put in, that line goes below 0. On, the line stops at 0 and a later purchase starts it again from 0. Off (the default) keeps the
figures as they always were. Index XIRR and Alpha are not affected: they always use the real cash flows.

## Capital Gains and Other income

Every investment has a **Capital Gains** tick box (`Instrument.capital_gains`), on when an investment is added. Untick it and the profit or loss on a sale is reported as **Other income** (Annual Report, Total income summary, report emails, Excel exports) instead of short or long term capital gains; this is a record-keeping aid, the CA decides. It replaces the old "Taxed as Interest" box, which meant the opposite: investments 0043 turned an old "on" into Capital Gains off and an old "off" into on. A backup made before that still restores, with the old flag turned the same way. The report-email placeholders `{{interest_income}}` and `{{fy_interest_income}}` keep their names and now carry Other income.

## Fee lines on in a new memo removed (owner round 2026-11)

The Appearances, Conferences and Drafts / Misc tick boxes on the memo form (added by `static/js/fees/memo-form.js`) and the three settings that chose which of them a new memo started with (`FeesSettings.default_line_appearances`, `default_line_conferences`, `default_line_misc`, Settings > Fee Register > Memos > Fee lines on in a new memo) are gone (fees migration 0021). Every fee line is always on the form; a count of 0 means the line is not used. The `WebSettings` sheet of the Excel backup no longer writes the three keys, and a restore of an older file ignores them. `default_lines_enabled` stays for the desktop file only.
