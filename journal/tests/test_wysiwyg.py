"""The rich text editor stores Markdown. journal/mdhtml.py is the reference for the HTML to Markdown rules (static/js/journal-md.js follows it);
journal/markdown.py renders the Markdown back. These tests check that the two agree and that pasted HTML is cleaned to the subset."""
from django.test import SimpleTestCase
from django.urls import reverse

from journal import library, markdown
from journal.mdhtml import html_to_markdown, text_to_markdown
from journal.textutil import plain, word_count

from .base import JTestCase


class RoundTrip(SimpleTestCase):
    """Markdown -> HTML (what the editor shows) -> Markdown comes back unchanged."""

    def check(self, md):
        self.assertEqual(html_to_markdown(markdown.render(md)), md)

    def test_paragraphs_and_line_breaks(self):
        self.check("One paragraph.")
        self.check("First line\nsecond line")
        self.check("First paragraph.\n\nSecond paragraph.")

    def test_headings(self):
        self.check("# One\n\n## Two\n\n### Three\n\ntext")

    def test_deeper_headings_become_level_three(self):
        self.assertEqual(html_to_markdown("<h4>Deep</h4><h6>Deeper</h6>"), "### Deep\n\n### Deeper")

    def test_lists(self):
        self.check("- one\n- two\n- three")
        self.check("1. one\n2. two\n3. three")
        self.check("- a\n- b\n\n1. x\n2. y")

    def test_quote_and_rule(self):
        self.check("> a quoted line\n> and another")
        self.check("before\n\n---\n\nafter")

    def test_marks(self):
        self.check("**bold** and *italic* and <u>underlined</u>")
        self.check("a **b** c *d* e <u>f</u> g")

    def test_nested_marks(self):
        self.check("***bold italic***")
        self.check("**bold with *italic* inside**")
        self.check("**bold ending in *italic***")
        self.check("<u>**underlined bold**</u>")
        self.check("<u>***all three***</u>")

    def test_links(self):
        self.check("[Quill](https://example.com/a?b=1&c=2)")
        self.check("[mail me](mailto:a@b.co)")
        self.check("[**bold link**](https://example.com)")

    def test_marks_inside_blocks(self):
        self.check("- **bold** item\n- [link](https://example.com)")
        self.check("## A *styled* heading")
        self.check("> *quoted* words")

    def test_plain_text_that_looks_like_marks_comes_back_as_typed(self):
        for md in (r"2 \* 3 \* 4", r"\*not italic\*", r"a \[bracket\] here", r"back\\slash", r"\<u>not underlined\</u>",
                   r"\# not a heading", r"\- not a bullet", r"1\. not a number", r"\> not a quote", r"\---"):
            self.check(md)

    def test_typed_text_is_escaped_then_renders_as_typed(self):
        html = "<p>*stars* and [brackets] and # hash</p><p>- dash start</p><p>1. one</p><p>&gt; angle</p><p>---</p>"
        md = html_to_markdown(html)
        shown = markdown.render(md)
        for typed in ("*stars*", "[brackets]", "# hash", "- dash start", "1. one", "&gt; angle", "---"):
            self.assertIn(typed, shown)
        for tag in ("<em>", "<h1>", "<ul>", "<ol>", "<blockquote>", "<hr>"):
            self.assertNotIn(tag, shown)

    def test_bold_straight_into_italic_keeps_both(self):
        md = html_to_markdown("<b>B</b><i>I</i>")
        shown = markdown.render(md)
        self.assertIn("<strong>B</strong>", shown)
        self.assertIn("<em>I</em>", shown)


class Sanitising(SimpleTestCase):
    def test_script_and_style_are_dropped_with_their_content(self):
        md = html_to_markdown("<p>keep</p><script>alert(1)</script><style>p{color:red}</style><p>this</p>")
        self.assertEqual(md, "keep\n\nthis")

    def test_event_handlers_and_attributes_are_dropped(self):
        md = html_to_markdown('<p onclick="alert(1)" class="x" id="y" style="color:red">text</p>')
        self.assertEqual(md, "text")

    def test_images_are_dropped(self):
        md = html_to_markdown('<p>a<img src="https://x.test/p.png" onerror="alert(1)">b</p><img src="data:image/png;base64,AAAA">')
        self.assertEqual(md, "ab")
        self.assertNotIn("![", md)

    def test_font_and_colour_tags_keep_only_the_words(self):
        md = html_to_markdown('<font color="red" face="Comic Sans" size="7">words</font> <span style="color:#f00;font-size:30px;font-family:x">more</span>')
        self.assertEqual(md, "words more")

    def test_unsafe_links_keep_only_their_words(self):
        for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x", "vbscript:x", "//evil.example", "file:///etc/passwd"):
            md = html_to_markdown('<a href="%s">click</a>' % bad)
            self.assertEqual(md, "click", bad)

    def test_safe_links_are_kept(self):
        self.assertEqual(html_to_markdown('<a href="https://example.com/x" target="_blank" onclick="x()">site</a>'), "[site](https://example.com/x)")
        self.assertEqual(html_to_markdown('<a href="mailto:a@b.co">mail</a>'), "[mail](mailto:a@b.co)")

    def test_link_address_cannot_break_out_of_the_markdown(self):
        md = html_to_markdown('<a href="https://x.test/a(b)*c\\d">t</a>')
        self.assertEqual(md, "[t](https://x.test/a%28b%29%2Ac%5Cd)")
        self.assertIn('href="https://x.test/a%28b%29%2Ac%5Cd"', markdown.render(md))

    def test_markup_in_text_stays_text(self):
        md = html_to_markdown("<p>&lt;script&gt;alert(1)&lt;/script&gt; and &lt;img src=x onerror=y&gt;</p>")
        shown = markdown.render(md)
        self.assertNotIn("<script", shown)
        self.assertNotIn("<img", shown)
        self.assertIn("&lt;script&gt;", shown)

    def test_other_tags_are_unwrapped(self):
        self.assertEqual(html_to_markdown("<section><article><span>one</span> <mark>two</mark></article></section>"), "one two")

    def test_marks_from_styles_and_tags(self):
        md = html_to_markdown('<span style="font-weight:700">B</span> <span style="font-style:italic">I</span> <span style="text-decoration:underline">U</span> <strong>S</strong> <em>E</em>')
        self.assertEqual(md, "**B** *I* <u>U</u> **S** *E*")

    def test_word_and_google_docs_markup(self):
        html = ('<meta charset="utf-8"><!--StartFragment--><p class="MsoNormal" style="margin:0"><span style="font-family:Calibri;font-weight:bold">Heading</span></p>'
                '<p class="MsoNormal"><span lang="EN-IN" style="color:black">Body</span></p><!--EndFragment-->')
        self.assertEqual(html_to_markdown(html), "**Heading**\n\nBody")

    def test_empty_and_blank_input(self):
        for html in ("", "   ", "<p><br></p>", "<div> </div>", "<script>x</script>", None):
            self.assertEqual(html_to_markdown(html), "")

    def test_unclosed_dropped_element_does_not_swallow_the_rest(self):
        self.assertEqual(html_to_markdown("<button><p>x</button><p>kept</p>"), "kept")

    def test_lists_quotes_and_rules_from_html(self):
        html = "<ul><li>one</li><li>two<ul><li>nested</li></ul></li></ul><ol><li>x</li><li>y</li></ol><blockquote><p>q1</p><p>q2</p></blockquote><hr>"
        self.assertEqual(html_to_markdown(html), "- one\n- two\n- nested\n\n1. x\n2. y\n\n> q1\n> q2\n\n---")

    def test_breaks_and_divs(self):
        self.assertEqual(html_to_markdown("<div>a<br>b<br><br>c</div><div><br></div><div>d</div>"), "a\nb\n\nc\n\nd")

    def test_whitespace_is_collapsed(self):
        self.assertEqual(html_to_markdown("<p>a&nbsp;&nbsp; b\n  c</p>"), "a b c")

    def test_edge_spaces_stay_outside_marks(self):
        self.assertEqual(html_to_markdown("<p><b>bold </b>next</p>"), "**bold** next")
        self.assertEqual(html_to_markdown("<p>a<b> </b>b</p>"), "a b")

    def test_control_characters_are_removed(self):
        self.assertEqual(html_to_markdown("<p>a\x01b\x02c</p>"), "abc")

    def test_output_never_holds_html(self):
        md = html_to_markdown('<div onmouseover="x"><b>bold</b><script>1</script><iframe src="//x"></iframe><u>u</u></div>')
        self.assertEqual(md, "**bold**<u>u</u>")


class PlainText(SimpleTestCase):
    def test_pasted_plain_text_is_shown_as_typed(self):
        md = text_to_markdown("# not a heading\n- not a list\n\nsecond *paragraph*")
        shown = markdown.render(md)
        self.assertIn("# not a heading", shown)
        self.assertIn("- not a list", shown)
        self.assertIn("*paragraph*", shown)
        self.assertEqual(shown.count("<p>"), 2)
        self.assertNotIn("<h1>", shown)
        self.assertNotIn("<li>", shown)

    def test_empty(self):
        self.assertEqual(text_to_markdown(""), "")
        self.assertEqual(text_to_markdown(None), "")


class RendererEscapes(SimpleTestCase):
    """The renderer reads a backslash before a mark character as plain text (the editor writes these)."""

    def test_escaped_marks_are_text(self):
        shown = markdown.render(r"\*a\* \[b\](https://example.com) \<u>c\</u>")
        for tag in ("<em>", "<a ", "<u>"):
            self.assertNotIn(tag, shown)
        self.assertIn("*a*", shown)
        self.assertIn("[b](https://example.com)", shown)

    def test_a_backslash_before_other_characters_stays(self):
        self.assertIn(r"C:\files\new", markdown.render(r"C:\files\new"))

    def test_nested_marks_render_inside_each_other(self):
        self.assertIn("<strong><em>x</em></strong>", markdown.render("***x***"))
        self.assertIn("<strong>a <em>b</em></strong>", markdown.render("**a *b***"))
        self.assertIn("<u><strong>x</strong></u>", markdown.render("<u>**x**</u>"))
        self.assertIn('<a href="https://e.com" target="_blank" rel="noopener noreferrer"><strong>x</strong></a>', markdown.render("[**x**](https://e.com)"))

    def test_highlight_still_works_inside_marks(self):
        self.assertIn("<strong><mark>word</mark></strong>", markdown.render("**word**", ["word"]))

    def test_plain_text_and_word_count_drop_escapes(self):
        self.assertEqual(plain(r"2 \* 3 and \# tag"), "2 * 3 and # tag")
        self.assertEqual(word_count(r"\*one\* two"), 2)


class EditorPages(JTestCase):
    def test_entry_page_has_the_rich_editor_and_the_markdown_value(self):
        entry = self.make_entry(body="Hello **world**\n\n- one\n- two")
        page = self.client.get(reverse("journal_entry", args=[entry.pk]))
        self.assertContains(page, 'data-j-body role="textbox" aria-multiline="true"')
        self.assertContains(page, "<strong>world</strong>")  # what the editor shows
        self.assertContains(page, "<li>two</li>")
        self.assertContains(page, "data-j-md")
        self.assertContains(page, "Hello **world**")  # what is stored (the hidden textarea)
        self.assertContains(page, "js/journal-md.js")
        self.assertNotContains(page, 'class="j-body j-text"')

    def test_entry_page_escapes_markup_in_the_body(self):
        entry = self.make_entry(body="<script>alert(1)</script> *x*")
        page = self.client.get(reverse("journal_entry", args=[entry.pk]))
        self.assertNotContains(page, "<script>alert(1)")
        self.assertContains(page, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_new_entry_page_has_an_empty_editor(self):
        page = self.client.get(reverse("journal_today"))
        self.assertContains(page, "data-j-body")
        self.assertContains(page, "data-j-md")

    def test_library_item_page_has_the_rich_editor_and_copy(self):
        item, _ = library.save_item(self.user, {"title": "Clause", "body": "Para with *emphasis*", "location": "", "tags": None, "folder": ""})
        page = self.client.get(reverse("journal_library_item", args=[item.pk]))
        self.assertContains(page, 'data-j-body role="textbox"')
        self.assertContains(page, "<em>emphasis</em>")
        self.assertContains(page, "Para with *emphasis*")
        self.assertContains(page, "data-copy-render")

    def test_the_stored_body_is_markdown_and_unchanged_by_saving_it(self):
        import json

        from journal import entries as svc

        body = "**bold** and *it*\n\n- a\n- b"
        day = svc.today().isoformat()
        reply = self.client.post(reverse("journal_autosave"), json.dumps({"date": day, "title": "", "body": body, "location": "", "tags": []}),
                                 content_type="application/json").json()
        from journal.models import Entry

        self.assertEqual(Entry.objects.get(pk=reply["id"]).body, body)
