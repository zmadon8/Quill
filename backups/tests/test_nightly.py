from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from backups.management.commands import nightly


class NightlyTests(SimpleTestCase):
    def run_with(self, failing=()):
        calls = []

        def fake(name):
            calls.append(name)
            return 1 if name in failing else 0

        out = StringIO()
        code = 0
        with mock.patch.object(nightly, "run_step", side_effect=fake):
            try:
                call_command("nightly", stdout=out)
            except SystemExit as exc:
                code = exc.code
        return calls, out.getvalue(), code

    def test_runs_every_step_in_order(self):
        calls, out, code = self.run_with()
        self.assertEqual(calls, [s.name for s in nightly.STEPS])
        self.assertEqual(code, 0)
        self.assertIn("== Summary", out)

    def test_failed_backup_skips_the_purges_but_not_the_housekeeping(self):
        calls, out, code = self.run_with(failing={"run_backup"})
        self.assertNotIn("purge_deleted_profiles", calls)
        self.assertNotIn("prune_prices", calls)
        self.assertIn("send_email_backups", calls)
        self.assertIn("clearsessions", calls)
        self.assertEqual(code, 1)
        self.assertIn("skipped", out)

    def test_best_effort_failure_does_not_fail_the_run(self):
        _calls, out, code = self.run_with(failing={"warm_investments_cache"})
        self.assertEqual(code, 0)
        self.assertIn("(ignored)", out)

    def test_reported_failure_fails_the_run_after_every_step(self):
        calls, out, code = self.run_with(failing={"fetch_prices"})
        self.assertEqual(code, 1)
        self.assertEqual(calls[-1], "clearsessions")
        self.assertIn("Investments > Settings > Price sources", out)

    def test_every_step_is_a_real_command(self):
        from django.core.management import get_commands
        missing = [s.name for s in nightly.STEPS if s.name not in get_commands()]
        self.assertEqual(missing, [])
