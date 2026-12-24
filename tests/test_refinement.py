"""Regression tests for the review fixes; no network access required."""
import hashlib
import io
import sqlite3
import zipfile
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import dataset_setup
from app import apply_filters
from pipeline import DB_PATH


def test_archived_dataset_setup_and_checksum(tmp_path, monkeypatch):
    raw_zip = tmp_path / "test.zip"
    with zipfile.ZipFile(raw_zip, "w") as z:
        for name in dataset_setup.FILES:
            z.writestr(name, "fixture\n")
    blob = raw_zip.read_bytes()
    monkeypatch.setattr(dataset_setup, "ARCHIVE_SHA256", hashlib.sha256(blob).hexdigest())
    monkeypatch.setattr(dataset_setup, "ROOT", tmp_path)
    monkeypatch.setattr(dataset_setup.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(blob))
    target = tmp_path / "extracted"
    dataset_setup.ensure_dataset(target)
    assert all((target / n).read_text() == "fixture\n" for n in dataset_setup.FILES)
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not the official archive")
    with pytest.raises(ValueError, match="SHA-256"):
        dataset_setup.extract_verified(bad, tmp_path / "bad")


def test_empty_and_partial_experiment_costs():
    df = pd.DataFrame({
        "city":["A","A"], "hour_band":["Night (00-04)"]*2, "week_num":[9]*2,
        "experiment_group":["control","free_delivery"],"store_id":["S"]*2,
        "is_post_launch":[True]*2,"is_night":[True]*2,
        "allocated_night_store_cost":[1150.0,1150.0],
    })
    cal = pd.DataFrame({"city":["A","A"],"store_id":["S","S"],"week_num":[9,9],
                        "scheduled_cost":[2300.0,2300.0]})
    def query(groups):
        return apply_filters(df,cal,["A"],["Night (00-04)"],(9,9),groups,["S"])[2]
    assert query(["control","free_delivery"]) == 4600
    assert query(["control"]) == query(["free_delivery"]) == 1150
    assert query([]) == 0


def test_actual_group_cost_reconciliation():
    with sqlite3.connect(DB_PATH) as conn:
        d = pd.read_sql_query("""
            SELECT city, hour_band, week_num, experiment_group, store_id,
            is_post_launch, is_night, allocated_night_store_cost FROM delivered_orders
            WHERE is_post_launch=1 AND is_night=1
        """, conn)
        cal = pd.read_sql_query("SELECT * FROM store_night_calendar",conn)
    cities=d.city.unique().tolist()
    stores=d.store_id.unique().tolist()
    groups=["control","free_delivery"]
    all_cost = apply_filters(d,cal,cities,["Night (00-04)"],(9,16),groups,stores)[2]
    individual = sum(apply_filters(d,cal,cities,["Night (00-04)"],(9,16),[g],stores)[2] for g in groups)
    assert individual + cal.unallocated_cost.sum() == pytest.approx(all_cost)


def test_single_group_store_drilldown_and_ask_data():
    at=AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"),default_timeout=120).run()
    at.sidebar.radio[0].set_value("Profitability & Unit Economics").run()
    at.sidebar.multiselect[2].set_value(["control"]).run()
    assert not at.exception
    # The store drill-down is the dataframe with the order-density and cost columns.
    frames=[x.value for x in at.dataframe if hasattr(x,"value")]
    store=next(f for f in frames if "ord_per_sn" in f and "fixed_cost" in f)
    with sqlite3.connect(DB_PATH) as conn:
        expected=conn.execute("SELECT SUM(allocated_night_store_cost) FROM delivered_orders WHERE is_post_launch=1 AND is_night=1 AND experiment_group='control'").fetchone()[0]
    assert store.fixed_cost.sum()==pytest.approx(expected)
    at.sidebar.radio[0].set_value("Ask the Data").run()
    at.button(key="sug_1").click().run()
    assert not at.exception
    assert "experiment lift" in at.text_input[0].value.lower()
