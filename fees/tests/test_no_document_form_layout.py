from django.test import SimpleTestCase

from fees.forms import SETTINGS_FLAGS
from fees.models import FeesSettings
from fees.services.settings import SETTINGS_KEYS


class DocumentFormLayoutRemovedTests(SimpleTestCase):
    def test_the_setting_no_longer_exists(self):
        self.assertNotIn("document_form_layout", [f.name for f in FeesSettings._meta.get_fields()])
        self.assertNotIn("document_form_layout", SETTINGS_KEYS)
        self.assertNotIn("document_form_layout", SETTINGS_FLAGS)
