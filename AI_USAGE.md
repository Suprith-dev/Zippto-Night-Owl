# AI Usage & Verification Log (M7)

This file records the actual ways AI assisted development on **Zippto Night Owl**, the real bugs/issues caught during execution, how they were corrected, and what was independently verified. No errors or verification steps have been fabricated.

---

## 1. Where AI Assisted & Why

| Phase | AI Assistance | Why Used |
|---|---|---|
| Schema & Anomaly Exploration | Wrote scratch Python exploration scripts to inspect raw CSVs, duplicate conflicts, timestamp formats, and refund linkages. | Quickly surface planted data quality issues across 340,249 rows without manual spreadsheet sampling. |
| Pipeline & SQLite (`pipeline.py`, `queries.py`) | Drafted modular vectorized cleaning, independent store-night calendar, unit economics formulas, and all 12 official SQLite queries. | Ensure consistent single-source-of-truth calculations and reproducible SQL exports. |
| Statistical Analysis (`experiment.py`, `forecasting.py`) | Implemented ITT panel builder, SRM & balance tests, Welch t-tests, two-proportion z-test, cluster-robust delta method for ratio metrics, weekly novelty tests, spillover comparison, and chronological holdout forecasting. | Avoid naive order-level independence assumptions and enforce proper time-series validation. |
| Dashboard & Reports (`app.py`, `build_report.py`, `ask_data.py`) | Built 9-page Streamlit UI with custom navy/slate/indigo styling, Plotly charts, interactive scenario simulator, safe read-only NL router, and ReportLab PDF generators with native vector charts. | Produce an investor-grade decision-support tool without heavy frontend infrastructure. |
| QA & Testing (`tests/`) | Generated pytest unit/integration tests and Streamlit `AppTest` checks covering all 9 pages, empty filters, synthetic zero-order store-nights, and 1-page PDF validation. | Independently verify every mandatory requirement before final delivery. |

---

## 2. Actual Issues Encountered & Corrected During Development

1. **Sandbox network block on `pip install`:**
   - *What happened:* First attempt to install Python packages (`pandas`, `numpy`, `scipy`, `streamlit`, `plotly`, `reportlab`, `pytest`) inside the offline sandbox failed with `NewConnectionError`.
   - *Fix:* Re-ran the `pip install` command outside the sandbox so packages installed cleanly into the project's `.venv` (Python 3.13.1).

2. **`KeyError: 'order_date_str'` in `pipeline.py` (`build_store_night_calendar`):**
   - *What happened:* Running `pipeline.py` raised `KeyError: 'order_date_str'` because `delivered_night` carried column name `order_date` rather than `order_date_str`.
   - *Fix:* Updated `groupby(["store_id", "order_date"])` and renamed `order_date` → `order_date_str` during aggregation before merging onto the store-night calendar.

3. **Nested quote syntax error in one-off PowerShell diagnostic command:**
   - *What happened:* An inline `python -c` command inspecting city-by-experiment-group economics failed with `SyntaxError: unterminated string literal` because PowerShell stripped inner double quotes.
   - *Fix:* Rewrote the inline query without nested double quotes and re-ran cleanly to verify city-level control vs treatment unit economics.

4. **Misleading positive `% lift` on negative baseline margins in `experiment.py`:**
   - *What happened:* On `Night Contribution Margin per Assigned User` (control = `−7.26`, treatment = `−26.69`) and `CM per Order` (control = `−11.17`, treatment = `−35.74`), `abs_diff / control * 100` produced `+267.5%` and `+219.99%`, which could mislead a reader into thinking free delivery improved margin.
   - *Fix:* Updated `experiment.py` to output `pct_lift = None` whenever `control <= 0`, reporting only absolute INR differences and CIs where relative % lift is mathematically meaningful. Added an assertion in `tests/test_experiment.py` to lock in this guard.

5. **Currency glyph compatibility in ReportLab PDFs:**
   - *What happened:* Standard Type 1 `Helvetica` in ReportLab does not include Unicode `₹` (`U+20B9`), which renders as missing glyph squares.
   - *Fix:* Standardized all ReportLab PDF labels, tables, and vector chart annotations to `INR` while retaining `₹` in the browser-rendered Streamlit dashboard.

6. **PDF visual layout defects caught during inspection:**
   - *What happened:* Visual inspection of `CFO_Memo.pdf` showed overlapping negative bar labels for Bengaluru/Mumbai in ReportLab's `HorizontalBarChart`, slight right-border overflow on Mumbai's action text (unwrapped raw table string), and markdown backticks printed literally in the footer. `Zippto_Night_Owl_Report.pdf` also had a short 4-row orphan page break and mismatched TOC section numbering.
   - *Fix:* Replaced `HorizontalBarChart` with custom pixel-accurate ReportLab `Rect`/`String` shapes, wrapped action cells in `Paragraph(...)`, removed literal backticks, aligned TOC section numbers, and added a clean page break before Bonus 1.

7. **`pytest` import path error (`ModuleNotFoundError`):**
   - *What happened:* Running `pytest.exe` directly failed to import root modules (`pipeline`, `experiment`, `ask_data`) during collection.
   - *Fix:* Added `tests/conftest.py` to prepend the repository root to `sys.path`.

8. **Pandas 3.x `ArrowStringArray` bug in `app.py` caught by `AppTest`:**
   - *What happened:* On the `Profitability & Unit Economics` page, `st_df["city"].fillna(... .values)` raised `TypeError: "value" parameter must be a scalar, dict or Series, but you passed a "ArrowStringArray"`.
   - *Fix:* Grouped the store-night calendar directly by `["city", "store_id"]` and merged order stats on `store_id`, eliminating the unnecessary `fillna`. Also replaced deprecated `use_container_width=True` with `width="stretch"` for Streamlit 1.69+.

9. **Hardcoded prose metrics audit:**
   - *What happened:* A grep audit across `app.py`, `ask_data.py`, and `build_report.py` found literal analytical figures inside narrative callout boxes (even though all tables, charts, SQL answers, and CSVs were dynamically computed).
   - *Fix:* Replaced all remaining literal narrative figures with live computed f-strings sourced from pipeline outputs so zero analytical answers are hardcoded anywhere in the application.

---

## 3. Independent Verification & Judgment Calls

- **Week 17 boundary investigation:** Raw inspection revealed 36 rows on `2026-11-23 00:00–05:03 IST`. Rather than blindly dropping or creating a 57th night in the store-night calendar, we verified that all 36 rows are `REFUNDED` (`-R`) records stamped exactly 6 hours after Sunday evening (`2026-11-22`) orders. Keeping the scheduled night calendar at 56 nights (28 Sep – 22 Nov) prevented silently inflating fixed costs by INR 36,800.
- **Refund attribution & sensitivity check:** Verified 100% of refunds link to original delivered non-test orders (0 orphans), including 33 post-launch refunds belonging to pre-launch orders. Verified both refund-adjusted Net GMV (Night CM/order: INR −24.36) and literal gross-GMV cost-sheet interpretation (INR −21.52) to confirm the management recommendation is invariant.
- **Benchmark reconciliation:** Independently checked calculated SQLite and pipeline outputs against supplied reference checks without hardcoding any value (all 17 key figures matched exactly).
- **Counterfactual transparency:** Separated observed 8-week city losses (INR −714,893 total) from hypothetical paid-fee counterfactual projections (e.g., Bengaluru turning slightly positive at ~INR +4.37/order if control demand represents half the user base under INR 25 fee) so executives never confuse projected savings with realized cash flow.
- **Publication gate:** Prepared git config, `.gitignore`, and Streamlit Cloud setup without pushing to GitHub or publishing publicly without explicit developer authorization.

---

## 23 December 2026 — ChatGPT refinement and verification

This section records the follow-up AI-assisted review of the Antigravity project. The
earlier entries are the supplied Antigravity development log, not claims that the
participant personally ran each check.

- Compared the supplied raw files with the official v1.1 ZIP; all nine files matched
  byte for byte. Rebuilt the analysis locally and compared all 12 answers with the
  uploaded project's answers. They match. This is a regression check, not access to the
  competition's hidden answer key.
- Identified a genuine AI-generated dashboard defect: selecting just one experiment arm
  charged that arm the complete scheduled fixed cost in store-level drill-down.
  Corrected the view to sum the arm's allocated per-order cost; unallocated zero-order
  store-night costs remain in the full market ledger. Added synthetic and real-data
  reconciliation tests.
- Found and corrected negative horizontal bar labels clipped at the plot edge, and
  separated fixed full-study recommendations from operational filter results.
- Refined the dashboard's layout, typography, charts and navigation, reviewed the PDFs,
  and added deployment preparation. No live Streamlit deployment was performed here.
- A new test surfaced a second technical issue: SQLite integer 0/1 flags must be
  converted to Boolean masks before pandas row selection. Otherwise integer label
  selection can explode the number of rows with duplicate indices. Converted both
  masks explicitly and reran the checks.
- The Ask the Data feature is a bounded, deterministic intent router over read-only SQL
  and exported results, not an unrestricted LLM. It returns a useful unsupported-question
  response rather than fabricating metrics.

The participant should reproduce the tests, manually check a sample order and the
one-group ledger, and verify the live deployment independently before describing their
own personal validation in the walkthrough.

Final follow-up test result: `python -m pytest -q` passed 21 tests (one non-blocking dependency
deprecation warning). The test runner and Streamlit must not rebuild the database concurrently;
a concurrent smoke test was stopped and the suite was successfully rerun without the app running.

## Follow-up audit by Codex

Codex ran the existing analysis and tests, wrote a separate raw-file verification test, generated the Markdown answers, added the CFO memo appendix and corrected the interpretation of the frequency lift in the walkthrough. The local results are automated checks. Publication, personal review and hosted validation remain pending.
