"""The extra formatting: alignment, indent, strikethrough, highlight, colour, size, superscript, subscript, checklists, tables and footnotes.
Markdown is the stored form; journal/mdhtml.py (HTML to Markdown) and journal/markdown.py (Markdown to HTML) must round-trip every feature, the
renderer may only produce the exact tags and values it defines, and the plain-text form (search, exports, word counts) drops the extra marks."""
import io
import json
import zipfile
from datetime import date

from django.test import SimpleTestCase
from django.urls import reverse

from journal import markdown, search
from journal.mdhtml import html_to_markdown, text_to_markdown
from journal.textutil import first_line, plain, word_count

from .base import JTestCase


class RoundTrip(SimpleTestCase):
    """Markdown -> HTML (what the editor shows) -> Markdown comes back unchanged."""

    def check(self, md):
        self.assertEqual(html_to_markdown(markdown.render(md)), md)

    def test_strikethrough(self):
        self.check("a ~~struck~~ word")
        self.check("~~**bold and struck**~~")

    def test_highlight_superscript_subscript(self):
        self.check("a <mark>marked</mark> word")
        self.check("x<sup>2</sup> and H<sub>2</sub>O")

    def test_colour_and_size(self):
        self.check('<span data-color="red">red</span>')
        self.check('<span data-size="large">big</span> and <span data-size="small">small</span>')
        self.check('<span data-color="blue" data-size="small">both</span>')
        for colour in markdown.COLORS:
            self.check('<span data-color="%s">x</span>' % colour)

    def test_marks_nest(self):
        self.check('<span data-color="green">**b** *i* <u>u</u> ~~s~~ <mark>m</mark></span>')
        self.check("<mark>a ~~b~~ c</mark>")

    def test_alignment_and_indent_on_every_block(self):
        self.check("<!-- align:center -->\nCentred")
        self.check("<!-- align:right -->\nRight")
        self.check("<!-- align:justify -->\nJustified")
        self.check("<!-- align:right indent:2 -->\n# Heading")
        self.check("<!-- indent:1 -->\nIndented")
        self.check("<!-- align:center -->\n- a\n- b")
        self.check("<!-- align:center -->\n1. a\n2. b")
        self.check("<!-- align:right -->\n> quoted")
        self.check("<!-- align:center -->\nOne\n\nTwo\n\n<!-- indent:3 -->\nThree")

    def test_left_is_the_default_and_is_not_written(self):
        self.assertEqual(html_to_markdown('<p data-align="left">x</p>'), "x")
        self.assertEqual(markdown.render("<!-- align:left -->\nx"), "<p>x</p>")

    def test_checklist(self):
        self.check("- [ ] open\n- [x] done\n- plain")
        self.assertIn('<li data-check="1">done</li>', markdown.render("- [x] done"))
        self.assertIn('<li data-check="0">open</li>', markdown.render("- [ ] open"))

    def test_table(self):
        self.check("| A | B |\n| --- | --- |\n| 1 | **2** |\n| x \\| y |  |")
        self.check("| Only |\n| --- |\n| one |")
        html = markdown.render("| A | B |\n| --- | --- |\n| 1 | 2 |")
        self.assertEqual(html, "<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>")

    def test_table_rows_are_padded_and_trimmed_to_the_header(self):
        html = markdown.render("| a | b |\n| --- | --- |\n| 1 |\n| 1 | 2 | 3 |")
        self.assertEqual(html.count("<td>"), 4)
        self.assertNotIn(">3<", html)

    def test_footnotes(self):
        self.check("Text[^1] and more[^2].\n\n[^1]: First note.\n\n[^2]: Second **note**.")
        html = markdown.render("Hi[^1]\n\n[^1]: Note")
        self.assertIn('<sup data-fnref="1">1</sup>', html)
        self.assertIn('<p data-fndef="1">Note</p>', html)

    def test_typed_text_that_looks_like_the_new_marks_comes_back_as_typed(self):
        for typed in ("~~not struck~~", "a | b", "| a | b |\n| --- | --- |", "<mark>x</mark>", "<!-- align:center -->", '<span data-color="red">x</span>',
                      "[^1]", "[^1]: not a note", "[ ] not a task", "x<sup>2</sup>"):
            md = text_to_markdown(typed)
            html = markdown.render(md)
            for tag in ("<s>", "<mark", "<sup", "<span", "<table", "data-align", "data-check", "data-fn"):
                self.assertNotIn(tag, html, typed)
            self.assertEqual(html_to_markdown(html), md, typed)

    def test_text_with_marks_inside_formatted_runs_is_escaped(self):
        html = '<p><strong>~~a~~ &lt;mark&gt;b&lt;/mark&gt;</strong></p>'
        md = html_to_markdown(html)
        self.assertNotIn("<s>", markdown.render(md))
        self.assertNotIn("<mark", markdown.render(md))
        self.assertEqual(html_to_markdown(markdown.render(md)), md)


class Sanitising(SimpleTestCase):
    def test_hostile_inline_tags_stay_visible_text(self):
        for bad in ('<span style="color:red" data-color="red">x</span>', '<span data-color="red" onclick="alert(1)">x</span>',
                    '<span data-color="javascript:1">x</span>', '<span data-color="pink">x</span>', '<span data-color="RED">x</span>',
                    '<span data-size="huge">x</span>', '<mark onclick="x">m</mark>', '<sup onmouseover="x">2</sup>', '<span data-color="red" style="x">x</span>',
                    '<span data-color="red" data-size="large" onclick="x">x</span>', '<span data-size="large" data-color="red">x</span>'):
            html = markdown.render(bad)
            self.assertIn("&lt;", html, bad)
            self.assertNotIn("onclick=", html.replace("&quot;", '"').split("&lt;")[0], bad)
            self.assertNotRegex(html, r"<(span|mark|sup)[^>]*(onclick|onmouseover|style)", bad)

    def test_only_exact_attributes_are_ever_written(self):
        html = markdown.render('<span data-color="red">a</span><span data-size="large">b</span><span data-color="grey" data-size="small">c</span>'
                               "<mark>d</mark><sup>e</sup><sub>f</sub>~~g~~")
        self.assertNotIn("style=", html)
        self.assertNotIn("onclick", html)
        for part in ('<span data-color="red">', '<span data-size="large">', '<span data-color="grey" data-size="small">', '<mark class="j-hl">', "<sup>", "<sub>", "<s>"):
            self.assertIn(part, html)

    def test_nested_and_unbalanced_tags_are_safe(self):
        html = markdown.render('<span data-color="red"><span data-color="blue">in</span></span> <mark><mark>x</mark>')
        self.assertNotIn("<script", html)
        self.assertNotRegex(html, r"<span[^>]*data-color=\"(?!red|amber|green|blue|grey)")
        self.assertNotRegex(html, r"<span[^>]*(style|on\w+)=")
        md = html_to_markdown(html)  # what the editor would store if that text were typed: it is plain text and reads back as the same text
        self.assertEqual(html_to_markdown(markdown.render(md)), md)

    def test_script_and_images_inside_new_marks_are_escaped(self):
        html = markdown.render('<mark><script>alert(1)</script></mark> <sup><img src=x onerror=y></sup> ~~<script>x</script>~~')
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        html = markdown.render("| <script>x</script> | b |\n| --- | --- |\n| <img src=x onerror=y> | d |")
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertIn("&lt;script&gt;", html)

    def test_bad_block_markers_are_text(self):
        for bad in ("<!-- align:evil -->", "<!-- indent:9 -->", "<!-- align:center onclick -->", "<!-- align:center; x -->", "<!-- align:center indent:1 align:right -->"):
            html = markdown.render(bad + "\ntext")
            self.assertNotIn("data-align", html, bad)
            self.assertNotIn("data-indent", html, bad)
            self.assertIn("&lt;!--", html, bad)

    def test_footnote_numbers_are_digits_only(self):
        self.assertNotIn("data-fn", markdown.render("[^abc] and [^1234]"))
        self.assertNotIn("data-fn", markdown.render('[^1" onclick="x]'))
        self.assertEqual(html_to_markdown('<sup data-fnref="1x">1</sup>'), "<sup>1</sup>")
        self.assertEqual(html_to_markdown('<p data-fndef="1&quot; onclick=&quot;x">t</p>'), "t")

    def test_pasted_html_keeps_only_the_subset(self):
        self.assertEqual(html_to_markdown('<p style="text-align:center;color:red;font-size:30px" onclick="x()">c</p>'), "<!-- align:center -->\nc")
        self.assertEqual(html_to_markdown('<span style="color:red;background:yellow;font-family:Comic Sans MS">x</span>'), "x")
        self.assertEqual(html_to_markdown('<span data-color="red" style="position:fixed">x</span>'), '<span data-color="red">x</span>')
        self.assertEqual(html_to_markdown("<font color=red>x</font>"), "x")
        self.assertEqual(html_to_markdown("<del>a</del><strike>b</strike><s>c</s>"), "~~abc~~")
        self.assertEqual(html_to_markdown('<span style="text-decoration:line-through">y</span>'), "~~y~~")
        self.assertEqual(html_to_markdown('<span style="vertical-align:super">2</span>'), "<sup>2</sup>")
        self.assertEqual(html_to_markdown('<p data-align="center" data-indent="2">a</p>'), "<!-- align:center indent:2 -->\na")
        self.assertEqual(html_to_markdown('<p data-indent="9">a</p>'), "a")
        self.assertEqual(html_to_markdown('<span data-size="huge">x</span><span data-color="javascript:x">y</span>'), "xy")
        self.assertEqual(html_to_markdown('<span data-color="red">a<span data-color="">b</span>c</span>'), '<span data-color="red">a</span>b<span data-color="red">c</span>')

    def test_pasted_tables_become_pipe_tables(self):
        html = "<table><tr><th>H</th><th><b>I</b></th></tr><tr><td>1</td><td>a|b</td></tr></table>"
        self.assertEqual(html_to_markdown(html), "| H | **I** |\n| --- | --- |\n| 1 | a\\|b |")
        self.assertEqual(html_to_markdown("<table><tr><td></td></tr></table>"), "")
        cell = "<table><tr><td><p>one</p><p>two</p></td><td><ul><li>a</li><li>b</li></ul></td></tr></table>"
        self.assertEqual(html_to_markdown(cell), "| one two | a b |\n| --- | --- |")

    def test_pasted_checklist_and_footnotes(self):
        self.assertEqual(html_to_markdown('<ul><li data-check="0">a</li><li data-check="1">b</li><li>c</li></ul>'), "- [ ] a\n- [x] b\n- c")
        self.assertEqual(html_to_markdown('<p>x<sup data-fnref="1">1</sup></p><p data-fndef="1">note</p>'), "x[^1]\n\n[^1]: note")

    def test_links_inside_new_marks_still_need_a_safe_address(self):
        html = markdown.render('<mark>[bad](javascript:alert(1))</mark> [good](https://example.com)')
        self.assertNotIn("javascript:", html)
        self.assertEqual(html.count("<a "), 1)

    def test_a_table_cell_link_cannot_break_the_row(self):
        md = html_to_markdown('<table><tr><td><a href="https://x.test/a|b">t</a></td></tr></table>')
        self.assertIn("https://x.test/a%7Cb", md)
        self.assertEqual(markdown.render(md).count("<td>") + markdown.render(md).count("<th>"), 1)


class CopyHtml(SimpleTestCase):
    """The Copy button's HTML uses fixed inline styles (the page's stylesheet does not travel into Word or an email)."""

    def test_formatting_survives_as_inline_styles(self):
        html = markdown.render("<!-- align:center indent:1 -->\n<span data-color=\"red\" data-size=\"large\">x</span> <mark>m</mark> ~~s~~", copy=True)
        self.assertIn('<p style="text-align:center;margin-left:2em;">', html)
        self.assertIn('<span style="color:#B42318;font-size:1.3em;">x</span>', html)
        self.assertIn('<mark style="background:#FFF1B8">m</mark>', html)
        self.assertIn("<s>s</s>", html)
        self.assertNotIn("data-", html)
        self.assertNotIn("class=", html)

    def test_checklist_tables_and_footnotes_for_copy(self):
        html = markdown.render("- [ ] a\n- [x] b\n\n| A |\n| --- |\n| 1 |\n\nT[^1]\n\n[^1]: n", copy=True)
        self.assertIn("\u2610 a", html)
        self.assertIn("\u2611 b", html)
        self.assertIn("<th style=", html)
        self.assertIn("<sup>1</sup>", html)
        self.assertNotIn("data-", html)

    def test_copy_html_is_still_escaped(self):
        html = markdown.render('<span data-color="red" onclick="x">a</span> <script>x</script>', copy=True)
        self.assertNotIn("<script", html)
        self.assertNotIn("onclick=\"x\"", html.replace("&quot;", '"').replace("&lt;", "<").split("<span")[0])
        self.assertNotRegex(html, r"<span[^>]*onclick")


class PlainText(SimpleTestCase):
    def test_extra_marks_are_removed(self):
        md = '~~a~~ <mark>b</mark> c<sup>2</sup> d<sub>3</sub> <span data-color="red" data-size="large">e</span> <span data-size="small">f</span>'
        self.assertEqual(plain(md), "a b c2 d3 e f")

    def test_block_markers_vanish(self):
        self.assertEqual(plain("<!-- align:center indent:2 -->\nHello").strip(), "Hello")
        self.assertEqual(first_line("<!-- align:right -->\n# Title"), "Title")

    def test_checklist_table_and_footnotes_read_naturally(self):
        self.assertEqual(plain("- [ ] open\n- [x] done"), "\u2610 open\n\u2611 done")
        self.assertEqual(plain("| A | B |\n| --- | --- |\n| 1 | 2 |"), "A\tB\n1\t2")
        self.assertEqual(plain("Hi[^1]\n\n[^1]: Note"), "Hi[1]\n\n[1] Note")

    def test_escaped_text_is_not_stripped(self):
        self.assertEqual(plain("\\~~x\\~~ \\<mark>y\\</mark>"), "~~x~~ <mark>y</mark>")
        self.assertEqual(plain("a \\| b"), "a | b")

    def test_word_count_ignores_the_syntax(self):
        self.assertEqual(word_count("<!-- align:center -->\n<mark>one</mark> ~~two~~ three"), 3)
        self.assertEqual(word_count("| A | B |\n| --- | --- |\n| 1 | 2 |"), 4)


class ExportAndSearch(JTestCase):
    BODY = ('<!-- align:center -->\nA <mark>highlighted</mark> and ~~struck~~ word.\n\n- [x] ticked task\n\n| Name | Role |\n| --- | --- |\n| Asha | clerk |\n\n'
            'Note[^1]\n\n[^1]: The footnote text')

    def setUp(self):
        super().setUp()
        self.entry = self.make_entry(day=date(2026, 5, 1), title="Formatting", body=self.BODY)

    def test_search_finds_the_words_and_ignores_the_tags(self):
        def hits(q):
            return [h.entry.pk for h in search.run(self.user, q)]

        for word in ("highlighted", "struck", "ticked", "asha", "clerk", "footnote"):
            self.assertEqual(hits(word), [self.entry.pk], word)
        for tag_word in ("mark", "align", "center", "span", "sup", "data", "indent"):
            self.assertEqual(hits(tag_word), [], tag_word)
        self.assertEqual(hits("<mark>"), [])

    def test_matched_line_has_no_tags(self):
        hit = search.run(self.user, "highlighted")[0]
        self.assertEqual(hit.line, "A highlighted and struck word.")

    def test_zip_keeps_the_markdown_as_written(self):
        r = self.client.post(reverse("journal_export_zip"))
        archive = zipfile.ZipFile(io.BytesIO(r.content))
        text = archive.read([n for n in archive.namelist() if n.endswith("2026-05-01.md")][0]).decode("utf-8")
        self.assertIn("<!-- align:center -->\nA <mark>highlighted</mark> and ~~struck~~ word.", text)
        self.assertIn("- [x] ticked task", text)
        self.assertIn("| Name | Role |\n| --- | --- |\n| Asha | clerk |", text)
        self.assertIn("[^1]: The footnote text", text)
        readme = archive.read("README.txt").decode("utf-8")
        for word in ("~~strikethrough~~", "<mark>", "- [x]", "| --- |", "[^1]", "<!-- align:center -->"):
            self.assertIn(word, readme)

    def test_word_book_has_plain_text(self):
        r = self.client.post(reverse("journal_export_range"), {"start": "2026-05-01", "end": "2026-05-31", "format": "docx"})
        xml = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode("utf-8")
        self.assertIn("A highlighted and struck word.", xml)
        self.assertIn("\u2611 ticked task", xml)
        self.assertIn("Asha\tclerk", xml)
        self.assertNotIn("&lt;mark", xml)
        self.assertNotIn("align:center", xml)

    def test_print_page_renders_the_formatting(self):
        r = self.client.post(reverse("journal_export_range"), {"start": "", "end": "", "format": "print"})
        self.assertContains(r, '<p data-align="center">')
        self.assertContains(r, '<mark class="j-hl">highlighted</mark>')
        self.assertContains(r, "<s>struck</s>")
        self.assertContains(r, '<li data-check="1">ticked task</li>')
        self.assertContains(r, "<table>")
        self.assertContains(r, '<p data-fndef="1">The footnote text</p>')

    def test_entry_page_renders_the_formatting(self):
        page = self.client.get(reverse("journal_entry", args=[self.entry.pk]))
        self.assertContains(page, '<mark class="j-hl">highlighted</mark>')
        self.assertContains(page, "<table>")
        self.assertContains(page, '<li data-check="1">ticked task</li>')

    def test_hostile_text_in_an_entry_cannot_make_tags_on_any_page(self):
        evil = self.make_entry(day=date(2026, 5, 2), title="Evil", body='<span data-color="red" onclick="alert(1)">x</span> <mark onclick="y">z</mark>')
        page = self.client.get(reverse("journal_entry", args=[evil.pk]))
        self.assertNotContains(page, 'onclick="alert(1)">x')
        self.assertNotContains(page, '<mark onclick')
        print_page = self.client.post(reverse("journal_export_range"), {"start": "2026-05-02", "end": "2026-05-02", "format": "print"})
        self.assertNotContains(print_page, '<span data-color="red" onclick')


class LibraryCopy(JTestCase):
    def test_render_endpoint_gives_styled_html_and_plain_text(self):
        body = '<!-- align:center -->\n<span data-color="red">hot</span> <mark>m</mark>\n\n- [ ] task\n\n| A | B |\n| --- | --- |\n| 1 | 2 |'
        reply = self.client.post(reverse("journal_library_render"), json.dumps({"title": "T", "body": body}), content_type="application/json")
        data = reply.json()
        self.assertIn("text-align:center", data["html"])
        self.assertIn("color:#B42318", data["html"])
        self.assertIn("\u2610 task", data["html"])
        self.assertNotIn("data-", data["html"])
        self.assertEqual(data["text"], "T\n\nhot m\n\n\u2610 task\n\nA\tB\n1\t2")

    def test_hostile_text_stays_escaped_in_the_copy(self):
        body = '<span data-color="red" onclick="x">a</span> <script>x</script>'
        reply = self.client.post(reverse("journal_library_render"), json.dumps({"title": "", "body": body}), content_type="application/json")
        self.assertNotIn("<script", reply.json()["html"])
        self.assertNotRegex(reply.json()["html"], r"<span[^>]*onclick")

    def test_preview_copy_button_carries_the_styled_html_and_text(self):
        from journal import library

        item = library.save_item(self.user, {"title": "Clause", "body": "<mark>hi</mark> and\n\n- [x] done", "location": "", "folder": "", "tags": None})[0]
        page = self.client.get(reverse("journal_library") + "?sel=%d" % item.pk).content.decode()
        self.assertIn("data-copy-html=", page)
        self.assertIn("data-copy-text=", page)
        self.assertIn("background:#FFF1B8", page)
        self.assertIn("\u2611 done", page)
