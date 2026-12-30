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

When the run fails, the last log line names the failed steps ("NIGHTLY FAILED: ..."), and an email naming them, with the
last lines each one printed, goes to every active Admin who has an email address (when the site can send email).
"""
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass

from django.conf import settings
from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)

#: How many of a failed step's last output lines are kept for the summary and the email.
TAIL_LINES = 6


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
    """Run one management command in a child process. Its output goes to the log as before.

    Returns ``(exit code, last lines of its output)``; the lines say why it failed.
    """
    manage = settings.BASE_DIR / "manage.py"
    done = subprocess.run([sys.executable, str(manage), name], check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1"})
    sys.stdout.write(done.stdout or "")
    sys.stdout.flush()
    lines = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    return done.returncode, "\n".join(lines[-TAIL_LINES:])


def admin_emails():
    """Email addresses of the active Admins."""
    from django.contrib.auth import get_user_model

    users = get_user_model().objects.filter(is_superuser=True, is_active=True).exclude(email="")
    return sorted({u.email for u in users})


def send_failure_email(failures, skipped):
    """Tell the Admins which steps failed and why. Never raises; returns a line for the log.

    ``failures`` is a list of ``(Step, last output lines)``; ``skipped`` the names of steps not run.
    """
    try:
        from mailer import sender
        from mailer.services import is_configured

        if not is_configured():
            return "Failure email not sent: this server cannot send email."
        to = admin_emails()
        if not to:
            return "Failure email not sent: no active Admin has an email address."
        names = ", ".join(step.name for step, _tail in failures)
        parts = [f"The nightly job failed. Failed: {names}.", ""]
        for step, tail in failures:
            parts.append(f"{step.name}" + (f" (see {step.hint})" if step.hint else ""))
            parts.extend(f"    {line}" for line in tail.splitlines())
            parts.append("")
        if skipped:
            parts.append("Skipped because an earlier backup step failed: " + ", ".join(skipped))
        message = sender.build_message(f"{sender.site_name()}: nightly job FAILED ({names})", "\n".join(parts).rstrip() + "\n", to)
        message.send(fail_silently=False)
        return f"Failure email sent to {', '.join(to)}."
    except Exception as exc:  # noqa: BLE001 - reporting a failure must never hide it
        logger.warning("Nightly failure email not sent: %s", exc.__class__.__name__)
        return f"Failure email not sent ({exc.__class__.__name__})."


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
                results.append((step, "skipped", 0.0, ""))
                continue
            self.stdout.write(f"== {step.name}")
            self.stdout.flush()
            started = time.monotonic()
            code, tail = run_step(step.name)
            elapsed = time.monotonic() - started
            ok = code == 0
            if step.chain and not ok:
                chain_ok = False
            results.append((step, "ok" if ok else "FAILED", elapsed, tail if not ok else ""))

        self.stdout.write("== Summary")
        failed = False
        failures = []
        for step, state, elapsed, tail in results:
            line = f"{step.name:<24} {state:<8} {elapsed:6.1f}s"
            if state == "FAILED":
                line += f"  (see {step.hint})" if step.hint else "  (ignored)"
                if step.report or step.chain:
                    failed = True
                    failures.append((step, tail))
            elif state == "skipped":
                line += "  (an earlier backup step failed)"
            self.stdout.write(line)
        if failed:
            skipped = [step.name for step, state, _elapsed, _tail in results if state == "skipped"]
            self.stdout.write(send_failure_email(failures, skipped))
            self.stdout.write("NIGHTLY FAILED: " + ", ".join(f"{step.name} ({step.hint})" if step.hint else step.name
                                                              for step, _tail in failures))
            sys.exit(1)
