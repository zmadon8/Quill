from django.test import SimpleTestCase

from journal import markdown
from journal.textutil import first_line, fold, plain, word_count


class Render(SimpleTestCase):
    def test_script_is_escaped(self):
        html = markdown.render("<script>alert(1)</script> and <img src=x onerror=alert(1)>")
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertIn("&lt;script&gt;", html)

    def test_javascript_links_are_not_links(self):
        for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x", "vbscript:x", " javascript:alert(1)", "//evil.example"):
            html = markdown.render(f"[click]({bad})")
            self.assertNotIn("<a ", html, bad)
            self.assertNotIn("href", html, bad)

    def test_good_links_open_in_a_new_tab_safely(self):
        html = markdown.render("[Quill](https://example.com/a?b=1&c=2) and [mail](mailto:a@b.co) and [plain](http://x.org)")
        self.assertEqual(html.count('target="_blank"'), 3)
        self.assertEqual(html.count('rel="noopener noreferrer"'), 3)
        self.assertIn("b=1&amp;c=2", html)

    def test_attribute_injection_in_a_link_is_escaped(self):
        html = markdown.render('[x](https://a.com/"onmouseover="alert(1))')
        self.assertNotIn('onmouseover="alert', html)

    def test_no_images(self):
        html = markdown.render("![alt](https://example.com/a.png)")
        self.assertNotIn("<img", html)

    def test_allowed_marks(self):
        html = markdown.render("# Head\n\n**b** *i* <u>u</u>\n\n- one\n- two\n\n1. a\n2. b\n\n> quote\n\n---\n\nend")
        for piece in ("<h1>Head</h1>", "<strong>b</strong>", "<em>i</em>", "<u>u</u>", "<ul><li>one</li><li>two</li></ul>", "<ol><li>a</li><li>b</li></ol>",
                      "<blockquote>quote</blockquote>", "<hr>", "<p>end</p>"):
            self.assertIn(piece, html)

    def test_deep_headings_stop_at_three(self):
        self.assertIn("<h3>x</h3>", markdown.render("###### x"))

    def test_other_html_like_tags_are_text(self):
        self.assertIn("&lt;b&gt;", markdown.render("<b>not bold</b>"))
        self.assertIn("&lt;u", markdown.render("<u onclick=x>y</u>"))

    def test_highlight_ignores_case_and_accents_and_only_marks_text(self):
        html = markdown.render("Caf\u00e9 and a [link](https://cafe.example.com/)", ["cafe"])
        self.assertIn("<mark>Caf\u00e9</mark>", html)
        self.assertIn('href="https://cafe.example.com/"', html)
        self.assertNotIn('href="https://<mark>', html)

    def test_highlight_never_cuts_an_entity(self):
        html = markdown.render("Tom & Jerry", ["amp", "&"])
        self.assertIn("&amp;", html)
        self.assertNotIn("<mark>amp", html)

    def test_mark_text_escapes(self):
        self.assertEqual(markdown.mark_text("<b>x</b>"), "&lt;b&gt;x&lt;/b&gt;")


class TextUtil(SimpleTestCase):
    def test_fold(self):
        self.assertEqual(fold("Caf\u00c9 STRASSE"), "cafe strasse")

    def test_plain_first_line_words(self):
        body = "## Heading here\n\n**Bold** start [a link](https://x.org)\n- item"
        self.assertEqual(first_line(body), "Heading here")
        self.assertNotIn("**", plain(body))
        self.assertNotIn("https", plain(body))
        self.assertEqual(word_count("one two  three"), 3)
        self.assertEqual(first_line(""), "")
