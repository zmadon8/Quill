"""Set a new journal passcode for one user (shell only). The entries are not touched, because the passcode only guards the screens.

    python manage.py journal_set_passcode USERNAME

It asks for the new passcode twice (nothing is shown as you type) and clears any wrong-attempt wait. Nothing in the web app does this.
"""
import getpass

from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from journal import lock
from journal.models import JournalSettings


class Command(BaseCommand):
    help = "Set a new passcode for a user's journal, keeping every entry."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        user = User.objects.filter(username=options["username"]).first()
        if user is None:
            raise CommandError("No such user.")
        if not JournalSettings.objects.filter(owner=user).exists():
            raise CommandError("That user has not started a journal, so there is no passcode to replace.")
        code = getpass.getpass("New passcode: ")  # looked up at call time, so a test can replace getpass.getpass
        error = lock.validate_new_passcode(code, getpass.getpass("Again: "))
        if error:
            raise CommandError(error)
        lock.set_passcode(user, code)
        self.stdout.write("The passcode was changed. The entries were not touched.")
