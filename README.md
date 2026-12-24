# Quill

A private website for one chambers, with three programs behind one login:

- **Case Law Diary**: Subjects, Topics, Sub-topics, Sections and Items with their citations, Notes and cross-references, Flags, search, Word export and an Offline copy.
- **Fee Register**: firms, matters, memos and payments, outstanding amounts, statistics and the memo as a Word or PDF document.
- **Investments**: holdings, transactions, prices, corporate actions, alerts and reports.

Each program keeps its data in **profiles** (separate data spaces, such as "Main" and "Junior"). People are given Editor or Reader access per profile; Admins manage users, profiles, settings and backups. Backups run every night and before any update, restore or import.

It is a Django 5.1 app on PostgreSQL, hosted on Render (`render.yaml`).

## Run it on your computer

Python 3.12 (3.11 also works).

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1                 # developer mode, with a throwaway SQLite database
python manage.py migrate
DJANGO_SUPERUSER_USERNAME=me DJANGO_SUPERUSER_PASSWORD='a long password' python manage.py create_first_admin
python manage.py runserver
```

`python manage.py make_screenshot_data` fills the database with sample data in every program.

## Checks

These are what CI runs (`.github/workflows/ci.yml`) on every push:

```
ruff check .                                         # rules in pyproject.toml
python manage.py check
python manage.py makemigrations --check --dry-run    # should report no changes
DJANGO_ALLOW_SQLITE=1 python manage.py test
```

The `Screenshots` workflow photographs the main pages at phone and desktop widths; download them from the run's Artifacts (`docs/UI-AUDIT.md`).

## Deploy

Render builds with `build.sh` and runs `python manage.py migrate_with_backup` before each new version goes live (a safety backup first if the database changes). The nightly job is `python manage.py nightly`, which runs every scheduled step in order and ends with a summary (`backups/management/commands/nightly.py`).

First-time setup, the first Admin account, environment variables and the restore rehearsal are in `docs/HOSTING_AND_DEPLOY.md` and `docs/FEATURES_AND_HISTORY.md` ("First-time setup on Render").

## Where things are documented

| Document | What is in it |
|---|---|
| `docs/MAINTENANCE.md` | The owner's guide: routine checks, what to do when something goes wrong, moving Render projects |
| `docs/HOSTING_AND_DEPLOY.md` | Hosting, cost, deploying and rolling back |
| `docs/SETTINGS.md` | Every setting: where it is changed and whom it affects (the in-site **Find a setting** box uses `accounts/settings_catalogue.py`) |
| `docs/DESIGN.md` | Design decisions, numbered (D1, D2, ...) |
| `docs/FEATURES_AND_HISTORY.md` | What each round added, and how the Case Law Diary's reading and editing work |
| `docs/EMAIL.md`, `docs/FEES_PDF_EXPORT.md`, `docs/PRICE_HELPER.md` | Email, memo PDFs through Microsoft 365, the price helper |

The site's own **Help** page (`/help/`) explains everyday use in plain words.
