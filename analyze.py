"""End-to-end reproducible runner: `python analyze.py`.

Runs the canonical data cleaning pipeline, SQLite build, all 12 SQL business questions,
M4 randomized experiment analysis, Bonus 1 daytime spillover, Bonus 2 4-week forecast,
and PDF report generation (CFO_Memo.pdf + Zippto_Night_Owl_Report.pdf).
"""

from __future__ import annotations

import time

from experiment import run_experiment_analysis
from forecasting import run_forecast
from pipeline import DB_PATH, OUTPUTS_DIR, run_pipeline
from queries import export_answers


def run_all(generate_pdfs: bool = True) -> dict:
    """Execute the full analytical pipeline and print a concise verification summary."""
    t0 = time.perf_counter()
    print("[1/5] Running canonical data cleaning & unit economics pipeline...")
    data = run_pipeline()

    print("[2/5] Executing all 12 official SQLite business questions...")
    answers_df, question_details = export_answers(DB_PATH, OUTPUTS_DIR)

    print("[3/5] Running M4 randomized experiment (ITT) & Bonus 1 spillover analysis...")
    exp_results = run_experiment_analysis(
        delivered=data["delivered"],
        experiment=data["experiment"],
        customers=data["customers"],
        outputs_dir=OUTPUTS_DIR,
    )

    print("[4/5] Running Bonus 2 four-week night demand forecast...")
    fc_results = run_forecast(data["delivered"], horizon=4, outputs_dir=OUTPUTS_DIR)

    if generate_pdfs:
        print("[5/5] Generating CFO_Memo.pdf (1 page) and Zippto_Night_Owl_Report.pdf...")
        from build_report import build_all_reports
        build_all_reports(data, answers_df, question_details, exp_results, fc_results, OUTPUTS_DIR)
    else:
        print("[5/5] Skipping PDF generation (generate_pdfs=False).")

    elapsed = time.perf_counter() - t0
    print(f"\nCompleted in {elapsed:.1f}s. Key outputs written to {OUTPUTS_DIR}/")
    print("\n--- OFFICIAL 12 ANSWERS ---")
    for _, row in answers_df.iterrows():
        print(f"  {row['q_num']}: {row['answer']}")

    print("\n--- EXPERIMENT (ITT, 42,000 USERS) ---")
    print(
        exp_results["effects"][
            ["metric", "treatment", "control", "abs_diff", "pct_lift", "p_value", "significant"]
        ].to_string(index=False)
    )
    print("\nNovelty check:", exp_results["novelty_summary"])
    print("\nForecast evaluation:")
    print(fc_results["evaluation"].to_string(index=False))
    print("Selected model:", fc_results["selected_model"])
    print(fc_results["future_only"].to_string(index=False))

    return {
        "data": data,
        "answers": answers_df,
        "question_details": question_details,
        "experiment": exp_results,
        "forecast": fc_results,
    }


if __name__ == "__main__":
    run_all(generate_pdfs=True)
