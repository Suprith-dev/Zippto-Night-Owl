"""Bonus 2 — Four-week night demand forecast using simple, transparent time-series models.

With only 8 post-launch weeks (Weeks 9-16), complex ML risks overfitting.
We compare:
1. Naive last-week forecast
2. Ordinary least squares linear trend
3. Moving average (3-week window)

Models are evaluated via chronological holdout (never random splits):
- Primary holdout: train on W9-W14 (6 weeks), validate on W15-W16 (2 weeks)
- One-step expanding-window check (W9-W11 -> W12 ... W9-W15 -> W16)

Uncertainty bands represent honest residual-based heuristic ranges, NOT calibrated 95%
prediction intervals given the very short 8-week sample.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipeline import OUTPUTS_DIR


def _mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def _mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    mask = y_true != 0
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100.0)


def _rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def _predict_naive(y_train: np.ndarray, horizon: int) -> np.ndarray:
    return np.repeat(float(y_train[-1]), horizon)


def _predict_linear(x_train: np.ndarray, y_train: np.ndarray, x_future: np.ndarray) -> np.ndarray:
    slope, intercept = np.polyfit(x_train, y_train, 1)
    return slope * x_future + intercept


def _predict_ma3(y_train: np.ndarray, horizon: int) -> np.ndarray:
    window = min(3, len(y_train))
    return np.repeat(float(np.mean(y_train[-window:])), horizon)


def run_forecast(
    delivered: pd.DataFrame,
    horizon: int = 4,
    outputs_dir: Path = OUTPUTS_DIR,
) -> dict[str, Any]:
    """Evaluate simple models chronologically and generate a 4-week night order forecast."""
    post_night = delivered.loc[delivered["is_post_launch"] & delivered["is_night"]]
    hist = (
        post_night.groupby("week_num", as_index=False)
        .agg(
            night_orders=("order_id", "size"),
            night_gmv=("gmv", "sum"),
            night_var_cm=("variable_contribution", "sum"),
            night_cm=("contribution_margin", "sum"),
        )
        .sort_values("week_num")
        .reset_index(drop=True)
    )

    x_all = hist["week_num"].to_numpy(dtype=float)
    y_all = hist["night_orders"].to_numpy(dtype=float)

    # Chronological holdout: train W9-W14 (first 6 weeks), validate W15-W16 (last 2 weeks)
    n_train = max(len(y_all) - 2, 3)
    x_tr, x_va = x_all[:n_train], x_all[n_train:]
    y_tr, y_va = y_all[:n_train], y_all[n_train:]

    model_preds = {
        "Naive (Last Week)": _predict_naive(y_tr, len(y_va)),
        "Linear Trend": _predict_linear(x_tr, y_tr, x_va),
        "3-Week Moving Average": _predict_ma3(y_tr, len(y_va)),
    }

    eval_rows = []
    for name, preds in model_preds.items():
        # Also compute expanding-window 1-step-ahead MAE over last 4 weeks
        ew_errs = []
        for split in range(4, len(y_all)):
            if name == "Naive (Last Week)":
                p1 = _predict_naive(y_all[:split], 1)[0]
            elif name == "Linear Trend":
                p1 = _predict_linear(x_all[:split], y_all[:split], np.array([x_all[split]]))[0]
            else:
                p1 = _predict_ma3(y_all[:split], 1)[0]
            ew_errs.append(abs(y_all[split] - p1))

        eval_rows.append(
            {
                "model": name,
                "holdout_mae": round(_mae(y_va, preds), 2),
                "holdout_mape_pct": round(_mape(y_va, preds), 2),
                "holdout_rmse": round(_rmse(y_va, preds), 2),
                "expanding_1step_mae": round(float(np.mean(ew_errs)), 2) if ew_errs else np.nan,
            }
        )

    eval_df = pd.DataFrame(eval_rows).sort_values(["holdout_mae", "expanding_1step_mae"]).reset_index(drop=True)
    best_model = str(eval_df.iloc[0]["model"])

    # Refit best model on all 8 weeks
    last_week = int(x_all[-1])
    x_fut = np.arange(last_week + 1, last_week + 1 + horizon, dtype=float)
    if best_model == "Naive (Last Week)":
        fut_pred = _predict_naive(y_all, horizon)
        fit_vals = np.concatenate([[y_all[0]], y_all[:-1]])
    elif best_model == "Linear Trend":
        slope, intercept = np.polyfit(x_all, y_all, 1)
        fut_pred = slope * x_fut + intercept
        fit_vals = slope * x_all + intercept
    else:
        fut_pred = _predict_ma3(y_all, horizon)
        fit_vals = pd.Series(y_all).rolling(3, min_periods=1).mean().shift(1).bfill().to_numpy()

    # Heuristic uncertainty band: max(in-sample residual std, holdout MAE) scaled mildly by horizon
    resid_std = float(np.std(y_all - fit_vals, ddof=1)) if len(y_all) > 2 else float(eval_df.iloc[0]["holdout_mae"])
    base_spread = max(resid_std, float(eval_df.iloc[0]["holdout_mae"]))

    hist_rows = []
    for _, r in hist.iterrows():
        hist_rows.append(
            {
                "week_num": int(r["week_num"]),
                "type": "Historical",
                "model": best_model,
                "night_orders": round(float(r["night_orders"]), 1),
                "range_low": None,
                "range_high": None,
            }
        )

    forecast_rows = []
    for step, (wk, pred) in enumerate(zip(x_fut, fut_pred), start=1):
        spread = base_spread * np.sqrt(step)
        forecast_rows.append(
            {
                "week_num": int(wk),
                "type": "Forecast",
                "model": best_model,
                "night_orders": round(float(pred), 1),
                "range_low": round(max(0.0, float(pred - 1.5 * spread)), 1),
                "range_high": round(float(pred + 1.5 * spread), 1),
            }
        )

    forecast_df = pd.DataFrame(hist_rows + forecast_rows)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    forecast_df.to_csv(outputs_dir / "forecast.csv", index=False)

    slope_all, _ = np.polyfit(x_all, y_all, 1)
    return {
        "history": hist,
        "evaluation": eval_df,
        "selected_model": best_model,
        "forecast_table": forecast_df,
        "future_only": pd.DataFrame(forecast_rows),
        "weekly_slope": round(float(slope_all), 2),
        "assumptions": [
            "Only 8 post-launch weeks (Weeks 9-16) exist; simple low-variance models outperform complex ML in small samples.",
            "Validation uses chronological holdout (train W9-W14, validate W15-W16) and expanding 1-step checks — never random splits.",
            "Shaded bands show heuristic ±1.5 × spread × sqrt(horizon) ranges based on residual volatility, NOT calibrated 95% prediction intervals.",
            "Forecast assumes current city footprint (16 night-enabled stores), pricing, promo structure, and 50/50 free-delivery split remain unchanged.",
        ],
    }
