"""Automated tests for M4 — experiment analysis, novelty, and Bonus 1 spillover."""

from __future__ import annotations

import pandas as pd
import pytest

from experiment import _ratio_of_totals_delta, _two_prop_z, _welch_diff
from pipeline import OUTPUTS_DIR


def test_experiment_csv_uses_full_itt_and_has_valid_stats():
    ef = pd.read_csv(OUTPUTS_DIR / "experiment.csv")
    assert len(ef) >= 7
    freq = ef.loc[ef["metric"].str.contains("Night Orders per Assigned")].iloc[0]
    assert freq["treatment"] == pytest.approx(0.746706, abs=1e-4)
    assert freq["control"] == pytest.approx(0.650129, abs=1e-4)
    assert freq["pct_lift"] == pytest.approx(14.855, abs=0.05)
    assert freq["ci_low"] < freq["abs_diff"] < freq["ci_high"]
    assert freq["p_value"] < 0.001

    vcm = ef.loc[ef["metric"].str.contains("Variable Contribution")].iloc[0]
    assert vcm["abs_diff"] < 0
    assert vcm["p_value"] < 0.001

    # Negative-control rows must NOT show misleading % lift
    cm_user = ef.loc[ef["metric"].str.contains("Contribution Margin per Assigned")].iloc[0]
    assert pd.isna(cm_user["pct_lift"])


def test_weekly_novelty_covers_weeks_9_to_16():
    wk = pd.read_csv(OUTPUTS_DIR / "weekly_experiment.csv")
    assert wk["week_num"].tolist() == list(range(9, 17))
    early_lift = wk.loc[wk["week_num"] <= 12, "pct_lift"].mean()
    late_lift = wk.loc[wk["week_num"] >= 13, "pct_lift"].mean()
    assert early_lift > late_lift  # Lift fades over time


def test_ratio_delta_method_and_welch_sanity():
    res_w = _welch_diff([1, 2, 3, 4], [0, 1, 2, 3])
    assert res_w["abs_diff"] == pytest.approx(1.0)

    res_p = _two_prop_z(50, 100, 30, 100)
    assert res_p["abs_diff"] == pytest.approx(0.20)
    assert res_p["p_value"] < 0.01

    res_r = _ratio_of_totals_delta([100, 200, 300], [1, 2, 3], [50, 100, 150], [1, 2, 3])
    assert res_r["treatment"] == pytest.approx(100.0)
    assert res_r["control"] == pytest.approx(50.0)
    assert res_r["abs_diff"] == pytest.approx(50.0)
