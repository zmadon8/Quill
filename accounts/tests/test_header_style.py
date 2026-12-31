"""The header bar is always Words (round 23: the Words or Logo choice and the hide-Home option are gone). Only the user
badge, Search, Home and Sign out are icons. The diary, Fee Register and Investments headers have no Settings link: the user
name opens My settings, whose tabs lead to each program's settings."""
import re

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from diary.tests.helpers import join_main

User = get_user_model()
PASSWORD = "x-long-pass-123"
NAMES = ("Export", "Help")  # the Trash is a tab of History, not a header item
SIGN_OUT = r'<button type="submit" class="link nav-icon signout-button" aria-label="Sign out" title="Sign out">(.*?)</button>'


@override_settings(SECURE_SSL_REDIRECT=False)
class HeaderStyleTests(TestCase):
    def setUp(self):
        self.editor = join_main(User.objects.create_user("eddie", password=PASSWORD), "editor")
        self.client.force_login(self.editor)

    def header(self, name="diary_home"):
        html = self.client.get(reverse(name)).content.decode()
        return html.split('<header class="site-header"')[1].split("</header>")[0]

    def visible_text(self, header):
        nav = header.split('class="program-nav"')[1]
        return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", nav))

    def test_words_show_the_names_and_only_the_fixed_items_are_icons(self):
        header = self.header()
        text = self.visible_text(header)
        for word in NAMES:
            self.assertIn(word, text, word)
        for word in ("Search", "Home", "Sign out"):
            self.assertNotIn(word, text, word)  # always icons
        self.assertNotIn('class="nav-icon on"', header)
        self.assertEqual(header.count("nav-icon"), 1)  # Sign out only
        self.assertIn('class="icon-tool search-toggle"', header)
        self.assertIn('class="home-button" href=', header)
        self.assertIsNotNone(re.search(SIGN_OUT, header, re.S))
        # The Settings gear, Search, Home and Sign out are the only icons (no Back and Forward: the browser has them)
        self.assertEqual(header.count("<svg"), 4)

    def test_search_can_be_a_word_on_a_button_for_one_user(self):
        # Owner round 2026-11: My settings > Display > Search button as a word; only that user's header changes.
        self.editor.search_as_word = True
        self.editor.save(update_fields=["search_as_word"])
        for name in ("diary_home", "fees_memos", "investments_dashboard"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                if response.status_code != 200:
                    continue        # a program this user is not in
                header = response.content.decode().split('<header class="site-header"')[1].split("</header>")[0]
                self.assertIn('class="search-word search-toggle"', header)
                self.assertIn(">Search</button>", header)
        page = self.client.get(reverse("my_settings") + "?tab=display").content.decode()
        self.assertIn('name="search_as_word"', page)
        self.client.post(reverse("my_settings"), {"tab": "display", "colour_theme": "oxblood"})
        self.editor.refresh_from_db()
        self.assertFalse(self.editor.search_as_word)
        self.assertIn('class="icon-tool search-toggle"', self.header())

    def test_the_trash_is_a_tab_of_history_not_a_header_item(self):
        self.assertNotIn(reverse("trash"), self.header())
        history = self.client.get(reverse("diary_history")).content.decode()
        self.assertIn('<nav class="subnav" aria-label="Sections of this page"><a href="%s" class="on" aria-current="page">History</a>'
                      '<a href="%s">Trash</a></nav>' % (reverse("diary_history"), reverse("trash")), history)
        trash = self.client.get(reverse("trash")).content.decode()
        self.assertIn('<a href="%s" class="on" aria-current="page">Trash</a>' % reverse("trash"), trash)
        header = trash.split('<header class="site-header"')[1].split("</header>")[0]
        self.assertIn('<a href="%s" class="on"' % reverse("diary_history"), header)  # History stays lit on the Trash page
        reader = join_main(User.objects.create_user("rita", password=PASSWORD), "reader")
        self.client.force_login(reader)
        self.assertNotIn(reverse("trash"), self.client.get(reverse("diary_history")).content.decode())

    def test_the_diary_header_has_the_settings_gear_left_of_the_user_name(self):
        header = self.header()
        self.assertIn('class="home-button gear-button" href="%s"' % reverse("profile_settings"), header)
        self.assertIn('aria-label="Settings"', header)
        self.assertIn(reverse("my_settings"), header)  # the user name
        self.assertLess(header.index("gear-button"), header.index('class="who"'))

    def test_the_gear_opens_start_screens_on_home_and_the_program_settings_in_a_program(self):
        home = self.header("home")
        self.assertIn('class="home-button gear-button" href="%s?tab=start"' % reverse("my_settings"), home)
        self.assertLess(home.index("gear-button"), home.index('class="who"'))

    def test_home_is_always_shown(self):
        self.assertIn('class="home-button" href=', self.header())
        self.assertIn('class="home-button" href=', self.header("my_settings"))

    def test_export_is_the_only_download_item(self):
        # D101: no separate Offline item; Export opens the Export page.
        header = self.header()
        self.assertNotIn('aria-label="Offline"', header)
        self.assertNotIn("type=offline", header)
        export = re.search(r'<a [^>]*aria-label="Export"[^>]*>(.*?)</a>', header, re.S)
        self.assertIn('href="%s"' % reverse("export"), export.group(0))
        self.assertEqual(export.group(1), "Export")

    def test_every_member_still_gets_the_offline_copy_from_the_export_page(self):
        reader = join_main(User.objects.create_user("rita", password=PASSWORD))
        self.client.force_login(reader)
        self.assertNotIn('aria-label="Offline"', self.header())
        resp = self.client.get(reverse("export_download") + "?type=offline&review=1")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp["Content-Disposition"])
        self.assertIn("text/html", resp["Content-Type"])

    def test_the_current_page_is_still_marked(self):
        # The Export page uses the diary header bar (the Help page uses the suite Home header).
        header = self.header("export")
        self.assertRegex(header, r'class="on" aria-current="page" aria-label="Export"')

    def test_there_is_no_header_bar_choice_anywhere(self):
        self.assertNotContains(self.client.get(reverse("my_settings")), "header_style")
        self.assertNotContains(self.client.get(reverse("my_settings")), "show_home_button")
        admin = join_main(User.objects.create_user("adam", password=PASSWORD, is_superuser=True), "editor")
        self.client.force_login(admin)
        body = self.client.get(reverse("settings")).content.decode()
        self.assertNotIn("_brand", body)
        self.assertNotIn("Logo", body)

    def test_context_variables(self):
        from accounts.context_processors import header_style, suite_names

        request = self.client.get(reverse("diary_home")).wsgi_request
        self.assertTrue(header_style(request)["header_words"])
        self.assertTrue(suite_names(request)["home_header_words"])
        self.assertNotIn("show_home_button", header_style(request))


@override_settings(SECURE_SSL_REDIRECT=False)
class SuiteHeaderTests(TestCase):
    """The main Home page header is words too: just Help (no Settings item; the user name opens settings). Settings is one row of tabs over every settings page: Users &
    Profiles (Admin), Account and Profile View, Backup (Admin), Display (which holds Start Screens) and one tab per program the user can open.
    The user name in the header opens My settings."""

    GROUPS = ("Help",)
    ADMIN_TABS = ["Users &amp; Profiles", "Account and Profile View", "Backup", "Display", "Case Law Diary"]
    USER_TABS = ["Account and Profile View", "Display", "Case Law Diary"]

    def setUp(self):
        self.admin = join_main(User.objects.create_user("adam", password=PASSWORD, is_superuser=True), "editor")
        self.client.force_login(self.admin)

    def page(self, name="home", query=""):
        url = reverse(name) + ("?home=1" if name == "home" else query)
        return self.client.get(url).content.decode()

    def header(self, name="home", query=""):
        return self.page(name, query).split('<header class="site-header"')[1].split("</header>")[0]

    def _subnav(self, html, index):
        """The labels in the ``index``-th <nav class="subnav"> (0 = the Settings tabs)."""
        parts = html.split('class="subnav"')
        if len(parts) <= index + 1:
            return []
        nav = parts[index + 1].split("</nav>")[0]
        return re.findall(r">([^<]+)</a>", nav)

    def tabs(self, name, query=""):
        return self._subnav(self.page(name, query), 0)

    def second_row(self, name, query=""):
        parts = self.page(name, query).split('class="settings-nav" aria-label="Pages of this tab"')
        return re.findall(r">([^<]+)</a>", parts[1].split("</nav>")[0]) if len(parts) > 1 else []

    def test_every_home_page_item_is_a_word_and_sign_out_is_an_icon(self):
        header = self.header()
        nav = re.sub(r"<[^>]*>", " ", header.split('class="program-nav"')[1])
        for word in self.GROUPS:
            self.assertIn(word, nav, word)
        for gone in ("Admins", "Profiles", "Import", "My Settings", "Site", "Users &amp; Profiles", "Case Law Diary"):
            self.assertNotIn('aria-label="%s"' % gone, header, gone)
        self.assertNotIn("Sign out", nav)
        logout = re.search(SIGN_OUT, header, re.S)
        self.assertIsNotNone(logout)
        self.assertIn("<svg", logout.group(1))
        self.assertEqual(header.count("nav-icon"), 1)

    def test_every_settings_page_has_the_same_tabs_and_no_header_item_is_marked(self):
        pages = (("user_list", ""), ("profile_list", ""), ("settings", ""), ("backup_list", ""), ("user_create", ""),
                 ("my_settings", ""), ("my_settings", "?tab=display"), ("my_settings", "?tab=start"), ("password_change", ""))
        self.assertEqual(self.tabs("profile_settings"), self.ADMIN_TABS)  # inside the program, the same tabs
        for name, query in pages:
            self.assertEqual(self.tabs(name, query), self.ADMIN_TABS, (name, query))
            self.assertIn('aria-label="Settings"', self.header(name, query), (name, query))
        self.assertEqual(self.tabs("home"), [])

    def test_the_current_tab_is_marked(self):
        for name, query, label in (("user_list", "", "Users &amp; Profiles"), ("profile_list", "", "Users &amp; Profiles"),
                                   ("admin_profile_access", "", "Users &amp; Profiles"), ("my_settings", "", "Account and Profile View"),
                                   ("password_change", "", "Account and Profile View"), ("backup_list", "", "Backup"),
                                   ("settings", "", "Display"), ("my_settings", "?tab=display", "Display"),
                                   ("my_settings", "?tab=start", "Display"), ("profile_settings", "", "Case Law Diary")):
            html = self.page(name, query)
            nav = html.split('class="subnav"')[1].split("</nav>")[0]
            on = re.findall(r'class="on" aria-current="page">([^<]+)</a>', nav)
            self.assertEqual(on, [label], (name, query))

    def test_users_and_profiles_and_display_have_a_second_row(self):
        for name in ("user_list", "user_create"):
            self.assertEqual(self.second_row(name), ["Users", "Profiles", "Profile Access"], name)
        self.assertEqual(self.second_row("profile_list"), ["Users", "Profiles", "Profile Access"])
        self.assertEqual(self.second_row("settings"), ["My Display", "My Home Page", "Start Screens", "Names"])
        self.assertEqual(self.second_row("my_settings", "?tab=display"), ["My Display", "My Home Page", "Start Screens", "Names"])
        self.assertEqual(self.second_row("my_settings", "?tab=start"), ["My Display", "My Home Page", "Start Screens", "Names"])
        self.assertEqual(self.second_row("my_settings"), [])

    def test_the_old_email_backups_and_import_tabs_are_gone(self):
        labels = self.tabs("backup_list")
        self.assertNotIn("Email Backups", labels)
        self.assertNotIn("Import", labels)
        self.assertNotIn("Page Names", labels)

    def test_the_program_tab_is_named_after_the_program(self):
        from accounts import suite

        suite.set_names({suite.KEY_HOME: "Home", suite.KEY_DIARY: "Judgments"})
        self.assertEqual(self.tabs("my_settings"), self.ADMIN_TABS[:-1] + ["Judgments"])
        header = self.header()
        self.assertNotIn('aria-label="Judgments"', header)
        self.assertNotIn('aria-label="Case Law Diary"', header)

    def test_the_settings_gear_is_the_only_settings_item_in_the_header(self):
        header = self.header()
        self.assertEqual(header.count('aria-label="Settings"'), 1)
        self.assertNotIn('aria-label="Case Law Diary"', header)

    def test_the_user_name_opens_my_settings(self):
        header = self.header()
        self.assertRegex(header, r'<a class="who" href="%s[^"]*"' % re.escape(reverse("my_settings")))

    def test_a_non_admin_sees_no_admin_tabs(self):
        reader = join_main(User.objects.create_user("rita", password=PASSWORD))
        self.client.force_login(reader)
        header = self.header()
        self.assertNotIn('aria-label="Admins"', header)
        self.assertIn('aria-label="Help"', header)
        self.assertIn('aria-label="Settings"', header)
        self.assertEqual(self.tabs("my_settings"), self.USER_TABS)
        loner = User.objects.create_user("lone", password=PASSWORD)  # no program profile: only the personal tabs
        self.client.force_login(loner)
        self.assertEqual(self.tabs("my_settings"), ["Account and Profile View", "Display"])
        self.assertNotIn('aria-label="Case Law Diary"', self.header())
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 403)
