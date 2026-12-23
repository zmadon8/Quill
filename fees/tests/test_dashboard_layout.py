from django.test import SimpleTestCase

from fees.services import dashboard
from fees.views_dashboard import HEADLINE_KPIS, _kpi_layout, _kpi_rows


class KpiLayoutTests(SimpleTestCase):
    def rows(self, ids):
        return _kpi_rows({k: 0 for k in ids}, list(ids))

    def test_default_layout_shows_every_figure(self):
        rows = self.rows(dashboard.DEFAULT_KPI_IDS)
        layout = _kpi_layout(rows, explicit=False)
        placed = [k["id"] for k in layout["headline"]] + [k["id"] for k in layout["other"]]
        placed += [cell["id"] for row in layout["table"] for cell in row["cells"] if cell]
        # A headline figure also keeps its place in its table row, so each row reads across all three periods.
        self.assertEqual(set(placed), set(dashboard.DEFAULT_KPI_IDS))
        self.assertEqual([k["id"] for k in layout["headline"]], list(HEADLINE_KPIS))
        self.assertEqual(layout["columns"], ["This month", "This year", "Last 30 days"])

    def test_a_missing_period_is_an_empty_cell(self):
        layout = _kpi_layout(self.rows(dashboard.DEFAULT_KPI_IDS), explicit=False)
        drafts = next(row for row in layout["table"] if row["label"].startswith("Drafts"))
        self.assertIsNone(drafts["cells"][0])  # there is no "drafts this month" figure

    def test_a_saved_choice_keeps_its_own_boxes_and_order(self):
        rows = self.rows(["drafts_last30", "billed_this_year"])
        self.assertEqual(_kpi_layout(rows, explicit=True), {"boxes": rows})
