"""Owner round 2026-11: remove Name / Short name from the matter form, the Plaintiff v. Defendant name, Memos opening on All Years,
custom amounts hidden until ticked, and the Plaintiff type / Defendant type show-or-hide tags."""
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

from fees.errors import FeesError
from fees.exports import word
from fees.exports.placeholders import FLAG_ALIASES, build_placeholder_map, is_known_tag
from fees.models import FeesSettings, Group, Matter, Memo, Payment
from fees.services import matters
from fees.services import settings as settings_service
from fees.tests.test_views_write import WriteBase


class AutoNameTests(SimpleTestCase):
    def test_both_parties(self):
        self.assertEqual(matters.auto_name("Ram", "Shyam"), "Ram v. Shyam")

    def test_parties_are_trimmed(self):
        self.assertEqual(matters.auto_name("  Ram ", " Shyam  "), "Ram v. Shyam")

    def test_one_party_gives_just_that_party(self):
        self.assertEqual(matters.auto_name("Ram", ""), "Ram")
        self.assertEqual(matters.auto_name(None, "Shyam"), "Shyam")

    def test_no_party_gives_nothing(self):
        self.assertEqual(matters.auto_name("", "  "), "")
        self.assertEqual(matters.auto_name(None, None), "")

    def test_cut_to_the_name_limit(self):
        self.assertLessEqual(len(matters.auto_name("P" * 100, "D" * 100)), matters.MAX_MATTER_NAME)


class MatterNameSettingTests(WriteBase):
    def setUp(self):
        super().setUp()
        self.firm = self.seed["firm_a"]
        self.group = Group.objects.filter(firm=self.firm).first()

    def matter_post(self, **over):
        data = {"firm_id": str(self.firm.pk), "group_id": str(self.group.pk)}
        data.update(over)
        return data

    def make(self, name, **fields):
        return matters.create_matter(self.profile, self.firm.pk, self.group.pk, name, **fields)

    def edit(self, matter, **post):
        return self.post("fees_matter_edit", self.matter_post(**post), {"matter_id": matter.pk})

    # ---- the two settings ----
    def test_both_settings_are_off_by_default(self):
        config = settings_service.get_settings(self.profile)
        self.assertIs(config["hide_matter_name"], False)
        self.assertIs(config["hide_matter_short_name"], False)

    def test_the_settings_save_from_the_settings_page(self):
        response = self.post("fees_settings", {"tab": "memos", "hide_matter_name": "1", "hide_matter_short_name": "0"})
        self.assertEqual(response.status_code, 302)
        config = settings_service.get_settings(self.profile)
        self.assertIs(config["hide_matter_name"], True)
        self.assertIs(config["hide_matter_short_name"], False)

    def test_the_settings_are_per_profile(self):
        settings_service.update_settings(self.profile, {"hide_matter_name": True})
        self.assertIs(settings_service.get_settings(self.other_profile)["hide_matter_name"], False)

    # ---- the matter form ----
    def test_the_form_shows_both_boxes_by_default(self):
        html = self.client.get(reverse("fees_matter_new"), {"firm": self.firm.pk}).content.decode()
        self.assertIn('name="name"', html)
        self.assertIn('name="short_name"', html)

    def test_the_form_has_no_name_box_when_removed(self):
        settings_service.update_settings(self.profile, {"hide_matter_name": True})
        html = self.client.get(reverse("fees_matter_new"), {"firm": self.firm.pk}).content.decode()
        self.assertNotIn('name="name"', html)
        self.assertIn('name="short_name"', html)

    def test_the_form_has_no_short_name_box_when_removed(self):
        settings_service.update_settings(self.profile, {"hide_matter_short_name": True})
        html = self.client.get(reverse("fees_matter_new"), {"firm": self.firm.pk}).content.decode()
        self.assertIn('name="name"', html)
        self.assertNotIn('name="short_name"', html)

    def test_a_removed_short_name_is_kept_on_save(self):
        matter = self.make("Keep Short", short_name="KEEP")
        settings_service.update_settings(self.profile, {"hide_matter_short_name": True})
        response = self.edit(matter, name="Keep Short Edited")
        self.assertEqual(response.status_code, 302)
        matter.refresh_from_db()
        self.assertEqual(matter.name, "Keep Short Edited")
        self.assertEqual(matter.short_name, "KEEP")

    def test_a_shown_short_name_can_still_be_cleared(self):
        matter = self.make("Clear Short", short_name="GONE")
        self.edit(matter, name="Clear Short", short_name="")
        matter.refresh_from_db()
        self.assertEqual(matter.short_name, "")

    # ---- the Plaintiff v. Defendant name ----
    def test_a_blank_name_becomes_plaintiff_v_defendant(self):
        response = self.post("fees_matter_new", self.matter_post(name="", plaintiff_name="Ram", defendant_name="Shyam"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Matter.objects.filter(profile=self.profile, name="Ram v. Shyam").exists())

    def test_a_removed_name_box_names_the_matter_from_its_parties(self):
        settings_service.update_settings(self.profile, {"hide_matter_name": True})
        self.post("fees_matter_new", self.matter_post(plaintiff_name="Sita", defendant_name="Gita"))
        self.assertTrue(Matter.objects.filter(profile=self.profile, name="Sita v. Gita").exists())

    def test_a_typed_name_wins(self):
        self.post("fees_matter_new", self.matter_post(name="Typed Name", plaintiff_name="Ram", defendant_name="Shyam"))
        self.assertTrue(Matter.objects.filter(profile=self.profile, name="Typed Name").exists())
        self.assertFalse(Matter.objects.filter(profile=self.profile, name="Ram v. Shyam").exists())

    def test_no_name_and_no_parties_is_refused(self):
        count = Matter.objects.filter(profile=self.profile).count()
        response = self.post("fees_matter_new", self.matter_post(name=""))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(Matter.objects.filter(profile=self.profile).count(), count)
        with self.assertRaises(FeesError) as ctx:
            self.make("")
        self.assertEqual(ctx.exception.code, "INVALID_MATTER_NAME")

    def test_the_service_names_a_matter_from_its_parties(self):
        matter = self.make("  ", plaintiff_name="A", defendant_name="B")
        self.assertEqual(matter.name, "A v. B")

    def test_two_unnamed_matters_with_the_same_parties_clash(self):
        self.make("", plaintiff_name="A", defendant_name="B")
        with self.assertRaises(FeesError) as ctx:
            self.make("", plaintiff_name="A", defendant_name="B")
        self.assertEqual(ctx.exception.code, "DUPLICATE_MATTER_NAME")

    def test_clearing_the_name_on_edit_re_derives_it(self):
        matter = self.make("Old Name", plaintiff_name="A", defendant_name="B")
        self.edit(matter, name="", plaintiff_name="A", defendant_name="B")
        matter.refresh_from_db()
        self.assertEqual(matter.name, "A v. B")

    def test_an_auto_named_matter_follows_its_parties_while_the_name_box_is_removed(self):
        matter = self.make("", plaintiff_name="A", defendant_name="B")
        settings_service.update_settings(self.profile, {"hide_matter_name": True})
        self.edit(matter, plaintiff_name="A", defendant_name="C")
        matter.refresh_from_db()
        self.assertEqual(matter.name, "A v. C")

    def test_a_typed_name_does_not_follow_the_parties(self):
        matter = self.make("Typed Name", plaintiff_name="A", defendant_name="B")
        settings_service.update_settings(self.profile, {"hide_matter_name": True})
        self.edit(matter, plaintiff_name="A", defendant_name="C")
        matter.refresh_from_db()
        self.assertEqual(matter.name, "Typed Name")


class MemosOpenOnAllYearsTests(WriteBase):
    CURRENT = "2026-27"

    def setUp(self):
        super().setUp()
        Payment.objects.filter(profile=self.profile).delete()
        Memo.objects.filter(profile=self.profile).delete()
        self.new_memo(date="2026-07-15")
        self.new_memo(date="2025-05-02")

    def open(self, name="fees_memos", query=None):
        with mock.patch("fees.views_memos.current_financial_year", return_value=self.CURRENT):
            return self.client.get(reverse(name), query or {})

    def test_off_by_default_so_the_current_year_is_chosen(self):
        self.assertIs(settings_service.get_settings(self.profile)["memos_default_all_years"], False)
        response = self.open()
        self.assertEqual(response.context["filters"]["financial_year"], self.CURRENT)
        self.assertEqual(len(response.context["items"]), 1)

    def test_on_the_page_opens_on_all_years(self):
        settings_service.update_settings(self.profile, {"memos_default_all_years": True})
        response = self.open()
        self.assertNotIn("financial_year", response.context["filters"])
        self.assertEqual(len(response.context["items"]), 2)
        self.assertNotIn(" selected>", response.content.decode().split('name="fy"', 1)[1].split("</select>", 1)[0])

    def test_on_a_year_in_the_link_is_still_used(self):
        settings_service.update_settings(self.profile, {"memos_default_all_years": True})
        response = self.open(query={"fy": "2025-26"})
        self.assertEqual(response.context["filters"]["financial_year"], "2025-26")
        self.assertEqual(len(response.context["items"]), 1)

    def test_the_setting_saves_from_the_settings_page(self):
        response = self.post("fees_settings", {"tab": "years", "memos_default_all_years": "1"})
        self.assertEqual(response.status_code, 302)
        self.assertIs(settings_service.get_settings(self.profile)["memos_default_all_years"], True)
        self.post("fees_settings", {"tab": "years", "memos_default_all_years": "0"})
        self.assertIs(settings_service.get_settings(self.profile)["memos_default_all_years"], False)

    def test_the_setting_is_per_profile(self):
        settings_service.update_settings(self.profile, {"memos_default_all_years": True})
        self.assertIs(FeesSettings.objects.get(profile=self.other_profile).memos_default_all_years, False)


class CustomAmountsTickTests(WriteBase):
    def memo_post(self, **over):
        data = {
            "matter_id": str(self.seed["matter_1"].pk),
            "date": "2026-08-10",
            "addressee_line1": "Typed addressee",
            "num_appearances": "2",
            "fees_per_appearance": "1000",
            "action": "save",
        }
        data.update(over)
        return data

    def saved(self):
        return Memo.objects.filter(profile=self.profile, addressee_line1="Typed addressee").get()

    def test_the_form_has_a_named_tick_and_a_box_group_for_the_script_to_hide(self):
        html = self.client.get(reverse("fees_memo_new")).content.decode()
        self.assertIn('name="custom_amounts"', html)
        self.assertIn('name="custom_amounts_present"', html)
        self.assertIn("data-custom-boxes", html)

    def test_the_script_hides_the_boxes_until_the_tick_is_on(self):
        from pathlib import Path

        script = (Path(__file__).resolve().parents[2] / "static" / "js" / "fees" / "memo-form.js").read_text()
        self.assertIn("customBoxes.hidden = !on", script)

    def test_the_style_sheet_lets_the_hidden_attribute_win_over_the_grid(self):
        # .memo-grid sets display:grid, which overrides [hidden] unless a rule says otherwise (the boxes stayed visible without it).
        from pathlib import Path

        css = (Path(__file__).resolve().parents[2] / "static" / "css" / "fees.css").read_text()
        self.assertIn("[data-custom-boxes][hidden] { display: none; }", css)

    def test_ticked_custom_amounts_are_used(self):
        self.post("fees_memo_new", self.memo_post(custom_amounts_present="1", custom_amounts="1", custom_total_fees="7000"))
        self.assertEqual(self.saved().total_fees, Decimal("7000.00"))

    def test_unticked_custom_amounts_are_ignored_even_if_a_box_holds_a_figure(self):
        self.post("fees_memo_new", self.memo_post(custom_amounts_present="1", custom_total_fees="7000", custom_fees_appearances="500"))
        memo = self.saved()
        self.assertEqual(memo.total_fees, Decimal("2000.00"))
        self.assertIsNone(memo.custom_total_fees)
        self.assertIsNone(memo.custom_fees_appearances)

    def test_unticking_on_edit_removes_the_custom_amounts(self):
        self.post("fees_memo_new", self.memo_post(custom_amounts_present="1", custom_amounts="1", custom_total_fees="7000"))
        memo = self.saved()
        self.post("fees_memo_edit", self.memo_post(custom_amounts_present="1"), {"memo_id": memo.pk})
        memo.refresh_from_db()
        self.assertEqual(memo.total_fees, Decimal("2000.00"))
        self.assertIsNone(memo.custom_total_fees)

    def test_a_post_without_the_marker_still_reads_the_boxes(self):
        self.post("fees_memo_new", self.memo_post(custom_total_fees="7000"))
        self.assertEqual(self.saved().total_fees, Decimal("7000.00"))


def memo_with_types(**over):
    memo = {"plaintiff_name": "Ram", "defendant_name": "Shyam", "plaintiff_type": "Plaintiff", "defendant_type": "Defendant"}
    memo.update(over)
    return memo


class PartyTypeTagTests(SimpleTestCase):
    def test_the_flags_and_their_short_names_exist(self):
        self.assertEqual(FLAG_ALIASES["SHOW_PLAINTIFF_TYPE"], "IF_PL_TYPE")
        self.assertEqual(FLAG_ALIASES["SHOW_DEFENDANT_TYPE"], "IF_DEF_TYPE")

    def test_a_template_with_the_tags_is_accepted(self):
        for name in ("#SHOW_PLAINTIFF_TYPE", "/SHOW_PLAINTIFF_TYPE", "#IF_PL_TYPE", "/IF_PL_TYPE",
                     "#SHOW_DEFENDANT_TYPE", "/SHOW_DEFENDANT_TYPE", "#IF_DEF_TYPE", "/IF_DEF_TYPE"):
            self.assertTrue(is_known_tag(name), name)

    def test_both_types_filled_in(self):
        mapping = build_placeholder_map(memo_with_types())
        for key in ("SHOW_PLAINTIFF_TYPE", "IF_PL_TYPE", "SHOW_DEFENDANT_TYPE", "IF_DEF_TYPE"):
            self.assertIs(mapping[key], True, key)

    def test_a_blank_type_hides_only_its_own_flag(self):
        mapping = build_placeholder_map(memo_with_types(plaintiff_type="", defendant_type="  "))
        for key in ("SHOW_PLAINTIFF_TYPE", "IF_PL_TYPE", "SHOW_DEFENDANT_TYPE", "IF_DEF_TYPE"):
            self.assertIs(mapping[key], False, key)
        # The names still show: the type flags do not depend on them.
        self.assertIs(mapping["SHOW_PLAINTIFF"], True)
        self.assertIs(mapping["SHOW_DEFENDANT"], True)
        mapping = build_placeholder_map(memo_with_types(defendant_type=""))
        self.assertIs(mapping["IF_PL_TYPE"], True)
        self.assertIs(mapping["IF_DEF_TYPE"], False)

    def test_the_type_does_not_need_a_name(self):
        mapping = build_placeholder_map(memo_with_types(plaintiff_name="", plaintiff_type="Petitioner"))
        self.assertIs(mapping["IF_PL"], False)
        self.assertIs(mapping["IF_PL_TYPE"], True)

    def test_a_section_with_the_type_flag_is_kept_or_dropped_in_the_document(self):
        xml = (
            "<w:p><w:r><w:t>{{#IF_PL_TYPE}}PT {{L12}}{{/IF_PL_TYPE}}</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>{{#SHOW_DEFENDANT_TYPE}}DT {{LINE_14_DEFENDANT_TYPE}}{{/SHOW_DEFENDANT_TYPE}}</w:t></w:r></w:p>"
        )
        shown = word.render_xml(xml, build_placeholder_map(memo_with_types()))
        self.assertIn("PT Plaintiff", shown)
        self.assertIn("DT Defendant", shown)
        hidden = word.render_xml(xml, build_placeholder_map(memo_with_types(plaintiff_type="", defendant_type="")))
        self.assertNotIn("PT", hidden)
        self.assertNotIn("DT", hidden)
        half = word.render_xml(xml, build_placeholder_map(memo_with_types(defendant_type="")))
        self.assertIn("PT Plaintiff", half)
        self.assertNotIn("DT", half)
