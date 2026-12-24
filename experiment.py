"""M4 — Randomized experiment analysis (ITT) and Bonus 1 — Daytime spillover analysis.

All inference is performed at the user (randomization unit) level, including all 42,000
assigned customers (zero-order users included). Order-level ratios (AOV, CM/order) use
a cluster-robust delta method variance estimator at the customer level.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from pipeline import OUTPUTS_DIR

ALPHA = 0.05
Z_CRIT = float(stats.norm.ppf(1.0 - ALPHA / 2.0))


def _welch_diff(treat: np.ndarray, ctrl: np.ndarray) -> dict[str, float]:
    """Two-sample Welch t-test for difference in means (treat - ctrl)."""
    t = np.asarray(treat, dtype=float)
    c = np.asarray(ctrl, dtype=float)
    nt, nc = len(t), len(c)
    mt, mc = float(np.mean(t)), float(np.mean(c))
    vt, vc = float(np.var(t, ddof=1)), float(np.var(c, ddof=1))
    diff = mt - mc
    se = float(np.sqrt(vt / nt + vc / nc))
    if se == 0.0:
        return {
            "treatment": mt,
            "control": mc,
            "abs_diff": diff,
            "pct_lift": ((diff / mc) * 100.0) if mc != 0 else np.nan,
            "ci_low": diff,
            "ci_high": diff,
            "p_value": 1.0 if diff == 0 else 0.0,
            "se": 0.0,
        }
    t_stat = diff / se
    df_num = (vt / nt + vc / nc) ** 2
    df_den = ((vt / nt) ** 2) / max(nt - 1, 1) + ((vc / nc) ** 2) / max(nc - 1, 1)
    dof = df_num / df_den if df_den > 0 else nt + nc - 2
    t_crit = float(stats.t.ppf(1.0 - ALPHA / 2.0, dof))
    p_val = float(2.0 * stats.t.sf(abs(t_stat), dof))
    pct_lift = (diff / mc * 100.0) if mc != 0 else np.nan
    return {
        "treatment": mt,
        "control": mc,
        "abs_diff": diff,
        "pct_lift": pct_lift,
        "ci_low": diff - t_crit * se,
        "ci_high": diff + t_crit * se,
        "p_value": p_val,
        "se": se,
    }


def _two_prop_z(k_t: int, n_t: int, k_c: int, n_c: int) -> dict[str, float]:
    """Two-proportion z-test with unpooled Wald 95% CI."""
    p_t = k_t / n_t
    p_c = k_c / n_c
    diff = p_t - p_c
    p_pool = (k_t + k_c) / (n_t + n_c)
    se_pool = float(np.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n_t + 1.0 / n_c)))
    z_stat = diff / se_pool if se_pool > 0 else 0.0
    p_val = float(2.0 * stats.norm.sf(abs(z_stat)))
    se_wald = float(np.sqrt(p_t * (1.0 - p_t) / n_t + p_c * (1.0 - p_c) / n_c))
    return {
        "treatment": p_t,
        "control": p_c,
        "abs_diff": diff,
        "pct_lift": (diff / p_c * 100.0) if p_c != 0 else np.nan,
        "ci_low": diff - Z_CRIT * se_wald,
        "ci_high": diff + Z_CRIT * se_wald,
        "p_value": p_val,
        "se": se_wald,
    }


def _ratio_of_totals_delta(
    num_t: np.ndarray, den_t: np.ndarray, num_c: np.ndarray, den_c: np.ndarray
) -> dict[str, float]:
    """Cluster-robust delta-method inference for ratio of totals (e.g., AOV, CM/order).

    Each array element is one assigned user's total numerator (GMV or CM) and denominator
    (order count), which properly accounts for within-user correlation of repeated orders.
    """
    def _one_group(y: np.ndarray, x: np.ndarray) -> tuple[float, float]:
        y = np.asarray(y, dtype=float)
        x = np.asarray(x, dtype=float)
        n = len(y)
        mx = float(np.mean(x))
        my = float(np.mean(y))
        if mx == 0.0:
            return np.nan, 0.0
        r = my / mx
        resid = y - r * x
        var_r = float(np.var(resid, ddof=1)) / (n * mx * mx)
        return r, var_r

    rt, vt = _one_group(num_t, den_t)
    rc, vc = _one_group(num_c, den_c)
    diff = rt - rc
    se = float(np.sqrt(vt + vc))
    z_stat = diff / se if se > 0 else 0.0
    p_val = float(2.0 * stats.norm.sf(abs(z_stat)))
    return {
        "treatment": rt,
        "control": rc,
        "abs_diff": diff,
        "pct_lift": (diff / rc * 100.0) if rc != 0 and pd.notna(rc) else np.nan,
        "ci_low": diff - Z_CRIT * se,
        "ci_high": diff + Z_CRIT * se,
        "p_value": p_val,
        "se": se,
    }


def _smd(treat: np.ndarray, ctrl: np.ndarray) -> float:
    """Standardized Mean Difference (Cohen's d / pooled SD)."""
    mt, mc = float(np.mean(treat)), float(np.mean(ctrl))
    vt, vc = float(np.var(treat, ddof=1)), float(np.var(ctrl, ddof=1))
    pooled = float(np.sqrt((vt + vc) / 2.0))
    return (mt - mc) / pooled if pooled > 0 else 0.0


def build_user_panel(
    delivered: pd.DataFrame,
    experiment: pd.DataFrame,
    customers: pd.DataFrame,
) -> pd.DataFrame:
    """Construct an intent-to-treat panel of ALL assigned users (incl. zero-order users)."""
    panel = experiment[["customer_id", "experiment_group", "assigned_at"]].merge(
        customers[["customer_id", "city", "signup_date"]], on="customer_id", how="left"
    )

    pre = delivered.loc[~delivered["is_post_launch"]]
    post_night = delivered.loc[delivered["is_post_launch"] & delivered["is_night"]]
    post_day = delivered.loc[delivered["is_post_launch"] & (~delivered["is_night"])]

    pre_agg = (
        pre.groupby("customer_id", as_index=False)
        .agg(pre_orders=("order_id", "size"), pre_gmv=("gmv", "sum"), pre_net_gmv=("net_gmv", "sum"))
    )
    pn_agg = (
        post_night.groupby("customer_id", as_index=False)
        .agg(
            night_orders=("order_id", "size"),
            night_gmv=("gmv", "sum"),
            night_net_gmv=("net_gmv", "sum"),
            night_delivery_fee=("delivery_fee", "sum"),
            night_var_cm=("variable_contribution", "sum"),
            night_cm=("contribution_margin", "sum"),
            night_refunds=("refund_amount", "sum"),
        )
    )
    pd_agg = (
        post_day.groupby("customer_id", as_index=False)
        .agg(
            day_orders=("order_id", "size"),
            day_gmv=("gmv", "sum"),
            day_net_gmv=("net_gmv", "sum"),
            day_var_cm=("variable_contribution", "sum"),
        )
    )

    panel = panel.merge(pre_agg, on="customer_id", how="left")
    panel = panel.merge(pn_agg, on="customer_id", how="left")
    panel = panel.merge(pd_agg, on="customer_id", how="left")

    num_cols = [
        "pre_orders", "pre_gmv", "pre_net_gmv",
        "night_orders", "night_gmv", "night_net_gmv", "night_delivery_fee",
        "night_var_cm", "night_cm", "night_refunds",
        "day_orders", "day_gmv", "day_net_gmv", "day_var_cm",
    ]
    for col in num_cols:
        panel[col] = panel[col].fillna(0.0)
    panel["night_converted"] = (panel["night_orders"] >= 1).astype(int)
    panel["night_repeat"] = (panel["night_orders"] >= 2).astype(int)
    return panel


def run_randomization_checks(
    panel: pd.DataFrame, customers: pd.DataFrame, experiment: pd.DataFrame
) -> dict[str, Any]:
    """Validate SRM, assignment coverage, city balance, and pre-launch covariate balance."""
    t_df = panel.loc[panel["experiment_group"] == "free_delivery"]
    c_df = panel.loc[panel["experiment_group"] == "control"]
    nt, nc = len(t_df), len(c_df)
    total = nt + nc

    chi2_srm, p_srm = stats.chisquare([nt, nc], f_exp=[total / 2.0, total / 2.0])

    # City balance chi-square
    city_ct = pd.crosstab(panel["city"], panel["experiment_group"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(city_ct)
    city_share = city_ct.div(city_ct.sum(axis=0), axis=1) * 100.0
    city_balance_rows = []
    for city in sorted(city_ct.index.tolist()):
        city_balance_rows.append(
            {
                "city": city,
                "free_delivery_n": int(city_ct.loc[city, "free_delivery"]),
                "control_n": int(city_ct.loc[city, "control"]),
                "free_delivery_pct": round(float(city_share.loc[city, "free_delivery"]), 2),
                "control_pct": round(float(city_share.loc[city, "control"]), 2),
                "diff_pp": round(float(city_share.loc[city, "free_delivery"] - city_share.loc[city, "control"]), 2),
            }
        )

    pre_ord = _welch_diff(t_df["pre_orders"].to_numpy(), c_df["pre_orders"].to_numpy())
    pre_gmv = _welch_diff(t_df["pre_gmv"].to_numpy(), c_df["pre_gmv"].to_numpy())

    balance_table = pd.DataFrame(
        [
            {
                "metric": "Pre-launch orders per user (Weeks 1-8)",
                "free_delivery": round(pre_ord["treatment"], 4),
                "control": round(pre_ord["control"], 4),
                "abs_diff": round(pre_ord["abs_diff"], 4),
                "smd": round(_smd(t_df["pre_orders"].to_numpy(), c_df["pre_orders"].to_numpy()), 4),
                "p_value": round(pre_ord["p_value"], 4),
                "status": "Balanced" if pre_ord["p_value"] >= 0.05 else "Check",
            },
            {
                "metric": "Pre-launch GMV per user (INR, Weeks 1-8)",
                "free_delivery": round(pre_gmv["treatment"], 2),
                "control": round(pre_gmv["control"], 2),
                "abs_diff": round(pre_gmv["abs_diff"], 2),
                "smd": round(_smd(t_df["pre_gmv"].to_numpy(), c_df["pre_gmv"].to_numpy()), 4),
                "p_value": round(pre_gmv["p_value"], 4),
                "status": "Balanced" if pre_gmv["p_value"] >= 0.05 else "Check",
            },
        ]
    )

    return {
        "n_treatment": nt,
        "n_control": nc,
        "total_assigned": total,
        "treatment_share_pct": round(nt / total * 100.0, 3),
        "coverage_pct": round(experiment["customer_id"].nunique() / customers["customer_id"].nunique() * 100.0, 2),
        "srm_chi2": round(float(chi2_srm), 4),
        "srm_p_value": round(float(p_srm), 4),
        "srm_pass": bool(p_srm >= 0.01),
        "city_chi2": round(float(chi2_city), 4),
        "city_p_value": round(float(p_city), 4),
        "city_balance": pd.DataFrame(city_balance_rows),
        "pre_launch_balance": balance_table,
        "caveat": (
            "Passing SRM and baseline balance tests shows no evidence of broken assignment, "
            "but does not prove randomization was perfect against unobserved confounders or "
            "implementation bugs."
        ),
    }


def compute_treatment_effects(panel: pd.DataFrame) -> pd.DataFrame:
    """Compute ITT treatment effects (free_delivery vs control) with user-level inference."""
    t_df = panel.loc[panel["experiment_group"] == "free_delivery"]
    c_df = panel.loc[panel["experiment_group"] == "control"]
    nt, nc = len(t_df), len(c_df)

    specs = [
        (
            "Night Conversion (>=1 night order)",
            "proportion",
            _two_prop_z(int(t_df["night_converted"].sum()), nt, int(c_df["night_converted"].sum()), nc),
            "Two-proportion z-test (assigned user = unit). Proxy because session/checkout data is unavailable.",
        ),
        (
            "Night Orders per Assigned User",
            "orders/user",
            _welch_diff(t_df["night_orders"].to_numpy(), c_df["night_orders"].to_numpy()),
            "Welch two-sample t-test across all 42,000 assigned users (ITT).",
        ),
        (
            "Night AOV (INR, Gross GMV per Order)",
            "INR/order",
            _ratio_of_totals_delta(
                t_df["night_gmv"].to_numpy(),
                t_df["night_orders"].to_numpy(),
                c_df["night_gmv"].to_numpy(),
                c_df["night_orders"].to_numpy(),
            ),
            "Customer-clustered ratio-of-totals delta method (accounts for repeat orders per customer).",
        ),
        (
            "Night Variable Contribution per Assigned User (INR)",
            "INR/user",
            _welch_diff(t_df["night_var_cm"].to_numpy(), c_df["night_var_cm"].to_numpy()),
            "Welch t-test (ITT). Primary causal profit test because night store fixed cost is shared infrastructure.",
        ),
        (
            "Night Contribution Margin per Assigned User (INR)",
            "INR/user",
            _welch_diff(t_df["night_cm"].to_numpy(), c_df["night_cm"].to_numpy()),
            "Welch t-test (ITT) after allocating active store-night fixed cost per order.",
        ),
        (
            "Night Contribution Margin per Order (INR)",
            "INR/order",
            _ratio_of_totals_delta(
                t_df["night_cm"].to_numpy(),
                t_df["night_orders"].to_numpy(),
                c_df["night_cm"].to_numpy(),
                c_df["night_orders"].to_numpy(),
            ),
            "Customer-clustered ratio-of-totals delta method (accounts for repeat orders per customer).",
        ),
        (
            "Daytime Orders per Assigned User (Post-Launch)",
            "orders/user",
            _welch_diff(t_df["day_orders"].to_numpy(), c_df["day_orders"].to_numpy()),
            "Welch t-test (ITT). Causal test of whether free night delivery spills over to daytime ordering.",
        ),
    ]

    rows = []
    for metric, unit, res, method in specs:
        sig = res["p_value"] < ALPHA
        if "Conversion" in metric:
            interp = (
                f"Statistically significant {'increase' if res['abs_diff']>0 else 'decrease'} "
                f"of {res['abs_diff']*100:+.2f} pp ({res['pct_lift']:+.2f}% relative lift)."
                if sig
                else "Not statistically significant at alpha = 0.05."
            )
        elif "Variable Contribution" in metric or "Contribution Margin" in metric:
            interp = (
                f"Statistically significant {'gain' if res['abs_diff']>0 else 'loss'} of "
                f"INR {res['abs_diff']:+.2f} per {unit.split('/')[-1]}. "
                "Statistical significance does not imply commercial profitability."
                if sig
                else "No statistically significant profit impact at alpha = 0.05."
            )
        elif "Daytime" in metric:
            interp = (
                f"Statistically significant spillover of {res['abs_diff']:+.4f} day orders/user."
                if sig
                else "No statistically significant causal spillover to daytime order frequency (p >= 0.05)."
            )
        else:
            interp = (
                f"Statistically significant difference of {res['abs_diff']:+.4f} ({res['pct_lift']:+.2f}% lift)."
                if sig
                else "No statistically significant difference at alpha = 0.05."
            )
        rows.append(
            {
                "metric": metric,
                "unit": unit,
                "treatment": round(res["treatment"], 6),
                "control": round(res["control"], 6),
                "abs_diff": round(res["abs_diff"], 6),
                "pct_lift": round(res["pct_lift"], 4) if (pd.notna(res["pct_lift"]) and res["control"] > 0) else None,
                "ci_low": round(res["ci_low"], 6),
                "ci_high": round(res["ci_high"], 6),
                "p_value": float(res["p_value"]),
                "significant": bool(sig),
                "method": method,
                "interpretation": interp,
            }
        )
    return pd.DataFrame(rows)


def compute_weekly_novelty(
    delivered: pd.DataFrame, experiment: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Calculate weekly ITT night order frequency treatment effects across weeks 9-16."""
    post_night = delivered.loc[delivered["is_post_launch"] & delivered["is_night"]]
    weeks = sorted(post_night["week_num"].unique().tolist())

    users = experiment[["customer_id", "experiment_group"]].copy()
    t_ids = users.loc[users["experiment_group"] == "free_delivery", "customer_id"].values
    c_ids = users.loc[users["experiment_group"] == "control", "customer_id"].values
    nt, nc = len(t_ids), len(c_ids)

    weekly_rows = []
    early_t = np.zeros(nt)
    early_c = np.zeros(nc)
    late_t = np.zeros(nt)
    late_c = np.zeros(nc)

    for w in weeks:
        w_counts = post_night.loc[post_night["week_num"] == w].groupby("customer_id").size()
        wt = w_counts.reindex(t_ids, fill_value=0).to_numpy(dtype=float)
        wc = w_counts.reindex(c_ids, fill_value=0).to_numpy(dtype=float)
        res = _welch_diff(wt, wc)
        if w <= 12:
            early_t += wt
            early_c += wc
        else:
            late_t += wt
            late_c += wc

        weekly_rows.append(
            {
                "week_num": int(w),
                "phase": "Early (W9-W12)" if w <= 12 else "Late (W13-W16)",
                "treatment_orders_per_user": round(res["treatment"], 5),
                "control_orders_per_user": round(res["control"], 5),
                "abs_diff": round(res["abs_diff"], 5),
                "pct_lift": round(res["pct_lift"], 2),
                "ci_low": round(res["ci_low"], 5),
                "ci_high": round(res["ci_high"], 5),
                "p_value": float(res["p_value"]),
                "treatment_orders": int(wt.sum()),
                "control_orders": int(wc.sum()),
            }
        )

    weekly_df = pd.DataFrame(weekly_rows)
    early_res = _welch_diff(early_t, early_c)
    late_res = _welch_diff(late_t, late_c)
    diff_in_diff = _welch_diff(late_t - early_t, late_c - early_c)

    # Linear trend test on weekly % lift / abs_diff across weeks 9-16
    slope, intercept, r_val, slope_p, _ = stats.linregress(
        weekly_df["week_num"].to_numpy(dtype=float),
        weekly_df["abs_diff"].to_numpy(dtype=float),
    )

    fading_summary = {
        "early_weeks": "W9-W12",
        "late_weeks": "W13-W16",
        "early_lift_pct": round(early_res["pct_lift"], 2),
        "late_lift_pct": round(late_res["pct_lift"], 2),
        "early_abs_diff": round(early_res["abs_diff"], 4),
        "late_abs_diff": round(late_res["abs_diff"], 4),
        "late_minus_early_diff": round(diff_in_diff["abs_diff"], 4),
        "late_minus_early_ci_low": round(diff_in_diff["ci_low"], 4),
        "late_minus_early_ci_high": round(diff_in_diff["ci_high"], 4),
        "late_minus_early_p": float(diff_in_diff["p_value"]),
        "weekly_diff_slope": round(float(slope), 5),
        "weekly_diff_slope_p": round(float(slope_p), 4),
        "shows_significant_fade": bool(diff_in_diff["p_value"] < 0.05 and diff_in_diff["abs_diff"] < 0),
    }
    return weekly_df, fading_summary


def compute_daytime_spillover(panel: pd.DataFrame) -> dict[str, Any]:
    """Bonus 1 — Compare descriptive association vs causal ITT effect on daytime orders."""
    night_users = panel.loc[panel["night_orders"] >= 1]
    non_night_users = panel.loc[panel["night_orders"] == 0]

    pre_diff = _welch_diff(night_users["pre_orders"].to_numpy(), non_night_users["pre_orders"].to_numpy())
    post_diff = _welch_diff(night_users["day_orders"].to_numpy(), non_night_users["day_orders"].to_numpy())
    change_night = night_users["day_orders"].to_numpy() - night_users["pre_orders"].to_numpy()
    change_non = non_night_users["day_orders"].to_numpy() - non_night_users["pre_orders"].to_numpy()
    did_obs = _welch_diff(change_night, change_non)

    # Causal check from randomized experiment
    t_df = panel.loc[panel["experiment_group"] == "free_delivery"]
    c_df = panel.loc[panel["experiment_group"] == "control"]
    causal_day = _welch_diff(t_df["day_orders"].to_numpy(), c_df["day_orders"].to_numpy())
    causal_day_did = _welch_diff(
        (t_df["day_orders"] - t_df["pre_orders"]).to_numpy(),
        (c_df["day_orders"] - c_df["pre_orders"]).to_numpy(),
    )

    comparison = pd.DataFrame(
        [
            {
                "population": "Night Users (>=1 post-launch night order)",
                "users": len(night_users),
                "pre_launch_day_orders_per_user": round(float(night_users["pre_orders"].mean()), 4),
                "post_launch_day_orders_per_user": round(float(night_users["day_orders"].mean()), 4),
                "change_post_minus_pre": round(float(change_night.mean()), 4),
                "post_launch_day_gmv_per_user": round(float(night_users["day_gmv"].mean()), 2),
            },
            {
                "population": "Non-Night Users (0 post-launch night orders)",
                "users": len(non_night_users),
                "pre_launch_day_orders_per_user": round(float(non_night_users["pre_orders"].mean()), 4),
                "post_launch_day_orders_per_user": round(float(non_night_users["day_orders"].mean()), 4),
                "change_post_minus_pre": round(float(change_non.mean()), 4),
                "post_launch_day_gmv_per_user": round(float(non_night_users["day_gmv"].mean()), 2),
            },
        ]
    )

    return {
        "comparison_table": comparison,
        "observational_pre_diff": pre_diff,
        "observational_post_diff": post_diff,
        "observational_did": did_obs,
        "causal_itt_day_orders": causal_day,
        "causal_itt_day_did": causal_day_did,
    }


def run_experiment_analysis(
    delivered: pd.DataFrame,
    experiment: pd.DataFrame,
    customers: pd.DataFrame,
    outputs_dir: Path = OUTPUTS_DIR,
) -> dict[str, Any]:
    """Run full M4 + Bonus 1 experiment suite and export CSV outputs."""
    panel = build_user_panel(delivered, experiment, customers)
    randomization = run_randomization_checks(panel, customers, experiment)
    effects_df = compute_treatment_effects(panel)
    weekly_df, novelty_summary = compute_weekly_novelty(delivered, experiment)
    spillover = compute_daytime_spillover(panel)

    outputs_dir.mkdir(parents=True, exist_ok=True)
    effects_df.to_csv(outputs_dir / "experiment.csv", index=False)
    weekly_df.to_csv(outputs_dir / "weekly_experiment.csv", index=False)

    return {
        "panel": panel,
        "randomization": randomization,
        "effects": effects_df,
        "weekly": weekly_df,
        "novelty_summary": novelty_summary,
        "spillover": spillover,
        "limitations": [
            "Non-compliance: zero observed non-compliance in this dataset (100% of free_delivery night orders paid INR 0 and 100% of control paid INR 25), though future promo rollouts could differ.",
            "Logging quality: no app session/impression logs exist, so conversion is defined as >=1 delivered night order per assigned user.",
            "Capacity interference (SUTVA): free-delivery demand may compete for the same riders and dark-store pickers used by control customers, slightly dampening control on-time rates or inflating demand gap.",
            "Limited horizon: only 8 post-launch weeks (Weeks 9-16) are observed, which cannot rule out longer-term habit decay, churn, or seasonal swings.",
        ],
    }
