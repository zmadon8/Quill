"""What uses the database's disk space, worked out only when an Admin asks (Backups > Storage Used).

Read-only. It reads sizes and row counts, never the contents of any diary, fee, investment or backup record.

The database is split into four parts that always add up to its total size:

* **Backups**: the table that holds every saved backup file.
* **Profiles**: one figure per profile (diary, Fee Register, Investments), from the profile-scoped tables in
  ``backups.registry.PROGRAM_PROFILE_MODELS``, so a new profile-scoped model is counted without any change here.
* **System**: every other table (users, settings, logins, sessions, logs, shared records), plus empty profile tables.
* **Other**: what PostgreSQL itself keeps (its catalog) and anything not in a table.

PostgreSQL only reports sizes per table, not per profile. A profile's figure is therefore an estimate: each table's real size
(table + indexes + out-of-line data) is shared among the profiles in proportion to the size of their rows
(``pg_column_size``). The database total and the backups total are exact. On other databases (tests, local use) only row
counts are available.
"""
from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.models import Max, Min
from django.utils import timezone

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


def _profile_table_rows(model, postgres):
    """``{profile_id: (rows, estimated bytes)}`` for one profile-scoped table. ``None`` is the key for rows with no profile."""
    table = _quote(model._meta.db_table)
    if postgres:
        found = _rows(f"SELECT profile_id, COUNT(*), COALESCE(SUM(pg_column_size(t.*)), 0) FROM {table} t GROUP BY profile_id")
        return {pid: (int(n), int(size)) for pid, n, size in found}
    found = _rows(f"SELECT profile_id, COUNT(*) FROM {table} GROUP BY profile_id")
    return {pid: (int(n), 0) for pid, n in found}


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

    profile_tables = set()
    for labels in registry.PROGRAM_PROFILE_MODELS.values():
        for label in labels:
            try:
                profile_tables.add(apps.get_model(label)._meta.db_table)
            except LookupError:
                continue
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
        "hints": [],
    }

    system_tables = sorted(
        (
            {"table": name, "bytes": table_bytes.get(name)}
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
    listed = system_tables[:SYSTEM_TABLES_SHOWN]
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
    if data["limit_bytes"] is None:
        hints.append("The disk size is not set, so free space is not shown. Set the server setting DB_DISK_LIMIT_MB to the database disk size in MB.")
    elif data["warn"]:
        hints.append("The database is close to the disk size. A disk can be enlarged in the Render dashboard but never made smaller.")
    return hints
