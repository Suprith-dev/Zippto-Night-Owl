"""Automated tests for M1 — canonical data quality & cleaning pipeline."""

from __future__ import annotations

import pandas as pd

from pipeline import (
    CITY_ALIASES,
    DB_PATH,
    LAUNCH_TIMESTAMP,
    OUTPUTS_DIR,
    load_raw_data,
    normalize_city,
    normalize_timestamps_to_ist,
    clean_and_enrich,
)
import json


def test_city_normalization_aliases():
    s = pd.Series(["Bangalore", "BLR", " bengaluru ", "Bombay", "mumbai", "Gurgaon", "Hyd", "Hyderabad"])
    out = normalize_city(s).tolist()
    assert out == [
        "Bengaluru", "Bengaluru", "Bengaluru",
        "Mumbai", "Mumbai", "Gurugram", "Hyderabad", "Hyderabad",
    ]


def test_utc_to_ist_conversion_does_not_shift_ist():
    ts = pd.Series(["2026-09-27T18:30:00Z", "2026-09-28 00:00:00", "2026-10-01T00:00:00Z"])
    src = pd.Series(["legacy_pos", "app", "legacy_pos"])
    ist, is_utc = normalize_timestamps_to_ist(ts, src)

    assert is_utc.tolist() == [True, False, True]
    assert ist.iloc[0] == pd.Timestamp("2026-09-28 00:00:00")
    assert ist.iloc[1] == pd.Timestamp("2026-09-28 00:00:00")  # NOT shifted!
    assert ist.iloc[2] == pd.Timestamp("2026-10-01 05:30:00")


def test_data_quality_audit_reconciliation():
    audit_path = OUTPUTS_DIR / "data_quality.json"
    assert audit_path.exists(), "Run `python analyze.py` first."
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    rec = audit["row_reconciliation"]
    bd = audit["breakdown"]

    assert rec["raw_rows"] == 340249
    assert rec["duplicate_order_id_rows_removed"] == 3702
    assert rec["delivered_orders_final"] == 316981
    assert rec["reconciles_exactly"] is True
    assert bd["raw_utc_rows"] == 102224
    assert bd["unmapped_cities"] == 0
    assert bd["order_store_city_mismatches"] == 0
    assert bd["invalid_timestamps"] == 0
    assert bd["orphan_refunds"] == 0
    assert bd["pre_launch_delivered_night_orders"] == 0
    assert bd["post_launch_non_enabled_night_orders"] == 0
    assert sum(bd["duplicate_conflicts"].values()) == 0
    assert bd["delivered_minutes_null_by_status"].get("DELIVERED", 0) == 0


def test_launch_and_hour_boundaries_in_sqlite():
    import sqlite3

    with sqlite3.connect(DB_PATH) as conn:
        bad_pre = conn.execute(
            "SELECT COUNT(*) FROM delivered_orders WHERE is_post_launch = 0 AND is_night = 1"
        ).fetchone()[0]
        bad_hour = conn.execute(
            "SELECT COUNT(*) FROM delivered_orders WHERE is_night = 1 AND (hour < 0 OR hour >= 4)"
        ).fetchone()[0]
        bad_status = conn.execute(
            "SELECT COUNT(*) FROM delivered_orders WHERE status != 'DELIVERED'"
        ).fetchone()[0]
    assert bad_pre == 0
    assert bad_hour == 0
    assert bad_status == 0
