# Zippto Night Owl submission guide

[Answers with executable SQL](outputs/answers.md) · [Decision memo](outputs/CFO_Memo.pdf) · [Full report](outputs/Zippto_Night_Owl_Report.pdf) · [Definitions](DATA_DICTIONARY.md)

## Project description

Built Zippto Night Owl to evaluate late-night grocery delivery across four Indian cities. A reproducible Python and SQLite pipeline reconciles 340,249 source rows, refunds and scheduled store costs. A randomized analysis of 42,000 users shows that free delivery raised night orders per user by 14.86% while reducing variable contribution by ₹12.73 per user. A Streamlit dashboard, SQL assistant, four-week forecast and CFO memo support city-level decisions.

## Local audit

The source files, analytical modules and nine dashboard views already existed. The audit prioritized a separate reconstruction of all twelve answers, report completeness and experiment wording. The checkout has no Git metadata.

The independent test reads raw CSVs directly, uses store IDs for city, converts explicit offsets, retains the first duplicate, and subtracts enabled-store costs across 56 dates. It matched all twelve published answers at display precision. It shares the refund-adjusted margin assumption. The literal gross-GMV sensitivity gives −₹21.52 per night order, still a loss.

The 22-test run passed. After adding the appendix assertion the PDF and query subset passed again (4 tests). The nine-page report ends with the one-page memo. Local validation used Python 3.13, Streamlit 1.55 and ReportLab 5.2 with locally available dependencies. The exact deployment environment and public URLs remain unverified.

## Unofficial rubric estimate

| Criterion | Estimate | Evidence and uncertainties |
|---|---:|---|
| M1 Data quality | 12/12 | Source reconciliation, timestamps, variants and linked refunds |
| M2 Economics | 17/18 | Full calendar and sensitivity. Confirm organizer refund convention |
| M3 Questions | 20/20 | Twelve SQL answers with independent cross-check |
| M4 Experiment | 19/20 | Assigned-user tests, clustered ratios and fading effect. Conversion is a proxy |
| M5 Dashboard | 10/12 | Nine views tested locally. Hosted performance unverified |
| M6 Memo | 9/10 | One page included in report. Check printed legibility |
| M7 AI judgment | 6/8 | AI_USAGE.md and walkthrough. Personal defense pending |
| Bonuses | 23/30 combined | Daytime comparison, short forecast backtest and constrained SQL assistant |

Working estimate **93/100 mandatory and 116/130 overall**. No official grading or answer key.

## Rebuild and launch in PowerShell

Run from the project directory with Python 3.12 installed. Stop the dashboard before rebuilding SQLite.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe analyze.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Publication checklist

1. Verify the eligible existing public repository, creation date, genuine history, default branch and organizer rules. Clone it separately. Copy reviewed project files into that clone without replacing its .git directory. Keep data/raw, data/processed, .deps, virtual environments, logs and secrets out.
2. In that clone run the commands below. Inspect the staged list and diff before committing. Resolve any tracked private files before pushing.

```powershell
git remote -v
git status --short
git add -- .gitignore .streamlit/config.toml *.py *.md requirements.txt tests outputs
git diff --cached --stat
git diff --cached
git commit -m "Validate Night Owl results and include the CFO memo in the report"
git push origin HEAD
```

3. In Streamlit Community Cloud select the reviewed repository and branch, app.py and Python 3.12. Set public access. Verify the organizer archive downloads on a cold start and check memory, filters, assistant and PDF downloads.
4. Open the repository, dashboard and direct report links signed out. Check all nine pages and print preview the memo. Confirm the cost convention, AI disclosure and personal walkthrough answers. Verify the deadline and links before submitting personally.

## Fifteen walkthrough questions

1. **Why normalize timestamps first?** A UTC evening can fall after midnight in India and change both day and cost band.
2. **Why deduplicate by ID?** The same order may have different source formats. The pipeline checks substantive fields before choosing a row.
3. **How do counts reconcile?** Subtract 3,702 duplicates, 900 test rows, 8,661 cancellations and 10,005 refunds from 340,249.
4. **Why link refunds?** They reduce the original sale even if the event arrives in another period.
5. **Why can positive variable margin lose money?** ₹45.87 per delivery cannot cover ₹2,300 at 32.75 orders per store-night. Break-even is 50.14.
6. **How are empty nights handled?** The schedule exists independently of demand and retains the full cost.
7. **What was randomized?** The night fee waiver. The trial cannot identify the effect of launching night service.
8. **Why include inactive users?** Selecting buyers after assignment can bias the comparison.
9. **What does the frequency interval mean?** The estimated increase is 0.0966 orders per user with a 95% interval of 0.0670 to 0.1262.
10. **Why cluster AOV?** Multiple baskets from one customer can be correlated.
11. **Did retention improve?** 85.72% of night buyers repeated within the observed window. That alone cannot establish incremental retention.
12. **Did the lift persist?** Frequency lift fell from 22.37% to 7.46% between four-week blocks.
13. **Was there daytime spillover?** The estimated difference was +0.0326 orders per user, p = 0.275. The evidence is inconclusive.
14. **Why a flat forecast?** The trailing three-week average had the lowest two-week holdout MAE of 25.83. The naive baseline did slightly better on rolling one-step error. Eight weeks give limited evidence.
15. **How was AI checked?** The independent raw-file test verified all twelve answers. The audit also corrected wording that confused order frequency with repeat behavior. Describe only checks you actually performed.
