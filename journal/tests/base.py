"""Helpers for the Journal tests. Nothing here needs a network."""
from datetime import datetime, timezone as dt_timezone

from django.test import TestCase, override_settings

from accounts.models import ROLE_EDITOR, User
from journal import entries as svc
from journal import lock

PASSCODE = "correct horse"
PASSWORD = "pw-for-tests-1"


def make_user(name, admin=False, journal=True):
    # Journal access is off by default and granted by an Admin; most tests need it on.
    return User.objects.create_user(username=name, password=PASSWORD, is_superuser=admin, is_staff=admin, journal_enabled=journal)


def at(year, month, day, hour=9, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


@override_settings(JOURNAL_ENABLED=True, SECURE_SSL_REDIRECT=False)
class JTestCase(TestCase):
    """``self.user`` has a passcode and an unlocked client; ``self.other`` is a second user with their own journal."""

    def setUp(self):
        self.user = make_user("owner")
        self.other = make_user("other")
        lock.set_passcode(self.user, PASSCODE)
        lock.set_passcode(self.other, PASSCODE)
        self.client.force_login(self.user)
        self.unlock(self.client)

    def unlock(self, client, code=PASSCODE):
        return client.post("/journal/lock/", {"passcode": code})

    def client_for(self, user):
        from django.test import Client

        client = Client()
        client.force_login(user)
        self.unlock(client)
        return client

    def make_entry(self, user=None, day=None, title="", body="", tags=None, **kw):
        entry, _ = svc.save(user or self.user, {"title": title, "body": body, "location": kw.pop("location", ""), "tags": tags},
                            day=day or svc.today(), new=kw.pop("new", False), now=kw.pop("now", None))
        return entry


__all__ = ["JTestCase", "make_user", "at", "PASSCODE", "PASSWORD", "ROLE_EDITOR"]
