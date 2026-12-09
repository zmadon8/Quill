"""Edit Statistics in Excel, one financial year at a time (D257): download a year, upload a year back."""
import io
from decimal import Decimal

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from fees.models import PeriodAdjustment
from fees.services import statistics_excel
from fees.tests.test_views_read import SeededViewsBase

HEADINGS = ["Month", "Working days", "Extra appearances", "Extra conferences", "Extra drafts", "Add amount recovered", "Replace appearances",
            "Replace conferences", "Replace drafts", "Replace billed", "Replace received", "Replace received plus tds"]


def workbook_bytes(rows, title="2026-27"):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def sheet_rows(response):
    from openpyxl import load_workbook

    data = b"".join(response.streaming_content) if response.streaming else response.content
    book = load_workbook(io.BytesIO(data), read_only=True)
    try:
        return {s.title: [list(r) for r in s.iter_rows(values_only=True)] for s in book.worksheets}
    finally:
        book.close()


class StatisticsExcelTests(SeededViewsBase):
    def upload(self, data, fy="2026-27", user=None):
        self.login(user or self.editor)
        file = SimpleUploadedFile("stats.xlsx", data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return self.client.post(reverse("fees_settings_statistics_upload"), {"fy": fy, "file": file})

    def said(self, response):
        return [str(m) for m in get_messages(response.wsgi_request)]

    def month(self, month, fy="2026-27"):
        return PeriodAdjustment.objects.filter(profile=self.profile, financial_year=fy, month=month).first()

    def test_download_is_one_sheet_for_the_year_april_to_march_with_the_saved_figures(self):
        self.login(self.reader)
        response = self.client.get(reverse("fees_settings_statistics_download") + "?fy=2026-27")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Edit Statistics 2026-27.xlsx", response["Content-Disposition"])
        sheets = sheet_rows(response)
        self.assertEqual(list(sheets), ["2026-27"])
        rows = sheets["2026-27"]
        self.assertEqual(rows[0], HEADINGS)
        self.assertEqual([r[0] for r in rows[1:]], ["April", "May", "June", "July", "August", "September", "October",
                                                    "November", "December", "January", "February", "March"])
        april = rows[1]
        self.assertEqual(april[1:5], [20, 1, 0, 0])
        self.assertEqual(april[5], 0)        # nothing added to Amount Recovered
        self.assertEqual(Decimal(str(april[9])), Decimal("1234.5"))
        self.assertIsNone(april[6])          # no Replace appearances: blank, the worked-out figure
        self.assertEqual(rows[2][1:5], [0, 0, 0, 0])

    def test_a_downloaded_year_uploads_back_unchanged(self):
        self.login(self.reader)
        response = self.client.get(reverse("fees_settings_statistics_download") + "?fy=2026-27")
        rows = sheet_rows(response)["2026-27"]
        before = list(PeriodAdjustment.objects.filter(profile=self.profile).values_list("financial_year", "month", "working_days", "ov_billed"))
        result = self.upload(workbook_bytes(rows))
        self.assertEqual(result.status_code, 302)
        self.assertIn("nothing changed", " ".join(self.said(result)))
        after = list(PeriodAdjustment.objects.filter(profile=self.profile).values_list("financial_year", "month", "working_days", "ov_billed"))
        self.assertEqual(before, after)

    def test_upload_saves_the_months_in_the_file_and_leaves_the_rest(self):
        rows = [HEADINGS, ["May", 22, 2, 1, 0, 7500.5, None, None, None, "50,000", None, None], ["jun", 18, None, None, None, None, 4, None, None, None, None, None]]
        response = self.upload(workbook_bytes(rows))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("tab=years&fy=2026-27#settings-years"))
        self.assertIn("Edit Statistics for 2026-27 uploaded (2 months changed).", self.said(response))
        may, june, april = self.month(5), self.month(6), self.month(4)
        self.assertEqual((may.working_days, may.extra_appearances, may.extra_conferences, may.ov_billed), (22, 2, 1, Decimal("50000")))
        self.assertEqual(may.extra_recovered, Decimal("7500.50"))
        self.assertEqual((june.working_days, june.extra_appearances, june.ov_appearances), (18, 0, Decimal("4")))
        self.assertEqual((april.working_days, april.ov_billed), (20, Decimal("1234.50")))   # not in the file: unchanged

    def test_a_column_left_out_keeps_the_saved_figure(self):
        response = self.upload(workbook_bytes([["Month", "Working days"], ["April", 25]]))
        self.assertEqual(response.status_code, 302)
        april = self.month(4)
        self.assertEqual((april.working_days, april.extra_appearances, april.ov_billed), (25, 1, Decimal("1234.50")))

    def test_a_blank_replace_clears_it_and_a_blank_count_is_zero(self):
        self.upload(workbook_bytes([["Month", "Extra appearances", "Replace billed"], ["April", None, None]]))
        april = self.month(4)
        self.assertEqual((april.extra_appearances, april.ov_billed, april.working_days), (0, None, 20))

    def test_a_mistake_anywhere_saves_nothing(self):
        rows = [HEADINGS, ["May", 22] + [None] * 10, ["June", "lots"] + [None] * 10]
        response = self.upload(workbook_bytes(rows))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(any("Nothing was uploaded." in m and "June 2026-27" in m for m in self.said(response)))
        self.assertIsNone(self.month(5))

    def test_bad_files_are_refused_with_a_reason(self):
        cases = (
            (b"not a workbook", "could not be read"),
            (workbook_bytes([["Period", "Working days"], ["April", 1]]), 'must say "Month"'),
            (workbook_bytes([["Month", "Holidays"], ["April", 1]]), '"Holidays" is not a column'),
            (workbook_bytes([["Month", "Working days"], ["Aprilish", 1]]), '"Aprilish" is not a month'),
            (workbook_bytes([["Month", "Working days"], ["April", 1], ["Apr", 2]]), "more than once"),
            (workbook_bytes([["Month", "Working days"], ["April", 1]], title="2025-26"), "This file is for 2025-26, not 2026-27"),
        )
        for data, reason in cases:
            with self.subTest(reason=reason):
                response = self.upload(data)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(any(reason in m for m in self.said(response)), self.said(response))
        self.assertEqual(self.month(4).working_days, 20)

    def test_no_file_is_refused(self):
        self.login(self.editor)
        response = self.client.post(reverse("fees_settings_statistics_upload"), {"fy": "2026-27"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(any("Choose an Excel file" in m for m in self.said(response)))

    def test_a_reader_cannot_upload(self):
        response = self.upload(workbook_bytes([["Month", "Working days"], ["April", 3]]), user=self.reader)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.month(4).working_days, 20)

    def test_upload_only_touches_this_profile(self):
        self.upload(workbook_bytes([["Month", "Working days"], ["April", 9]]))
        other = PeriodAdjustment.objects.get(profile=self.other_profile, financial_year="2026-27", month=4)
        self.assertEqual(other.working_days, 20)

    def test_settings_page_shows_download_for_everyone_and_upload_for_editors(self):
        self.login(self.reader)
        reader = self.client.get(reverse("fees_settings") + "?tab=years&fy=2026-27").content.decode()
        self.assertIn('action="%s"' % reverse("fees_settings_statistics_download"), reader)
        self.assertNotIn('action="%s"' % reverse("fees_settings_statistics_upload"), reader)
        self.login(self.editor)
        editor = self.client.get(reverse("fees_settings") + "?tab=years&fy=2026-27").content.decode()
        self.assertIn('action="%s"' % reverse("fees_settings_statistics_upload"), editor)
        self.assertIn('enctype="multipart/form-data"', editor)
        self.assertIn("Upload Excel", editor)

    def test_the_headings_match_the_grid(self):
        self.assertEqual(["Month"] + [label for _key, label in statistics_excel.COLUMNS], HEADINGS)
