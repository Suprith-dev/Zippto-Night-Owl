# Zippto Night Owl — Profitability & Growth Intelligence

An end-to-end, reproducible business decision-support system built for the **AccioJob India AI Open — Round 2 (Data Analyst)** competition.

Zippto launched midnight-to-4 AM grocery delivery across **Bengaluru, Mumbai, Gurugram, and Hyderabad** on **28 September 2026 (00:00 IST)**. The CFO believes night delivery burns cash; the Growth team believes it builds habits. This project resolves the disagreement with validated data cleaning, unit economics, SQLite queries, randomized experiment inference, spillover analysis, four-week forecasting, an auditable natural-language query engine, an executive CFO memo, and a 9-page interactive Streamlit dashboard.

---

## Key Business Findings

- **Observed night loss (8 weeks, W9–W16):** **INR −714,893** across **29,343 delivered night orders** (**INR −24.36/order** vs Day **INR +94.88/order**).
- **Fixed-cost density drives the city gap:** Blended variable contribution margin per night order is nearly identical across all 4 cities (**INR 44.85–47.12/order**). **Gurugram (INR −53.49/order)** and **Hyderabad (INR −54.67/order)** drive **77.9% of total losses** because they average ~23 orders/store-night vs ~50 needed to cover the INR 2,300 fixed store cost.
- **Free delivery lifts volume (+14.86%, p < 0.001) but burns profit & fades:**
  - Intent-to-treat (42,000 assigned users): `0.746706` vs `0.650129` night orders/user.
  - No statistically significant conversion difference (21.53% vs 21.18%, p = 0.377) and no statistically significant AOV difference (INR 475.54 vs INR 474.54, p = 0.708).
  - Variable contribution per assigned user drops **INR −12.73 (−33.1%, p < 1e−50)**.
  - **Novelty decay:** Lift drops from **+22.37% (W9–W12)** to **+7.46% (W13–W16)** (p = 5.47e−9).
- **High repeat (85.72%), unproven daytime spillover:** Existing night customers reorder frequently, yet daytime ordering shows no statistically significant causal spillover from the free-delivery test (+0.0326 orders/user, p = 0.275).
- **Executive recommendation:** **Modify, do not blindly scale or exit.** Test ending blanket free night delivery, pilot paid delivery in Bengaluru, test Mumbai consolidation or fee/MOV, and evaluate pausing or consolidating low-density nights in Gurugram and Hyderabad. These are proposals, not guaranteed savings.

---

## Dashboard Features (9 Pages)

1. **Executive Overview** — KPIs, night vs day margin, city ranking, weekly trend, takeaway.
2. **Profitability & Unit Economics** — Revenue-to-margin waterfall, refund sensitivity, hourly/city/store drill-down, break-even analysis, and an interactive **scenario simulator** (clearly separated from observed data).
3. **Experiment Intelligence** — SRM, balance checks, ITT treatment effects with 95% CIs & p-values, weekly novelty decay, limitations.
4. **Growth & Retention** — Order frequency distribution, night repeat rate, Bonus 1 daytime spillover (descriptive vs causal).
5. **Demand Forecast** — Bonus 2 chronological holdout comparison (Naive, Linear Trend, 3-Week Moving Average) and Weeks 17–20 forecast with heuristic uncertainty ranges.
6. **Data Quality** — Raw-to-clean row reconciliation, duplicate/UTC/refund audit, scheduled store-night fixed-cost ledger.
7. **Business Question Explorer** — All 12 official competition questions, calculated answers, executable SQLite queries, downloadable CSV/SQL.
8. **Ask the Data** — Bonus 3 safe, deterministic read-only query-backed natural-language analytics assistant (no API key required).
9. **CFO Decision Center** — City action matrix (observed vs counterfactual clearly separated), evidence summary, decision thresholds, PDF downloads.

---

## Architecture & Project Structure

```
zippto-night-owl/
├── app.py                     # 9-page interactive Streamlit dashboard
├── analyze.py                 # End-to-end reproducible pipeline runner
├── pipeline.py                # M1 cleaning, audit, M2 unit economics & SQLite loader
├── queries.py                 # M3 all 12 official SQLite queries & exports
├── experiment.py              # M4 ITT experiment, novelty & Bonus 1 spillover
├── forecasting.py             # Bonus 2 chronological holdout & 4-week forecast
├── ask_data.py                # Bonus 3 safe read-only NL analytics engine
├── build_report.py            # M6 CFO_Memo.pdf (1 page) & full report generator
├── requirements.txt           # Runtime & test dependencies
├── .streamlit/config.toml     # Theme & server configuration
├── data/raw/                  # Competition raw inputs (v1.1)
├── outputs/                   # Generated CSV, SQL, JSON, and PDF deliverables
├── tests/                     # Automated pytest suite (all M1-M6 + Bonus checks)
├── WALKTHROUGH.md             # AI walkthrough guide & methodology Q&A
└── AI_USAGE.md                # Honest AI assistance & verification log
```

---

## Technology Stack

- **Python 3.12 (tested in the refinement environment)**
- **Data & Stats:** Pandas, NumPy, SciPy, SQLite
- **Visualization & App:** Streamlit, Plotly
- **Reports:** ReportLab (native vector charts, zero extra plotting deps)
- **QA:** Pytest, Streamlit `AppTest`

---

## Dataset Reference

- **Dataset:** `zippto_night_owl_v1.1` (India AI Open Round 2)
- **Source files in `data/raw/`:** `orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_sheet.json`, `cost_rider_by_hour.csv`, `questions.md`, `README.md`.
- **Raw data is excluded from Git by default.** The local handoff contains only the organizer-supplied dataset for local execution; do not publish it without permission. If absent, dataset_setup.py fetches the official v1.1 ZIP, verifies its SHA-256, and extracts the expected files. If the organizer URL cannot be accessed by the hosting service, obtain approved data access or explicit redistribution permission before submission.

---

## Setup & Running Locally

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Prepare the dataset if missing (the original local ZIP also works)
python dataset_setup.py

# 4. Reproduce all analytical outputs, SQLite DB, and PDF reports
python analyze.py

# 5. Run automated tests
pytest -v

# 6. Launch the interactive dashboard
streamlit run app.py
```

---

## Deploying to Streamlit Community Cloud

1. Push this repository to a **new public GitHub repository**.
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, and select **New app**.
3. Set:
   - **Repository:** your repo
   - **Branch:** `main` (or `master`)
   - **Main file path:** `app.py`
4. Choose Python 3.12 in Advanced settings, then click **Deploy**. No API keys or secrets are required. On first launch the host must download the organizer ZIP and pass its SHA-256 check if raw data is absent. Public-host download has not been verified during this refinement.
5. Verify the live URL in an incognito/signed-out browser window and keep it accessible through **31 January** per competition requirements.

---

## Analytical Methodology & Known Limitations

- **Canonical cleaning:** City aliases normalized before deduplication; `legacy_pos` UTC timestamps converted to IST (`+05:30`) while `app` IST timestamps stay untouched; 0 substantive conflicts across duplicate `order_id`s; test orders removed; `-R` refund rows linked to original delivered orders.
- **Fixed-cost completeness:** Independent store-night calendar (`night_enabled == True` × every date since `2026-09-28`) ensures zero-order store-nights retain full INR 2,300 cost.
- **Refund-adjusted net revenue:** Goods margin (22%) is applied to `(Net GMV - Discount)` where `Net GMV = GMV - Linked Refund`. Literal gross-GMV sensitivity is also reported (Night CM/order: INR −21.52 vs −24.36; decision unchanged).
- **Limitations:** 8-week post-launch window; no app session/checkout logs (conversion = ≥1 delivered night order); potential rider-capacity interference (SUTVA); heuristic forecast ranges are not calibrated 95% prediction intervals.

---

## AI Assistance Disclosure

AI assistance was used for code scaffolding, statistical review, report layout, and test generation. AI-assisted checks and test results are documented. Personal verification by the participant remains necessary; do not represent AI verification as your own work. See [AI_USAGE.md](AI_USAGE.md) for the complete log.

## Review and testing

See [REVIEW.md](REVIEW.md) for requirement coverage and verification results. The refined
suite passed **21 tests** in the review environment. Run analysis and tests before starting
the dashboard, not concurrently with it: both analysis and dashboard startup rebuild the
same SQLite database. Public cloud startup and the organizer URL must still be tested.

[Audit and submission guide](SUBMISSION.md) · [Data dictionary](DATA_DICTIONARY.md) · [Twelve answers and SQL](outputs/answers.md)
