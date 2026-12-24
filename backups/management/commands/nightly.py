"""The nightly job (render.yaml, ``diary-daily-backup``): every scheduled step in a fixed order, each in its own process.

Order and rules (unchanged from the shell line this replaces):

* Investments first, so pins exist before the backup and before any pruning: fetch_prices, create_sip_entries, pin_prices.
* The backup chain: run_backup, then purge_deleted_profiles, purge_old_history and prune_prices, each only if every step
  before it in the chain succeeded (each purge also refuses on its own if today's backup is missing).
* Then the housekeeping steps, which always run.

Each step is ``python manage.py <step>`` in a child process, so its memory is returned before the next one starts and a crash
in one step cannot stop the others. At the end a summary lists every step as ok, FAILED or skipped.

Exit code: 1 if the backup chain failed or any step marked ``report`` failed, so Render shows the run as failed and the
owner sees it. Steps marked ``report=False`` (best effort, as before) are listed but never fail the run.
"""
import subprocess
import sys
import time
from dataclasses import dataclass

from django.conf import settings
from django.core.management.base import BaseCommand


@dataclass(frozen=True)
class Step:
    name: str
    hint: str = ""        # where to look when it fails
    report: bool = True   # a failure fails the whole run
    chain: bool = False   # part of the backup chain: skipped once an earlier chain step failed


STEPS = (
    Step("fetch_prices", "Investments > Settings > Price sources"),
    Step("create_sip_entries", report=False),
    Step("pin_prices", "Investments > Settings > Price history"),
    Step("run_backup", "Backups > History", chain=True),
    Step("purge_deleted_profiles", "Backups > History", chain=True),
    Step("purge_old_history", "Backups > History", chain=True),
    Step("prune_prices", "Investments > Settings > Price history", chain=True),
    Step("send_email_backups", "Backups > Email backups"),
    Step("refresh_offline_copies", "Profiles > Offline link"),
    Step("warm_investments_cache", report=False),
    Step("send_alert_emails", report=False),
    Step("send_report_emails", "Investments > Settings > Email reports"),
    Step("pdf_keepalive", "Fee Register > Settings > Word"),
    Step("clearsessions", report=False),
)


def run_step(name):
    """Run one management command in a child process. Returns its exit code."""
    manage = settings.BASE_DIR / "manage.py"
    return subprocess.run([sys.executable, str(manage), name], check=False).returncode


class Command(BaseCommand):
    help = "Run every nightly step (prices, backup and purges, emails, housekeeping) and print a summary."

    def add_arguments(self, parser):
        parser.add_argument("--only", nargs="*", default=None, help="Run only these steps, in the usual order (for testing by hand).")

    def handle(self, *args, only=None, **options):
        steps = [s for s in STEPS if only is None or s.name in only]
        results = []
        chain_ok = True
        for step in steps:
            if step.chain and not chain_ok:
                results.append((step, "skipped", 0.0))
                continue
            self.stdout.write(f"== {step.name}")
            self.stdout.flush()
            started = time.monotonic()
            code = run_step(step.name)
            elapsed = time.monotonic() - started
            ok = code == 0
            if step.chain and not ok:
                chain_ok = False
            results.append((step, "ok" if ok else "FAILED", elapsed))

        self.stdout.write("== Summary")
        failed = False
        for step, state, elapsed in results:
            line = f"{step.name:<24} {state:<8} {elapsed:6.1f}s"
            if state == "FAILED":
                line += f"  (see {step.hint})" if step.hint else "  (ignored)"
                failed = failed or step.report or step.chain
            elif state == "skipped":
                line += "  (an earlier backup step failed)"
            self.stdout.write(line)
        if failed:
            sys.exit(1)
