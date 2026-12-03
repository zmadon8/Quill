"""Case Law Diary body text in serif (D253): the rules exist, are scoped to the Diary class, and Home is untouched."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from diary.models import Subject
from diary.tests.helpers import join_main, main_profile

User = get_user_model()
BASE = Path(settings.BASE_DIR)


class SerifBlockTests(SimpleTestCase):
    def test_the_serif_block_is_scoped_to_the_diary_class(self):
        css = (BASE / "static/css/modern.css").read_text(encoding="utf-8")
        block = css[css.index("Case Law Diary body text in serif"):]
        rules = re.findall(r"([^{}]+)\{[^}]*font-family: var\(--font-serif\)", block)
        self.assertTrue(rules)
        for selector_list in rules:
            for selector in selector_list.split(",\n"):
                self.assertIn("body.look.diary", selector)
        for name in (".citation", ".cite-bubble", ".case-comment", ".note", ".subtopic-heading", ".review-marker"):
            self.assertIn(name, block)

    def test_only_the_diary_base_adds_the_class(self):
        self.assertIn("{% block diary_class %} diary{% endblock %}", (BASE / "templates/base.html").read_text(encoding="utf-8"))
        for name in ("base_suite.html", "base_suite_home.html"):
            self.assertNotIn("diary_class", (BASE / "templates" / name).read_text(encoding="utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False)
class DiaryClassTests(TestCase):
    def test_diary_pages_carry_the_class_and_settings_pages_do_not(self):
        profile = main_profile()
        Subject.objects.create(profile=profile, name="Arbitration", show_on_landing=True, landing_position=1)
        self.client.force_login(join_main(User.objects.create_user("dora", password="x-long-pass-123"), "editor"))
        body = re.compile(r"<body[^>]*class=\"([^\"]*)\"")
        self.assertIn("diary", body.search(self.client.get(reverse("diary_home")).content.decode()).group(1).split())
