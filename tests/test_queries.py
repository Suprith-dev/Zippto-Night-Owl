"""Automated tests for M3 SQL queries, Bonus 2 forecast, and Bonus 3 Ask the Data."""

from __future__ import annotations

import pandas as pd
import pytest

from ask_data import SUGGESTED_QUESTIONS, answer_question
from pipeline import DB_PATH, OUTPUTS_DIR
from queries import run_all_questions


def test_all_12_sql_queries_execute_and_match_benchmarks():
    answers_df, details = run_all_questions(DB_PATH)
    assert len(answers_df) == 12
    assert set(answers_df["q_num"].tolist()) == {f"Q{i}" for i in range(1, 13)}

    assert int(details["Q1"].iloc[0]["delivered_orders"]) == 316981
    assert details["Q2"].iloc[0]["city"] == "Bengaluru"
    assert float(details["Q3"].iloc[0]["night_share_pct"]) == pytest.approx(16.8904, abs=0.01)
    assert details["Q7"].iloc[0]["city"] == "Hyderabad"
    assert float(details["Q8"].iloc[0]["night_repeat_rate_pct"]) == pytest.approx(85.7159, abs=0.05)
    assert int(details["Q10"].iloc[0]["duplicate_rows_removed"]) == 3702
    assert int(details["Q11"].iloc[0]["raw_utc_rows"]) == 102224

    for _, row in answers_df.iterrows():
        assert len(str(row["sql_query"]).strip()) > 15
        assert len(str(row["answer"]).strip()) > 5


def test_forecast_output_structure():
    fc = pd.read_csv(OUTPUTS_DIR / "forecast.csv")
    hist = fc.loc[fc["type"] == "Historical"]
    fut = fc.loc[fc["type"] == "Forecast"]
    assert len(hist) == 8
    assert len(fut) == 4
    assert fut["week_num"].tolist() == [17, 18, 19, 20]
    assert (fut["range_high"] > fut["range_low"]).all()


def test_ask_data_handles_suggested_and_empty_questions():
    for prompt in SUGGESTED_QUESTIONS:
        res = answer_question(prompt, DB_PATH, OUTPUTS_DIR)
        assert res["matched"] is True, f"Prompt failed to match: {prompt}"
        assert res["sql_or_source"] is not None

    empty_res = answer_question("", DB_PATH, OUTPUTS_DIR)
    assert empty_res["matched"] is False
    unk_res = answer_question("What is the weather on Mars tomorrow?", DB_PATH, OUTPUTS_DIR)
    assert unk_res["matched"] is False
