"""M3 — Execute all 12 official competition business questions via SQLite.

Produces answers.csv and answers.sql without hardcoding any analytical values.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline import DB_PATH, OUTPUTS_DIR

QUESTION_SPECS: list[dict[str, str]] = [
    {
        "q_num": "Q1",
        "question": "How many delivered orders are there after cleaning (all 16 weeks)?",
        "definition": "Count of unique, non-test orders with status = 'DELIVERED' after deduplication and refund separation.",
        "scope": "All 16 weeks (2026-08-03 to 2026-11-22 IST)",
        "sql": """SELECT COUNT(*) AS delivered_orders
FROM delivered_orders;""",
    },
    {
        "q_num": "Q2",
        "question": "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
        "definition": "SUM(gmv - linked refund_amount) per city, ordered descending.",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), delivered orders",
        "sql": """SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunds,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY city
ORDER BY net_gmv DESC;""",
    },
    {
        "q_num": "Q3",
        "question": "What share of orders since launch are night orders (%)?",
        "definition": "Night orders (00:00-03:59 IST) divided by total delivered orders since launch, times 100.",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), delivered orders",
        "sql": """SELECT
    SUM(is_night) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(is_night) / COUNT(*), 4) AS night_share_pct
FROM delivered_orders
WHERE is_post_launch = 1;""",
    },
    {
        "q_num": "Q4",
        "question": "What is the average order value (GMV) of night orders and of day orders since launch?",
        "definition": "AVG(gmv) on original delivered orders grouped by time_band (Night vs Day).",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), delivered orders",
        "sql": """SELECT
    time_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(net_gmv), 2) AS net_aov_inr
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;""",
    },
    {
        "q_num": "Q5",
        "question": "What is the on-time % (delivered within promised minutes) for night and for day orders since launch?",
        "definition": "Percentage of delivered orders where delivered_minutes <= promised_minutes.",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), delivered orders",
        "sql": """SELECT
    time_band,
    COUNT(*) AS orders,
    SUM(is_on_time) AS on_time_orders,
    ROUND(100.0 * SUM(is_on_time) / COUNT(*), 2) AS on_time_pct
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;""",
    },
    {
        "q_num": "Q6",
        "question": "What is the contribution margin per order for night and for day orders since launch?",
        "definition": "(SUM(variable_contribution) - SUM(scheduled night store cost incl. zero-order store-nights)) / COUNT(orders).",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), refund-adjusted net revenue",
        "sql": """WITH fixed_cost AS (
    SELECT SUM(scheduled_cost) AS total_night_store_cost
    FROM store_night_calendar
),
band_totals AS (
    SELECT
        time_band,
        COUNT(*) AS orders,
        SUM(variable_contribution) AS var_cm
    FROM delivered_orders
    WHERE is_post_launch = 1
    GROUP BY time_band
)
SELECT
    b.time_band,
    b.orders,
    ROUND(b.var_cm, 2) AS variable_contribution,
    ROUND(CASE WHEN b.time_band = 'Night' THEN f.total_night_store_cost ELSE 0.0 END, 2) AS night_store_cost,
    ROUND((b.var_cm - CASE WHEN b.time_band = 'Night' THEN f.total_night_store_cost ELSE 0.0 END) / b.orders, 2) AS cm_per_order_inr
FROM band_totals b
CROSS JOIN fixed_cost f
ORDER BY CASE b.time_band WHEN 'Night' THEN 1 ELSE 2 END;""",
    },
    {
        "q_num": "Q7",
        "question": "Which city has the most negative contribution margin per night order?",
        "definition": "City with lowest (SUM(night variable_contribution) - SUM(scheduled city night store cost)) / night orders.",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), night orders & complete store-night calendar",
        "sql": """WITH city_night AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(variable_contribution) AS var_cm
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY city
),
city_fixed AS (
    SELECT
        city,
        SUM(scheduled_cost) AS fixed_cost
    FROM store_night_calendar
    GROUP BY city
)
SELECT
    n.city,
    n.night_orders,
    ROUND(n.var_cm / n.night_orders, 2) AS var_cm_per_order_inr,
    ROUND(f.fixed_cost, 2) AS night_store_cost_inr,
    ROUND((n.var_cm - f.fixed_cost) / n.night_orders, 2) AS cm_per_order_inr
FROM city_night n
JOIN city_fixed f ON n.city = f.city
ORDER BY cm_per_order_inr ASC;""",
    },
    {
        "q_num": "Q8",
        "question": "What is the night repeat rate (% of night customers with >= 2 night orders since launch)?",
        "definition": "Customers with >= 2 delivered night orders divided by customers with >= 1 delivered night order, times 100.",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), delivered night orders",
        "sql": """WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY customer_id
)
SELECT
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    COUNT(*) AS total_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_repeat_rate_pct
FROM cust_night;""",
    },
    {
        "q_num": "Q9",
        "question": "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?",
        "definition": "100 * SUM(linked refund_amount) / SUM(original delivered GMV), attributed to original order's time band.",
        "scope": "Since launch (>= 2026-09-28 00:00 IST), delivered orders with linked -R refunds",
        "sql": """SELECT
    time_band,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4) AS refund_rate_pct
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;""",
    },
    {
        "q_num": "Q10",
        "question": "How many duplicate order rows did you remove?",
        "definition": "Extra duplicate rows removed after normalizing city spellings and UTC->IST timestamps, deduplicated on canonical order_id.",
        "scope": "Full raw orders.csv (340,249 rows)",
        "sql": """SELECT CAST(value AS INTEGER) AS duplicate_rows_removed
FROM data_audit_metrics
WHERE metric = 'duplicate_order_id_rows_removed';""",
    },
    {
        "q_num": "Q11",
        "question": "How many raw rows have timestamps stamped in UTC?",
        "definition": "Count of raw orders.csv rows from legacy_pos with trailing 'Z' UTC timestamps.",
        "scope": "Full raw orders.csv (340,249 rows)",
        "sql": """SELECT CAST(value AS INTEGER) AS raw_utc_rows
FROM data_audit_metrics
WHERE metric = 'raw_utc_rows';""",
    },
    {
        "q_num": "Q12",
        "question": "Experiment: night orders per assigned user in free-delivery vs control since launch, and % lift?",
        "definition": "Intent-to-treat: total delivered night orders divided by ALL assigned users (incl. zero-order users).",
        "scope": "All 42,000 assigned users; night orders since 2026-09-28 00:00 IST",
        "sql": """WITH user_counts AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(o.night_orders, 0) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS night_orders
        FROM delivered_orders
        WHERE is_post_launch = 1 AND is_night = 1
        GROUP BY customer_id
    ) o ON e.customer_id = o.customer_id
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS night_orders,
        1.0 * SUM(night_orders) / COUNT(*) AS orders_per_user
    FROM user_counts
    GROUP BY experiment_group
)
SELECT
    g.experiment_group,
    g.assigned_users,
    g.night_orders,
    ROUND(g.orders_per_user, 6) AS orders_per_user,
    ROUND(100.0 * (
        (SELECT orders_per_user FROM grp WHERE experiment_group = 'free_delivery') /
        (SELECT orders_per_user FROM grp WHERE experiment_group = 'control') - 1.0
    ), 4) AS pct_lift_vs_control
FROM grp g
ORDER BY CASE g.experiment_group WHEN 'free_delivery' THEN 1 ELSE 2 END;""",
    },
]


def _format_answer(q_num: str, df: pd.DataFrame) -> str:
    """Turn each SQL query result DataFrame into a concise human-readable answer string."""
    if q_num == "Q1":
        return f"{int(df.iloc[0]['delivered_orders']):,} delivered orders"
    if q_num == "Q2":
        parts = [
            f"#{int(r['city_rank'])} {r['city']}: INR {r['net_gmv']:,.2f}"
            for _, r in df.iterrows()
        ]
        return " | ".join(parts)
    if q_num == "Q3":
        r = df.iloc[0]
        return f"{r['night_share_pct']:.4f}% ({int(r['night_orders']):,} / {int(r['total_orders']):,})"
    if q_num == "Q4":
        parts = [f"{r['time_band']}: INR {r['aov_inr']:,.2f}" for _, r in df.iterrows()]
        return " | ".join(parts)
    if q_num == "Q5":
        parts = [f"{r['time_band']}: {r['on_time_pct']:.2f}%" for _, r in df.iterrows()]
        return " | ".join(parts)
    if q_num == "Q6":
        parts = [f"{r['time_band']}: INR {r['cm_per_order_inr']:,.2f}" for _, r in df.iterrows()]
        return " | ".join(parts)
    if q_num == "Q7":
        worst = df.iloc[0]
        ranking = ", ".join(f"{r['city']} (INR {r['cm_per_order_inr']:,.2f})" for _, r in df.iterrows())
        return f"{worst['city']} (INR {worst['cm_per_order_inr']:,.2f}/order) — All: {ranking}"
    if q_num == "Q8":
        r = df.iloc[0]
        return f"{r['night_repeat_rate_pct']:.4f}% ({int(r['repeat_customers']):,} / {int(r['total_night_customers']):,})"
    if q_num == "Q9":
        parts = [f"{r['time_band']}: {r['refund_rate_pct']:.4f}%" for _, r in df.iterrows()]
        return " | ".join(parts)
    if q_num == "Q10":
        return f"{int(df.iloc[0]['duplicate_rows_removed']):,} duplicate rows removed"
    if q_num == "Q11":
        return f"{int(df.iloc[0]['raw_utc_rows']):,} raw UTC-stamped rows"
    if q_num == "Q12":
        fd = df.loc[df["experiment_group"] == "free_delivery"].iloc[0]
        ct = df.loc[df["experiment_group"] == "control"].iloc[0]
        return (
            f"Free delivery: {fd['orders_per_user']:.6f} orders/user | "
            f"Control: {ct['orders_per_user']:.6f} orders/user | "
            f"Lift: +{fd['pct_lift_vs_control']:.4f}%"
        )
    return df.to_dict(orient="records").__str__()


def run_all_questions(db_path: Path = DB_PATH) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Execute all 12 SQL queries against SQLite and return summary + raw result tables."""
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite DB not found at {db_path}. Run pipeline.py first.")

    rows: list[dict[str, Any]] = []
    details: dict[str, pd.DataFrame] = {}

    with sqlite3.connect(db_path) as conn:
        for spec in QUESTION_SPECS:
            df_res = pd.read_sql_query(spec["sql"], conn)
            details[spec["q_num"]] = df_res
            rows.append(
                {
                    "q_num": spec["q_num"],
                    "question": spec["question"],
                    "answer": _format_answer(spec["q_num"], df_res),
                    "definition": spec["definition"],
                    "scope": spec["scope"],
                    "sql_query": spec["sql"],
                }
            )
    return pd.DataFrame(rows), details


def export_answers(
    db_path: Path = DB_PATH, outputs_dir: Path = OUTPUTS_DIR
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Run all 12 queries and export outputs/answers.csv and outputs/answers.sql."""
    answers_df, details = run_all_questions(db_path)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    answers_df.to_csv(outputs_dir / "answers.csv", index=False)
    sections = ["# Zippto Night Owl business questions"]
    for row in answers_df.itertuples():
        sections.append(
            f"## {row.q_num}. {row.question}\n\n**{row.answer}**\n\n"
            f"{row.scope}\n\n{row.definition}\n\n```sql\n{row.sql_query}\n```"
        )
    (outputs_dir / "answers.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")

    sql_blocks = [
        "-- Zippto Night Owl: Official 12 Business Questions (SQLite)\n"
        "-- Reproducible against data/processed/zippto.db generated by pipeline.py\n"
    ]
    for spec in QUESTION_SPECS:
        sql_blocks.append(f"-- {spec['q_num']}: {spec['question']}\n-- Scope: {spec['scope']}\n{spec['sql']}\n")
    (outputs_dir / "answers.sql").write_text("\n".join(sql_blocks), encoding="utf-8")
    return answers_df, details


if __name__ == "__main__":
    df, _ = export_answers()
    for _, row in df.iterrows():
        print(f"{row['q_num']}: {row['answer']}")
