"""Owner round (2026-12): the Custom memo number switch and the header-bar label rename.

Two Settings features:
* Settings > Memos > "Custom memo number" (``custom_memo_number_enabled``). Off hides the "Custom" tick
  and its number box on the memo form (creating and editing, both layouts) and the Custom number box on
  a draft's Finalise form. Existing memos are untouched: a memo already carrying a custom number keeps
  it, editing it does not renumber it, and a new memo takes the next automatic number.
* Settings > Display > "Header names" (``header_labels``). A renamed page shows its new name in the
  header bar only: the URL, the page's own heading and exports keep the default names.
"""
import datetime

from django.test import override_settings
from django.urls import reverse

from fees.errors import FeesError
from fees.models import FeesSettings
from fees.services import memos, settings as settings_service
from fees.services.settings import HEADER_LABEL_KEYS, MAX_HEADER_LABEL, update_settings
from fees.tests.test_memos import base_input
from fees.tests.test_ui_pages import UiPageBase


def _switch_off(profile):
    FeesSettings.objects.filter(profile=profile).update(custom_memo_number_enabled=False)


@override_settings(SECURE_SSL_REDIRECT=False)
class CustomMemoNumberSwitchTests(UiPageBase):
    """The tick is hidden and nothing already saved changes."""

    def memo_form_page(self, name, kwargs=None, query=""):
        response = self.page(name, kwargs=kwargs, query=query, user=self.editor)
        self.assertEqual(response.status_code, 200)
        return self.html(response)

    def test_on_by_default(self):
        """A fresh profile shows the Custom tick on the memo form."""
        text = self.memo_form_page("fees_memo_new")
        self.assertIn("data-custom-number-tick", text)
        self.assertIn('name="custom_memo_number"', text)

    def test_off_hides_the_tick_and_box(self):
        """Off: no tick, no number box, on the create form and the edit form."""
        _switch_off(self.profile)
        for name, kwargs in (("fees_memo_new", None), ("fees_memo_edit", {"memo_id": self.ids()["memo"]})):
            text = self.memo_form_page(name, kwargs)
            self.assertNotIn("data-custom-number-tick", text)
            self.assertNotIn('name="custom_memo_number"', text)
            # The saved memo's number still shows on the edit form.
            if kwargs:
                self.assertIn(self.seed["memo_a"].memo_number, text)

    def test_off_new_memo_gets_the_next_number(self):
        """A memo created with the tick hidden gets the next automatic number."""
        _switch_off(self.profile)
        matter = self.seed["matter_1"]
        memo = memos.create_memo(self.profile, base_input(matter.pk, custom_memo_number=""))
        self.assertRegex(memo.memo_number or "", r"\d{4}-\d{2}/\d+")

    def test_off_edit_keeps_a_custom_number(self):
        """Editing a memo that already has a custom number, with the tick hidden, keeps the number."""
        memo = self.seed["memo_a"]
        memo.memo_number = "SPECIAL/9"
        memo.seq = 0
        memo.save(update_fields=["memo_number", "seq"])
        _switch_off(self.profile)
        updated = memos.update_memo(
            self.profile,
            memo.pk,
            base_input(memo.matter_id, custom_memo_number=""),   # the form posts nothing when the box is hidden
        )
        self.assertEqual(updated.memo_number, "SPECIAL/9")

    def test_off_draft_finalise_uses_the_next_number(self):
        """The draft's Finalise form has no Custom number box; the draft numbers itself automatically."""
        _switch_off(self.profile)
        text = self.memo_form_page("fees_memo_detail", {"memo_id": self.ids()["draft"]})
        self.assertNotIn('name="custom_memo_number"', text)
        draft = self.seed["draft"]
        draft.date = datetime.date(2026, 8, 1)   # a draft needs a date before it can be finalised
        draft.save(update_fields=["date"])
        memo = memos.finalize_draft(self.profile, draft.pk, None)
        self.assertRegex(memo.memo_number or "", r"\d{4}-\d{2}/\d+")

    def test_settings_page_shows_the_switch(self):
        """The switch is on the Settings > Memos page and saving it updates the profile."""
        self.login(self.editor)
        text = self.html(self.client.get(reverse("fees_settings") + "?tab=memos"))
        self.assertIn('name="custom_memo_number_enabled"', text)
        response = self.client.post(
            reverse("fees_settings"), {"tab": "memos", "custom_memo_number_enabled": "0"}, follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            FeesSettings.objects.filter(profile=self.profile).values_list("custom_memo_number_enabled", flat=True).first()
        )


@override_settings(SECURE_SSL_REDIRECT=False)
class HeaderLabelTests(UiPageBase):
    """The header-bar name of a page can be renamed; only the header bar changes."""

    def _rename(self, **labels):
        update_settings(self.profile, {"header_labels": labels})

    def test_default_names(self):
        """Without a rename every header entry keeps its default name."""
        text = self.html(self.page("fees_feebook"))
        self.assertIn(">Feebook</a>", text)
        self.assertNotIn(">Payments</a>", text)

    def test_feebook_renamed_to_payments(self):
        """A renamed page shows the new name in the header bar, on every page, and the URL is unchanged."""
        self._rename(feebook="Payments")
        for name in ("fees_memos", "fees_feebook", "fees_outstanding"):
            text = self.html(self.page(name))
            self.assertIn(">Payments</a>", text)
            self.assertIn(reverse("fees_feebook"), text)
        # The page itself keeps its own name.
        text = self.html(self.page("fees_feebook"))
        self.assertIn("Feebook", text)

    def test_blank_label_keeps_the_default(self):
        """An empty label is dropped, so the default name shows."""
        self._rename(feebook="   ", memos="Bills")
        text = self.html(self.page("fees_memos"))
        self.assertIn(">Bills</a>", text)
        self.assertIn(">Feebook</a>", text)

    def test_service_validation(self):
        """Only known pages can be renamed, and a name is at most 40 characters."""
        with self.assertRaises(Exception):
            update_settings(self.profile, {"header_labels": {"nope": "X"}})
        with self.assertRaises(Exception):
            update_settings(self.profile, {"header_labels": {"feebook": "P" * (MAX_HEADER_LABEL + 1)}})
        # A valid rename stores, and the read shows it back.
        update_settings(self.profile, {"header_labels": {key: "" for key in HEADER_LABEL_KEYS} | {"firms": "Clients"}})
        config = settings_service.get_settings(self.profile)
        self.assertEqual(config["header_labels"], {"firms": "Clients"})

    def test_settings_page_saves_the_labels(self):
        """The Display section's boxes save into header_labels."""
        self.login(self.editor)
        text = self.html(self.client.get(reverse("fees_settings") + "?tab=display"))
        self.assertIn('name="header_label_feebook"', text)
        response = self.client.post(
            reverse("fees_settings"),
            {"tab": "display", "header_label_feebook": "Payments", "header_label_statistics": ""},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        labels = FeesSettings.objects.filter(profile=self.profile).values_list("header_labels", flat=True).first()
        self.assertEqual(labels, {"feebook": "Payments"})
        self.assertIn(">Payments</a>", self.html(self.page("fees_memos")))
