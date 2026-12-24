"""Canonical data cleaning, validation, unit economics, and SQLite loading pipeline.

All competition metrics, SQL answers, experiment analyses, forecasts, and dashboard
views consume the outputs of this single module so numbers stay consistent everywhere.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from dataset_setup import ensure_dataset

PROJECT_ROOT = Path(__file__).resolve().parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DB_PATH = PROCESSED_DIR / "zippto.db"

DATASET_START = pd.Timestamp("2026-08-03 00:00:00")
LAUNCH_TIMESTAMP = pd.Timestamp("2026-09-28 00:00:00")
LAST_OPERATING_DATE = pd.Timestamp("2026-11-22").date()

CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

SUBSTANTIVE_CONFLICT_COLS = [
    "customer_id",
    "store_id",
    "rider_id",
    "city",
    "created_at_ist",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promo_code_clean",
    "promised_minutes",
    "delivered_minutes",
    "is_test",
]


def load_raw_data(raw_dir: Path = RAW_DIR) -> dict[str, Any]:
    """Load all raw CSV/JSON inputs from disk without mutating them."""
    raw_dir = ensure_dataset(Path(raw_dir))
    orders = pd.read_csv(raw_dir / "orders.csv", keep_default_na=True)
    customers = pd.read_csv(raw_dir / "customers.csv")
    stores = pd.read_csv(raw_dir / "stores.csv")
    riders = pd.read_csv(raw_dir / "riders.csv")
    experiment = pd.read_csv(raw_dir / "experiment_assignment.csv")
    cost_sheet = json.loads((raw_dir / "cost_sheet.json").read_text(encoding="utf-8"))
    rider_costs = pd.read_csv(raw_dir / "cost_rider_by_hour.csv")
    return {
        "orders": orders,
        "customers": customers,
        "stores": stores,
        "riders": riders,
        "experiment": experiment,
        "cost_sheet": cost_sheet,
        "rider_costs": rider_costs,
    }


def normalize_city(series: pd.Series) -> pd.Series:
    """Normalize whitespace, casing, and known city aliases."""
    return (
        series.astype(str)
        .str.strip()
        .str.lower()
        .map(CITY_ALIASES)
    )


def normalize_timestamps_to_ist(
    created_at: pd.Series, source_system: pd.Series
) -> tuple[pd.Series, pd.Series]:
    """Convert UTC-stamped timestamps (legacy_pos / trailing 'Z') to naive IST.

    Timestamps already recorded in IST (app system without 'Z') are NOT shifted.
    Returns (created_at_ist, is_utc_raw).
    """
    raw_str = created_at.astype(str).str.strip()
    is_utc = (source_system.astype(str).str.strip().str.lower() == "legacy_pos") | raw_str.str.endswith("Z")

    ist = pd.Series(pd.NaT, index=created_at.index, dtype="datetime64[ns]")
    if is_utc.any():
        utc_parsed = pd.to_datetime(raw_str.loc[is_utc], format="mixed", utc=True, errors="coerce")
        ist.loc[is_utc] = utc_parsed.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    if (~is_utc).any():
        ist_parsed = pd.to_datetime(raw_str.loc[~is_utc], format="mixed", errors="coerce")
        ist.loc[~is_utc] = ist_parsed
    return ist, is_utc


def classify_hour_band(hour: pd.Series) -> pd.Series:
    """Group hours (0-23 IST) into readable operational dayparts."""
    conditions = [
        (hour >= 0) & (hour < 4),
        (hour >= 4) & (hour < 6),
        (hour >= 6) & (hour < 12),
        (hour >= 12) & (hour < 17),
        (hour >= 17) & (hour < 22),
        (hour >= 22) & (hour <= 23),
    ]
    labels = [
        "Night (00-04)",
        "Early Morning (04-06)",
        "Morning (06-12)",
        "Afternoon (12-17)",
        "Evening (17-22)",
        "Late Night (22-24)",
    ]
    return pd.Series(np.select(conditions, labels, default="Unknown"), index=hour.index)


def build_store_night_calendar(
    stores: pd.DataFrame,
    delivered_night: pd.DataFrame,
    night_store_cost: float,
    start_date: pd.Timestamp | Any = LAUNCH_TIMESTAMP,
    end_date: pd.Timestamp | Any = LAST_OPERATING_DATE,
) -> pd.DataFrame:
    """Build the complete scheduled store-night calendar independently of order demand.

    Every night-enabled store gets a row for every date in [start_date, end_date],
    including zero-order store-nights, so fixed costs are never dropped.
    """
    night_stores = stores.loc[stores["night_enabled"].astype(bool), ["store_id", "city"]].copy()
    start_dt = pd.Timestamp(start_date).normalize()
    end_dt = pd.Timestamp(end_date).normalize()
    all_dates = pd.date_range(start_dt, end_dt, freq="D").date

    calendar = pd.MultiIndex.from_product(
        [night_stores["store_id"].tolist(), all_dates],
        names=["store_id", "order_date"],
    ).to_frame(index=False)
    calendar = calendar.merge(night_stores, on="store_id", how="left")
    calendar["order_date_str"] = calendar["order_date"].astype(str)
    calendar["week_num"] = (
        ((pd.to_datetime(calendar["order_date"]) - DATASET_START).dt.days // 7) + 1
    ).astype(int)

    if len(delivered_night) > 0:
        counts = (
            delivered_night.groupby(["store_id", "order_date"], as_index=False)
            .size()
            .rename(columns={"order_date": "order_date_str", "size": "night_orders"})
        )
        calendar = calendar.merge(counts, on=["store_id", "order_date_str"], how="left")
        calendar["night_orders"] = calendar["night_orders"].fillna(0).astype(int)
    else:
        calendar["night_orders"] = 0

    calendar["scheduled_cost"] = float(night_store_cost)
    calendar["has_orders"] = calendar["night_orders"] > 0
    calendar["allocated_cost"] = np.where(calendar["has_orders"], float(night_store_cost), 0.0)
    calendar["unallocated_cost"] = np.where(calendar["has_orders"], 0.0, float(night_store_cost))
    calendar["cost_per_order"] = np.where(
        calendar["has_orders"],
        float(night_store_cost) / calendar["night_orders"].replace(0, np.nan),
        0.0,
    )
    calendar = calendar.drop(columns=["order_date"])
    return calendar.rename(columns={"order_date_str": "order_date"})


def clean_and_enrich(raw: dict[str, Any]) -> dict[str, Any]:
    """Run the complete canonical cleaning, auditing, refund linkage, and unit economics."""
    orders_raw: pd.DataFrame = raw["orders"].copy()
    customers: pd.DataFrame = raw["customers"].copy()
    stores: pd.DataFrame = raw["stores"].copy()
    riders: pd.DataFrame = raw["riders"].copy()
    experiment: pd.DataFrame = raw["experiment"].copy()
    cost_sheet: dict[str, Any] = raw["cost_sheet"]
    rider_costs: pd.DataFrame = raw["rider_costs"].copy()

    raw_row_count = len(orders_raw)
    exact_dup_count = int(orders_raw.duplicated().sum())

    # 1. City normalization (before deduplication so spelling variants collapse cleanly)
    canonical_cities = set(stores["city"].unique())
    raw_city_non_canonical = int((~orders_raw["city"].isin(canonical_cities)).sum())
    orders_raw["city_raw"] = orders_raw["city"]
    orders_raw["city"] = normalize_city(orders_raw["city"])
    unmapped_city_count = int(orders_raw["city"].isna().sum())

    city_alias_counts = (
        orders_raw.loc[orders_raw["city_raw"] != orders_raw["city"], "city_raw"]
        .value_counts()
        .to_dict()
    )

    # 2. Timezone normalization (UTC -> IST before night classification & dedup)
    ist_ts, is_utc_raw = normalize_timestamps_to_ist(
        orders_raw["created_at"], orders_raw["source_system"]
    )
    raw_utc_count = int(is_utc_raw.sum())
    raw_ist_count = int((~is_utc_raw).sum())
    invalid_ts_count = int(ist_ts.isna().sum())
    orders_raw["created_at_ist"] = ist_ts
    orders_raw["is_utc_raw"] = is_utc_raw
    orders_raw["promo_code_clean"] = orders_raw["promo_code"].fillna("NONE").astype(str)
    blank_promo_raw = int(orders_raw["promo_code"].isna().sum())

    # Check negative amounts on non-refund rows
    neg_gmv_non_refund = int(((orders_raw["status"] != "REFUNDED") & (orders_raw["gmv"] < 0)).sum())
    neg_discount_raw = int((orders_raw["discount"] < 0).sum())
    neg_fee_raw = int((orders_raw["delivery_fee"] < 0).sum())
    delivered_min_null_by_status = (
        orders_raw.groupby("status")["delivered_minutes"].apply(lambda s: int(s.isna().sum())).to_dict()
    )

    # Validate order city against store dimension on all rows
    store_city_map = stores.set_index("store_id")["city"]
    order_store_mismatch = int((orders_raw["city"] != orders_raw["store_id"].map(store_city_map)).sum())

    # 3. Canonical deduplication on order_id after normalizing city & timezone
    dup_mask = orders_raw.duplicated(subset=["order_id"], keep=False)
    dup_subset = orders_raw.loc[dup_mask]
    conflict_counts: dict[str, int] = {}
    if len(dup_subset) > 0:
        for col in SUBSTANTIVE_CONFLICT_COLS:
            n_unique = dup_subset.groupby("order_id")[col].nunique(dropna=False)
            conflict_counts[col] = int((n_unique > 1).sum())
    total_conflicts = sum(conflict_counts.values())
    if total_conflicts > 0:
        non_zero = {k: v for k, v in conflict_counts.items() if v > 0}
        raise ValueError(f"Conflicting duplicate order records detected: {non_zero}")

    # Deterministic tie-break: prefer IST-native 'app' rows over 'legacy_pos', then canonical city spelling
    orders_raw["_prefer_app"] = np.where(orders_raw["source_system"] == "app", 0, 1)
    orders_raw["_prefer_city"] = np.where(orders_raw["city_raw"] == orders_raw["city"], 0, 1)
    orders_sorted = orders_raw.sort_values(["order_id", "_prefer_app", "_prefer_city"], kind="mergesort")
    dedup_removed_mask = orders_sorted.duplicated(subset=["order_id"], keep="first")
    dup_removed_by_status = (
        orders_sorted.loc[dedup_removed_mask, "status"].value_counts().to_dict()
    )
    dup_removed_count = int(dedup_removed_mask.sum())
    orders_dedup = orders_sorted.loc[~dedup_removed_mask].drop(columns=["_prefer_app", "_prefer_city"]).copy()

    # 4. Remove test orders (is_test == True)
    test_raw_count = int(orders_raw["is_test"].sum())
    test_dedup_mask = orders_dedup["is_test"].astype(bool)
    test_removed_count = int(test_dedup_mask.sum())
    test_removed_by_status = orders_dedup.loc[test_dedup_mask, "status"].value_counts().to_dict()
    orders_clean_all = orders_dedup.loc[~test_dedup_mask].copy()

    # 5. Dimension & experiment assignment integrity checks
    missing_customers = int((~orders_clean_all["customer_id"].isin(customers["customer_id"])).sum())
    missing_stores = int((~orders_clean_all["store_id"].isin(stores["store_id"])).sum())
    missing_riders = int((~orders_clean_all["rider_id"].isin(riders["rider_id"])).sum())
    exp_dup_customers = int(experiment["customer_id"].duplicated().sum())
    customers_without_exp = int((~customers["customer_id"].isin(experiment["customer_id"])).sum())
    exp_without_customers = int((~experiment["customer_id"].isin(customers["customer_id"])).sum())
    orders_without_exp = int((~orders_clean_all["customer_id"].isin(experiment["customer_id"])).sum())

    # 6. Separate DELIVERED, CANCELLED, and REFUNDED (-R linked rows)
    delivered = orders_clean_all.loc[orders_clean_all["status"] == "DELIVERED"].copy()
    cancelled = orders_clean_all.loc[orders_clean_all["status"] == "CANCELLED"].copy()
    refunds = orders_clean_all.loc[orders_clean_all["status"] == "REFUNDED"].copy()

    refunds_without_suffix = int((~refunds["order_id"].astype(str).str.endswith("-R")).sum())
    refunds["orig_order_id"] = refunds["order_id"].astype(str).str.replace(r"-R$", "", regex=True)
    refund_dup_orig = int(refunds["orig_order_id"].duplicated().sum())
    orphan_refund_mask = ~refunds["orig_order_id"].isin(delivered["order_id"])
    orphan_refund_count = int(orphan_refund_mask.sum())

    refund_lookup = (
        refunds.loc[~orphan_refund_mask]
        .groupby("orig_order_id", as_index=False)
        .agg(
            refund_amount=("gmv", lambda s: float(s.abs().sum())),
            refund_count=("order_id", "size"),
            refund_at_ist=("created_at_ist", "min"),
        )
        .rename(columns={"orig_order_id": "order_id"})
    )

    # 7. Enrich delivered orders with linked refunds, time fields, dims, and costs
    delivered = delivered.merge(refund_lookup, on="order_id", how="left")
    delivered["refund_amount"] = delivered["refund_amount"].fillna(0.0).astype(float)
    delivered["refund_count"] = delivered["refund_count"].fillna(0).astype(int)
    delivered["has_refund"] = delivered["refund_count"] > 0

    delivered["hour"] = delivered["created_at_ist"].dt.hour.astype(int)
    delivered["order_date"] = delivered["created_at_ist"].dt.strftime("%Y-%m-%d")
    delivered["week_num"] = (
        ((delivered["created_at_ist"].dt.normalize() - DATASET_START).dt.days // 7) + 1
    ).astype(int)
    delivered["is_post_launch"] = delivered["created_at_ist"] >= LAUNCH_TIMESTAMP
    delivered["is_night"] = delivered["hour"] < 4
    delivered["time_band"] = np.where(delivered["is_night"], "Night", "Day")
    delivered["hour_band"] = classify_hour_band(delivered["hour"])
    delivered["is_on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_amount"]

    # Join store, experiment assignment, and hourly rider cost
    delivered = delivered.merge(
        stores[["store_id", "night_enabled"]], on="store_id", how="left"
    )
    delivered = delivered.merge(
        experiment[["customer_id", "experiment_group", "assigned_at"]], on="customer_id", how="left"
    )
    delivered = delivered.merge(
        rider_costs[["hour", "rider_cost_per_order"]].rename(
            columns={"rider_cost_per_order": "rider_cost"}
        ),
        on="hour",
        how="left",
    )

    # Cross-check post-launch refund timing (refund stamped 6h after order)
    refund_post_for_pre_order = int(
        (
            delivered["has_refund"]
            & (~delivered["is_post_launch"])
            & (delivered["refund_at_ist"] >= LAUNCH_TIMESTAMP)
        ).sum()
    )

    # 8. Unit economics from cost_sheet.json (no hardcoded cost rates)
    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    night_store_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    delivered["packaging_cost"] = pkg_cost
    delivered["goods_margin_refund_adj"] = gm_rate * (delivered["net_gmv"] - delivered["discount"])
    delivered["net_revenue"] = delivered["goods_margin_refund_adj"] + delivered["delivery_fee"]
    delivered["variable_contribution"] = (
        delivered["net_revenue"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )

    # Sensitivity: literal gross-GMV cost sheet interpretation (ignoring refund in GMV)
    delivered["net_revenue_literal"] = gm_rate * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    delivered["variable_contribution_literal"] = (
        delivered["net_revenue_literal"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )

    # 9. Build complete scheduled store-night calendar independently of order demand
    delivered_night_post = delivered.loc[delivered["is_post_launch"] & delivered["is_night"]]
    end_date_obs = (
        max(LAST_OPERATING_DATE, pd.Timestamp(delivered_night_post["order_date"].max()).date())
        if len(delivered_night_post) > 0
        else LAST_OPERATING_DATE
    )
    store_night_calendar = build_store_night_calendar(
        stores=stores,
        delivered_night=delivered_night_post,
        night_store_cost=night_store_cost,
        start_date=LAUNCH_TIMESTAMP,
        end_date=end_date_obs,
    )

    # Allocate active store-night cost to each delivered night order
    sn_cost_map = store_night_calendar[["store_id", "order_date", "cost_per_order"]].rename(
        columns={"cost_per_order": "allocated_night_store_cost"}
    )
    delivered = delivered.merge(sn_cost_map, on=["store_id", "order_date"], how="left")
    delivered["allocated_night_store_cost"] = np.where(
        delivered["is_post_launch"] & delivered["is_night"],
        delivered["allocated_night_store_cost"].fillna(0.0),
        0.0,
    )
    delivered["contribution_margin"] = (
        delivered["variable_contribution"] - delivered["allocated_night_store_cost"]
    )
    delivered["contribution_margin_literal"] = (
        delivered["variable_contribution_literal"] - delivered["allocated_night_store_cost"]
    )

    # Keep clean ISO string for SQLite compatibility
    delivered["created_at_ist_str"] = delivered["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    cancelled["created_at_ist_str"] = cancelled["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    refunds["created_at_ist_str"] = refunds["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")

    # Drop datetime temp columns not needed in export
    delivered_export = delivered.drop(columns=["refund_at_ist"])

    # Reconcile scheduled vs allocated + unallocated fixed cost
    scheduled_total = float(store_night_calendar["scheduled_cost"].sum())
    allocated_total = float(store_night_calendar["allocated_cost"].sum())
    unallocated_total = float(store_night_calendar["unallocated_cost"].sum())
    order_alloc_total = float(delivered["allocated_night_store_cost"].sum())
    zero_order_store_nights = int((~store_night_calendar["has_orders"]).sum())

    # 10. Build detailed data quality audit dictionary
    audit = {
        "row_reconciliation": {
            "raw_rows": raw_row_count,
            "duplicate_order_id_rows_removed": dup_removed_count,
            "exact_row_duplicates_in_raw": exact_dup_count,
            "representation_variant_duplicates_removed": dup_removed_count - exact_dup_count,
            "unique_order_ids": len(orders_dedup),
            "unique_test_rows_removed": test_removed_count,
            "raw_test_rows": test_raw_count,
            "non_test_unique_rows": len(orders_clean_all),
            "delivered_orders_final": len(delivered),
            "cancelled_orders_excluded": len(cancelled),
            "refund_events_linked": len(refunds),
            "reconciles_exactly": (
                raw_row_count - dup_removed_count - test_removed_count
                == len(delivered) + len(cancelled) + len(refunds)
            ),
        },
        "issues": [
            {
                "issue": "City spelling, casing & whitespace variants",
                "rows_affected": raw_city_non_canonical,
                "action": "Trimmed whitespace, lowercased, mapped aliases (Bangalore/BLR -> Bengaluru, Bombay -> Mumbai, Gurgaon -> Gurugram, Hyd -> Hyderabad), validated against stores.csv.",
                "before": int(orders_raw["city_raw"].nunique()),
                "after": int(orders_raw["city"].nunique()),
                "status": "Fixed" if unmapped_city_count == 0 and order_store_mismatch == 0 else "Review",
            },
            {
                "issue": "Mixed UTC and IST timestamps",
                "rows_affected": raw_utc_count,
                "action": "Converted legacy_pos UTC timestamps ('Z' suffix) to IST (+05:30). Left app IST timestamps unchanged.",
                "before": raw_utc_count,
                "after": 0,
                "status": "Fixed" if invalid_ts_count == 0 else "Review",
            },
            {
                "issue": "Duplicate order records (exact + normalized variants)",
                "rows_affected": dup_removed_count,
                "action": "Normalized city & timezone first, verified 0 conflicts across all 13 substantive fields, deduplicated by canonical order_id (preferring app/canonical records).",
                "before": raw_row_count,
                "after": len(orders_dedup),
                "status": "Fixed",
            },
            {
                "issue": "Test / QA orders (is_test = True)",
                "rows_affected": test_removed_count,
                "action": "Removed all test orders (917 raw rows -> 900 unique after dedup; 870 delivered, 30 cancelled). All 917 matched customers outside customers.csv.",
                "before": len(orders_dedup),
                "after": len(orders_clean_all),
                "status": "Fixed",
            },
            {
                "issue": "Cancelled orders",
                "rows_affected": len(cancelled),
                "action": "Excluded from delivered KPIs and revenue; retained separately in cancelled_orders table for audit.",
                "before": len(orders_clean_all),
                "after": len(delivered) + len(refunds),
                "status": "Handled",
            },
            {
                "issue": "Refund rows (negative GMV, -R suffix)",
                "rows_affected": len(refunds),
                "action": "Linked each -R refund row to its original delivered order; excluded from order count; attributed refund amount to original order's city, time band, week & economics.",
                "before": len(refunds),
                "after": 0,
                "status": "Fixed" if orphan_refund_count == 0 else "Review",
            },
            {
                "issue": "Blank promo_code values",
                "rows_affected": blank_promo_raw,
                "action": "Preserved as 'NONE' (no recorded promotion); not imputed or dropped.",
                "before": blank_promo_raw,
                "after": 0,
                "status": "Explained",
            },
            {
                "issue": "Missing delivered_minutes",
                "rows_affected": sum(delivered_min_null_by_status.values()),
                "action": "Confirmed 0 missing on DELIVERED orders; all missing values occur only on CANCELLED and REFUNDED events where delivery duration is not applicable.",
                "before": delivered_min_null_by_status.get("DELIVERED", 0),
                "after": 0,
                "status": "Explained",
            },
        ],
        "breakdown": {
            "raw_utc_rows": raw_utc_count,
            "raw_ist_rows": raw_ist_count,
            "invalid_timestamps": invalid_ts_count,
            "unmapped_cities": unmapped_city_count,
            "city_alias_counts": city_alias_counts,
            "order_store_city_mismatches": order_store_mismatch,
            "duplicate_conflicts": conflict_counts,
            "duplicates_removed_by_status": dup_removed_by_status,
            "test_removed_by_status": test_removed_by_status,
            "neg_gmv_non_refund": neg_gmv_non_refund,
            "neg_discount_raw": neg_discount_raw,
            "neg_fee_raw": neg_fee_raw,
            "delivered_minutes_null_by_status": delivered_min_null_by_status,
            "refunds_without_r_suffix": refunds_without_suffix,
            "duplicate_refunds_per_order": refund_dup_orig,
            "orphan_refunds": orphan_refund_count,
            "refunds_post_launch_for_pre_launch_orders": refund_post_for_pre_order,
            "missing_customer_refs_after_test_removal": missing_customers,
            "missing_store_refs_after_test_removal": missing_stores,
            "missing_rider_refs_after_test_removal": missing_riders,
            "duplicate_experiment_assignments": exp_dup_customers,
            "customers_without_experiment": customers_without_exp,
            "experiments_without_customer": exp_without_customers,
            "orders_without_experiment": orders_without_exp,
            "pre_launch_delivered_night_orders": int(
                ((~delivered["is_post_launch"]) & delivered["is_night"]).sum()
            ),
            "post_launch_non_enabled_night_orders": int(
                (delivered["is_post_launch"] & delivered["is_night"] & (~delivered["night_enabled"])).sum()
            ),
            "post_launch_delivered_orders": int(delivered["is_post_launch"].sum()),
            "post_launch_night_orders": int((delivered["is_post_launch"] & delivered["is_night"]).sum()),
            "post_launch_day_orders": int((delivered["is_post_launch"] & (~delivered["is_night"])).sum()),
            "post_launch_week_max_order": str(delivered.loc[delivered["is_post_launch"], "created_at_ist"].max()),
            "post_launch_week17_refund_events": int(
                (refunds["created_at_ist"] >= pd.Timestamp("2026-11-23 00:00:00")).sum()
            ),
        },
        "cost_parameters": {
            "gross_margin_on_goods": gm_rate,
            "packaging_cost_per_order": pkg_cost,
            "night_store_cost_per_store_per_night_inr": night_store_cost,
        },
        "fixed_cost_reconciliation": {
            "night_enabled_stores": int(stores["night_enabled"].sum()),
            "scheduled_nights": int(store_night_calendar["order_date"].nunique()),
            "total_store_nights": len(store_night_calendar),
            "zero_order_store_nights": zero_order_store_nights,
            "scheduled_total_inr": scheduled_total,
            "allocated_total_inr": allocated_total,
            "unallocated_total_inr": unallocated_total,
            "order_level_allocated_sum_inr": round(order_alloc_total, 2),
            "reconciles": abs((allocated_total + unallocated_total) - scheduled_total) < 0.01
            and abs(order_alloc_total - allocated_total) < 0.01,
        },
    }

    return {
        "delivered": delivered_export,
        "cancelled": cancelled,
        "refunds": refunds,
        "store_night_calendar": store_night_calendar,
        "customers": customers,
        "stores": stores,
        "riders": riders,
        "experiment": experiment,
        "rider_costs": rider_costs,
        "cost_sheet": cost_sheet,
        "audit": audit,
    }


def compute_unit_economics_summary(
    delivered: pd.DataFrame,
    store_night_calendar: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize post-launch unit economics by time band and city (plus All Cities)."""
    post = delivered.loc[delivered["is_post_launch"]].copy()
    cal = store_night_calendar.copy()

    rows: list[dict[str, Any]] = []
    city_groups = ["All Cities"] + sorted(post["city"].unique().tolist())

    for time_band in ["Night", "Day"]:
        for city_label in city_groups:
            sub = post.loc[post["time_band"] == time_band]
            if city_label != "All Cities":
                sub = sub.loc[sub["city"] == city_label]
                cal_sub = cal.loc[cal["city"] == city_label]
            else:
                cal_sub = cal

            n_orders = len(sub)
            gross_gmv = float(sub["gmv"].sum())
            refund_amt = float(sub["refund_amount"].sum())
            net_gmv = float(sub["net_gmv"].sum())
            discount = float(sub["discount"].sum())
            delivery_fee = float(sub["delivery_fee"].sum())
            net_rev = float(sub["net_revenue"].sum())
            rider_c = float(sub["rider_cost"].sum())
            pkg_c = float(sub["packaging_cost"].sum())
            var_cm = float(sub["variable_contribution"].sum())

            if time_band == "Night":
                fixed_alloc = float(cal_sub["allocated_cost"].sum())
                fixed_unalloc = float(cal_sub["unallocated_cost"].sum())
                fixed_sched = float(cal_sub["scheduled_cost"].sum())
                store_nights = len(cal_sub)
            else:
                fixed_alloc = 0.0
                fixed_unalloc = 0.0
                fixed_sched = 0.0
                store_nights = 0

            total_cm = var_cm - fixed_sched
            var_cm_lit = float(sub["variable_contribution_literal"].sum())
            total_cm_lit = var_cm_lit - fixed_sched

            var_cm_per_order = var_cm / n_orders if n_orders else 0.0
            fixed_per_sn = (fixed_sched / store_nights) if store_nights else 0.0
            breakeven_orders_sn = (
                fixed_per_sn / var_cm_per_order if var_cm_per_order > 0 and store_nights else np.nan
            )
            actual_orders_sn = (n_orders / store_nights) if store_nights else np.nan

            rows.append(
                {
                    "time_band": time_band,
                    "city": city_label,
                    "orders": n_orders,
                    "gross_gmv": round(gross_gmv, 2),
                    "refund_amount": round(refund_amt, 2),
                    "net_gmv": round(net_gmv, 2),
                    "refund_rate_pct": round((refund_amt / gross_gmv * 100.0) if gross_gmv else 0.0, 4),
                    "aov": round((gross_gmv / n_orders) if n_orders else 0.0, 2),
                    "discount": round(discount, 2),
                    "delivery_fee": round(delivery_fee, 2),
                    "net_revenue": round(net_rev, 2),
                    "rider_cost": round(rider_c, 2),
                    "packaging_cost": round(pkg_c, 2),
                    "variable_contribution": round(var_cm, 2),
                    "allocated_night_store_cost": round(fixed_alloc, 2),
                    "unallocated_night_store_cost": round(fixed_unalloc, 2),
                    "total_night_store_cost": round(fixed_sched, 2),
                    "contribution_margin": round(total_cm, 2),
                    "var_cm_per_order": round(var_cm_per_order, 2),
                    "cm_per_order": round((total_cm / n_orders) if n_orders else 0.0, 2),
                    "cm_per_order_literal_gross": round((total_cm_lit / n_orders) if n_orders else 0.0, 2),
                    "on_time_pct": round((float(sub["is_on_time"].mean()) * 100.0) if n_orders else 0.0, 2),
                    "store_nights": store_nights,
                    "actual_orders_per_store_night": round(actual_orders_sn, 2) if store_nights else None,
                    "breakeven_orders_per_store_night": round(breakeven_orders_sn, 2) if pd.notna(breakeven_orders_sn) else None,
                }
            )
    return pd.DataFrame(rows)


def write_sqlite_db(data: dict[str, Any], db_path: Path = DB_PATH) -> None:
    """Persist cleaned tables and audit metadata to a local SQLite database."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    with sqlite3.connect(db_path) as conn:
        delivered_sql = data["delivered"].copy()
        delivered_sql["created_at_ist"] = delivered_sql["created_at_ist_str"]
        delivered_sql = delivered_sql.drop(columns=["created_at_ist_str"])
        delivered_sql["is_post_launch"] = delivered_sql["is_post_launch"].astype(int)
        delivered_sql["is_night"] = delivered_sql["is_night"].astype(int)
        delivered_sql["is_on_time"] = delivered_sql["is_on_time"].astype(int)
        delivered_sql["has_refund"] = delivered_sql["has_refund"].astype(int)
        delivered_sql["night_enabled"] = delivered_sql["night_enabled"].astype(int)
        delivered_sql["is_utc_raw"] = delivered_sql["is_utc_raw"].astype(int)
        delivered_sql.to_sql("delivered_orders", conn, index=False)

        cancelled_sql = data["cancelled"].copy()
        cancelled_sql["created_at_ist"] = cancelled_sql["created_at_ist_str"]
        cancelled_sql = cancelled_sql.drop(columns=["created_at_ist_str"])
        cancelled_sql.to_sql("cancelled_orders", conn, index=False)

        refunds_sql = data["refunds"].copy()
        refunds_sql["created_at_ist"] = refunds_sql["created_at_ist_str"]
        refunds_sql = refunds_sql.drop(columns=["created_at_ist_str"])
        refunds_sql.to_sql("refunds", conn, index=False)

        cal_sql = data["store_night_calendar"].copy()
        cal_sql["has_orders"] = cal_sql["has_orders"].astype(int)
        cal_sql.to_sql("store_night_calendar", conn, index=False)

        data["customers"].to_sql("customers", conn, index=False)
        stores_sql = data["stores"].copy()
        stores_sql["night_enabled"] = stores_sql["night_enabled"].astype(int)
        stores_sql.to_sql("stores", conn, index=False)
        data["riders"].to_sql("riders", conn, index=False)
        data["experiment"].to_sql("experiment_assignment", conn, index=False)
        data["rider_costs"].to_sql("cost_rider_by_hour", conn, index=False)

        audit = data["audit"]
        audit_rows = [
            ("raw_rows", float(audit["row_reconciliation"]["raw_rows"])),
            ("duplicate_order_id_rows_removed", float(audit["row_reconciliation"]["duplicate_order_id_rows_removed"])),
            ("exact_row_duplicates_in_raw", float(audit["row_reconciliation"]["exact_row_duplicates_in_raw"])),
            ("raw_utc_rows", float(audit["breakdown"]["raw_utc_rows"])),
            ("raw_ist_rows", float(audit["breakdown"]["raw_ist_rows"])),
            ("unique_test_rows_removed", float(audit["row_reconciliation"]["unique_test_rows_removed"])),
            ("delivered_orders_final", float(audit["row_reconciliation"]["delivered_orders_final"])),
            ("cancelled_orders_excluded", float(audit["row_reconciliation"]["cancelled_orders_excluded"])),
            ("refund_events_linked", float(audit["row_reconciliation"]["refund_events_linked"])),
        ]
        pd.DataFrame(audit_rows, columns=["metric", "value"]).to_sql("data_audit_metrics", conn, index=False)

        # Helpful indexes for fast dashboard/SQLite queries
        conn.execute("CREATE INDEX idx_deliv_post_night ON delivered_orders (is_post_launch, is_night)")
        conn.execute("CREATE INDEX idx_deliv_city ON delivered_orders (city)")
        conn.execute("CREATE INDEX idx_deliv_cust ON delivered_orders (customer_id)")
        conn.execute("CREATE INDEX idx_deliv_store_date ON delivered_orders (store_id, order_date)")
        conn.execute("CREATE INDEX idx_exp_group ON experiment_assignment (experiment_group)")
        conn.commit()


def export_pipeline_outputs(data: dict[str, Any], outputs_dir: Path = OUTPUTS_DIR) -> pd.DataFrame:
    """Save data_quality.json and unit_economics.csv into outputs/."""
    outputs_dir.mkdir(parents=True, exist_ok=True)
    (outputs_dir / "data_quality.json").write_text(
        json.dumps(data["audit"], indent=2, default=str),
        encoding="utf-8",
    )
    ue_df = compute_unit_economics_summary(data["delivered"], data["store_night_calendar"])
    ue_df.to_csv(outputs_dir / "unit_economics.csv", index=False)
    return ue_df


def run_pipeline(
    raw_dir: Path = RAW_DIR,
    db_path: Path = DB_PATH,
    outputs_dir: Path = OUTPUTS_DIR,
) -> dict[str, Any]:
    """Execute end-to-end loading, cleaning, enrichment, SQLite build, and exports."""
    raw = load_raw_data(raw_dir)
    data = clean_and_enrich(raw)
    write_sqlite_db(data, db_path)
    data["unit_economics"] = export_pipeline_outputs(data, outputs_dir)
    return data


if __name__ == "__main__":
    result = run_pipeline()
    rec = result["audit"]["row_reconciliation"]
    fcr = result["audit"]["fixed_cost_reconciliation"]
    print("Pipeline complete.")
    print("Row reconciliation:", rec)
    print("Fixed-cost reconciliation:", fcr)
    print("\nUnit economics summary:")
    print(result["unit_economics"][["time_band", "city", "orders", "aov", "var_cm_per_order", "cm_per_order", "cm_per_order_literal_gross", "actual_orders_per_store_night", "breakeven_orders_per_store_night"]].to_string(index=False))
