# Submission readiness — 23 December 2026

## Marking-scheme review

| Area | Points | Evidence in project |
| --- | ---: | --- |
| M1 — Data quality | 12 | pipeline.py, outputs/data_quality.json, Data quality page |
| M2 — Unit economics | 18 | pipeline.py, outputs/unit_economics.csv, Unit economics page (hour, city, store), fixed-cost ledger |
| M3 — 12 questions | 20 | queries.py, outputs/answers.csv, outputs/answers.sql, report section 7 |
| M4 — Experiment | 20 | experiment.py, outputs/experiment.csv, outputs/weekly_experiment.csv, Experiment page |
| M5 — Dashboard | 12 | app.py, dashboard_style.css, operational filters (city/hour/week/group/store) |
| M6 — CFO memo | 10 | outputs/CFO_Memo.pdf, one page; CFO decision page |
| M7 — AI judgment | 8 | AI_USAGE.md, WALKTHROUGH.md, genuine corrected defect and verification |
| Bonus — Daytime halo | + | descriptive pre/post and randomized ITT daytime comparison |
| Bonus — Forecast | + | chronological holdout, three models, four weeks, explicitly heuristic range |
| Bonus — Ask the data | + | read-only deterministic SQL intent router, query trace and unsupported-question fallback |

Total mandatory rubric: 100 points; possible bonus: 30 points. No official score or
judge answer key has been provided; coverage is not a guarantee of points.

## Reproduced metrics

| Metric | Result |
| --- | ---: |
| Clean delivered orders, 16 weeks | 316,981 |
| Removed duplicates | 3,702 |
| Raw UTC timestamp rows | 102,224 |
| Since-launch delivered orders | 173,726 |
| Night share | 16.8904% |
| Night contribution/order | INR -24.36 |
| Day contribution/order | INR +94.88 |
| Total night loss | INR -714,893 |
| Night repeat rate | 85.7159% |
| Free-delivery frequency lift | +14.8550% |
| Free-delivery variable CM/user effect | INR -12.73 |

The 12 exported answers match the supplied Antigravity version after recomputing from
the matching v1.1 inputs.

## Submission gates still requiring participant verification

1. Re-run `python analyze.py` and tests on your own machine.
2. Check all pages, including filtered views, PDF links, and ask-data queries.
3. Review raw-data permission from the organizer; do not commit raw inputs by default.
4. Push to the existing public repository created during the competition build window.
5. Deploy to Streamlit Community Cloud on Python 3.12 and verify the organizer download
   works there. Use only approved data-access arrangements if the URL is unavailable.
6. Test the actual live dashboard and PDF link in a signed-out browser.
7. Review the exact files, personally verify the margin build-up and experiment
   interpretation, and truthfully disclose AI assistance during the walkthrough.

## Review test results

- `python analyze.py` reproduced the 12 answers on the official v1.1 inputs and regenerated both PDFs.
- `python -m pytest -q`: **21 passed**, one non-blocking dependency deprecation warning.
- Test coverage includes all nine Streamlit pages, empty filters, a single-arm store drill-down,
  suggested Ask the Data button, actual and synthetic fixed-cost reconciliations, mock archive
  download and checksum rejection, the SQL answers, and the one-page CFO memo.
- The PDF pages were rendered and visually inspected.
- Git ignore rules were verified in a scratch repository.
- Run analysis and automated tests with the interactive dashboard stopped: both analysis and
  first dashboard startup regenerate the SQLite database, and concurrent writers can lock it.
