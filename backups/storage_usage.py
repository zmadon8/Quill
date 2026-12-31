"""What uses the database's disk space, worked out only when an Admin asks (Backups > Storage Used).

Read-only. It reads sizes and row counts, never the contents of any diary, fee, investment or backup record.

The database is split into four parts that always add up to its total size:

* **Backups**: the table that holds every saved backup file.
* **Profiles**: one figure per profile (diary, Fee Register, Investments), from the profile-scoped tables in
  ``backups.registry.PROGRAM_PROFILE_MODELS``, so a new profile-scoped model is counted without any change here.
* **System**: every other table (users, settings, logins, sessions, logs, shared records), plus empty profile tables.
* **Other**: what PostgreSQL itself keeps (its catalog) and anything not in a table.

Two views break the "program itself" part down further: the investment price data by investment (``_investments``), and the
tables left behind by the removed Journal, which are named as such.

PostgreSQL only reports sizes per table, not per profile. A profile's figure is therefore an estimate: each table's real size
(table + indexes + out-of-line data) is shared among the profiles in proportion to the size of their rows
(``pg_column_size``). The database total and the backups total are exact. On other databases (tests, local use) only row
counts are available.
"""
import csv
import io

from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.models import Max, Min
from django.utils import timezone

from accounts import legacy_journal

from . import registry
from .models import BACKUP_KINDS, BackupFile

#: The bar turns to a warning at this share of the disk.
WARN_PERCENT = 80
#: Dead rows (deleted or replaced rows not yet cleaned up) above which the page suggests the reclaim command.
DEAD_ROWS_HINT = 1000
#: A backups share of the database above this (percent) triggers the hint about BACKUP_KEEP_COUNT.
BACKUPS_HINT_PERCENT = 50
#: How many of the largest system tables are listed by name.
SYSTEM_TABLES_SHOWN = 12

JOURNAL_NOTE = "Left over from the removed Journal. Private text that no backup ever held. See the note at the top."
PROGRAM_LABELS = {"diary": "Case Law Diary", "fees": "Fee Register", "investments": "Investments"}


def _rows(sql, params=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, params or [])
        return cursor.fetchall()


def _quote(name):
    return connection.ops.quote_name(name)


def _table_sizes():
    """``{table: total bytes}`` (table + indexes + out-of-line data) for every table in the public schema."""
    return {
        name: int(total)
        for name, total in _rows(
            "SELECT c.relname, pg_total_relation_size(c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r'"
        )
    }


def _grouped_rows(model, column, postgres):
    """``{value of column: (rows, estimated bytes)}`` for one table, grouped by ``column`` (``profile_id`` or ``instrument_id``).
    ``None`` is the key for rows with no value."""
    table = _quote(model._meta.db_table)
    column = _quote(column)
    if postgres:
        found = _rows(f"SELECT {column}, COUNT(*), COALESCE(SUM(pg_column_size(t.*)), 0) FROM {table} t GROUP BY {column}")
        return {key: (int(n), int(size)) for key, n, size in found}
    found = _rows(f"SELECT {column}, COUNT(*) FROM {table} GROUP BY {column}")
    return {key: (int(n), 0) for key, n in found}


def _profile_table_rows(model, postgres):
    return _grouped_rows(model, "profile_id", postgres)


def _backups(table_bytes, postgres, existing):
    table = BackupFile._meta.db_table
    result = {"count": 0, "bytes": None, "payload_bytes": None, "oldest": None, "newest": None, "by_kind": []}
    if table not in existing:
        return result
    size_fn = "octet_length" if postgres else "length"
    kinds = dict(BACKUP_KINDS)
    for kind, n, payload in _rows(
        f"SELECT kind, COUNT(*), COALESCE(SUM({size_fn}(data)), 0) FROM {_quote(table)} GROUP BY kind ORDER BY 3 DESC"
    ):
        result["by_kind"].append({"kind": kind, "label": kinds.get(kind, kind), "count": int(n), "bytes": int(payload)})
    result["count"] = sum(k["count"] for k in result["by_kind"])
    result["payload_bytes"] = sum(k["bytes"] for k in result["by_kind"])
    if result["count"]:
        span = BackupFile.objects.aggregate(first=Min("created_at"), last=Max("created_at"))
        result["oldest"], result["newest"] = span["first"], span["last"]
    if postgres:
        result["bytes"] = table_bytes.get(table, 0)
    return result


def _profiles(table_bytes, postgres, existing):
    """One entry per profile that has rows, sorted largest first (by rows when sizes are not available)."""
    from accounts.models import Profile

    people = {p.pk: p for p in Profile.objects.all()}
    by_profile = {}
    shared_rows = 0
    for labels in registry.PROGRAM_PROFILE_MODELS.values():
        for label in labels:
            try:
                model = apps.get_model(label)
            except LookupError:
                continue
            table = model._meta.db_table
            if table not in existing:
                continue
            found = _profile_table_rows(model, postgres)
            estimate_total = sum(size for _, size in found.values())
            real_total = table_bytes.get(table, 0)
            for pid, (n, size) in found.items():
                share = round(real_total * size / estimate_total) if postgres and estimate_total else 0
                if pid is None:
                    shared_rows += n
                    continue
                entry = by_profile.setdefault(pid, {"rows": 0, "bytes": 0, "tables": []})
                entry["rows"] += n
                entry["bytes"] += share
                entry["tables"].append({"label": str(model._meta.verbose_name_plural).title(), "rows": n, "bytes": share if postgres else None})
    out = []
    for pid, entry in by_profile.items():
        profile = people.get(pid)
        entry["tables"].sort(key=lambda t: (-(t["bytes"] or 0), -t["rows"], t["label"]))
        out.append({
            "id": pid,
            "name": profile.name if profile else f"(removed profile {pid})",
            "program": profile.program if profile else "",
            "program_label": PROGRAM_LABELS.get(profile.program, profile.program) if profile else "",
            "deleted": bool(profile and profile.deleted_at),
            "rows": entry["rows"],
            "bytes": entry["bytes"] if postgres else None,
            "tables": entry["tables"],
        })
    out.sort(key=lambda p: (-(p["bytes"] or 0), -p["rows"], p["name"].lower()))
    return out, shared_rows


INSTRUMENTS_SHOWN = 100


def _profile_table_names():
    names = set()
    for labels in registry.PROGRAM_PROFILE_MODELS.values():
        for label in labels:
            try:
                names.add(apps.get_model(label)._meta.db_table)
            except LookupError:
                continue
    return names


def _investments(table_bytes, postgres, existing, profile_tables):
    """Investment price data by investment.

    Covers every Investments table that points at an instrument but is not profile-scoped (fetched prices, typed prices, symbols,
    pinned prices and so on). These are part of "the program itself", so this view splits that part; it adds nothing to the total.
    The two shared lists of every AMFI fund and every NSE share belong to no single investment and are reported by themselves.
    Returns ``None`` when the Investments program is not installed.
    """
    try:
        instrument_model = apps.get_model("investments.Instrument")
        config = apps.get_app_config("investments")
    except LookupError:
        return None
    if instrument_model._meta.db_table not in existing:
        return None

    per_instrument = {}
    table_totals = []
    for model in config.get_models():
        table = model._meta.db_table
        if table in profile_tables or table not in existing or model is instrument_model:
            continue
        if "instrument" not in [f.name for f in model._meta.concrete_fields]:
            continue
        found = _grouped_rows(model, "instrument_id", postgres)
        estimate_total = sum(size for _, size in found.values())
        real_total = table_bytes.get(table, 0)
        label = str(model._meta.verbose_name_plural).title()
        table_rows = 0
        table_share = 0
        for iid, (n, size) in found.items():
            share = round(real_total * size / estimate_total) if postgres and estimate_total else 0
            table_rows += n
            table_share += share
            entry = per_instrument.setdefault(iid, {"rows": 0, "bytes": 0, "tables": []})
            entry["rows"] += n
            entry["bytes"] += share
            entry["tables"].append({"label": label, "rows": n, "bytes": share if postgres else None})
        table_totals.append({"label": label, "table": table, "rows": table_rows, "bytes": real_total if postgres else None})
    table_totals.sort(key=lambda t: (-(t["bytes"] or 0), -t["rows"], t["label"]))

    instruments = {i.pk: i for i in instrument_model.objects.select_related("profile").filter(pk__in=[k for k in per_instrument if k is not None])}
    kinds = dict(instrument_model._meta.get_field("kind").choices)
    rows = []
    for iid, entry in per_instrument.items():
        inst = instruments.get(iid)
        if inst is None:
            continue
        entry["tables"].sort(key=lambda t: (-(t["bytes"] or 0), -t["rows"], t["label"]))
        rows.append({
            "name": inst.name,
            "kind": kinds.get(inst.kind, inst.kind),
            "code": inst.code,
            "owner": inst.profile.name if inst.profile_id else "Shared by every profile",
            "rows": entry["rows"],
            "bytes": entry["bytes"] if postgres else None,
            "tables": entry["tables"],
        })
    rows.sort(key=lambda r: (-(r["bytes"] or 0), -r["rows"], r["name"].lower()))

    catalogues = []
    for label, text in (("investments.AmfiScheme", "Every mutual fund scheme in AMFI's daily file"), ("investments.NseSecurity", "Every share on NSE's list of listed securities")):
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        table = model._meta.db_table
        if table in existing:
            catalogues.append({"table": table, "text": text, "rows": model.objects.count(), "bytes": table_bytes.get(table) if postgres else None})
    return {"instruments": rows[:INSTRUMENTS_SHOWN], "instrument_count": len(rows), "tables": table_totals, "catalogues": catalogues}


def _dead_rows():
    return int(sum(dead or 0 for (dead,) in _rows("SELECT n_dead_tup FROM pg_stat_user_tables")))


def _disk_limit_bytes():
    megabytes = getattr(settings, "DB_DISK_LIMIT_MB", 0) or 0
    return megabytes * 1024 * 1024 if megabytes > 0 else None


def measure():
    """Work out the whole breakdown and return it as plain data (nothing is stored)."""
    postgres = connection.vendor == "postgresql"
    existing = set(connection.introspection.table_names())
    table_bytes = _table_sizes() if postgres else {}
    backups = _backups(table_bytes, postgres, existing)
    profiles, shared_rows = _profiles(table_bytes, postgres, existing)

    profile_tables = _profile_table_names()
    backup_table = BackupFile._meta.db_table

    data = {
        "measured_at": timezone.now(),
        "sizes_available": postgres,
        "database_type": connection.vendor,
        "backups": backups,
        "profiles": profiles,
        "profiles_bytes": sum(p["bytes"] for p in profiles) if postgres else None,
        "shared_rows": shared_rows,
        "db_bytes": None, "limit_bytes": None, "used_percent": None, "free_bytes": None, "warn": False,
        "system": {"bytes": None, "tables": [], "rest_bytes": None},
        "other_bytes": None,
        "dead_rows": None,
        "investments": _investments(table_bytes, postgres, existing, profile_tables),
        "journal_tables": [],
        "journal_bytes": 0,
        "hints": [],
    }

    leftover = set(legacy_journal.present_tables())
    data["journal_tables"] = sorted(leftover)
    system_tables = sorted(
        (
            {"table": name, "bytes": table_bytes.get(name), "note": JOURNAL_NOTE if name in leftover else ""}
            for name in existing
            if name not in profile_tables and name != backup_table
        ),
        key=lambda t: (-(t["bytes"] or 0), t["table"]),
    )
    if not postgres:
        data["system"]["tables"] = system_tables[:SYSTEM_TABLES_SHOWN]
        return data

    db_bytes = int(_rows("SELECT pg_database_size(current_database())")[0][0])
    tables_total = sum(table_bytes.values())
    backups_bytes = backups["bytes"] or 0
    system_bytes = tables_total - backups_bytes - data["profiles_bytes"]
    # The largest few, plus every leftover Journal table so it is always visible.
    listed = [t for i, t in enumerate(system_tables) if i < SYSTEM_TABLES_SHOWN or t["table"] in leftover]
    data["journal_bytes"] = sum(table_bytes.get(t, 0) for t in leftover)
    data["db_bytes"] = db_bytes
    data["system"] = {"bytes": system_bytes, "tables": listed, "rest_bytes": system_bytes - sum(t["bytes"] or 0 for t in listed)}
    data["other_bytes"] = db_bytes - tables_total
    data["dead_rows"] = _dead_rows()

    limit = _disk_limit_bytes()
    if limit:
        data["limit_bytes"] = limit
        data["used_percent"] = round(db_bytes * 100 / limit, 1)
        data["free_bytes"] = max(limit - db_bytes, 0)
        data["warn"] = data["used_percent"] >= WARN_PERCENT

    data["hints"] = _hints(data)
    return data


def _hints(data):
    hints = []
    db_bytes = data["db_bytes"] or 0
    backups_bytes = data["backups"]["bytes"] or 0
    if db_bytes and backups_bytes * 100 / db_bytes >= BACKUPS_HINT_PERCENT:
        hints.append(
            "Saved backups use most of the space. Lowering the server setting BACKUP_KEEP_COUNT makes the app keep fewer of them."
        )
    if (data["dead_rows"] or 0) >= DEAD_ROWS_HINT:
        hints.append(
            f"The database holds about {data['dead_rows']:,} deleted rows whose space has not been handed back. In the Render "
            "Shell, run: python manage.py db_reclaim_space (it only reports), then add --confirm to reclaim the space."
        )
    if data["journal_tables"]:
        hints.append(
            f"The removed Journal's tables are still in the database ({data['journal_bytes'] / 1048576:.1f} MB)"
            + ". They hold every journal entry as private text, and no backup ever contained it, so they cannot be restored once dropped. "
            "In the Render Shell, python manage.py drop_journal_tables lists them and adding --yes drops them (docs/MAINTENANCE.md, section 13a). "
            "Until then, anyone who owned journal entries cannot be deleted for good."
        )
    if data["limit_bytes"] is None:
        hints.append("The disk size is not set, so free space is not shown. Set the server setting DB_DISK_LIMIT_MB to the database disk size in MB.")
    elif data["warn"]:
        hints.append("The database is close to the disk size. A disk can be enlarged in the Render dashboard but never made smaller.")
    return hints


def _cell(value):
    """A value for a CSV cell. Text that a spreadsheet would run as a formula (names are typed by users) gets a leading quote."""
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def csv_rows(report):
    """The whole report as rows of ``Section, Name, Detail, Records, Size (bytes), Note`` (sizes in bytes; empty where unknown)."""
    rows = [["Section", "Name", "Detail", "Records", "Size (bytes)", "Note"]]

    def add(section, name, detail="", records=None, size=None, note=""):
        rows.append([section, name, detail, records, size, note])

    stamp = timezone.localtime(report["measured_at"]).strftime("%Y-%m-%d %H:%M")
    add("Summary", "Measured at", stamp)
    add("Summary", "Database used", report["database_type"], None, report["db_bytes"])
    add("Summary", "Disk size", "", None, report["limit_bytes"])
    add("Summary", "Free space", "", None, report["free_bytes"])
    backups = report["backups"]
    add("Parts", "Saved backups", "", backups["count"], backups["bytes"], "Exact")
    add("Parts", "Profiles (all)", "", len(report["profiles"]), report["profiles_bytes"], "Estimate")
    add("Parts", "The program itself and its settings", "", None, report["system"]["bytes"])
    add("Parts", "PostgreSQL itself", "", None, report["other_bytes"])
    for kind in backups["by_kind"]:
        add("Backups by kind", kind["label"], "", kind["count"], kind["bytes"])
    for p in report["profiles"]:
        note = "Estimate" + ("; deleted, waiting for removal" if p["deleted"] else "")
        add("Profiles", p["name"], p["program_label"] or p["program"], p["rows"], p["bytes"], note)
        for t in p["tables"]:
            add("Profile tables", f"{p['name']} / {t['label']}", p["program_label"] or p["program"], t["rows"], t["bytes"], "Estimate")
    for t in report["system"]["tables"]:
        add("Program tables", t["table"], "", None, t["bytes"], t.get("note", ""))
    if report["system"]["rest_bytes"]:
        add("Program tables", "All other tables, shared records and empty profile tables", "", report["shared_rows"] or None, report["system"]["rest_bytes"])
    inv = report["investments"]
    if inv:
        for i in inv["instruments"]:
            add("Investments by investment", i["name"], f"{i['kind']}; {i['owner']}", i["rows"], i["bytes"], "Estimate")
            for t in i["tables"]:
                add("Investment tables by investment", f"{i['name']} / {t['label']}", i["owner"], t["rows"], t["bytes"], "Estimate")
        for t in inv["tables"]:
            add("Investment tables", t["table"], t["label"], t["rows"], t["bytes"])
        for c in inv["catalogues"]:
            add("Shared lists", c["table"], c["text"], c["rows"], c["bytes"])
    for hint in report["hints"]:
        add("Hints", hint)
    return rows


def to_csv(report):
    """The report as CSV text (with a byte-order mark so Excel reads names in any script correctly)."""
    out = io.StringIO()
    out.write("\ufeff")
    writer = csv.writer(out, lineterminator="\r\n")
    for row in csv_rows(report):
        writer.writerow([_cell(v) for v in row])
    return out.getvalue()
