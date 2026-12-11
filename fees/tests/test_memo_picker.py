"""New Memo: one Firm then Matter picker (active firms and matters only), the memo form hidden until a firm and a matter are picked,
defaults loaded when a matter is chosen, and the firm / matter checks on save."""
from django.urls import reverse

from fees.models import Firm, Matter, Memo
from fees.services import firms, matters
from fees.tests import test_views_write as w


class PickerBase(w.WriteBase):
    def setUp(self):
        super().setUp()
        self.firm_a, self.firm_b = self.seed["firm_a"], self.seed["firm_b"]
        self.m1, self.m2, self.m3 = self.seed["matter_1"], self.seed["matter_2"], self.seed["matter_3"]
        self.url = reverse("fees_memo_new")

    def page(self, query=""):
        response = self.client.get(self.url + query)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def picker_json(self, **params):
        return self.client.get(reverse("fees_memo_picker"), params).json()


class PickerPageTests(PickerBase):
    def test_one_picker_and_no_second_matter_select_or_defaults_button(self):
        text = self.page()
        self.assertEqual(text.count('name="matter_id"'), 1)
        self.assertIn('<input type="hidden" name="matter_id"', text)
        self.assertNotIn("Load Defaults", text)
        self.assertNotIn("Start from a matter", text)
        self.assertIn('name="firm"', text)
        self.assertIn('name="matter"', text)
        self.assertNotIn("Show archived firms and matters", text)
        self.assertIn("js/fees/memo-picker.js", text)

    def test_only_active_firms_are_listed_by_default_and_the_matter_list_waits_for_a_firm(self):
        firms.set_firm_status(self.profile, self.firm_b.pk, "archived")
        text = self.page()
        self.assertIn("Alpha &amp; Co", text)
        self.assertNotIn("Beta Ltd", text)
        self.assertIn("Choose a firm first", text)
        self.assertNotIn("Matter One", text)

    def test_firm_param_lists_that_firms_active_matters_grouped_by_group(self):
        text = self.page("?firm=%d" % self.firm_a.pk)
        self.assertIn("Matter One", text)
        self.assertIn("Matter Two", text)
        self.assertNotIn("Matter Three", text)
        self.assertIn('<optgroup label="Second Group">', text)

    def test_archived_matters_and_firms_are_never_listed(self):
        matters.archive_matter(self.profile, self.m2.pk)
        firms.set_firm_status(self.profile, self.firm_b.pk, "archived")
        for query in ("?firm=%d" % self.firm_a.pk, "?firm=%d&archived=1" % self.firm_a.pk):
            text = self.page(query)
            self.assertNotIn("Matter Two", text)
            self.assertNotIn("Beta Ltd", text)
            self.assertNotIn("(archived)", text)

    def test_matter_link_preselects_firm_and_matter_and_fills_the_defaults(self):
        text = self.page("?matter=%d" % self.m1.pk)
        self.assertIn('<option value="%d" selected>Alpha &amp; Co</option>' % self.firm_a.pk, text)
        self.assertIn('<option value="%d" selected>Matter One</option>' % self.m1.pk, text)
        self.assertIn('name="matter_id" value="%d"' % self.m1.pk, text)
        self.assertIn('name="firm_id" value="%d"' % self.firm_a.pk, text)
        self.assertIn('name="court_name" rows="3" aria-label="Cause title">High Court</textarea>', text)

    def test_a_matter_of_another_firm_in_the_query_is_dropped_when_the_firm_was_changed(self):
        text = self.page("?firm=%d&matter=%d" % (self.firm_b.pk, self.m1.pk))
        self.assertIn('name="matter_id" value=""', text)
        self.assertNotIn("High Court", text)
        self.assertIn("Matter Three", text)

    def test_an_archived_matter_link_picks_nothing_and_keeps_the_form_hidden(self):
        matters.archive_matter(self.profile, self.m2.pk)
        text = self.page("?matter=%d" % self.m2.pk)
        self.assertNotIn("Matter Two", text)
        self.assertIn('name="matter_id" value=""', text)
        self.assertIn("data-memo-form hidden", text)

    def test_the_memo_form_is_hidden_until_a_firm_and_a_matter_are_picked(self):
        notice_hidden = 'data-pick-first role="status" hidden'
        blank = self.page()
        self.assertIn("data-memo-form hidden", blank)
        self.assertNotIn(notice_hidden, blank)
        self.assertIn("Choose a firm and a matter above to start the memo.", blank)
        only_firm = self.page("?firm=%d" % self.firm_a.pk)
        self.assertIn("data-memo-form hidden", only_firm)
        for query in ("?matter=%d" % self.m1.pk, "?firm=new&matter=new", "?firm=%d&matter=new" % self.firm_a.pk):
            text = self.page(query)
            self.assertNotIn("data-memo-form hidden", text, query)
            self.assertIn(notice_hidden, text, query)

    def test_saving_without_a_firm_and_matter_is_refused(self):
        before = Memo.objects.count()
        response = self.post("fees_memo_new", {"matter_id": "", "date": "2026-08-10", "num_appearances": "1", "fees_per_appearance": "1000", "action": "save"})
        self.assertEqual(response.status_code, 422)
        self.assertIn("Choose a firm and a matter before saving a memo.", response.content.decode())
        self.assertIn("data-memo-form hidden", response.content.decode())
        self.assertEqual(Memo.objects.count(), before)

    def test_another_profiles_matter_link_is_a_404(self):
        self.assertEqual(self.client.get(self.url, {"matter": self.other_seed["matter_1"].pk}).status_code, 404)

    def test_the_form_shown_again_after_an_error_keeps_the_firm_and_matter(self):
        response = self.client.post(self.url, {"matter_id": str(self.m3.pk), "date": "", "action": "save"})
        self.assertEqual(response.status_code, 422)
        text = response.content.decode()
        self.assertIn('<option value="%d" selected>Matter Three</option>' % self.m3.pk, text)
        self.assertIn('name="firm_id" value="%d"' % self.firm_b.pk, text)

    def test_the_form_shown_again_after_an_error_keeps_a_firm_chosen_without_a_matter(self):
        response = self.client.post(self.url, {"firm_id": str(self.firm_b.pk), "date": "", "action": "save"})
        self.assertEqual(response.status_code, 422)
        text = response.content.decode()
        self.assertIn('<option value="%d" selected>Beta Ltd</option>' % self.firm_b.pk, text)
        self.assertIn('name="firm_id" value="%d"' % self.firm_b.pk, text)
        self.assertIn("data-memo-form hidden", text)

    def test_the_form_shown_again_after_an_error_marks_only_the_unchanged_defaults_as_filled_in_for_you(self):
        defaults = self.client.get(reverse("fees_memo_matter_defaults"), {"matter": self.m1.pk}).json()["fields"]
        posted = {"matter_id": str(self.m1.pk), "date": "", "action": "save"}
        posted.update(defaults)
        posted["client_position"] = "Typed by hand"
        text = self.client.post(self.url, posted).content.decode()
        marker = text.split("data-autofilled-fields=")[1].split('"')[1] if "data-autofilled-fields=" in text else ""
        names = marker.split()
        self.assertNotIn("client_position", names)
        for name in defaults:
            if name != "client_position":
                self.assertIn(name, names)

    def test_a_fresh_page_marks_the_settings_cause_title_as_filled_in_for_you(self):
        from fees.services import settings as settings_service
        settings_service.update_settings(self.profile, {"default_court_name": "High Court"})
        text = self.page()
        self.assertIn("High Court", text)
        self.assertIn("court_name", text.split("data-autofilled-fields=")[1].split('"')[1].split())

    def test_defaults_endpoint_sends_the_settings_defaults_as_a_fallback(self):
        from fees.services import settings as settings_service
        settings_service.update_settings(self.profile, {"default_court_name": "High Court"})
        out = self.client.get(reverse("fees_memo_matter_defaults"), {"matter": self.m1.pk}).json()
        self.assertEqual(out["fallback"].get("court_name"), "High Court")


class PickerEndpointTests(PickerBase):
    def test_picker_json_lists_active_firms_only_and_a_firms_matters_by_group(self):
        firms.set_firm_status(self.profile, self.firm_b.pk, "archived")
        out = self.picker_json(firm=self.firm_a.pk)
        self.assertEqual([f["name"] for f in out["firms"]], ["Alpha & Co"])
        self.assertEqual({g["name"]: [m["name"] for m in g["matters"]] for g in out["groups"]}.get("Second Group"), ["Matter Two"])
        self.assertEqual(self.picker_json()["groups"], [])

    def test_picker_json_never_includes_archived_firms_and_matters(self):
        firms.set_firm_status(self.profile, self.firm_b.pk, "archived")
        matters.archive_matter(self.profile, self.m2.pk)
        out = self.picker_json(firm=self.firm_a.pk, archived=1)
        self.assertEqual([f["name"] for f in out["firms"]], ["Alpha & Co"])
        names = [m["name"] for g in out["groups"] for m in g["matters"]]
        self.assertNotIn("Matter Two", names)

    def test_picker_json_ignores_another_profiles_firm(self):
        out = self.picker_json(firm=self.other_seed["firm_a"].pk)
        self.assertIsNone(out["firm_id"])
        self.assertEqual(out["groups"], [])

    def test_defaults_endpoint_returns_the_matters_filled_fields_only(self):
        out = self.client.get(reverse("fees_memo_matter_defaults"), {"matter": self.m1.pk}).json()
        self.assertTrue(out["ok"])
        self.assertEqual((out["matter_id"], out["firm_id"], out["archived"]), (self.m1.pk, self.firm_a.pk, False))
        self.assertEqual(out["fields"]["court_name"], "High Court")
        self.assertEqual(out["fields"]["addressee_line1"], "To Alpha")     # the matter's own Addressee line 1 (no firm-name tick any more)
        self.assertNotIn("plaintiff_name", out["fields"])
        self.assertNotIn("notes", out["fields"])

    def test_defaults_endpoint_refuses_another_profiles_matter_and_a_missing_one(self):
        url = reverse("fees_memo_matter_defaults")
        self.assertEqual(self.client.get(url, {"matter": self.other_seed["matter_1"].pk}).status_code, 404)
        self.assertEqual(self.client.get(url, {"matter": "x"}).status_code, 422)

    def test_a_reader_may_read_both_endpoints(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse("fees_memo_picker")).status_code, 200)
        self.assertEqual(self.client.get(reverse("fees_memo_matter_defaults"), {"matter": self.m1.pk}).status_code, 200)


class PickerSaveTests(PickerBase):
    def memo_post(self, **over):
        data = {
            "matter_id": str(self.m3.pk),
            "date": "2026-08-10",
            "addressee_line1": "Typed addressee",
            "num_appearances": "2",
            "fees_per_appearance": "1000",
            "action": "save",
        }
        data.update(over)
        return data

    def test_a_matter_that_is_not_in_the_chosen_firm_is_rejected(self):
        before = Memo.objects.count()
        response = self.post("fees_memo_new", self.memo_post(matter_id=str(self.m3.pk), firm_id=str(self.firm_a.pk)))
        self.assertEqual(response.status_code, 422)
        self.assertIn("does not belong to the chosen firm", response.content.decode())
        self.assertEqual(Memo.objects.count(), before)

    def test_a_matter_in_the_chosen_firm_saves(self):
        response = self.post("fees_memo_new", self.memo_post(matter_id=str(self.m2.pk), firm_id=str(self.firm_a.pk)))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Memo.objects.order_by("-pk").first().matter_id, self.m2.pk)

    def test_the_firm_is_optional_on_save(self):
        self.assertEqual(self.post("fees_memo_new", self.memo_post(matter_id=str(self.m3.pk))).status_code, 302)

    def test_an_archived_matter_still_cannot_get_a_finished_memo_but_can_get_a_draft(self):
        matters.archive_matter(self.profile, self.m2.pk)
        refused = self.post("fees_memo_new", self.memo_post(matter_id=str(self.m2.pk)))
        self.assertNotEqual(refused.status_code, 302)
        self.assertIn("Active Matters", refused.content.decode())
        draft = self.post("fees_memo_new", self.memo_post(matter_id=str(self.m2.pk), action="draft"))
        self.assertEqual(draft.status_code, 302)
        self.assertTrue(Matter.objects.get(pk=self.m2.pk).is_archived)


class NewFirmAndMatterTests(PickerBase):
    """New Firm / New Matter in the picker: created with the memo in one transaction (drafts too), and reachable without JavaScript."""

    def memo_post(self, **over):
        data = {
            "firm_id": "new",
            "matter_id": "new",
            "new_firm_name": "Fresh Firm",
            "date": "2026-08-10",
            "addressee_line1": "The Registrar",
            "court_name": "High Court of Test",
            "client_position": "Petitioner",
            "plaintiff_name": "Asha",
            "plaintiff_type": "Petitioner",
            "defendant_name": "State",
            "defendant_type": "Respondent",
            "num_appearances": "2",
            "fees_per_appearance": "1000",
            "action": "save",
        }
        data.update(over)
        return data

    def test_the_first_options_are_new_firm_and_new_matter_before_the_existing_names(self):
        text = self.page("?firm=%d" % self.firm_a.pk)
        firm_list = text.split("data-picker-firm>")[1].split("</select>")[0]
        self.assertLess(firm_list.index("New Firm"), firm_list.index("Alpha &amp; Co"))
        self.assertLess(firm_list.index("Choose a firm"), firm_list.index("New Firm"))
        matter_list = text.split("data-picker-matter")[1].split("</select>")[0]
        self.assertLess(matter_list.index("New Matter"), matter_list.index("Matter One"))
        self.assertNotIn("New Matter", self.page())   # no firm chosen: the matter list waits

    def test_a_new_firm_and_matter_are_created_with_the_memo_and_the_memo_boxes_become_the_matter_defaults(self):
        firm_count, matter_count = Firm.objects.count(), Matter.objects.count()
        response = self.post("fees_memo_new", self.memo_post(new_matter_short_name="Asha case", new_client_new="Asha Rao"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Firm.objects.count(), firm_count + 1)
        self.assertEqual(Matter.objects.count(), matter_count + 1)
        memo = Memo.objects.order_by("-pk").first()
        matter = Matter.objects.get(pk=memo.matter_id)
        self.assertEqual(matter.firm.name, "Fresh Firm")
        self.assertEqual(matter.name, "Asha v. State")
        self.assertEqual(matter.short_name, "Asha case")
        self.assertEqual(matter.addressee_line1, "The Registrar")
        self.assertEqual(matter.court_name, "High Court of Test")
        self.assertEqual(matter.client_position, "Petitioner")
        self.assertEqual((matter.plaintiff_name, matter.defendant_name), ("Asha", "State"))
        self.assertIsNone(matter.group_id)
        self.assertEqual(matter.client.name, "Asha Rao")

    def test_a_new_matter_in_an_existing_firm_with_a_partner_and_a_typed_name(self):
        group = self.m2.group
        firm_count = Firm.objects.count()
        response = self.post("fees_memo_new", self.memo_post(
            firm_id=str(self.firm_a.pk), new_firm_name="", new_matter_name="Brand New Matter", new_group_id=str(group.pk)))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Firm.objects.count(), firm_count)
        matter = Matter.objects.get(pk=Memo.objects.order_by("-pk").first().matter_id)
        self.assertEqual((matter.firm_id, matter.name, matter.group_id), (self.firm_a.pk, "Brand New Matter", group.pk))

    def test_a_partner_of_another_firm_is_refused_and_nothing_is_saved(self):
        other_group = self.m3.group
        counts = (Firm.objects.count(), Matter.objects.count(), Memo.objects.count())
        response = self.post("fees_memo_new", self.memo_post(firm_id=str(self.firm_a.pk), new_matter_name="X", new_group_id=str(other_group.pk)))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(counts, (Firm.objects.count(), Matter.objects.count(), Memo.objects.count()))
        text = response.content.decode()
        self.assertIn('value="X"', text)
        self.assertIn("The Registrar", text)

    def test_a_duplicate_firm_name_saves_nothing_and_keeps_what_was_typed(self):
        counts = (Firm.objects.count(), Matter.objects.count(), Memo.objects.count())
        response = self.post("fees_memo_new", self.memo_post(new_firm_name="alpha & co"))
        self.assertEqual(response.status_code, 409)
        text = response.content.decode()
        self.assertIn("already exists", text)
        self.assertEqual(counts, (Firm.objects.count(), Matter.objects.count(), Memo.objects.count()))
        self.assertIn('value="alpha &amp; co"', text)
        self.assertIn("The Registrar", text)
        self.assertIn('name="firm_id" value="new"', text)
        self.assertNotIn("data-new-firm hidden", text)
        self.assertNotIn("data-new-matter hidden", text)

    def test_a_duplicate_matter_name_in_a_firm_saves_nothing(self):
        counts = (Matter.objects.count(), Memo.objects.count())
        response = self.post("fees_memo_new", self.memo_post(firm_id=str(self.firm_a.pk), new_matter_name=self.m1.name.upper()))
        self.assertEqual(response.status_code, 409)
        self.assertIn("already exists", response.content.decode())
        self.assertEqual(counts, (Matter.objects.count(), Memo.objects.count()))

    def test_a_memo_that_fails_after_the_firm_and_matter_were_made_leaves_neither(self):
        counts = (Firm.objects.count(), Matter.objects.count(), Memo.objects.count())
        response = self.post("fees_memo_new", self.memo_post(date=""))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(counts, (Firm.objects.count(), Matter.objects.count(), Memo.objects.count()))
        self.assertIn('value="Fresh Firm"', response.content.decode())

    def test_a_blank_firm_name_or_a_matter_with_no_name_and_no_parties_is_refused(self):
        counts = (Firm.objects.count(), Matter.objects.count(), Memo.objects.count())
        self.assertEqual(self.post("fees_memo_new", self.memo_post(new_firm_name="  ")).status_code, 422)
        self.assertEqual(self.post("fees_memo_new", self.memo_post(plaintiff_name="", defendant_name="")).status_code, 422)
        self.assertEqual(counts, (Firm.objects.count(), Matter.objects.count(), Memo.objects.count()))

    def test_save_as_draft_creates_the_firm_and_matter_too(self):
        response = self.post("fees_memo_new", self.memo_post(action="draft"))
        self.assertEqual(response.status_code, 302)
        memo = Memo.objects.order_by("-pk").first()
        self.assertTrue(memo.is_draft)
        self.assertEqual(Matter.objects.get(pk=memo.matter_id).firm.name, "Fresh Firm")

    def test_a_new_matter_cannot_be_added_to_an_archived_firm(self):
        firms.set_firm_status(self.profile, self.firm_b.pk, "archived")
        counts = (Matter.objects.count(), Memo.objects.count())
        response = self.post("fees_memo_new", self.memo_post(firm_id=str(self.firm_b.pk), new_matter_name="Late"))
        self.assertEqual(response.status_code, 422)
        self.assertIn("archived firm", response.content.decode())
        self.assertEqual(counts, (Matter.objects.count(), Memo.objects.count()))

    def test_another_profiles_firm_is_not_usable_for_a_new_matter(self):
        counts = (Matter.objects.count(), Memo.objects.count())
        response = self.post("fees_memo_new", self.memo_post(firm_id=str(self.other_seed["firm_a"].pk), new_matter_name="Sneaky"))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(counts, (Matter.objects.count(), Memo.objects.count()))

    def test_without_javascript_the_picker_link_opens_the_new_firm_and_new_matter_boxes(self):
        text = self.page("?firm=new&matter=new")
        self.assertIn('<option value="new" selected>New Firm</option>', text)
        self.assertIn('<option value="new" selected>New Matter</option>', text)
        self.assertIn('name="firm_id" value="new"', text)
        self.assertIn('name="matter_id" value="new"', text)
        self.assertIn('name="new_firm_name"', text)
        self.assertNotIn("data-new-firm hidden", text)
        self.assertNotIn("data-new-matter hidden", text)

    def test_without_javascript_an_existing_firm_with_new_matter_shows_only_the_matter_boxes(self):
        text = self.page("?firm=%d&matter=new" % self.firm_a.pk)
        self.assertIn("data-new-firm hidden", text)
        self.assertNotIn("data-new-matter hidden", text)
        self.assertIn('name="firm_id" value="%d"' % self.firm_a.pk, text)
        self.assertIn('name="matter_id" value="new"', text)

    def test_the_boxes_stay_hidden_for_an_ordinary_page_and_the_ids_are_not_duplicated(self):
        text = self.page()
        self.assertIn("data-new-firm hidden", text)
        self.assertIn("data-new-matter hidden", text)
        self.assertEqual(text.count('id="mp-firm"'), 1)
        self.assertEqual(text.count('name="new_firm_name"'), 1)

    def test_picker_json_lists_the_partners_and_clients_of_the_firm(self):
        out = self.picker_json(firm=self.firm_a.pk)
        self.assertIn("Second Group", [p["name"] for p in out["partners"]])
        self.assertIsInstance(out["clients"], list)
        self.assertEqual(self.picker_json()["partners"], [])


class FirmNameAddresseeTests(PickerBase):
    """D261: a new memo is addressed to the firm when nothing else is set."""

    def addressee(self, text):
        return text.split('name="addressee_line1" value="')[1].split('"')[0]

    def test_a_matter_with_a_blank_addressee_starts_the_memo_with_the_firm_name(self):
        Matter.objects.filter(pk=self.m2.pk).update(addressee_line1="")
        self.assertEqual(self.addressee(self.page("?matter=%d" % self.m2.pk)), "Alpha &amp; Co")
        out = self.client.get(reverse("fees_memo_matter_defaults"), {"matter": self.m2.pk}).json()
        self.assertEqual(out["fields"]["addressee_line1"], "Alpha & Co")

    def test_a_matters_own_addressee_still_wins(self):
        self.assertEqual(self.addressee(self.page("?matter=%d" % self.m1.pk)), "To Alpha")

    def test_without_javascript_a_new_matter_in_a_firm_starts_with_the_firm_name(self):
        self.assertEqual(self.addressee(self.page("?firm=%d&matter=new" % self.firm_a.pk)), "Alpha &amp; Co")

    def new_post(self, **over):
        data = {"firm_id": "new", "matter_id": "new", "new_firm_name": "Fresh Firm", "date": "2026-08-10", "addressee_line1": "",
                "plaintiff_name": "Asha", "defendant_name": "State", "num_appearances": "1", "fees_per_appearance": "1000", "action": "save"}
        data.update(over)
        return data

    def test_a_blank_addressee_with_a_new_firm_becomes_the_firm_name_on_the_memo_and_the_matter(self):
        self.assertEqual(self.post("fees_memo_new", self.new_post()).status_code, 302)
        memo = Memo.objects.order_by("-pk").first()
        self.assertEqual(memo.addressee_line1, "Fresh Firm")
        self.assertEqual(Matter.objects.get(pk=memo.matter_id).addressee_line1, "Fresh Firm")

    def test_a_blank_addressee_with_a_new_matter_in_a_firm_becomes_that_firm_name(self):
        self.post("fees_memo_new", self.new_post(firm_id=str(self.firm_a.pk), new_firm_name="", new_matter_name="Another One"))
        memo = Memo.objects.order_by("-pk").first()
        self.assertEqual((memo.addressee_line1, Matter.objects.get(pk=memo.matter_id).addressee_line1), ("Alpha & Co", "Alpha & Co"))

    def test_a_typed_addressee_is_kept(self):
        self.post("fees_memo_new", self.new_post(addressee_line1="The Registrar"))
        self.assertEqual(Memo.objects.order_by("-pk").first().addressee_line1, "The Registrar")


class BlankAddresseeMigrationTests(PickerBase):
    def test_the_migration_fills_only_blank_addressees(self):
        import importlib

        from django.apps import apps

        Matter.objects.filter(pk=self.m2.pk).update(addressee_line1="  ")
        module = importlib.import_module("fees.migrations.0033_blank_addressee_takes_firm_name")
        module.firm_name_into_blank_line1(apps, None)
        self.assertEqual(Matter.objects.get(pk=self.m2.pk).addressee_line1, "Alpha & Co")
        self.assertEqual(Matter.objects.get(pk=self.m1.pk).addressee_line1, "To Alpha")

