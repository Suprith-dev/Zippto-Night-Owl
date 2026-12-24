"""Automated tests for M2 — unit economics formulas and store-night fixed-cost ledger."""

from __future__ import annotations

import json
import sqlite3

import pandas as pd
import pytest

from pipeline import DB_PATH, OUTPUTS_DIR, build_store_night_calendar


def test_synthetic_zero_order_store_night_preserves_fixed_cost():
    """Verify empty store-nights retain full INR 2,300 fixed cost in unallocated ledger."""
    stores = pd.DataFrame([
        {"store_id": "S1", "city": "Bengaluru", "night_enabled": True},
        {"store_id": "S2", "city": "Mumbai", "night_enabled": True},
        {"store_id": "S3", "city": "Mumbai", "night_enabled": False},
    ])
    delivered_night = pd.DataFrame([
        {"store_id": "S1", "order_date": "2026-09-28"},
        {"store_id": "S1", "order_date": "2026-09-28"},
    ])
    cal = build_store_night_calendar(
        stores=stores,
        delivered_night=delivered_night,
        night_store_cost=2300.0,
        start_date="2026-09-28",
        end_date="2026-09-29",
    )
    # 2 night-enabled stores x 2 nights = 4 store-nights (3 have zero orders!)
    assert len(cal) == 4
    assert int((~cal["has_orders"]).sum()) == 3
    assert cal["scheduled_cost"].sum() == pytest.approx(4 * 2300.0)
    assert cal["allocated_cost"].sum() == pytest.approx(2300.0)
    assert cal["unallocated_cost"].sum() == pytest.approx(3 * 2300.0)
    assert cal.loc[(cal["store_id"] == "S1") & (cal["order_date"] == "2026-09-28"), "cost_per_order"].iloc[0] == pytest.approx(1150.0)


def test_fixed_cost_reconciliation_on_real_dataset():
    audit = json.loads((OUTPUTS_DIR / "data_quality.json").read_text(encoding="utf-8"))
    fcr = audit["fixed_cost_reconciliation"]
    assert fcr["night_enabled_stores"] == 16
    assert fcr["scheduled_nights"] == 56
    assert fcr["total_store_nights"] == 896
    assert fcr["scheduled_total_inr"] == pytest.approx(896 * 2300.0)
    assert fcr["allocated_total_inr"] + fcr["unallocated_total_inr"] == pytest.approx(fcr["scheduled_total_inr"])
    assert fcr["reconciles"] is True


def test_order_level_margin_formulas_match_cost_sheet():
    cost_sheet = json.loads((OUTPUTS_DIR / "data_quality.json").read_text(encoding="utf-8"))["cost_parameters"]
    gm = cost_sheet["gross_margin_on_goods"]
    pkg = cost_sheet["packaging_cost_per_order"]

    with sqlite3.connect(DB_PATH) as conn:
        df = pd.read_sql_query(
            "SELECT gmv, refund_amount, net_gmv, discount, delivery_fee, rider_cost, packaging_cost, "
            "net_revenue, variable_contribution, allocated_night_store_cost, contribution_margin "
            "FROM delivered_orders WHERE is_post_launch = 1 LIMIT 500",
            conn,
        )
    exp_net_gmv = df["gmv"] - df["refund_amount"]
    exp_net_rev = gm * (exp_net_gmv - df["discount"]) + df["delivery_fee"]
    exp_var_cm = exp_net_rev - df["rider_cost"] - pkg
    exp_cm = exp_var_cm - df["allocated_night_store_cost"]

    assert (df["net_gmv"] - exp_net_gmv).abs().max() < 1e-6
    assert (df["net_revenue"] - exp_net_rev).abs().max() < 1e-6
    assert (df["variable_contribution"] - exp_var_cm).abs().max() < 1e-6
    assert (df["contribution_margin"] - exp_cm).abs().max() < 1e-6


def test_unit_economics_benchmarks_and_sensitivity():
    ue = pd.read_csv(OUTPUTS_DIR / "unit_economics.csv")
    night_all = ue.loc[(ue["time_band"] == "Night") & (ue["city"] == "All Cities")].iloc[0]
    day_all = ue.loc[(ue["time_band"] == "Day") & (ue["city"] == "All Cities")].iloc[0]
    assert night_all["cm_per_order"] == pytest.approx(-24.36, abs=0.05)
    assert day_all["cm_per_order"] == pytest.approx(94.88, abs=0.05)
    assert night_all["cm_per_order_literal_gross"] > night_all["cm_per_order"]
    assert night_all["cm_per_order_literal_gross"] < 0  # Decision unchanged
