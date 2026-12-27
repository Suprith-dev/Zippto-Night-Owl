"""Automated tests for M5 Streamlit dashboard (all 9 pages + filters) and M6 PDFs."""

from __future__ import annotations

from pathlib import Path
import re

from streamlit.testing.v1 import AppTest

from pipeline import OUTPUTS_DIR

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")

PAGES = [
    "Executive Overview",
    "Profitability & Unit Economics",
    "Experiment Intelligence",
    "Growth & Retention",
    "Demand Forecast",
    "Data Quality",
    "Business Question Explorer",
    "Ask the Data",
    "CFO Decision Center",
]


def test_all_dashboard_pages_render_without_exception():
    at = AppTest.from_file(APP_PATH, default_timeout=60).run()
    assert not at.exception, f"Initial load exception: {at.exception}"

    for page in PAGES:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, f"Exception on page '{page}': {at.exception}"


def test_dashboard_empty_filter_selection_does_not_crash():
    at = AppTest.from_file(APP_PATH, default_timeout=60).run()
    at.sidebar.multiselect[0].set_value([]).run()  # Empty City selection
    assert not at.exception, f"Crash on empty City filter: {at.exception}"


def test_generated_pdfs_exist_and_cfo_memo_is_one_page():
    memo = OUTPUTS_DIR / "CFO_Memo.pdf"
    report = OUTPUTS_DIR / "Zippto_Night_Owl_Report.pdf"
    assert memo.exists() and memo.stat().st_size > 2000
    assert report.exists() and report.stat().st_size > 5000

    # Count /Type /Page objects (excluding /Pages) reliably inside ReportLab PDF
    raw = memo.read_bytes()
    pages = re.findall(rb"/Type\s*/Page\b(?!s)", raw)
    assert len(pages) == 1, f"Expected CFO_Memo.pdf to be exactly 1 page, got {len(pages)}"
    from pypdf import PdfReader
    assert PdfReader(report).pages[-1].extract_text() == PdfReader(memo).pages[0].extract_text()
