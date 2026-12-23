"""Fee Register user interface (Phase 8): the page shell, and a base class later UI tests reuse.

``UiPageBase`` renders a page as a signed-in user and checks the things every page must have: status 200, the
landmarks (header, main, program navigation), the skip link, the stylesheet, a single page heading, and no em dash.
Later screens subclass it and add their own checks on top of ``assert_page``.
"""
import io
import re

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from fees.models import Client, FeesSettings, Group, Matter, Memo, Payment, PeriodAdjustment, SavedView
from fees.services import dashboard, memos, payments
from fees.services.financial_year import current_financial_year
from fees.tests import xlsx_support as xs
from fees.tests.test_dashboard import make_memo
from fees.tests.test_views_read import SeededViewsBase

EM_DASH = "\u2014"
NAV_LABELS = ["Statistics", "Memos", "Firms", "Feebook", "Outstanding", "History"]


@override_settings(SECURE_SSL_REDIRECT=False)
class UiPageBase(SeededViewsBase):
    """Seeded profile plus helpers that render a page and check the parts every page shares."""

    def page(self, name, kwargs=None, query="", user=None):
        """GET a page as ``user`` (the Reader by default) and return the response."""
        self.login(user or self.reader)
        if name in ("fees_memos", "fees_memo_drafts", "fees_feebook") and "fy=" not in query:
            # These lists open on the current financial year; the seeded rows span two years, so ask for every year.
            query += ("&" if "?" in query else "?") + "fy="
        return self.client.get(reverse(name, kwargs=kwargs or {}) + query)

    def html(self, response):
        return response.content.decode("utf-8")

    def assert_page(self, response, label=""):
        """The checks every Fee Register page passes."""
        self.assertEqual(response.status_code, 200, label)
        text = self.html(response)
        self.assertNotIn(EM_DASH, text, label)
        self.assertIn('<html lang="en">', text, label)
        self.assertEqual(len(re.findall(r"<main[ >]", text)), 1, label)
        self.assertIn('<main id="main">', text, label)
        self.assertIn('href="#main"', text, label)
        self.assertIn('<header class="site-header"', text, label)
        self.assertIn('<nav class="program-nav" aria-label="Main">', text, label)
        self.assertIn("css/fees.css", text, label)
        self.assertEqual(len(re.findall(r"<h1[ >]", text)), 1, label)  # exactly one, visible or visually hidden
        return text

    def assert_no_unlabelled_controls(self, text, label=""):
        """Every text, search, select or file input has an id with a label for it, or an aria-label, or sits inside a label."""
        for match in re.finditer(r"<(input|select|textarea)\b([^>]*)>", text):
            attrs = match.group(2)
            if re.search(r'type="(hidden|submit|button|checkbox|radio)"', attrs):
                continue
            if "aria-label" in attrs:
                continue
            ident = re.search(r'\bid="([^"]+)"', attrs)
            if ident and ('for="%s"' % ident.group(1)) in text:
                continue
            before = text[: match.start()]
            self.assertGreater(before.rfind("<label"), before.rfind("</label>"), "%s: unlabelled %s" % (label, match.group(0)))


class ShellTests(UiPageBase):
    PAGES = (
        ("fees_dashboard", ""),
        ("fees_memos", ""),
        ("fees_memo_drafts", ""),
        ("fees_firms", ""),
        ("fees_feebook", ""),
        ("fees_outstanding", ""),
        ("fees_settings", ""),
        ("fees_backup", ""),
        ("fees_search_page", "?q=alpha"),
    )

    def test_every_page_has_the_shell(self):
        for name, query in self.PAGES:
            with self.subTest(page=name):
                # Backup carries payment details, so it is open to an Editor only (Readers get 403).
                user = self.editor if name == "fees_backup" else None
                self.assert_page(self.page(name, query=query, user=user), name)

    def test_search_and_filter_inputs_are_labelled(self):
        for name, query in (("fees_memos", ""), ("fees_search_page", "?q=alpha")):
            with self.subTest(page=name):
                self.assert_no_unlabelled_controls(self.html(self.page(name, query=query)), name)

    def test_program_nav_order_and_current_page(self):
        # The seeded profile has Statistics switched off, which leaves it out of the menu; switch it on.
        get_user_model().objects.update(statistics_enabled=True)
        text = self.html(self.page("fees_memos"))
        nav = text[text.index('<nav class="program-nav"'):text.index("</nav>")]
        positions = [nav.index(">%s</a>" % label) for label in NAV_LABELS]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(nav.count('aria-current="page"'), 1)
        self.assertRegex(nav, r'<a href="%s" class="on" aria-current="page">Memos</a>' % re.escape(reverse("fees_memos")))

    def test_statistics_is_left_out_when_switched_off(self):
        get_user_model().objects.update(statistics_enabled=False)
        nav = self.html(self.page("fees_memos"))
        nav = nav[nav.index('<nav class="program-nav"'):nav.index("</nav>")]
        self.assertNotIn(">Statistics</a>", nav)
        self.assertNotIn(">Dashboard</a>", nav)
        self.assertEqual(nav.count('href="%s"' % reverse("fees_dashboard")), 0)

    def test_statistics_entry_is_current_on_the_dashboard_and_statistics_pages(self):
        get_user_model().objects.update(statistics_enabled=True)
        for name in ("fees_dashboard", "fees_statistics"):
            with self.subTest(page=name):
                text = self.html(self.page(name))
                nav = text[text.index('<nav class="program-nav"'):text.index("</nav>")]
                self.assertEqual(nav.count('aria-current="page"'), 1)
                self.assertRegex(nav, r'<a href="%s" class="on" aria-current="page">Statistics</a>' % re.escape(reverse("fees_dashboard")))
                self.assertNotIn(">Dashboard</a>", nav)

    def test_statistics_show_by_names_month_quarter_and_financial_year(self):
        get_user_model().objects.update(statistics_enabled=True)
        text = self.html(self.page("fees_statistics"))
        for value, label in (("month", "Month"), ("quarter", "Quarter"), ("financialYear", "Financial Year")):
            self.assertRegex(text, r'<option value="%s"( selected)?>%s</option>' % (value, label))

    def test_body_carries_the_ledger_class_and_stylesheet_order(self):
        text = self.html(self.page("fees_memos"))
        self.assertRegex(text, r'<body class="ledger w-\dxl">')
        self.assertLess(text.index("css/site.css"), text.index("css/ledger.css"))
        self.assertLess(text.index("css/ledger.css"), text.index("css/fees.css"))

    def test_program_name_links_to_the_dashboard(self):
        text = self.html(self.page("fees_firms"))
        self.assertIn('<span class="brand"><a href="%s" title="' % reverse("fees_dashboard"), text)

    def test_search_icon_and_bar(self):
        text = self.html(self.page("fees_memos"))
        self.assertIn('data-search-toggle aria-controls="search-pop" aria-expanded="false" aria-label="Search"', text)
        self.assertIn('<div class="search-pop" id="search-pop" hidden>', text)
        self.assertIn('role="search" method="get" action="%s"' % reverse("fees_search_page"), text)
        self.assertIn('for="search-pop-q"', text)
        # The diary's own search script must not attach to this form.
        self.assertNotIn("search-pop-form", text)

    def test_search_bar_keeps_the_query(self):
        text = self.html(self.page("fees_search_page", query="?q=alpha"))
        self.assertIn('name="q" value="alpha"', text)

    def test_scripts_and_styles_are_local_and_in_order(self):
        text = self.html(self.page("fees_memos"))
        self.assertLess(text.index("css/tokens.css"), text.index("css/site.css"))
        self.assertLess(text.index("css/site.css"), text.index("css/fees.css"))
        self.assertIn("js/fees/money.js", text)
        self.assertIn("js/fees/columns.js", text)
        self.assertNotRegex(text, r'(?:src|href)="https?://')

    def test_back_bar_only_when_a_page_asks_for_it(self):
        self.assertNotIn('class="crumb-row"', self.html(self.page("fees_memos")))


class ConfirmPageTests(UiPageBase):
    def test_clear_confirm_page(self):
        text = self.assert_page(self.page("fees_backup_clear", user=self.admin), "clear")
        self.assertIn('class="confirm warning-box"', text)
        self.assertIn('name="confirmation"', text)
        self.assertIn("Cancel", text)

    def test_busy_page_is_a_complete_document(self):
        from django.template.loader import render_to_string

        text = render_to_string("fees/busy.html")
        self.assertIn('<html lang="en">', text)
        self.assertIn('<main id="main"', text)  # the landmark the skip link targets (it also carries a class)
        self.assertNotIn(EM_DASH, text)


class PagerTests(UiPageBase):
    def render_pager(self, **meta):
        from django.template.loader import render_to_string

        return render_to_string("fees/_pager.html", {"meta": meta, "query_string": "fy=2026-27"})

    def test_pager_is_hidden_for_one_page(self):
        self.assertEqual(self.render_pager(page=1, total_pages=1, has_prev=False, has_next=False).strip(), "")

    def test_pager_links_keep_the_filters(self):
        text = self.render_pager(page=2, total_pages=3, has_prev=True, has_next=True)
        self.assertIn('<nav class="pager" aria-label="Pages">', text)
        self.assertIn('href="?fy=2026-27&amp;page=1"', text)
        self.assertIn('href="?fy=2026-27&amp;page=3"', text)
        self.assertIn("Page 2 of 3", text)

    def test_first_page_has_no_previous_link(self):
        text = self.render_pager(page=1, total_pages=3, has_prev=False, has_next=True)
        self.assertNotIn('rel="prev"', text)
        self.assertIn('aria-disabled="true"', text)


class TableFooterTests(UiPageBase):
    def test_footer_formats_figures_with_the_unit(self):
        from django.template.loader import render_to_string

        text = render_to_string(
            "fees/_table_footer.html",
            {"label_span": 2, "label": "Total (3)", "figures": [1234567, 50], "trailing": 1, "money_unit": "full"},
        )
        self.assertIn('<th scope="row" colspan="2">Total (3)</th>', text)
        self.assertIn('<td class="money">12,34,567</td>', text)
        self.assertIn('<td class="money">50</td>', text)
        self.assertIn('<td colspan="1"></td>', text)


class MemoScreenTests(UiPageBase):
    """T8.2: memo list, drafts, memo form and memo detail."""

    def test_memo_list_has_table_landmarks(self):
        text = self.assert_page(self.page("fees_memos"), "memos")
        self.assertIn('<th scope="col" class="memo-no" data-col-fixed>Memo No.</th>', text)
        self.assertIn('<th scope="row" colspan="4">Total (', text)
        self.assertIn('data-fees-columns="memos"', text)
        self.assertIn('aria-label="Memo actions"', text)
        self.assertIn('class="status-legend"', text)
        for word in ("Paid", "Unpaid", "Overdue", "Written Off"):
            self.assertIn("</span>%s</span>" % word, text)
        self.assertIn(">Draft Memos</a>", text)
        self.assertNotIn(">Payment</a>", text)
        self.assert_no_unlabelled_controls(text, "memos")

    def test_memos_filters_are_firm_partner_and_matter_on_the_bar(self):
        for name in ("fees_memos", "fees_memo_drafts"):
            text = self.html(self.page(name))
            bar = text[text.index('class="filters"'):text.index("</form>", text.index('class="filters"'))]
            self.assertNotIn("View Filters", bar, name)
            self.assertIn('href="%s">Reset Filters</a>' % reverse(name), bar)     # owner round 2026-11
            self.assertNotIn("<dialog", bar, name)
            self.assertEqual('name="unpaid"' in bar, name == "fees_memos", name)   # Outstanding Only, on Memos
            self.assertLess(bar.index('name="fy"'), bar.index('name="firm"'))
            self.assertLess(bar.index('name="firm"'), bar.index('name="group"'))
            self.assertLess(bar.index('name="group"'), bar.index('name="matter"'))
            self.assertEqual(bar.count(' class="capped"'), 3, name)
            self.assertEqual(bar.count("this.form.submit()"), 5 if name == "fees_memos" else 4, name)   # each applies at once

    def test_outstanding_all_memos_filters_apply_at_once_with_capped_lists(self):
        text = self.html(self.page("fees_outstanding_detail"))
        start = text.index('aria-label="Filter outstanding memos"')
        bar = text[start:text.index("</form>", start)]
        self.assertEqual(bar.count('<button type="submit">Filter</button>'), bar.count('<noscript><button type="submit">Filter</button></noscript>'))
        for name in ("firm", "group", "client"):
            self.assertRegex(bar, r'<select name="%s" class="capped" onchange="' % name)
        for name in ("view", "sort"):
            self.assertIn('<select name="%s" onchange="this.form.submit()"' % name, bar)

    def test_editor_ticks_memos_to_pay_instead_of_a_payment_button(self):
        editor = self.html(self.page("fees_memos", user=self.editor))
        self.assertNotIn(">Payment</a>", editor)
        self.assertIn('<form method="get" action="%s" data-pay-form' % reverse("fees_payment_new"), editor)
        self.assertIn(">Pay Ticked Memos</button>", editor)
        head = editor[editor.index("<thead>"):editor.index("</thead>")]
        self.assertLess(head.index("Select to pay"), head.index(">Memo No.</th>"))   # the tick column is on the far left
        ticks = editor.count('type="checkbox" name="memo"')
        self.assertGreater(ticks, 0)
        self.assertIn("js/fees/outstanding.js", editor)
        FeesSettings.objects.update_or_create(profile=self.profile, defaults={"hide_payment_when_paid": True})
        hidden = self.html(self.page("fees_memos", user=self.editor))
        self.assertLessEqual(hidden.count('type="checkbox" name="memo"'), ticks)
        reader = self.html(self.page("fees_memos"))
        self.assertNotIn("data-pay-form", reader)
        self.assertNotIn('name="memo"', reader)

    def test_pay_ticked_memos_is_never_greyed_out(self):
        """Owner round 2026-12: the button looks the same with nothing ticked; pressed then, the page says "Please select a memo first"."""
        from pathlib import Path

        for page in (self.page("fees_memos", user=self.editor), self.page("fees_outstanding_detail", user=self.editor)):
            html = self.html(page)
            button = html[html.index('<button type="submit" name="ticked" value="1" class="success">'):]
            self.assertTrue(button.startswith('<button type="submit" name="ticked" value="1" class="success">Pay Ticked Memos</button>'))
            self.assertNotIn("disabled", button[:button.index("</button>")])
        script = (Path(__file__).resolve().parents[2] / "static" / "js" / "fees" / "outstanding.js").read_text()
        self.assertIn("Please select a memo first", script)
        self.assertNotIn(".disabled", script)

    def test_matter_page_ticks_memos_to_pay(self):
        i = self.ids()
        editor = self.html(self.page("fees_matter_detail", {"matter_id": i["matter"]}, user=self.editor))
        self.assertIn(">Pay Ticked Memos</button>", editor)
        self.assertNotIn(">Payment</a>", editor)

    def test_reader_has_no_new_memo_button(self):
        text = self.html(self.page("fees_memos"))
        self.assertNotIn(reverse("fees_memo_new"), text)
        editor = self.html(self.page("fees_memos", user=self.editor))
        self.assertIn('href="%s"' % reverse("fees_memo_new"), editor)

    def test_status_is_words_as_well_as_a_marker(self):
        text = self.html(self.page("fees_memos"))
        self.assertRegex(text, r'<span class="status status-[a-z-]+" title="[A-Za-z ()]+"><span class="status-sq" aria-hidden="true"></span><span class="status-word visually-hidden">[A-Z]')

    def test_status_words_show_when_markers_are_off(self):
        FeesSettings.objects.update_or_create(profile=self.profile, defaults={"show_status_dots": False})
        text = self.html(self.page("fees_memos"))
        self.assertRegex(text, r'<span class="status status-[a-z-]+"><span class="status-word">[A-Z]')
        self.assertNotIn("visually-hidden\">Paid", text)

    def test_drafts_page(self):
        text = self.assert_page(self.page("fees_memo_drafts"), "drafts")
        self.assertIn('data-fees-columns="drafts"', text)
        self.assertIn("status-draft", text)
        self.assertIn("(draft)", text)

    def test_memo_form_works_without_script(self):
        text = self.assert_page(self.page("fees_memo_new", user=self.editor), "form")
        self.assertIn('method="post" action="%s"' % reverse("fees_memo_new"), text)
        for name in ("matter_id", "date", "num_appearances", "fees_per_appearance", "custom_total_fees"):
            self.assertIn('name="%s"' % name, text)
        self.assertIn('name="action" value="draft"', text)
        self.assertIn('name="action" value="save"', text)
        self.assertIn("js/fees/memo-form.js", text)
        # The live total stays hidden until the script shows it.
        self.assertIn("data-fee-total hidden", text)
        self.assertIn('data-totals-url="%s"' % reverse("fees_memo_preview_totals"), text)
        self.assert_no_unlabelled_controls(text, "form")
        # The addressee's second line may run over several lines.
        self.assertRegex(text, r'<textarea name="addressee_line2" rows="1" style="width:100%;resize:vertical"')

    def test_addressee_second_line_keeps_its_line_breaks(self):
        from fees.forms import clean_text
        from fees.models import Memo

        self.assertEqual(clean_text({"addressee_line2": "Mumbai\r\nIndia\n"}, "addressee_line2", Memo), "Mumbai\nIndia")

    def test_reader_sees_the_form_without_the_script_or_save_buttons(self):
        text = self.assert_page(self.page("fees_memo_new"), "form-reader")
        self.assertNotIn("memo-form.js", text)
        self.assertNotIn('name="action"', text)

    def test_edit_form_for_a_numbered_memo_and_a_draft(self):
        i = self.ids()
        numbered = self.assert_page(self.page("fees_memo_edit", {"memo_id": i["memo"]}, user=self.editor), "edit")
        self.assertIn('data-new="0"', numbered)
        self.assertNotIn('value="draft"', numbered)
        draft = self.assert_page(self.page("fees_memo_edit", {"memo_id": i["draft"]}, user=self.editor), "edit-draft")
        self.assertIn('data-draft="1"', draft)
        self.assertIn('value="draft"', draft)

    def test_preview_totals_uses_the_server_rule(self):
        self.login(self.reader)
        response = self.client.get(
            reverse("fees_memo_preview_totals"),
            {"num_appearances": "2", "fees_per_appearance": "1,500", "num_conferences": "1", "fees_per_conference": "500",
             "fees_misc_drafting": "250.50"},
        )
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["total_fees"], "3750.50")
        self.assertIn("thousand", body["words"].lower())

    def test_preview_totals_override_and_errors(self):
        self.login(self.reader)
        url = reverse("fees_memo_preview_totals")
        body = self.client.get(url, {"num_appearances": "2", "fees_per_appearance": "100", "custom_total_fees": "999"}).json()
        self.assertEqual(body["total_fees"], "999.00")
        bad = self.client.get(url, {"fees_per_appearance": "abc"})
        self.assertEqual(bad.status_code, 422)
        self.assertFalse(bad.json()["ok"])
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_memo_detail_with_payments(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_memo_detail", {"memo_id": i["memo"]}), "detail")
        self.assertIn("<h2>Payments</h2>", text)
        self.assertIn('<th scope="col" class="money">Amount</th>', text)
        self.assertIn('<th scope="row" colspan="3">Total fees</th>', text)
        self.assertNotIn(reverse("fees_payment_new"), text)
        self.assertNotIn(reverse("fees_memo_edit", kwargs={"memo_id": i["memo"]}), text)
        self.assertNotIn(reverse("fees_memo_delete", kwargs={"memo_id": i["memo"]}), text)

    def test_memo_detail_for_an_editor_has_the_actions(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_memo_detail", {"memo_id": i["memo"]}, user=self.editor), "detail-editor")
        self.assertIn(reverse("fees_memo_delete", kwargs={"memo_id": i["memo"]}), text)
        self.assertIn(reverse("fees_payment_new"), text)
        self.assert_no_unlabelled_controls(text, "detail-editor")
        draft = self.assert_page(self.page("fees_memo_detail", {"memo_id": i["draft"]}, user=self.editor), "detail-draft")
        self.assertIn(reverse("fees_memo_finalise", kwargs={"memo_id": i["draft"]}), draft)


class FirmScreenTests(UiPageBase):
    """T8.3: firms, firm page with its groups, matter page and the matter form (including a move)."""

    def test_firm_list(self):
        text = self.assert_page(self.page("fees_firms"), "firms")
        self.assertIn('class="firm-list"', text)
        self.assertRegex(text, r'class="firm-status is-(active|archived)">(Active|Archived)</span>')
        self.assertNotIn("+ Matter", text)
        self.assertIn('aria-label="Show firms"', text)
        self.assertNotIn(reverse("fees_firm_new"), text)
        editor = self.html(self.page("fees_firms", user=self.editor))
        self.assertIn('href="%s"' % reverse("fees_firm_new"), editor)
        self.assertNotIn("+ Matter", editor)
        self.assertNotIn("+ Memo", editor)
        self.assertNotIn("New matter for", editor)
        self.assertNotIn("New memo for", editor)
        self.assertIn(">Archive</button>", editor)

    def test_firm_page_for_a_reader_has_no_edit_controls(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_firm_detail", {"firm_id": i["firm"]}), "firm")
        self.assertIn('aria-labelledby="groups-heading"', text)
        self.assertIn('class="breadcrumb" aria-label="Back"', text)
        self.assertNotIn("/groups/add/", text)
        self.assertNotIn("/rename/", text)
        self.assertNotIn("/remove/", text)
        self.assertNotIn(reverse("fees_firm_status", kwargs={"firm_id": i["firm"]}), text)
        self.assertNotIn(reverse("fees_firm_edit", kwargs={"firm_id": i["firm"]}), text)

    def test_firm_page_has_partners_and_clients_buttons(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_firm_detail", {"firm_id": i["firm"]}, user=self.editor), "firm-editor")
        self.assertIn('<a class="button secondary" href="%s">Partners</a>' % reverse("fees_firm_partners", kwargs={"firm_id": i["firm"]}), text)
        self.assertIn('<a class="button secondary" href="%s">Clients</a>' % reverse("fees_firm_clients", kwargs={"firm_id": i["firm"]}), text)
        self.assertNotIn('class="group-pill-link"', text)
        self.assertNotIn(reverse("fees_group_add", kwargs={"firm_id": i["firm"]}), text)
        self.assertIn(reverse("fees_firm_status", kwargs={"firm_id": i["firm"]}), text)
        self.assert_no_unlabelled_controls(text, "firm-editor")

    def test_firm_page_switches_between_partner_wise_and_client_wise(self):
        i = self.ids()
        partner = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}))
        self.assertIn("Partner</strong>", partner)
        self.assertIn('href="?by=client&amp;matters=', partner)
        client = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}, "?by=client"))
        self.assertIn("Client</strong>", client)
        self.assertIn('href="?by=partner&amp;matters=', client)
        self.assertIn("Archived Only", client)

    def test_firm_page_leaves_out_partners_and_clients_with_no_matter_in_the_view(self):
        # Owner round 2026-11: no card for a partner or client without a matter in the chosen view.
        i = self.ids()
        lonely = Group.objects.create(profile=self.profile, firm_id=i["firm"], name="Partner With Nothing")
        archived_only = Group.objects.create(profile=self.profile, firm_id=i["firm"], name="Partner With Archived")
        Matter.objects.create(profile=self.profile, firm_id=i["firm"], group=archived_only, name="Old Matter Zeta", is_archived=True)
        active = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}, "?matters=active"))
        self.assertNotIn(lonely.name, active)
        self.assertNotIn(archived_only.name, active)
        archived = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}, "?matters=archived"))
        self.assertIn(archived_only.name, archived)
        self.assertNotIn(lonely.name, archived)
        everything = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}, "?matters=all"))
        self.assertNotIn(lonely.name, everything)

    def test_firm_page_names_the_other_grouping_beside_each_matter(self):
        # Owner round 2026-11: Partner-wise shows each matter's client, Client-wise its partner.
        i = self.ids()
        group = Group.objects.filter(firm_id=i["firm"]).first()
        matter = Matter.objects.filter(firm_id=i["firm"], is_archived=False).first()
        client = Client.objects.create(profile=self.profile, firm_id=i["firm"], name="Acme Holdings")
        Matter.objects.filter(pk=matter.pk).update(group=group, client=client)
        partner_wise = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}))
        self.assertIn('<span class="matter-other">&middot; Client: Acme Holdings</span>', partner_wise)
        self.assertNotIn("&middot; Partner: ", partner_wise)
        client_wise = self.html(self.page("fees_firm_detail", {"firm_id": i["firm"]}, "?by=client"))
        self.assertIn('<span class="matter-other">&middot; Partner: %s</span>' % escape(group.name), client_wise)
        self.assertNotIn("&middot; Client: ", client_wise)

    def test_partners_page_lists_the_partners_and_links_to_each(self):
        i = self.ids()
        group = Group.objects.filter(firm_id=i["firm"]).first()
        url = reverse("fees_group_detail", kwargs={"firm_id": i["firm"], "group_id": group.pk})
        reader = self.assert_page(self.page("fees_firm_partners", {"firm_id": i["firm"]}), "partners")
        self.assertIn('<a class="firm-name" href="%s">%s</a>' % (url, escape(group.name)), reader)
        self.assertNotIn("/groups/add/", reader)
        editor = self.assert_page(self.page("fees_firm_partners", {"firm_id": i["firm"]}, user=self.editor), "partners-editor")
        self.assertIn(reverse("fees_group_add", kwargs={"firm_id": i["firm"]}), editor)
        self.assert_no_unlabelled_controls(editor, "partners-editor")

    def test_clients_page_lists_the_firms_clients(self):
        i = self.ids()
        client = Client.objects.create(profile=self.profile, firm_id=i["firm"], name="Page Client")
        Matter.objects.filter(pk=i["matter"]).update(client=client)
        text = self.assert_page(self.page("fees_firm_clients", {"firm_id": i["firm"]}, user=self.editor), "clients-editor")
        detail = reverse("fees_firm_client_detail", kwargs={"firm_id": i["firm"], "client_id": client.pk})
        self.assertIn('<a class="firm-name" href="%s">Page Client</a>' % detail, text)
        page = self.assert_page(self.page("fees_firm_client_detail", {"firm_id": i["firm"], "client_id": client.pk}, user=self.editor), "client-of-firm")
        self.assertIn(reverse("fees_matter_detail", kwargs={"matter_id": i["matter"]}), page)
        self.assertIn("Archived Only", page)

    def test_group_page_is_limited_to_its_group(self):
        i = self.ids()
        group = Group.objects.filter(firm_id=i["firm"]).first()
        kwargs = {"firm_id": i["firm"], "group_id": group.pk}
        reader = self.assert_page(self.page("fees_group_detail", kwargs), "group")
        firm_id, group_id = i["firm"], group.pk
        # No Statement button: it showed the same as the Ledger (owner round 2026-11); the address still works.
        self.assertNotIn("%s?group=%d" % (reverse("fees_firm_statement", kwargs={"firm_id": firm_id}), group_id), reader)
        self.assertIn("%s?group=%d" % (reverse("fees_firm_ledger", kwargs={"firm_id": firm_id}), group_id), reader)
        self.assertIn("?firm=%d&amp;group=%d" % (firm_id, group_id), reader)
        self.assertNotIn(reverse("fees_matter_new"), reader)
        self.assertNotIn("Edit Partner", reader)
        editor = self.assert_page(self.page("fees_group_detail", kwargs, user=self.editor), "group-editor")
        self.assertIn("Edit Partner", editor)
        self.assertIn("%s?firm=%d&amp;group=%d" % (reverse("fees_matter_new"), firm_id, group_id), editor)
        self.assertIn(reverse("fees_group_rename", kwargs=kwargs), editor)
        self.assert_no_unlabelled_controls(editor, "group-editor")
        for matter in Matter.objects.filter(firm_id=firm_id).exclude(group=group):
            self.assertNotIn(reverse("fees_matter_detail", kwargs={"matter_id": matter.pk}), editor)

    def test_firm_forms(self):
        i = self.ids()
        new = self.assert_page(self.page("fees_firm_new", user=self.editor), "firm-new")
        self.assertIn('name="name"', new)
        edit = self.assert_page(self.page("fees_firm_edit", {"firm_id": i["firm"]}, user=self.editor), "firm-edit")
        self.assertIn('name="notes"', edit)
        self.assert_no_unlabelled_controls(edit, "firm-edit")
        reader = self.assert_page(self.page("fees_firm_edit", {"firm_id": i["firm"]}), "firm-edit-reader")
        self.assertNotIn(">Save</button>", reader)

    def test_matter_page(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_matter_detail", {"matter_id": i["matter"]}), "matter")
        self.assertIn('data-fees-columns="matter-memos"', text)
        self.assertIn('name="outstanding" value="1" form="matter-filter" onchange="this.form.submit()"> Outstanding Only</label>', text)   # a tick in the table toolbar (it belongs to the matter-filter form)
        self.assertNotIn('class="list-filter" aria-label="Show memos"', text)
        self.assertIn('<th scope="col" class="money">Apps</th>', text)
        self.assertIn('<th scope="col" class="money">Confs</th>', text)
        self.assertNotIn(">Payment</a>", text)
        self.assertNotIn(reverse("fees_matter_archive", kwargs={"matter_id": i["matter"]}), text)
        editor = self.assert_page(self.page("fees_matter_detail", {"matter_id": i["matter"]}, user=self.editor), "matter-editor")
        self.assertIn(reverse("fees_matter_archive", kwargs={"matter_id": i["matter"]}), editor)
        self.assertIn("Edit Or Move Matter", editor)

    def test_matter_form_new_and_move(self):
        i = self.ids()
        new = self.assert_page(self.page("fees_matter_new", user=self.editor), "matter-new")
        self.assert_no_unlabelled_controls(new, "matter-new")
        edit = self.assert_page(self.page("fees_matter_edit", {"matter_id": i["matter"]}, user=self.editor), "matter-edit")
        self.assertIn("change to move this matter", edit)
        self.assertIn('aria-label="Move to another firm"', edit)
        self.assert_no_unlabelled_controls(edit, "matter-edit")
        other = self.seed["firm_b"].pk
        query = "?firm=%d" % other
        moved = self.assert_page(self.page("fees_matter_edit", {"matter_id": i["matter"]}, query=query, user=self.editor), "matter-move")
        self.assertIn('name="firm_id" value="%d"' % other, moved)

    @staticmethod
    def addressee_line1_value(page):
        tag = re.search(r'<input\b[^>]*\bname="addressee_line1"[^>]*>', page)
        assert tag, "no addressee_line1 input"
        return re.search(r'\bvalue="([^"]*)"', tag.group(0)).group(1)

    def test_matter_form_layout(self):
        # Laid out like the memo form (owner round 2026-12): the two addressee lines (no firm-name tick), the cause title,
        # Brief on Behalf of, the Additional Details tick and the parties, each a drop-down type beside its name.
        i = self.ids()
        Matter.objects.filter(pk=i["matter"]).update(addressee_line1="Kept")
        edit = self.html(self.page("fees_matter_edit", {"matter_id": i["matter"]}, user=self.editor))
        self.assertIn('class="fees-form memo-form"', edit)
        # Document layout order: Firm, Partner, Client, Name, Short name, addressee, cause title, parties, brief, additional details, notes.
        order = [edit.index(x) for x in ('name="firm"', 'name="group_id"', 'name="client_id"', 'name="name"', 'name="short_name"',
                                         'name="addressee_line1"', 'name="addressee_line2"', 'name="court_name"', 'name="plaintiff_name"',
                                         'name="defendant_name"', 'name="client_position"', 'name="additional_details"', 'name="notes"')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(self.addressee_line1_value(edit), "Kept")
        self.assertNotIn('name="addressee_use_firm_name"', edit)
        self.assertRegex(edit, r'<textarea name="court_name" rows="3"[^>]*>')
        self.assertNotIn("Details, left", edit)
        for side in ("plaintiff", "defendant"):
            self.assertIn('<select name="%s_type_choice"' % side, edit)
        self.assertIn("js/fees/additional-details.js", edit)

    def test_additional_details_tick_is_off_and_hides_the_boxes_until_there_is_text(self):
        i = self.ids()
        for name, kwargs in (("fees_matter_edit", {"matter_id": i["matter"]}), ("fees_memo_new", None)):
            Matter.objects.filter(pk=i["matter"]).update(additional_details_left="", additional_details_right="")
            text = self.html(self.page(name, kwargs, user=self.editor))
            self.assertRegex(text, r'<input type="checkbox" name="additional_details" value="1" data-addl-tick> Additional Details', name)
            self.assertEqual(text.count("<label data-addl-box hidden>"), 2, name)
        Matter.objects.filter(pk=i["matter"]).update(additional_details_left="Left text")
        text = self.html(self.page("fees_matter_edit", {"matter_id": i["matter"]}, user=self.editor))
        self.assertIn('data-addl-tick checked>', text)
        self.assertEqual(text.count("<label data-addl-box>"), 2)

    def test_the_hidden_additional_details_boxes_are_not_shown_by_the_grid(self):
        # The memo grid draws its labels as flex boxes, which overrides the hidden attribute unless a rule says otherwise.
        from pathlib import Path

        css = (Path(__file__).resolve().parents[2] / "static" / "css" / "fees.css").read_text()
        self.assertIn("body.ledger .memo-form [data-addl-box][hidden] { display: none; }", css)

    def test_additional_details_are_cleared_when_the_tick_is_left_off(self):
        from fees.forms import memo_data_from_post

        base = {"matter_id": "1", "date": "2026-08-01", "additional_details_left": "L", "additional_details_right": "R"}
        kept = memo_data_from_post({**base, "additional_details_present": "1", "additional_details": "1"})
        self.assertEqual((kept["additional_details_left"], kept["additional_details_right"]), ("L", "R"))
        cleared = memo_data_from_post({**base, "additional_details_present": "1"})
        self.assertEqual((cleared["additional_details_left"], cleared["additional_details_right"]), ("", ""))
        self.assertEqual(memo_data_from_post(base)["additional_details_left"], "L")   # a form without the tick is unchanged

    def test_a_new_matter_has_the_firm_name_in_addressee_line_1_and_a_new_payment_starts_today(self):
        from django.utils import timezone

        from fees.models import Firm

        # Owner round 2026-12: no "use the firm name" tick on a new matter; the box starts with the chosen firm's name.
        firm = Firm.objects.get(pk=self.ids()["firm"])
        new = self.html(self.page("fees_matter_new", query="?firm=%d" % firm.pk, user=self.editor))
        self.assertNotIn('name="addressee_use_firm_name"', new)
        self.assertEqual(self.addressee_line1_value(new), escape(firm.name))
        payment = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertIn('name="date_of_payment" value="%s"' % timezone.localdate().isoformat(), payment)

    def test_an_old_matter_that_used_the_firm_name_shows_it_in_addressee_line_1(self):
        from fees.models import Firm

        i = self.ids()
        Matter.objects.filter(pk=i["matter"]).update(addressee_use_firm_name=True, addressee_line1="")
        firm = Firm.objects.get(pk=i["firm"])
        edit = self.html(self.page("fees_matter_edit", {"matter_id": i["matter"]}, user=self.editor))
        self.assertNotIn('name="addressee_use_firm_name"', edit)
        self.assertEqual(self.addressee_line1_value(edit), escape(firm.name))

    def test_client_position_is_not_shown_beside_the_firm_and_matter(self):
        # Client Position is only for the memo exported to Word (owner round 2026-11), so no page lists it.
        i = self.ids()
        Matter.objects.filter(pk=i["matter"]).update(client_position="Acme Holdings")
        for page in (self.page("fees_matter_detail", {"matter_id": i["matter"]}), self.page("fees_firm_detail", {"firm_id": i["firm"]})):
            self.assertNotIn("Acme Holdings", self.html(page))
            self.assertNotIn("Client Position:", self.html(page))


class FeebookAndPaymentTests(UiPageBase):
    """T8.4: the Feebook and the payment form."""

    def test_feebook_table_landmarks(self):
        text = self.assert_page(self.page("fees_feebook"), "feebook")
        self.assertIn('data-fees-columns="feebook"', text)
        self.assertIn('<th scope="col" class="money">Paid + TDS</th>', text)
        self.assertRegex(text, r'<th scope="row" colspan="4">Total \(\d+\)</th>')
        self.assertIn("<caption>", text)
        self.assertIn('aria-label="Feebook actions"', text)
        self.assert_no_unlabelled_controls(text, "feebook")

    def test_feebook_unaccounted_shows_plain_visible_text(self):
        text = self.html(self.page("fees_feebook", query="?unaccounted=1"))
        self.assertIn('<td class="memo-no">Unaccounted</td>', text)
        self.assertNotIn("status-unaccounted", text)

    def test_feebook_hides_edit_controls_from_a_reader(self):
        text = self.html(self.page("fees_feebook"))
        self.assertNotIn(reverse("fees_payment_new"), text)
        self.assertNotIn("/assign/", text)
        self.assertNotIn(">Attach<", text)

    def test_feebook_editor_can_edit(self):
        text = self.assert_page(self.page("fees_feebook", user=self.editor), "feebook-editor")
        self.assertIn(reverse("fees_payment_new"), text)
        self.assertNotIn("/assign/", text)
        self.assertIn('aria-label="Edit payment of ', text)
        self.assert_no_unlabelled_controls(text, "feebook-editor")

    def test_feebook_unaccounted_row_has_edit_but_no_attach_menu(self):
        """Owner decision: no "Attach Memo number" menu on Feebook rows; a memo is added from Edit."""
        text = self.html(self.page("fees_feebook", user=self.editor, query="?unaccounted=1"))
        body = text.split("<tbody>", 1)[-1].split("</tbody>", 1)[0]
        self.assertIn('aria-label="Edit payment of ', body)
        self.assertRegex(body, r'<td class="memo-no"><a href="%s"[^>]*>Unaccounted</a></td>' % re.escape(reverse("fees_payment_edit", args=[self.seed["unaccounted"]["id"]])))
        for gone in ("row-menu", "More actions", "/assign/", "Memo number", ">Attach<", "<form"):
            self.assertNotIn(gone, body)

    def test_payment_form_works_without_script(self):
        text = self.assert_page(self.page("fees_payment_new", user=self.editor), "payment")
        self.assertIn('method="post" action="%s"' % reverse("fees_payment_new"), text)
        for name in ("amount", "date_of_payment", "tds_rate", "auto_tds", "tds_amount", "payee", "bank_account_id",
                     "alloc_memo_0", "alloc_amount_0", "alloc_tds_0"):
            self.assertIn('name="%s"' % name, text)
        self.assertNotIn('name="alloc_memo_1"', text)     # one blank memo row when nothing was ticked (owner round 2026-11)
        self.assertIn('<button type="submit" class="primary">Save</button>', text)
        self.assertIn("js/fees/payment-form.js", text)
        # Script-made parts stay hidden until the script shows them.
        self.assertIn("data-payee-chips hidden", text)
        self.assertIn("data-remaining role=\"status\" aria-live=\"polite\" hidden", text)
        self.assertIn('data-payees-url="%s"' % reverse("fees_payment_payees"), text)
        self.assertIn('class="crumb-row"', text)
        self.assert_no_unlabelled_controls(text, "payment")

    def selected_memo(self, text, row):
        """The memo number chosen in the row's drop-down (the option marked selected), or None."""
        select = re.search(r'<select name="alloc_memo_%d".*?</select>' % row, text, re.S)
        self.assertIsNotNone(select, "no memo drop-down for row %d" % row)
        chosen = re.search(r'<option value="([^"]*)"[^>]*? selected', select.group(0))
        return chosen.group(1) if chosen else None

    def test_payment_form_for_a_memo_prefills_the_row_and_the_payee_matters(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_payment_new", query="?memo=%d" % i["memo"], user=self.editor), "payment-memo")
        memo = self.seed["memo_a"]
        memo.refresh_from_db()
        self.assertEqual(self.selected_memo(text, 0), memo.memo_number)
        self.assertNotIn('name="alloc_memo_1"', text)       # only the ticked memo, no blank row (owner round 2026-11)
        self.assertIn('data-matters="%d"' % i["matter"], text)
        self.assertIn("?memo=%d" % i["memo"], text)
        self.assertIn(reverse("fees_memo_detail", kwargs={"memo_id": i["memo"]}), text)

    def test_payment_form_for_several_memos(self):
        a, b = self.seed["memo_a"], self.seed["memo_b"]
        a.refresh_from_db()
        b.refresh_from_db()
        query = "?memo=%d&memo=%d" % (a.pk, b.pk)
        text = self.assert_page(self.page("fees_payment_new", query=query, user=self.editor), "payment-two")
        self.assertEqual(self.selected_memo(text, 0), a.memo_number)
        self.assertEqual(self.selected_memo(text, 1), b.memo_number)
        self.assertNotIn('name="alloc_memo_2"', text)
        self.assertIn("?memo=%d&amp;memo=%d" % (a.pk, b.pk), text)
        self.assertIn('data-matters="%d"' % self.ids()["matter"], text)

    def test_repeated_and_junk_memo_values_are_ignored(self):
        a = self.seed["memo_a"]
        text = self.assert_page(self.page("fees_payment_new", query="?memo=%d,x,%d" % (a.pk, a.pk), user=self.editor), "payment-dup")
        self.assertIn('name="alloc_memo_0"', text)
        self.assertEqual(text.count("?memo=%d" % a.pk), 1)

    def new_memos(self, count, **over):
        return [memos.create_memo(self.profile, xs.memo_input(self.seed["matter_1"].pk, **over)) for _ in range(count)]

    def test_payment_form_takes_more_than_five_memos_from_the_query(self):
        found = self.new_memos(7)
        query = "?" + "&".join("memo=%d" % m.pk for m in found)
        text = self.assert_page(self.page("fees_payment_new", query=query, user=self.editor), "payment-seven")
        for i, m in enumerate(found):
            self.assertRegex(text, r'<option value="%s" data-due="[^"]*" selected>' % re.escape(m.memo_number))
            self.assertIn('name="alloc_memo_%d"' % i, text)
        self.assertEqual(text.count("data-alloc-row>"), 7 + 1)  # the seven rows and the script's template row

    def test_each_row_is_a_separate_block_with_its_number(self):
        text = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertEqual(text.count('<div class="alloc-row" data-alloc-row>'), 1 + 1)   # one blank row (owner round 2026-11) and the template
        self.assertIn('<span data-row-no>1</span>', text)
        self.assertIn("<legend>Allocate To Memos</legend>", text)
        self.assertIn("+ Memo</button>", text)

    def test_memo_options_show_number_matter_and_amount_due(self):
        memo = self.new_memos(1, date="2030-03-01")[0]
        text = self.html(self.page("fees_payment_new", user=self.editor))
        matter = self.seed["matter_1"]
        parts = [memo.memo_number, matter.firm.name, matter.name] + ([matter.client.name] if matter.client_id else [])
        label = escape(" \u00b7 ".join(parts))   # the amount due is beside the drop-down, not inside it
        self.assertIn('<option value="%s" data-due="14000.00">%s</option>' % (memo.memo_number, label), text)
        self.assertIn('<option value="">Select...</option>', text)

    def test_memo_options_leave_out_drafts_written_off_and_paid_memos(self):
        paid = self.new_memos(1)[0]
        payments.add_payment_to_memo(self.profile, paid.pk, {"amount": 14000, "date_of_payment": "2026-08-01"})
        written_off = self.seed["memo_c"]
        written_off.refresh_from_db()
        text = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertNotIn('<option value="%s"' % paid.memo_number, text)
        self.assertNotIn('<option value="%s"' % written_off.memo_number, text)

    def test_memo_options_are_in_memo_no_order_and_the_known_matter_comes_first(self):
        # Same financial year, so memo numbers follow creation order; the dates are deliberately the other way round, so only the number decides the order.
        oldest = memos.create_memo(self.profile, xs.memo_input(self.seed["matter_1"].pk, date="2030-12-01"))
        older = memos.create_memo(self.profile, xs.memo_input(self.seed["matter_1"].pk, date="2030-08-01"))
        newest = memos.create_memo(self.profile, xs.memo_input(self.seed["matter_3"].pk, date="2030-05-01"))
        text = self.html(self.page("fees_payment_new", user=self.editor))
        order = [text.index('<option value="%s"' % m.memo_number) for m in (newest, older, oldest)]
        self.assertEqual(order, sorted(order))
        known = self.html(self.page("fees_payment_new", query="?memo=%d" % oldest.pk, user=self.editor))
        place = {m.memo_number: known.index('<option value="%s"' % m.memo_number) for m in (newest, older, oldest)}
        self.assertLess(place[older.memo_number], place[newest.memo_number])
        self.assertLess(place[oldest.memo_number], place[newest.memo_number])

    def test_memo_options_can_be_oldest_first(self):
        from fees.services import settings as settings_service

        first = memos.create_memo(self.profile, xs.memo_input(self.seed["matter_1"].pk, date="2030-12-01"))
        second = memos.create_memo(self.profile, xs.memo_input(self.seed["matter_1"].pk, date="2030-05-01"))
        settings_service.update_settings(self.profile, {"payment_memo_order": "oldest"})
        text = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertLess(text.index('<option value="%s"' % first.memo_number), text.index('<option value="%s"' % second.memo_number))

    def test_new_payment_starts_with_the_default_bank_and_mode(self):
        from fees.services import settings as settings_service

        bank = self.seed["bank"]
        mode = settings_service.payment_modes(self.profile)[0]
        settings_service.update_settings(self.profile, {"default_bank_account_id": str(bank.pk), "default_payment_mode": mode})
        text = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertIn('<option value="%s" selected>' % bank.pk, text)
        self.assertIn('<option value="%s" selected>' % escape(mode), text)
        # Blank means none again, and a bank that is switched off is not offered.
        settings_service.update_settings(self.profile, {"default_bank_account_id": "", "default_payment_mode": ""})
        text = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertNotIn('<option value="%s" selected>' % bank.pk, text)
        self.assertNotIn('<option value="%s" selected>' % escape(mode), text)

    def test_default_mode_must_be_in_the_list_and_removing_the_bank_clears_the_default(self):
        from fees.errors import FeesError
        from fees.models import BankAccount
        from fees.services import settings as settings_service

        with self.assertRaises(FeesError):
            settings_service.update_settings(self.profile, {"default_payment_mode": "No Such Mode"})
        spare = BankAccount.objects.create(profile=self.profile, name="Spare account")
        settings_service.update_settings(self.profile, {"default_bank_account_id": spare.pk})
        self.assertEqual(settings_service.get_settings(self.profile)["default_bank_account_id"], spare.pk)
        settings_service.delete_bank_account(self.profile, spare.pk)
        self.assertIsNone(settings_service.get_settings(self.profile)["default_bank_account_id"])

    def test_editing_keeps_an_already_paid_memo_in_the_list(self):
        memo = self.new_memos(1)[0]
        dto = payments.add_payment_to_memo(self.profile, memo.pk, {"amount": 14000, "date_of_payment": "2026-08-01"})
        text = self.html(self.page("fees_payment_edit", {"payment_id": dto["id"]}, user=self.editor))
        self.assertRegex(text, r'<option value="%s" data-due="0.00" selected>[^<]*</option>' % re.escape(memo.memo_number))
        self.assertIn("Due <strong>Rs 0</strong>", text)   # beside the drop-down

    def test_options_cost_one_query_however_many_rows(self):
        found = self.new_memos(6)
        few = "?memo=%d" % found[0].pk
        many = "?" + "&".join("memo=%d" % m.pk for m in found)
        self.login(self.editor)
        url = reverse("fees_payment_new")
        self.client.get(url + few)
        with CaptureQueriesContext(connection) as one:
            self.client.get(url + few)
        with CaptureQueriesContext(connection) as six:
            self.client.get(url + many)
        # Each memo named in the query is read once for its prefill; the option list adds nothing per row.
        self.assertLessEqual(len(six), len(one) + 5 * 6)

    def test_add_another_memo_without_script_adds_an_empty_row_and_saves_nothing(self):
        a = self.seed["memo_a"]
        a.refresh_from_db()
        self.login(self.editor)
        before = Payment.objects.filter(profile=self.profile).count()
        response = self.client.post(
            reverse("fees_payment_new"),
            {"amount": "100", "tds_rate": "0", "date_of_payment": "2026-09-01", "alloc_memo_0": a.memo_number,
             "alloc_amount_0": "100", "alloc_memo_1": "", "alloc_memo_2": "", "add_row": "1"},
        )
        self.assertEqual(response.status_code, 200)
        text = self.html(response)
        self.assertIn('name="alloc_memo_3"', text)
        self.assertNotIn('name="alloc_memo_4"', text)
        self.assertIn('name="alloc_amount_0" value="100"', text)
        self.assertRegex(text, r'<option value="%s" data-due="[^"]*" selected>' % re.escape(a.memo_number))
        self.assertIn('name="add_row" value="1"', text)
        self.assertEqual(Payment.objects.filter(profile=self.profile).count(), before)

    def test_payment_edit_form(self):
        i = self.ids()
        text = self.assert_page(self.page("fees_payment_edit", {"payment_id": i["payment"]}, user=self.editor), "payment-edit")
        self.assertIn('value="Alpha payer"', text)
        self.assertIn(reverse("fees_payment_delete", kwargs={"payment_id": i["payment"]}), text)
        self.assertIn('data-matters="%d"' % i["matter"], text)
        self.assert_no_unlabelled_controls(text, "payment-edit")

    def test_payment_form_posts_without_script(self):
        a = self.seed["memo_a"]
        a.refresh_from_db()
        self.login(self.editor)
        response = self.client.post(
            reverse("fees_payment_new") + "?memo=%d" % a.pk,
            {"amount": "100", "tds_rate": "10", "auto_tds": "1", "date_of_payment": "2026-09-01", "alloc_memo_0": a.memo_number},
        )
        self.assertEqual(response.status_code, 302)

    def test_failed_save_shows_the_form_again_with_the_error(self):
        a = self.seed["memo_a"]
        self.login(self.editor)
        response = self.client.post(reverse("fees_payment_new") + "?memo=%d" % a.pk, {"amount": "abc", "date_of_payment": "2026-09-01"})
        self.assertGreaterEqual(response.status_code, 400)
        text = self.html(response)
        self.assertIn('role="alert"', text)
        self.assertIn('data-matters="%d"' % self.ids()["matter"], text)

    def test_reader_opens_the_payment_form_read_only(self):
        for name, kwargs in (("fees_payment_new", None), ("fees_payment_edit", {"payment_id": self.ids()["payment"]})):
            response = self.page(name, kwargs)
            self.assertEqual(response.status_code, 200, name)
            text = self.html(response)
            self.assertIn("Only Editors can save a payment", text, name)
            self.assertNotIn('<button type="submit" class="primary">Save</button>', text, name)
            self.assertNotIn("Delete Payment", text, name)
            self.assertNotIn("js/fees/payment-form.js", text, name)

    def test_editor_sees_save_on_the_payment_form(self):
        text = self.html(self.page("fees_payment_new", user=self.editor))
        self.assertIn('<button type="submit" class="primary">Save</button>', text)
        self.assertNotIn("Only Editors can save a payment", text)

    def test_reader_cannot_save_a_payment(self):
        self.login(self.reader)
        self.assertEqual(self.client.post(reverse("fees_payment_new"), {}).status_code, 403)
        edit = reverse("fees_payment_edit", kwargs={"payment_id": self.ids()["payment"]})
        self.assertEqual(self.client.post(edit, {}).status_code, 403)

    def test_payment_script_does_not_use_the_single_fee_rule(self):
        from pathlib import Path

        import fees

        source = (Path(fees.__file__).resolve().parent.parent / "static" / "js" / "fees" / "payment-form.js").read_text()
        self.assertNotRegex(source, r"num_appearances\s*\*\s*fees_per_appearance")
        self.assertNotIn(EM_DASH, source)


class OutstandingScreenTests(UiPageBase):
    """T8.5: the firm summary and the detail (grouped, summary and in-order views, tick boxes plus Pay)."""

    def test_firm_summary(self):
        text = self.assert_page(self.page("fees_outstanding"), "outstanding")
        self.assertIn('data-fees-columns="outstanding-firms"', text)
        self.assertIn("<caption>", text)
        self.assertRegex(text, r'<th scope="col" class="money" data-col-fixed aria-sort="descending"><a class="sort-link" href="\?sort=outstanding">Outstanding</a></th>')
        self.assertRegex(text, r'<th scope="row">Total \(\d+ firms?\)</th>')
        self.assertIn('class="tools-summary"', text)   # the total sits in the table's toolbar row, beside Columns
        self.assertNotIn('>View</a>', text)  # the firm's name is the link (owner round 2026-12)
        self.assertNotIn('name="sort" value="amount"', text)
        self.assertIn(reverse("fees_outstanding_detail") + "?firm=%d" % self.ids()["firm"], text)
        self.assert_no_unlabelled_controls(text, "outstanding")

    def overdue_days(self, days):
        FeesSettings.objects.update_or_create(profile=self.profile, defaults={"overdue_days": days})

    def test_firm_summary_keeps_the_filters_in_the_detail_link(self):
        self.overdue_days(30)
        text = self.html(self.page("fees_outstanding", query="?overdue=1&written_off=1"))
        self.assertRegex(text, r'href="%s\?[^"]*overdue=1' % re.escape(reverse("fees_outstanding_detail")))

    def test_detail_for_a_firm_defaults_to_matter_totals(self):
        text = self.assert_page(self.page("fees_outstanding_detail", query="?firm=%d" % self.ids()["firm"]), "detail-summary")
        self.assertIn('data-fees-columns="outstanding-summary"', text)

    def test_detail_grouped_for_a_firm(self):
        query = "?firm=%d&view=grouped" % self.ids()["firm"]
        text = self.assert_page(self.page("fees_outstanding_detail", query=query), "detail")
        self.assertIn('data-fees-columns="outstanding-grouped"', text)
        self.assertIn('scope="rowgroup"', text)
        self.assertIn("Subtotal, ", text)
        self.assertIn("Grand total due", text)
        # The By Firm | All Memos sub-tabs replace the old back link; Export sits on the tab row.
        self.assertIn('<a href="/fees/outstanding/detail/" class="on" aria-current="page">All Memos</a>', text)
        self.assertRegex(text, r'<div class="tab-bar">\s*<nav class="stat-tabs sub-tabs" aria-label="Outstanding lists">')
        self.assertRegex(text, r'<span class="status status-(unpaid|partial|overdue)" title="[A-Za-z ()]+"><span class="status-sq" aria-hidden="true"></span><span class="status-word visually-hidden">')
        self.assert_no_unlabelled_controls(text, "detail")

    def test_detail_defaults_to_the_flat_list_for_all_firms(self):
        text = self.assert_page(self.page("fees_outstanding_detail"), "detail-flat")
        self.assertIn('data-fees-columns="outstanding-flat"', text)
        self.assertIn('<th scope="col">Matter</th>', text)
        self.assertNotIn('scope="rowgroup"', text)

    def test_detail_views_and_sorts(self):
        for view in ("grouped", "summary", "flat"):
            for sort in ("firm", "group", "client", "matter", "date", "due"):
                with self.subTest(view=view, sort=sort):
                    self.assert_page(self.page("fees_outstanding_detail", query="?view=%s&sort=%s" % (view, sort)), view)
        summary = self.html(self.page("fees_outstanding_detail", query="?view=summary"))
        self.assertIn('data-fees-columns="outstanding-summary"', summary)
        self.assertNotIn('name="memo"', summary)

    def test_unknown_view_and_sort_fall_back(self):
        self.assert_page(self.page("fees_outstanding_detail", query="?view=zzz&sort=zzz"), "fallback")

    def test_reader_has_no_tick_boxes_or_pay(self):
        text = self.html(self.page("fees_outstanding_detail", query="?view=grouped"))
        self.assertNotIn('name="memo"', text)
        self.assertNotIn(reverse("fees_payment_new"), text)
        self.assertNotIn("outstanding.js", text)

    def test_editor_ticks_go_to_the_payment_form_as_a_plain_get_form(self):
        text = self.assert_page(self.page("fees_outstanding_detail", query="?view=grouped", user=self.editor), "detail-editor")
        self.assertIn('<form method="get" action="%s" data-pay-form data-max="200">' % reverse("fees_payment_new"), text)
        self.assertRegex(text, r'<input type="checkbox" name="memo" value="\d+" data-due="[\d.]+" aria-label="Select memo ')
        self.assertIn("Pay Ticked Memos", text)
        self.assertIn("js/fees/outstanding.js", text)
        self.assert_no_unlabelled_controls(text, "detail-editor")

    def test_ticked_memos_open_the_payment_form_with_rows(self):
        a, b = self.seed["memo_a"], self.seed["memo_b"]
        self.login(self.editor)
        response = self.client.get(reverse("fees_payment_new"), {"memo": [a.pk, b.pk]})
        self.assertEqual(response.status_code, 200)

    def test_export_link_leaves_out_the_view_and_sort(self):
        self.overdue_days(30)
        text = self.html(self.page("fees_outstanding_detail", query="?view=flat&sort=due&overdue=1"))
        match = re.search(r'href="%s\?([^"]*)"' % re.escape(reverse("fees_outstanding_export")), text)
        self.assertIsNotNone(match)
        self.assertIn("overdue=1", match.group(1))
        self.assertNotIn("view=", match.group(1))
        self.assertNotIn("sort=", match.group(1))


class DashboardScreenTests(UiPageBase):
    """T8.6: KPI boxes, customise, recent matters."""

    def settings_on(self, **extra):
        get_user_model().objects.update(statistics_enabled=extra.pop("statistics_enabled", True))   # the user's own switch
        FeesSettings.objects.update_or_create(profile=self.profile, defaults=extra)

    def test_dashboard_landmarks_and_boxes(self):
        self.settings_on(statistics_enabled=True)
        text = self.assert_page(self.page("fees_dashboard"), "dashboard")
        self.assertNotIn("At a glance", text)
        self.assertNotIn('aria-label="Summary"', text)
        self.assertNotIn("Overview</h2>", text)
        self.assertNotIn('id="overview-heading"', text)
        self.assertIn('aria-label="Statistics sections"', text)
        self.assertIn('class="on" aria-current="page">Dashboard</a>', text)
        for label in ("Standard", "Explore"):
            self.assertIn(">%s</a>" % label, text)
        self.assertIn('aria-label="Dashboard boxes"', text)
        self.assertIn('aria-labelledby="recent-heading"', text)
        self.assertIn("<dt>Total Outstanding</dt>", text)
        # The default layout: four headline boxes, then the period figures in one table (views_dashboard._kpi_layout).
        self.assertIn('<caption>Figures by period</caption>', text)
        self.assertIn('<th scope="row">Appearances</th>', text)
        self.assertIn('<th scope="col" class="money">Memos</th>', text)
        self.assertIn("<caption>", text)

    def test_boxes_show_every_figure_when_the_saved_list_is_empty_or_unknown(self):
        self.settings_on(dashboard_kpis="")
        text = self.html(self.page("fees_dashboard"))
        periods = text[text.index("<caption>Figures by period</caption>"):]
        periods = periods[:periods.index("</table>")]
        for row in ("Billed", "Received", "Memos", "Appearances", "Conferences", "Drafts (documents)"):
            self.assertIn('<th scope="row">%s</th>' % row, periods)
        self.assertIn('<th scope="col" class="money">Last 30 days</th>', periods)
        self.assertIn("<dt>Memos Awaiting Payment</dt>", text)
        self.assertIn("<dt>Written Off</dt>", text)  # not a period figure: a box after the table
        self.settings_on(dashboard_kpis="nonsense")
        self.assertIn("<caption>Figures by period</caption>", self.html(self.page("fees_dashboard")))

    def test_boxes_follow_the_saved_selection_and_order(self):
        self.settings_on(dashboard_kpis="drafts_last30,billed_this_year")
        text = self.html(self.page("fees_dashboard"))
        boxes = text[text.index('aria-label="Dashboard boxes"'):text.index('id="recent-heading"')]
        grid = boxes[:boxes.index("</dl>")]
        self.assertLess(grid.index("Drafts (Documents), Last 30 Days"), grid.index("Billed This Year"))
        self.assertNotIn("Billed (Last 30 Days)", grid)

    def test_the_one_statistics_switch_takes_the_dashboard_away(self):
        self.settings_on(statistics_enabled=False)
        self.login(self.reader)
        response = self.client.get(reverse("fees_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("fees_landing"))

    def test_the_dashboard_boxes_choice_is_on_settings_for_editors_only(self):
        # Owner round 2026-12: no Customise button on the Dashboard; the choice is Settings > Years And Statistics > Dashboard boxes.
        self.settings_on()
        for user in (None, self.editor):
            dash = self.html(self.page("fees_dashboard", user=user))
            self.assertNotIn("kpi-customise", dash)
            self.assertNotIn('name="kpi"', dash)
        reader = self.html(self.page("fees_settings", query="?tab=years"))
        self.assertNotIn('name="kpi"', reader)
        editor = self.html(self.page("fees_settings", user=self.editor, query="?tab=years"))
        self.assertIn("Dashboard boxes", editor)
        self.assertIn('method="post" action="%s"' % reverse("fees_dashboard_kpis"), editor)
        self.assertIn('<button type="submit" class="primary">Save Boxes</button>', editor)
        self.assertEqual(editor.count('name="kpi"'), len(dashboard.KPI_IDS))
        self.assertIn("js/fees/dashboard-kpis.js", editor)

    def test_customise_groups_cover_every_kpi_and_the_order_list_has_arrows(self):
        self.settings_on(dashboard_kpis="billed_this_year,memos_last30,drafts_last30")
        editor = self.html(self.page("fees_settings", user=self.editor, query="?tab=years"))
        for title in ("Billing", "Receipts", "Memos", "Appearances &amp; work", "Outstanding"):
            self.assertIn("<legend>%s</legend>" % title, editor)
        for kpi in dashboard.KPI_IDS:
            self.assertIn('name="kpi" value="%s"' % kpi, editor)
        self.assertIn("<h3>Order</h3>", editor)
        self.assertIn('name="order" value="billed_this_year,memos_last30,drafts_last30"', editor)
        # No JavaScript needed: the first Up and the last Down arrows are disabled, the rest submit.
        self.assertRegex(editor, r'value="billed_this_year:up"[^>]*disabled')
        self.assertRegex(editor, r'value="drafts_last30:down"[^>]*disabled')
        self.assertNotRegex(editor, r'value="memos_last30:up"[^>]*disabled')
        self.assertNotRegex(editor, r'value="memos_last30:down"[^>]*disabled')

    def test_arrow_button_post_reorders_and_reopens_the_panel(self):
        self.settings_on(dashboard_kpis="billed_this_year,memos_last30")
        self.login(self.editor)
        response = self.client.post(
            reverse("fees_dashboard_kpis"),
            {"kpi": ["billed_this_year", "memos_last30"], "order": "billed_this_year,memos_last30", "move": "memos_last30:up"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("tab=years", response["Location"])
        page = self.html(self.client.get(response["Location"]))
        self.assertIn('name="order" value="memos_last30,billed_this_year"', page)

    def test_recent_matters_link_to_matter_firm_and_memo(self):
        i = self.ids()
        text = self.html(self.page("fees_dashboard"))
        self.assertIn(reverse("fees_matter_detail", kwargs={"matter_id": i["matter"]}), text)
        self.assertIn(reverse("fees_firm_detail", kwargs={"firm_id": i["firm"]}), text)

    def test_kpi_labels_are_words(self):
        self.assertEqual(dashboard.KPI_LABELS["billed_last30"], "Billed (Last 30 Days)")
        self.assertEqual(dashboard.KPI_LABELS["memos_this_month"], "Memos This Month")
        self.assertEqual(dashboard.KPI_LABELS["memos_awaiting_payment"], "Memos Awaiting Payment")


class StatisticsFromYearTests(UiPageBase):
    """D254: Show By Financial Year starts at the chosen year; with none chosen every year shows."""

    def setUp(self):
        super().setUp()
        matter = Matter.objects.filter(profile=self.profile).order_by("pk").first()
        # Only the memos below count: an early Initial FY (the default 2026-27 would floor the list) and no seeded memos.
        Payment.objects.filter(profile=self.profile).delete()
        Memo.objects.filter(profile=self.profile).delete()
        FeesSettings.objects.filter(profile=self.profile).update(initial_financial_year="2019-20")
        for date in ("2024-07-10", "2025-07-10", "2026-07-10"):
            make_memo(self.profile, matter, date, apps=1, fee=1000)  # issued, not drafts (a draft counts as today, D251)
        self.login(self.reader)

    def keys(self, query):
        body = self.client.get(reverse("fees_statistics_data") + query).json()
        return [p["key"] for p in body["statistics"]["periods"]]

    def test_a_chosen_year_starts_the_list(self):
        self.assertEqual(sorted(self.keys("?granularity=financialYear&fy=2024-25")), ["2024-25", "2025-26", "2026-27"])
        self.assertEqual(sorted(self.keys("?granularity=financialYear&fy=2025-26")), ["2025-26", "2026-27"])

    def test_no_year_shows_every_year(self):
        everything = self.keys("?granularity=financialYear&fy=")
        self.assertEqual(everything, self.keys("?granularity=financialYear"))
        self.assertEqual(sorted(everything), ["2024-25", "2025-26", "2026-27"])

    def test_the_page_offers_all_years_and_says_from(self):
        chosen = self.html(self.client.get(reverse("fees_statistics") + "?granularity=financialYear&fy=2024-25"))
        self.assertIn('<option value="">All years</option>', chosen)
        self.assertIn("<caption>Statistics by financial year from 2024-25</caption>", chosen)
        self.assertIn("granularity=financialYear&amp;fy=2024-25", chosen)
        every = self.html(self.client.get(reverse("fees_statistics") + "?granularity=financialYear"))
        self.assertIn("<caption>Statistics by financial year</caption>", every)
        self.assertIn("granularity=financialYear&amp;fy=\"", every)
        self.assertNotIn("from 20", every.split("<caption>")[1].split("</caption>")[0])

    def test_the_export_follows_the_same_rule(self):
        def cells(query):
            response = self.client.get(reverse("fees_statistics_export") + query)
            self.assertEqual(response.status_code, 200)
            sheets = xs.read_workbook(io.BytesIO(b"".join(response.streaming_content)))
            return [str(v) for rows in sheets.values() for row in rows for v in row if v is not None]
        chosen = cells("?granularity=financialYear&fy=2025-26")
        every = cells("?granularity=financialYear&fy=")
        self.assertNotIn("2024-25", chosen)
        self.assertIn("2025-26", chosen)
        self.assertIn("2024-25", every)

    def test_month_mode_keeps_its_year(self):
        text = self.html(self.client.get(reverse("fees_statistics") + "?granularity=month&fy=2024-25"))
        self.assertIn("<caption>Statistics by month for 2024-25</caption>", text)
        self.assertNotIn('<option value="">All years</option>', text)
        fallback = self.html(self.client.get(reverse("fees_statistics") + "?granularity=month&fy="))
        self.assertIn("for %s</caption>" % current_financial_year(), fallback)


class StatisticsPageTests(UiPageBase):
    def test_standard_tab_renders_for_reader_and_editor(self):
        for user in (self.reader, self.editor):
            text = self.assert_page(self.page("fees_statistics", query="?granularity=month&fy=2026-27", user=user), "stats")
            self.assertIn('aria-label="Statistics sections"', text)
            self.assertIn('aria-current="page">Standard</a>', text)
            self.assertIn("<caption>Statistics by month for 2026-27</caption>", text)
            self.assertIn('<th scope="row">Amount Billed</th>', text)
            self.assertIn('class="money"', text)
            self.assertIn(reverse("fees_statistics_export"), text)
            self.assert_no_unlabelled_controls(text, "stats")

    def test_edit_statistics_is_not_a_statistics_tab(self):
        for user in (self.reader, self.editor):
            text = self.html(self.page("fees_statistics", user=user))
            self.assertNotIn(">Edit statistics</a>", text)
            self.assertNotIn(">Adjustments</a>", text)
            self.assertNotIn("tab=edit", text)
        # An old link to the edit tab shows the standard tab.
        old = self.html(self.page("fees_statistics", query="?tab=edit&fy=2026-27", user=self.editor))
        self.assertNotIn('class="ledger-table adjust-grid"', old)
        self.assertIn('aria-current="page">Standard</a>', old)

    def test_edit_grid_in_settings_is_a_form_grid_for_editors_and_read_only_for_readers(self):
        editor = self.assert_page(self.page("fees_settings", query="?fy=2026-27", user=self.editor), "edit")
        self.assertEqual(editor.count('id="adj-'), 1)  # one form for every year
        self.assertIn('action="%s"' % reverse("fees_settings_statistics_grid"), editor)
        self.assertIn('name="return_to" value="settings"', editor)
        self.assertIn('aria-label="Extra appearances, April 2026-27"', editor)
        self.assertNotIn('name="working_days__2026-27__4"', editor)   # working days are on the Working Days page (D262)
        self.assertIn('href="%s?fy=2026-27"' % reverse("fees_working_days"), editor)
        self.assertIn('aria-label="Replace billed, March 2026-27"', editor)
        self.assertIn('name="extra_appearances__2026-27__4"', editor)
        self.assertLess(editor.index(">April</th>"), editor.index(">March</th>"))
        grid = editor[editor.index('id="adj-grid"'):]
        self.assertEqual(grid[:grid.index("</form>")].count('<button type="submit"'), 1)  # a single Save
        self.assert_no_unlabelled_controls(editor, "edit")
        reader = self.assert_page(self.page("fees_settings", query="?fy=2026-27"), "edit-reader")
        self.assertNotIn("<form id=\"adj-", reader)
        self.assertNotIn('name="working_days"', reader)
        self.assertIn("Only an Editor can change them", reader)

    def test_edit_form_saves_a_month_and_goes_back_to_settings(self):
        self.login(self.editor)
        response = self.client.post(
            reverse("fees_settings_statistics_grid"),
            {"return_to": "settings", "fy": "2026-27", "month": "4", "working_days": "21", "override_billed": "5000"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("fees_settings") + "?fy=2026-27#settings-years")
        text = self.html(self.client.get(response["Location"]))
        self.assertEqual(PeriodAdjustment.objects.get(profile=self.profile, financial_year="2026-27", month=4).working_days, 21)
        self.assertIn('value="5000', text)
        self.assertIn("Adjustments saved.", text)

    def test_a_month_with_replaced_counts_can_be_saved_again(self):
        # The replaced counts are stored as decimals (3.00); the grid showed them back as "3.00", which then failed as "not a
        # whole number" on the next save of that month. They now show as whole numbers, and "3.00" is accepted too.
        self.login(self.editor)
        url = reverse("fees_settings_statistics_grid")
        base = {"return_to": "settings", "fy": "2026-27", "month": "5"}
        self.client.post(url, {**base, "working_days": "20", "override_appearances": "3"})
        text = self.html(self.client.get(reverse("fees_settings") + "?fy=2026-27"))
        self.assertIn('name="override_appearances__2026-27__5" value="3" ', text)
        response = self.client.post(url, {**base, "working_days": "22", "override_appearances": "3.00"})
        text = self.html(self.client.get(response["Location"]))
        self.assertIn("Adjustments saved.", text)
        self.assertNotIn("whole number", text)
        self.assertEqual(PeriodAdjustment.objects.get(profile=self.profile, financial_year="2026-27", month=5).working_days, 22)

    def test_edit_form_error_is_a_message_not_json(self):
        self.login(self.editor)
        response = self.client.post(
            reverse("fees_settings_statistics_grid"), {"return_to": "settings", "fy": "2026-27", "month": "4", "working_days": "x"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("Working days must be a whole number.", self.html(self.client.get(response["Location"])))

    def test_explore_tab_shows_form_and_table_by_default(self):
        text = self.assert_page(self.page("fees_statistics", query="?tab=explore"), "explore")
        for name in ("measure", "row_dim", "col_dim", "firm_id", "from_fy", "to_fy", "view"):
            self.assertIn('name="%s"' % name, text)
        self.assertLess(text.index('name="view"'), text.index('<button type="submit">Show</button>'))
        self.assertIn('<option value="table" selected>Table</option>', text)
        self.assertIn('<option value="projected">Projected Totals</option>', text)
        self.assertIn('<table class="ledger-table pivot-table', text)
        self.assertIn("<caption>Amount Billed by financial year</caption>", text)
        self.assertNotIn("data-chart-figure", text)
        self.assertNotIn("js/pivot-chart.js", text)
        self.assert_no_unlabelled_controls(text, "explore")

    def test_explore_shows_the_chosen_chart(self):
        for view in ("bar", "stacked", "line"):
            text = self.assert_page(self.page("fees_statistics", query="?tab=explore&view=" + view), view)
            self.assertIn('data-chart-type="%s"' % view, text)
            self.assertIn('id="pivot-data"', text)
            self.assertIn("js/pivot-chart.js", text)
            self.assertIn("<summary>Figures in this chart</summary>", text)
            self.assertIn('<option value="%s" selected>' % view, text)

    def test_explore_projected_totals(self):
        text = self.assert_page(self.page("fees_statistics", query="?tab=explore&view=projected&measure=memos"), "projected")
        self.assertIn("Choose one of those as the Measure.", text)
        text = self.html(self.page("fees_statistics", query="?tab=explore&view=projected&measure=billed&row_dim=firm"))
        self.assertIn("Projected Totals need Rows by Month or by Financial Year.", text)
        text = self.html(self.page("fees_statistics", query="?tab=explore&view=projected&measure=billed&row_dim=financialYear"))
        self.assertIn('aria-label="Projected Totals"', text)
        self.assertNotIn('<table class="ledger-table pivot-table', text)

    def test_explore_pivot_follows_the_query(self):
        text = self.html(self.page("fees_statistics", query="?tab=explore&measure=memos&row_dim=firm&col_dim=none"))
        self.assertIn("<caption>Memos (count) by firm</caption>", text)
        self.assertIn(escape(self.seed["firm_a"].name), text)  # "Alpha & Co" is shown as "Alpha &amp; Co"

    def test_explore_explains_a_pivot_that_cannot_be_made(self):
        text = self.assert_page(self.page("fees_statistics", query="?tab=explore&measure=feesPerWeek&row_dim=firm"), "per-week")
        self.assertIn('role="alert"', text)
        self.assertIn("Per-week measures need Month, Quarter or Financial Year rows.", text)
        self.assertNotIn("js/pivot-chart.js", text)

    def test_saved_views_are_listed_for_all_and_managed_by_editors(self):
        editor = self.assert_page(self.page("fees_statistics", query="?tab=explore", user=self.editor), "views-editor")
        view = SavedView.objects.get(profile=self.profile)
        self.assertIn(view.name, editor)
        self.assertIn(reverse("fees_statistics_view_delete", kwargs={"view_id": view.pk}), editor)
        self.assertIn('action="%s"' % reverse("fees_statistics_views"), editor)
        self.assertIn('aria-label="Save this pivot as a view"', editor)
        reader = self.assert_page(self.page("fees_statistics", query="?tab=explore"), "views-reader")
        self.assertIn(view.name, reader)
        self.assertNotIn(reverse("fees_statistics_view_delete", kwargs={"view_id": view.pk}), reader)
        self.assertNotIn('name="name"', reader)

    def test_saving_and_deleting_a_view_from_the_page(self):
        self.login(self.editor)
        saved = self.client.post(
            reverse("fees_statistics_views"),
            {"return_to": "statistics", "name": "Page view", "measure": "memos", "row_dim": "firm", "col_dim": "none"},
        )
        self.assertEqual(saved.status_code, 302)
        self.assertIn("tab=explore", saved["Location"])
        view = SavedView.objects.get(profile=self.profile, name="Page view")
        self.assertIn("View saved.", self.html(self.client.get(saved["Location"])))
        deleted = self.client.post(
            reverse("fees_statistics_view_delete", kwargs={"view_id": view.pk}), {"return_to": "statistics"}
        )
        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(SavedView.objects.filter(pk=view.pk).exists())

    def test_a_blank_view_name_is_a_message(self):
        self.login(self.editor)
        response = self.client.post(
            reverse("fees_statistics_views"), {"return_to": "statistics", "name": " ", "measure": "billed", "row_dim": "month", "col_dim": "none"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SavedView.objects.filter(profile=self.profile).count(), 1)

    def test_page_still_answers_when_statistics_is_switched_off(self):
        get_user_model().objects.update(statistics_enabled=False)
        text = self.assert_page(self.page("fees_statistics"), "off")
        self.assertIn("Statistics is switched off in Settings.", text)
        self.assertNotIn("still correct", text)
        self.assertNotIn("<caption>", text)
        nav = text[text.index('<nav class="program-nav"'):text.index("</nav>")]
        self.assertNotIn(">Statistics</a>", nav)


class StatusMarkerSettingTests(UiPageBase):
    """Owner decision 4: Settings > Show status markers hides the coloured square everywhere; the words stay."""

    MARKER = 'class="status-sq"'

    def set_dots(self, value):
        FeesSettings.objects.update_or_create(profile=self.profile, defaults={"show_status_dots": value})

    def marker_pages(self):
        """Pages that render a status marker when the setting is on: (label, url name, kwargs, query)."""
        i = self.ids()
        return [
            ("memos", "fees_memos", {}, ""),
            ("drafts", "fees_memo_drafts", {}, ""),
            ("memo detail", "fees_memo_detail", {"memo_id": i["memo"]}, ""),
            ("outstanding detail", "fees_outstanding_detail", {}, ""),
            ("outstanding detail by firm", "fees_outstanding_detail", {}, "?firm=%d&view=grouped" % i["firm"]),
        ]

    def other_pages(self):
        """Pages that show a marker only when the setting is on (or not at all); they are checked with it off."""
        i = self.ids()
        return [
            ("outstanding", "fees_outstanding", {}, ""),
            ("feebook", "fees_feebook", {}, ""),
            ("feebook unaccounted", "fees_feebook", {}, "?unaccounted=1"),
            ("firms", "fees_firms", {}, ""),
            ("firm", "fees_firm_detail", {"firm_id": i["firm"]}, ""),
            ("matter", "fees_matter_detail", {"matter_id": i["matter"]}, ""),
            ("dashboard", "fees_dashboard", {}, ""),
        ]

    def test_default_is_on_and_markers_show(self):
        for label, name, kwargs, query in self.marker_pages():
            text = self.assert_page(self.page(name, kwargs, query), label)
            self.assertIn(self.MARKER, text, label)

    def test_on_shows_markers_with_words(self):
        self.set_dots(True)
        for label, name, kwargs, query in self.marker_pages():
            self.assertIn(self.MARKER, self.html(self.page(name, kwargs, query)), label)

    def test_off_hides_every_marker_on_every_page(self):
        self.set_dots(False)
        for label, name, kwargs, query in self.marker_pages() + self.other_pages():
            text = self.assert_page(self.page(name, kwargs, query), label)
            self.assertNotIn("status-sq", text, label)

    def test_off_keeps_the_status_words_and_columns(self):
        self.set_dots(False)
        text = self.html(self.page("fees_memos"))
        self.assertRegex(text, r'<span class="status status-[a-z-]+"><span class="status-word">[A-Z][a-z]+')
        self.assertIn('<th scope="col" data-col-fixed>Status</th>', text)
        drafts = self.html(self.page("fees_memo_drafts"))
        self.assertIn('<span class="status status-draft"><span class="status-word">Draft</span></span>', drafts)
        detail = self.html(self.page("fees_outstanding_detail"))
        self.assertRegex(detail, r'<span class="status status-(unpaid|partial|overdue)"><span class="status-word">(Unpaid|Partly paid)')
        feebook = self.html(self.page("fees_feebook", query="?unaccounted=1"))
        self.assertIn('<td class="memo-no">Unaccounted</td>', feebook)

    def test_off_applies_to_editors_too(self):
        self.set_dots(False)
        text = self.html(self.page("fees_memos", user=self.editor))
        self.assertNotIn("status-sq", text)

    def test_turning_it_back_on_restores_the_markers(self):
        self.set_dots(False)
        self.assertNotIn("status-sq", self.html(self.page("fees_memos")))
        self.set_dots(True)
        self.assertIn(self.MARKER, self.html(self.page("fees_memos")))

    def test_hiding_adds_no_queries(self):
        counts = {}
        for value in (True, False):
            self.set_dots(value)
            self.login(self.reader)
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(reverse("fees_memos"))
            counts[value] = len(ctx)
        self.assertLessEqual(counts[False], counts[True])
