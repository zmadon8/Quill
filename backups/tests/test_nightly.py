from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import SimpleTestCase, TestCase

from backups.management.commands import nightly


class NightlyTests(SimpleTestCase):
    def fake_email(self, failures, skipped):
        self.emailed = ([(s.name, tail) for s, tail in failures], list(skipped))
        return "Failure email sent."

    def run_with(self, failing=()):
        self.emailed = None
        calls = []

        def fake(name):
            calls.append(name)
            return (1, f"boom in {name}") if name in failing else (0, "")

        out = StringIO()
        code = 0
        with mock.patch.object(nightly, "run_step", side_effect=fake), \
                mock.patch.object(nightly, "send_failure_email", side_effect=self.fake_email):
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

    def test_failure_ends_with_the_failed_step_names_and_emails_them(self):
        _calls, out, code = self.run_with(failing={"pdf_keepalive"})
        self.assertEqual(code, 1)
        last = out.strip().splitlines()[-1]
        self.assertEqual(last, "NIGHTLY FAILED: pdf_keepalive (Fee Register > Settings > Word)")
        self.assertEqual(self.emailed, ([("pdf_keepalive", "boom in pdf_keepalive")], []))

    def test_skipped_steps_are_named_in_the_email(self):
        self.run_with(failing={"run_backup"})
        self.assertEqual([n for n, _t in self.emailed[0]], ["run_backup"])
        self.assertIn("prune_prices", self.emailed[1])

    def test_a_clean_run_sends_no_email(self):
        _calls, out, _code = self.run_with()
        self.assertIsNone(self.emailed)
        self.assertNotIn("NIGHTLY FAILED", out)

    def test_ignored_failure_sends_no_email(self):
        self.run_with(failing={"warm_investments_cache"})
        self.assertIsNone(self.emailed)


class FailureEmailTests(TestCase):
    def failures(self):
        step = [s for s in nightly.STEPS if s.name == "pdf_keepalive"][0]
        return [(step, "CommandError: sign-in expired")]

    def test_emails_every_active_admin_with_the_reason(self):
        User = get_user_model()
        User.objects.create_user("a", email="a@example.com", password="x", is_superuser=True)
        User.objects.create_user("b", email="", password="x", is_superuser=True)
        User.objects.create_user("c", email="c@example.com", password="x")
        line = nightly.send_failure_email(self.failures(), ["prune_prices"])
        self.assertIn("a@example.com", line)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["a@example.com"])
        self.assertIn("pdf_keepalive", mail.outbox[0].subject)
        self.assertIn("CommandError: sign-in expired", mail.outbox[0].body)
        self.assertIn("prune_prices", mail.outbox[0].body)

    def test_no_admin_email_means_no_mail_and_no_error(self):
        line = nightly.send_failure_email(self.failures(), [])
        self.assertIn("not sent", line)
        self.assertEqual(len(mail.outbox), 0)

    def test_a_sending_error_is_reported_not_raised(self):
        get_user_model().objects.create_user("a", email="a@example.com", password="x", is_superuser=True)
        with mock.patch("mailer.sender.build_message", side_effect=RuntimeError("down")):
            line = nightly.send_failure_email(self.failures(), [])
        self.assertIn("not sent", line)
