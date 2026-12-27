# Technical Walkthrough Guide — Zippto Night Owl

This document explains every part of the system clearly so the developer can defend any design choice, formula, SQL query, or statistical test during the competition's AI walkthrough.

---

## 1. System Architecture

The application follows a **single-source-of-truth pipeline**:

```
data/raw/*.csv, *.json
        │
        ▼
  pipeline.py  ──► outputs/data_quality.json
        │      ──► outputs/unit_economics.csv
        │      ──► data/processed/zippto.db (SQLite)
        │
        ├──► queries.py      ──► outputs/answers.csv & answers.sql
        ├──► experiment.py   ──► outputs/experiment.csv & weekly_experiment.csv
        ├──► forecasting.py  ──► outputs/forecast.csv
        ├──► ask_data.py     ──► Safe read-only NL query responses
        ├──► build_report.py ──► outputs/CFO_Memo.pdf (1 pg) & Zippto_Night_Owl_Report.pdf
        └──► app.py          ──► 9-page interactive Streamlit dashboard
```

Every dashboard page, PDF report, and SQL answer reads from the exact same canonical cleaning and unit-economics engine — zero hardcoded answers and zero duplicate cleaning logic.

---

## 2. Purpose of Every Module

| Module | Responsibility |
|---|---|
| `pipeline.py` | Loads raw files, normalizes cities & UTC→IST timestamps, deduplicates `order_id`s, removes test orders, links `-R` refunds, computes unit economics, builds independent store-night calendar, writes SQLite DB & audit JSON. |
| `queries.py` | Executes all 12 official competition questions as real SQLite queries and exports `answers.csv` + `answers.sql`. |
| `experiment.py` | Intent-to-treat (ITT) experiment validation (SRM, balance, SMD), user-level treatment effects, cluster-robust delta method for ratios, weekly novelty decay (W9–W16), and Bonus 1 daytime spillover. |
| `forecasting.py` | Chronological holdout comparison (Naive, Linear Trend, 3-Week Moving Average) and 4-week night demand forecast (Weeks 17–20) with heuristic residual bands. |
| `ask_data.py` | Deterministic read-only SQL/artifact router supporting natural-language questions with zero API key dependency and zero risk of arbitrary SQL execution. |
| `build_report.py` | Generates a strictly 1-page `CFO_Memo.pdf` and a multi-page `Zippto_Night_Owl_Report.pdf` using ReportLab and native vector charts. |
| `app.py` | Polished 9-page Streamlit dashboard with global sidebar filters, empty-state handling, scenario simulator, and report downloads. |
| `analyze.py` | Single command (`python analyze.py`) that reproduces every artifact end-to-end. |

---

## 3. Data-Cleaning Decisions (M1)

1. **City normalization first:** Trim whitespace, lowercase, and map `Bangalore`/`BLR` → `Bengaluru`, `Bombay` → `Mumbai`, `Gurgaon` → `Gurugram`, `Hyd` → `Hyderabad`. Validated against `stores.csv` (0 unmapped, 0 mismatches).
2. **Timezone normalization before dedup & time-band split:** `source_system == 'legacy_pos'` (102,224 raw rows, all ending in `Z`) are UTC and converted to IST (`+05:30`). `app` rows (238,025 rows) are already IST and are **not shifted**.
3. **Deduplication on canonical `order_id`:** After normalizing city and timezone, there are **0 substantive conflicts** across all 13 fields for duplicate `order_id`s. Removing duplicates eliminates **3,702 rows** (1,133 exact duplicates + 2,569 spelling/timezone representation variants).
4. **Test orders:** Removed 900 unique `is_test = True` orders (917 raw rows: 870 delivered + 30 cancelled unique). All 917 raw test rows also corresponded to `customer_id`s outside `customers.csv`.
5. **Refund linkage (`-R` suffix):** 10,005 unique negative `REFUNDED` rows all link cleanly to `DELIVERED`, non-test orders (0 orphans). Every refund timestamp is **exactly 6 hours after** the original order — which explains why 36 refunds appear on `2026-11-23 00:00–05:03` (for Sunday evening `2026-11-22` orders) and 33 refunds appear after launch for pre-launch orders! Attributing refunds back to the original order's city, time band, and week prevents distortion.
6. **Cancelled orders & missing values:** 8,661 cancelled orders excluded from delivered KPIs. All 18,921 missing `delivered_minutes` belong exclusively to `CANCELLED` (8,793) and `REFUNDED` (10,128) rows (0 missing on `DELIVERED`). Blank `promo_code` values are preserved as `'NONE'`.

**Exact reconciliation:** `340,249 raw - 3,702 dupes - 900 test = 335,647 = 316,981 delivered + 8,661 cancelled + 10,005 linked refunds`.

---

## 4. Worked Example: Contribution Margin Calculation (M2)

Using parameters read directly from `cost_sheet.json` and `cost_rider_by_hour.csv`:
- Goods gross margin rate = **22%**
- Packaging cost = **INR 7.00 / order**
- Rider cost (00:00–03:59 IST) = **INR 58.00 / order** (vs INR 34.00 day, INR 42.00 shoulder)
- Night store fixed cost = **INR 2,300 / enabled store / night**

Suppose a delivered night order has `GMV = INR 500`, linked `Refund = INR 100`, `Discount = INR 50`, `Delivery Fee = INR 25`, at a store-night with `40` delivered night orders:

1. `Net GMV = 500 - 100 = INR 400`
2. `Goods Margin = 0.22 × (400 - 50) = INR 77.00`
3. `Net Revenue = 77.00 + 25.00 = INR 102.00`
4. `Variable Contribution = 102.00 - 58.00 - 7.00 = INR 37.00`
5. `Allocated Store Cost = 2,300 / 40 = INR 57.50`
6. `Contribution Margin = 37.00 - 57.50 = INR -20.50`

If a night-enabled store had **0 orders** on a scheduled night, `build_store_night_calendar()` still records the full **INR 2,300** in `unallocated_cost`, so `allocated + unallocated == scheduled_total` always holds.

**Refund sensitivity:** Applying 22% to gross GMV instead of Net GMV raises Night CM/order from **INR −24.36** to **INR −21.52** — the decision does not change.

---

## 5. Experiment Methodology & Confidence Interval Interpretation (M4)

- **Intent-to-Treat (ITT):** All 42,000 assigned users are kept in the denominator (`21,098 free_delivery`, `20,902 control`), including users with 0 orders.
- **User-level inference:** Repeated orders by the same customer are correlated. Counting orders as independent rows would understate standard errors. Therefore:
  - Conversion (`≥1 night order`) uses a **two-proportion z-test**.
  - Orders/user, variable CM/user, CM/user, and daytime orders/user use **Welch's two-sample t-test** on per-user totals.
  - Ratio metrics (AOV, CM/order) use the **cluster-robust delta method** on per-user `(numerator, denominator)` pairs: `resid = y - r*x`, `Var(r) = Var(resid) / (n * mean(x)^2)`.
- **Interpreting a 95% CI:** For night variable CM/user (`INR −12.73`), the 95% CI is strictly negative — meaning under repeated randomizations of the same population, the true treatment effect would be captured inside the interval 95% of the time, clearly ruling out a zero or positive profit impact.
- **SRM caveat:** Passing SRM (`p = 0.34`) and baseline balance checks indicates no evidence of broken assignment, but never proves randomization was perfect against unobserved issues.

---

## 6. Forecasting Methodology (Bonus 2)

- Because only **8 post-launch weeks (W9–W16)** exist, complex models (ARIMA, Prophet, XGBoost) would overfit.
- We compare three simple baselines using **chronological holdout** (train W9–W14, validate W15–W16) plus expanding 1-step checks:
  1. **3-Week Moving Average** — lowest holdout MAE (**25.83 orders**, 0.73% MAPE) → **selected**.
  2. **Naive (Last Week)** — 84.50 MAE.
  3. **Linear Trend** — 127.31 MAE.
- Uncertainty bands use heuristic residual volatility scaled by `sqrt(horizon)` — explicitly labeled **not** calibrated 95% prediction intervals.

---

## 7. Deployment Process

- `app.py` is the entrypoint; all paths use `Path(__file__).resolve().parent` (cross-platform Linux/Windows).
- `data/processed/zippto.db` is gitignored and built automatically inside `@st.cache_data` on first cold start.
- Zero required API keys or secrets.

---

## 8. Expected AI Walkthrough Questions & Concise Answers

1. **Why did you convert UTC to IST before deduplicating?**  
   Because the same order can appear once in `app` (IST) and once in `legacy_pos` (UTC). Converting first ensures both show the exact same timestamp, letting us verify zero conflicts and correctly classify night orders (`00:00–03:59 IST`).
2. **Why did 36 rows fall on `2026-11-23` after converting to IST?**  
   Every single one is a `REFUNDED` (`-R`) row. Refunds are timestamped exactly 6 hours after the original delivered order, so Sunday evening `2026-11-22` orders generated refund rows early Monday morning. Linking refunds back to the original order keeps them in Week 16 Day economics.
3. **Why is free delivery statistically significant yet commercially bad?**  
   It increases night orders per assigned user by **14.855%** (`p = 1.66e-10`). Differences in conversion (`p = 0.377`) and AOV (`p = 0.708`) are inconclusive. Waiving INR 25/order sacrifices pure margin on every infra-marginal order, cutting variable contribution by **INR −12.73/user (−33.1%)** — and the demand lift fades from **+22.4% → +7.5%** between early and late weeks.
4. **Why is Bengaluru viable when all 4 cities lost money overall?**  
   All 4 cities earn almost the exact same variable margin per order (~INR 45–47 blended; ~INR 58–61 at INR 25 fee). At INR 25 fee, break-even is ~39 orders/store-night. Bengaluru's control cohort already implies ~42.2 orders/store-night when scaled to 100% of users — slightly profitable — whereas Gurugram and Hyderabad sit at ~55% of break-even (~21–23 orders/store-night).
5. **Can we claim night users order more during the day because of Night Owl?**  
   No. Both groups had nearly identical daytime ordering pre-launch (3.45 vs 3.40 orders/user) and post-launch (3.44 vs 3.44), and the randomized free-delivery test found no statistically significant daytime lift (+0.0326, p = 0.275).
6. **How do you prevent empty store-nights from disappearing?**  
   `build_store_night_calendar()` builds the full Cartesian product of `night_enabled` stores × calendar dates since launch independently of `delivered_orders`. Empty store-nights retain full INR 2,300 cost in `unallocated_cost`. A unit test injects 3 synthetic zero-order store-nights to prove it.

---

## 9. Follow-up dashboard review: explain this in your own words

**Why do filtered costs and market costs differ?** Fixed store costs are shared. If
both experiment groups are selected, subtract the full scheduled store-night ledger
(including empty store-nights). If only one group is selected, show only its observed
order-level allocated share; zero-order nights cannot be causally attributed to either
arm. The two arm allocations plus any unallocated costs reconcile to the full market
cost. Variable contribution/user is the cleaner primary experiment outcome.

**Why don't operational filters alter every page?** The overview, economics and retention
views are interactive post-launch operational slices. Official business questions,
randomization, forecast and CFO conclusions deliberately keep their declared full-study
denominators, even while operational filters have values. This protects the reproducible
answers and prevents misleading ITT denominator changes.

**Where was AI wrong?** In the first dashboard, a single experiment-arm selection
reapplied full overnight fixed costs in the store drill-down. The review fixed the
allocation and added tests. Another real issue was an integer 0/1 mask from SQLite
used as a pandas row index; explicit Boolean conversion avoids repeated label selection.
Explain the specific issue and demonstrate the check rather than memorizing an answer.

**Why not claim that free delivery changed conversion or AOV?** Both confidence
intervals include zero, so the observed conversion/AOV differences are inconclusive.
The frequency lift is statistically significant, and the variable contribution per
assigned user declines. Assignment denominators include users placing zero orders.

**Why not push the raw dataset?** The brief requires a public repository but does not
explicitly authorize redistribution of raw files. The supplied local dataset is
ignored by Git; startup can fetch the original organizer archive and verifies its
checksum. The participant must check real public-host download and competition
permission before submitting. The source code, report, answer table, and SQL remain
versioned.
