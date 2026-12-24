"""Guard: the appearances / conferences / drafts boxes must fit 3 digits (D244).

The width was changed repeatedly (commits 784f39d, e1bdb13, e6be986) and kept reverting to 2 digits, so this test
reads the CSS and the template instead of rendering them.
"""
import glob
import os
import re

from django.test import SimpleTestCase

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC_CSS = os.path.join(ROOT, "static", "css", "fees-doc-layout.css")
TEMPLATE = os.path.join(ROOT, "templates", "fees", "memo_form.html")
MIN_CH = 4  # three digits plus room for padding


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _to_ch(value):
    match = re.fullmatch(r"([\d.]+)(ch|em)", value.strip())
    assert match, "unexpected unit: " + value
    number = float(match.group(1))
    return number if match.group(2) == "ch" else number * 1.0  # 1em is at least 1ch for digits


def _declarations(css, selector):
    """Declaration bodies of rules whose selector list ends with `selector`."""
    out = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if any(part.strip().endswith(selector) for part in sel.split(",")):
            out.append(body)
    return out


class CountBoxWidthTests(SimpleTestCase):
    def test_doc_fee_num_fits_three_digits(self):
        css = _read(DOC_CSS)
        base = [b for b in _declarations(css, ".doc-fee-num") if "min-width" in b]
        self.assertTrue(base, "the .doc-fee-num rule is missing")
        for body in base:
            min_width = re.search(r"min-width:\s*([^;]+);", body).group(1)
            self.assertGreaterEqual(_to_ch(min_width), MIN_CH)
            width = re.search(r"(?<![-\w])width:\s*([^;]+);", body)
            if width:
                self.assertGreaterEqual(_to_ch(width.group(1)), MIN_CH)

    def test_field_sizing_rule_exists(self):
        css = _read(DOC_CSS)
        self.assertRegex(css, r"@supports\s*\(\s*field-sizing:\s*content\s*\)", "the @supports (field-sizing: content) rule is missing")

    def test_no_override_narrows_the_count_boxes(self):
        css = _read(DOC_CSS)
        start = css.find("@media (max-width: 600px)")
        end = css.find("@supports")
        self.assertNotEqual(start, -1, "the phone block (@media (max-width: 600px)) is missing from fees-doc-layout.css")
        self.assertNotEqual(end, -1, "the @supports block is missing from fees-doc-layout.css")
        self.assertLess(start, end, "the @supports block must come after the phone block")
        mobile = css[start:end]
        self.assertNotIn("doc-fee-num", mobile, "the phone block must not restyle the count boxes")
        for sel, _body in re.findall(r"([^{}]+)\{([^{}]*)\}", mobile):
            if "num_" in sel or "data-doc-count" in sel:
                self.fail("phone block narrows a count box: " + sel)
        for path in glob.glob(os.path.join(ROOT, "static", "css", "*.css")):
            if path == DOC_CSS:
                continue
            text = _read(path)
            self.assertNotIn("doc-fee-num", text, os.path.basename(path) + " restyles .doc-fee-num")
            self.assertNotIn("name=num_", text.replace('"', "").replace("'", ""), os.path.basename(path))

    def test_template_count_boxes(self):
        html = _read(TEMPLATE)
        for name in ("num_appearances", "num_conferences", "num_drafts"):
            tags = re.findall(r'<input[^>]*name="%s"[^>]*>' % name, html)
            self.assertGreaterEqual(len(tags), 1, name)
            for tag in tags:
                if 'type="hidden"' in tag:
                    continue
                self.assertNotRegex(tag, r'style="[^"]*width', name + " has an inline width")
                self.assertNotIn("size=", tag)
                self.assertNotRegex(tag, r"maxlength=\"?[12]\b")
                if "doc-fee-num" in tag:
                    self.assertNotIn("style=", tag)


class RateBoxWidthTests(SimpleTestCase):
    MIN_RATE_CH = 13  # fits 1,00,000 with padding

    def test_doc_fee_rate_has_minimum_width(self):
        css = _read(DOC_CSS)
        base = [b for b in _declarations(css, ".doc-fee-rate") if "min-width" in b]
        self.assertTrue(base, "the .doc-fee-rate rule needs a min-width")
        for body in base:
            min_width = re.search(r"min-width:\s*([^;]+);", body).group(1)
            self.assertGreaterEqual(_to_ch(min_width), self.MIN_RATE_CH)

    def test_no_rule_shrinks_the_rate_box(self):
        css = _read(DOC_CSS)
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if "doc-fee-rate" in sel:
                self.assertNotRegex(body, r"min-width:\s*0", sel)
                width = re.search(r"(?<![-\w])width:\s*([\d.]+)ch", body)
                if width:
                    self.assertGreaterEqual(float(width.group(1)), self.MIN_RATE_CH, sel)

    def test_js_fallback_keeps_minimums(self):
        js = _read(os.path.join(ROOT, "static", "js", "fees", "memo-form.js"))
        self.assertRegex(js, r"doc-fee-rate\"\)\s*\?\s*13\s*:\s*5")
