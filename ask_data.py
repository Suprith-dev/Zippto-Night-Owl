"""Bonus 3 — Auditable, deterministic query-backed natural-language analytics assistant.

Maps user business questions to verified read-only SQLite queries or analytical module
outputs without requiring any paid API key or executing unrestricted SQL.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline import DB_PATH

SUGGESTED_QUESTIONS: list[str] = [
    "Which city has the worst night profitability?",
    "What is the free-delivery experiment lift?",
    "Are day orders more profitable than night orders?",
    "How many duplicates were removed?",
    "What is the night repeat rate?",
    "What is the next four-week forecast?",
    "Which city has the highest net GMV since launch?",
    "What is the night vs day on-time delivery rate?",
    "What is the night vs day refund rate?",
    "Do night users order more during the day (spillover)?",
    "What is the night break-even order volume per store-night?",
    "How many UTC timestamps were converted to IST?",
    "Does the free-delivery lift fade over time (novelty)?",
]


def _read_sql(sql: str, db_path: Path) -> pd.DataFrame:
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
        return pd.read_sql_query(sql, conn)


def answer_question(
    question: str,
    db_path: Path = DB_PATH,
    outputs_dir: Path | None = None,
) -> dict[str, Any]:
    """Answer a natural-language business question using verified read-only SQL/outputs."""
    q = (question or "").strip()
    ql = q.lower()
    out_dir = outputs_dir or (Path(__file__).resolve().parent / "outputs")

    if not q:
        return {
            "matched": False,
            "intent": "Empty Question",
            "answer": "Please enter a business question or pick one of the suggested prompts.",
            "metric": None,
            "sql_or_source": None,
            "interpretation": "Supported topics: profitability by city, day vs night margin, free-delivery lift, novelty effect, repeat rate, refunds, on-time %, duplicates, UTC timestamps, spillover, and 4-week forecast.",
            "data": None,
        }

    # 1. Worst / best city night profitability
    if any(k in ql for k in ["worst", "most negative", "least profitable", "best city", "city profit", "cities should"]):
        sql = """WITH cn AS (
    SELECT city, COUNT(*) AS night_orders, SUM(variable_contribution) AS var_cm
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY city
),
cf AS (
    SELECT city, SUM(scheduled_cost) AS fixed_cost
    FROM store_night_calendar
    GROUP BY city
)
SELECT cn.city, cn.night_orders,
       ROUND(cn.var_cm / cn.night_orders, 2) AS var_cm_per_order,
       ROUND((cn.var_cm - cf.fixed_cost) / cn.night_orders, 2) AS cm_per_order,
       ROUND(cn.var_cm - cf.fixed_cost, 2) AS total_cm
FROM cn JOIN cf ON cn.city = cf.city
ORDER BY cm_per_order ASC;"""
        df = _read_sql(sql, db_path)
        worst, best = df.iloc[0], df.iloc[-1]
        return {
            "matched": True,
            "intent": "City Night Profitability Ranking",
            "answer": (
                f"**{worst['city']}** has the worst night profitability at **INR {worst['cm_per_order']:,.2f} per order** "
                f"(total loss INR {worst['total_cm']:,.2f}). Best-performing city is **{best['city']}** at "
                f"**INR {best['cm_per_order']:,.2f} per order**."
            ),
            "metric": f"{worst['city']}: INR {worst['cm_per_order']:,.2f}/order",
            "sql_or_source": sql,
            "interpretation": "Variable margin per night order is nearly identical across all 4 cities (~INR 45-47). The gap is driven almost entirely by order density per store-night relative to the INR 2,300 fixed store cost.",
            "data": df,
        }

    # 2. Forecast
    if any(k in ql for k in ["forecast", "predict", "next 4", "four-week", "future demand", "next four"]):
        fc_path = out_dir / "forecast.csv"
        if not fc_path.exists():
            return {
                "matched": False,
                "intent": "Forecast Unavailable",
                "answer": "Forecast output not generated yet. Run `python analyze.py` first.",
                "metric": None,
                "sql_or_source": str(fc_path),
                "interpretation": "Forecast is persisted in outputs/forecast.csv.",
                "data": None,
            }
        fc = pd.read_csv(fc_path)
        fut = fc.loc[fc["type"] == "Forecast"].copy()
        model = str(fut.iloc[0]["model"])
        avg_wk = float(fut["night_orders"].mean())
        total_4w = float(fut["night_orders"].sum())
        return {
            "matched": True,
            "intent": "4-Week Night Demand Forecast",
            "answer": (
                f"Using the best chronologically validated model (**{model}**), projected night demand for "
                f"Weeks 17-20 averages **{avg_wk:,.0f} orders/week** (**{total_4w:,.0f} total orders** over 4 weeks)."
            ),
            "metric": f"{total_4w:,.0f} orders (Weeks 17-20)",
            "sql_or_source": f"Read from verified artifact: outputs/forecast.csv (model: {model})",
            "interpretation": "Heuristic volatility bands are wide due to only 8 observed post-launch weeks; treat as planning guidance rather than a calibrated 95% prediction interval.",
            "data": fut,
        }

    # 3. Novelty / fade
    if any(k in ql for k in ["novelty", "fade", "fading", "early vs late", "weekly lift", "decay"]):
        wk_path = out_dir / "weekly_experiment.csv"
        if wk_path.exists():
            wk = pd.read_csv(wk_path)
            early = wk.loc[wk["week_num"] <= 12]
            late = wk.loc[wk["week_num"] >= 13]
            e_lift = (early["treatment_orders"].sum() / early["control_orders"].sum() - 1) * 100
            l_lift = (late["treatment_orders"].sum() / late["control_orders"].sum() - 1) * 100
            # Adjust for exact group size ratio implicit in rates
            e_rate_t = early["treatment_orders_per_user"].mean()
            e_rate_c = early["control_orders_per_user"].mean()
            l_rate_t = late["treatment_orders_per_user"].mean()
            l_rate_c = late["control_orders_per_user"].mean()
            e_pct = (e_rate_t / e_rate_c - 1) * 100
            l_pct = (l_rate_t / l_rate_c - 1) * 100
            return {
                "matched": True,
                "intent": "Experiment Novelty Check (Weeks 9-16)",
                "answer": (
                    f"Early weeks (W9-W12) averaged **+{e_pct:.2f}%** lift vs late weeks (W13-W16) at **+{l_pct:.2f}%** lift."
                ),
                "metric": f"W9-W12: +{e_pct:.2f}% | W13-W16: +{l_pct:.2f}%",
                "sql_or_source": "Read from verified artifact: outputs/weekly_experiment.csv",
                "interpretation": "Compare the weekly confidence intervals and late-minus-early difference in the Experiment Intelligence page to assess whether demand fades or persists.",
                "data": wk[["week_num", "phase", "treatment_orders_per_user", "control_orders_per_user", "abs_diff", "pct_lift", "p_value"]],
            }

    # 4. Experiment lift
    if any(k in ql for k in ["experiment", "free delivery", "free-delivery", "lift", "control", "treatment", "a/b"]):
        sql = """WITH uc AS (
    SELECT e.customer_id, e.experiment_group, COALESCE(o.n, 0) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS n
        FROM delivered_orders
        WHERE is_post_launch = 1 AND is_night = 1
        GROUP BY customer_id
    ) o ON e.customer_id = o.customer_id
)
SELECT experiment_group, COUNT(*) AS assigned_users, SUM(night_orders) AS night_orders,
       ROUND(1.0 * SUM(night_orders) / COUNT(*), 6) AS orders_per_user
FROM uc
GROUP BY experiment_group
ORDER BY CASE experiment_group WHEN 'free_delivery' THEN 1 ELSE 2 END;"""
        df = _read_sql(sql, db_path)
        fd = df.loc[df["experiment_group"] == "free_delivery"].iloc[0]
        ct = df.loc[df["experiment_group"] == "control"].iloc[0]
        lift = (fd["orders_per_user"] / ct["orders_per_user"] - 1.0) * 100.0
        return {
            "matched": True,
            "intent": "Free-Delivery Experiment ITT Lift",
            "answer": (
                f"Free-delivery users placed **{fd['orders_per_user']:.6f} night orders/user** vs "
                f"**{ct['orders_per_user']:.6f}** in control — a **+{lift:.2f}% relative lift** "
                f"({int(fd['night_orders']):,} vs {int(ct['night_orders']):,} orders across 42,000 assigned users)."
            ),
            "metric": f"+{lift:.2f}% lift (ITT)",
            "sql_or_source": sql,
            "interpretation": "Order volume rose significantly, but check the profit effect on Experiment Intelligence: waiving INR 25/order removes substantial margin on every order (including infra-marginal orders).",
            "data": df,
        }

    # 5. Daytime spillover
    if any(k in ql for k in ["spillover", "during the day", "daytime", "more day orders", "habit"]):
        exp_path = out_dir / "experiment.csv"
        exp_df = pd.read_csv(exp_path) if exp_path.exists() else None
        sql = """WITH users AS (
    SELECT e.customer_id,
           CASE WHEN MAX(CASE WHEN d.is_post_launch = 1 AND d.is_night = 1 THEN 1 ELSE 0 END) = 1
                THEN 'Night User' ELSE 'Non-Night User' END AS user_type,
           SUM(CASE WHEN d.is_post_launch = 0 THEN 1 ELSE 0 END) AS pre_orders,
           SUM(CASE WHEN d.is_post_launch = 1 AND d.is_night = 0 THEN 1 ELSE 0 END) AS post_day_orders
    FROM experiment_assignment e
    LEFT JOIN delivered_orders d ON e.customer_id = d.customer_id
    GROUP BY e.customer_id
)
SELECT user_type, COUNT(*) AS users,
       ROUND(AVG(pre_orders), 4) AS pre_launch_day_orders_per_user,
       ROUND(AVG(post_day_orders), 4) AS post_launch_day_orders_per_user
FROM users
GROUP BY user_type;"""
        df = _read_sql(sql, db_path)
        causal_note = ""
        if exp_df is not None:
            row = exp_df.loc[exp_df["metric"].str.contains("Daytime", case=False)]
            if len(row) > 0:
                r = row.iloc[0]
                causal_note = (
                    f" However, in the randomized free-delivery test, daytime orders/user differed by only "
                    f"{r['abs_diff']:+.4f} (p = {r['p_value']:.4f}) — "
                    f"{'statistically significant' if r['significant'] else 'not statistically significant'}."
                )
        nu = df.loc[df["user_type"] == "Night User"].iloc[0]
        nn = df.loc[df["user_type"] == "Non-Night User"].iloc[0]
        return {
            "matched": True,
            "intent": "Daytime Spillover (Observational vs Causal)",
            "answer": (
                f"Night users placed **{nu['post_launch_day_orders_per_user']:.4f} post-launch day orders/user** "
                f"vs **{nn['post_launch_day_orders_per_user']:.4f}** for non-night users — "
                f"but they already averaged **{nu['pre_launch_day_orders_per_user']:.4f}** vs "
                f"**{nn['pre_launch_day_orders_per_user']:.4f}** *before* night launch (strong selection bias).{causal_note}"
            ),
            "metric": f"Pre: {nu['pre_launch_day_orders_per_user']:.2f} vs {nn['pre_launch_day_orders_per_user']:.2f}",
            "sql_or_source": sql,
            "interpretation": "Correlation is not causation: heavier customers naturally adopt new features first. Rely on the randomized ITT comparison for causal spillover claims.",
            "data": df,
        }

    # 6. Day vs night profitability
    if any(k in ql for k in ["day orders more profitable", "night vs day", "day vs night", "contribution margin", "profitable"]):
        sql = """WITH fc AS (SELECT SUM(scheduled_cost) AS fixed_cost FROM store_night_calendar)
SELECT d.time_band, COUNT(*) AS orders,
       ROUND(AVG(d.gmv), 2) AS aov_inr,
       ROUND(SUM(d.variable_contribution) / COUNT(*), 2) AS var_cm_per_order,
       ROUND((SUM(d.variable_contribution) - CASE WHEN d.time_band = 'Night' THEN fc.fixed_cost ELSE 0 END) / COUNT(*), 2) AS cm_per_order,
       ROUND(SUM(d.variable_contribution) - CASE WHEN d.time_band = 'Night' THEN fc.fixed_cost ELSE 0 END, 2) AS total_cm
FROM delivered_orders d CROSS JOIN fc
WHERE d.is_post_launch = 1
GROUP BY d.time_band
ORDER BY CASE d.time_band WHEN 'Night' THEN 1 ELSE 2 END;"""
        df = _read_sql(sql, db_path)
        night = df.loc[df["time_band"] == "Night"].iloc[0]
        day = df.loc[df["time_band"] == "Day"].iloc[0]
        return {
            "matched": True,
            "intent": "Day vs Night Unit Economics",
            "answer": (
                f"Yes — **Day** orders earn **INR {day['cm_per_order']:,.2f}/order** (total INR {day['total_cm']:,.2f}), "
                f"while **Night** orders lose **INR {night['cm_per_order']:,.2f}/order** (total INR {night['total_cm']:,.2f}) "
                f"after including the scheduled night store cost."
            ),
            "metric": f"Day: INR {day['cm_per_order']:,.2f} | Night: INR {night['cm_per_order']:,.2f}",
            "sql_or_source": sql,
            "interpretation": "Night has a lower AOV, higher rider cost (INR 58 vs INR 34), higher refund rate, waived delivery fees for 50% of users, and a INR 2,300 fixed store-night cost.",
            "data": df,
        }

    # 7. Duplicates removed
    if any(k in ql for k in ["duplicate", "dedup"]):
        sql = """SELECT metric, CAST(value AS INTEGER) AS count
FROM data_audit_metrics
WHERE metric IN ('raw_rows', 'duplicate_order_id_rows_removed', 'exact_row_duplicates_in_raw', 'delivered_orders_final');"""
        df = _read_sql(sql, db_path)
        d_map = dict(zip(df["metric"], df["count"]))
        return {
            "matched": True,
            "intent": "Duplicate Removal Audit",
            "answer": (
                f"**{d_map['duplicate_order_id_rows_removed']:,} duplicate order rows** were removed "
                f"({d_map['exact_row_duplicates_in_raw']:,} exact-row duplicates plus "
                f"{d_map['duplicate_order_id_rows_removed'] - d_map['exact_row_duplicates_in_raw']:,} representation variants "
                f"with different city spellings or UTC/IST timestamps)."
            ),
            "metric": f"{d_map['duplicate_order_id_rows_removed']:,} removed",
            "sql_or_source": sql,
            "interpretation": "Zero substantive field conflicts remained across duplicate order IDs after normalizing city names and UTC->IST timestamps.",
            "data": df,
        }

    # 8. UTC rows
    if any(k in ql for k in ["utc", "timezone", "legacy_pos", "ist"]):
        sql = """SELECT metric, CAST(value AS INTEGER) AS count
FROM data_audit_metrics
WHERE metric IN ('raw_utc_rows', 'raw_ist_rows', 'raw_rows');"""
        df = _read_sql(sql, db_path)
        d_map = dict(zip(df["metric"], df["count"]))
        return {
            "matched": True,
            "intent": "UTC-to-IST Timezone Audit",
            "answer": (
                f"**{d_map['raw_utc_rows']:,} raw rows** ({d_map['raw_utc_rows']/d_map['raw_rows']*100:.2f}%) "
                f"were stamped in UTC (`legacy_pos`) and converted to IST (+05:30). "
                f"{d_map['raw_ist_rows']:,} rows were already in IST (`app`) and left unchanged."
            ),
            "metric": f"{d_map['raw_utc_rows']:,} UTC rows",
            "sql_or_source": sql,
            "interpretation": "Converting UTC to IST before time-band classification and deduplication prevents misclassifying afternoon/evening legacy_pos orders as night orders.",
            "data": df,
        }

    # 9. Repeat rate
    if any(k in ql for k in ["repeat", "retention", "loyalty"]):
        sql = """WITH c AS (
    SELECT customer_id, COUNT(*) AS n
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY customer_id
)
SELECT SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       COUNT(*) AS total_night_customers,
       ROUND(100.0 * SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS repeat_rate_pct
FROM c;"""
        df = _read_sql(sql, db_path)
        r = df.iloc[0]
        return {
            "matched": True,
            "intent": "Night Customer Repeat Rate",
            "answer": (
                f"The night repeat rate is **{r['repeat_rate_pct']:.4f}%** "
                f"({int(r['repeat_customers']):,} of {int(r['total_night_customers']):,} night customers placed 2+ night orders since launch)."
            ),
            "metric": f"{r['repeat_rate_pct']:.2f}%",
            "sql_or_source": sql,
            "interpretation": "High repeat rate among existing night users signals genuine convenience demand among the core cohort — even while total unit economics stay negative under current fee/store structure.",
            "data": df,
        }

    # 10. Refund rate
    if "refund" in ql:
        sql = """SELECT time_band,
       ROUND(SUM(refund_amount), 2) AS refunded_gmv,
       ROUND(SUM(gmv), 2) AS gross_gmv,
       ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4) AS refund_rate_pct
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;"""
        df = _read_sql(sql, db_path)
        n = df.loc[df["time_band"] == "Night"].iloc[0]
        d = df.loc[df["time_band"] == "Day"].iloc[0]
        return {
            "matched": True,
            "intent": "Night vs Day Refund Rate",
            "answer": (
                f"Night refund rate is **{n['refund_rate_pct']:.4f}%** (INR {n['refunded_gmv']:,.2f}) vs "
                f"Day refund rate of **{d['refund_rate_pct']:.4f}%** (INR {d['refunded_gmv']:,.2f})."
            ),
            "metric": f"Night: {n['refund_rate_pct']:.2f}% | Day: {d['refund_rate_pct']:.2f}%",
            "sql_or_source": sql,
            "interpretation": "Refunds (-R rows) are linked back to the original delivered order's city, time band, and week so post-midnight refund timestamps do not distort order bands.",
            "data": df,
        }

    # 11. On-time delivery
    if any(k in ql for k in ["on-time", "on time", "sla", "late", "delivery time"]):
        sql = """SELECT time_band, COUNT(*) AS orders, SUM(is_on_time) AS on_time_orders,
       ROUND(100.0 * SUM(is_on_time) / COUNT(*), 2) AS on_time_pct,
       ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
       ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;"""
        df = _read_sql(sql, db_path)
        n = df.loc[df["time_band"] == "Night"].iloc[0]
        d = df.loc[df["time_band"] == "Day"].iloc[0]
        return {
            "matched": True,
            "intent": "Night vs Day On-Time Delivery %",
            "answer": (
                f"Night on-time delivery is **{n['on_time_pct']:.2f}%** (avg {n['avg_delivered_min']}m vs {n['avg_promised_min']}m promised) "
                f"vs Day at **{d['on_time_pct']:.2f}%** (avg {d['avg_delivered_min']}m vs {d['avg_promised_min']}m promised)."
            ),
            "metric": f"Night: {n['on_time_pct']:.2f}% | Day: {d['on_time_pct']:.2f}%",
            "sql_or_source": sql,
            "interpretation": "Note that night orders carry a 15-minute SLA promise while day orders carry a 10-minute promise, which contributes to the higher night on-time rate alongside lower traffic.",
            "data": df,
        }

    # 12. Break-even
    if any(k in ql for k in ["break-even", "breakeven", "break even", "how many orders"]):
        sql = """WITH cn AS (
    SELECT city, COUNT(*) AS night_orders, SUM(variable_contribution) AS var_cm
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY city
),
cf AS (
    SELECT city, COUNT(*) AS store_nights, SUM(scheduled_cost) AS fixed_cost
    FROM store_night_calendar
    GROUP BY city
)
SELECT cn.city,
       ROUND(1.0 * cn.night_orders / cf.store_nights, 2) AS actual_orders_per_sn,
       ROUND((cf.fixed_cost / cf.store_nights) / (cn.var_cm / cn.night_orders), 2) AS breakeven_orders_per_sn,
       ROUND(cn.var_cm / cn.night_orders, 2) AS var_cm_per_order
FROM cn JOIN cf ON cn.city = cf.city
ORDER BY actual_orders_per_sn DESC;"""
        df = _read_sql(sql, db_path)
        city_summary = ", ".join(
            f"**{r['city']}** ({r['actual_orders_per_sn']:.1f} vs {r['breakeven_orders_per_sn']:.1f} BE)"
            for _, r in df.iterrows()
        )
        avg_be = float(df["breakeven_orders_per_sn"].mean())
        return {
            "matched": True,
            "intent": "Night Store Break-Even Demand",
            "answer": (
                f"Under current blended variable margin, each night-enabled store needs **~{avg_be:.0f} orders/store-night** "
                f"to cover its scheduled fixed cost. Actual vs break-even by city: {city_summary}."
            ),
            "metric": f"~{avg_be:.0f} orders/store-night required",
            "sql_or_source": sql,
            "interpretation": "Removing the free-delivery subsidy (charging INR 25/order) raises variable CM/order and lowers break-even closer to ~39 orders/store-night — a hypothesis to test in Bengaluru and Mumbai, not a guaranteed profit improvement.",
            "data": df,
        }

    # 13. Net GMV by city
    if any(k in ql for k in ["net gmv", "gmv", "revenue", "top city", "highest"]):
        sql = """SELECT RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
       city, COUNT(*) AS orders,
       ROUND(SUM(gmv), 2) AS gross_gmv,
       ROUND(SUM(refund_amount), 2) AS refunds,
       ROUND(SUM(net_gmv), 2) AS net_gmv
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY city
ORDER BY net_gmv DESC;"""
        df = _read_sql(sql, db_path)
        top = df.iloc[0]
        return {
            "matched": True,
            "intent": "Net GMV Ranking by City (Since Launch)",
            "answer": (
                f"**{top['city']}** leads in post-launch net GMV at **INR {top['net_gmv']:,.2f}** "
                f"across {int(top['orders']):,} delivered orders."
            ),
            "metric": f"{top['city']}: INR {top['net_gmv']:,.2f}",
            "sql_or_source": sql,
            "interpretation": "Net GMV equals original delivered GMV minus linked -R refund amounts attributed to the original order's city.",
            "data": df,
        }

    # 14. Clean order count
    if any(k in ql for k in ["how many orders", "total orders", "delivered orders"]):
        sql = """SELECT
    COUNT(*) AS total_delivered_16w,
    SUM(is_post_launch) AS post_launch_orders,
    SUM(CASE WHEN is_post_launch = 1 AND is_night = 1 THEN 1 ELSE 0 END) AS night_orders_post_launch
FROM delivered_orders;"""
        df = _read_sql(sql, db_path)
        r = df.iloc[0]
        return {
            "matched": True,
            "intent": "Delivered Order Volume Summary",
            "answer": (
                f"After cleaning, there are **{int(r['total_delivered_16w']):,} delivered orders** across 16 weeks, "
                f"including **{int(r['post_launch_orders']):,} post-launch orders** and **{int(r['night_orders_post_launch']):,} night orders**."
            ),
            "metric": f"{int(r['total_delivered_16w']):,} delivered",
            "sql_or_source": sql,
            "interpretation": "Excludes duplicate rows, test orders, cancelled orders, and separate -R refund events.",
            "data": df,
        }

    return {
        "matched": False,
        "intent": "Unsupported / Out-of-Scope Question",
        "answer": (
            "I could not safely match that question to a verified query template. "
            "Try asking about city profitability, day vs night margins, free-delivery lift, novelty decay, "
            "night repeat rate, refund rate, on-time %, break-even demand, duplicates, UTC timestamps, spillover, or the 4-week forecast."
        ),
        "metric": None,
        "sql_or_source": None,
        "interpretation": "To prevent hallucinated numbers or unsafe SQL execution, Ask the Data only runs vetted read-only queries.",
        "data": None,
    }
