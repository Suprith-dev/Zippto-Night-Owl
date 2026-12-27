"""Zippto Night Owl — Profitability & Growth Intelligence Dashboard.

Run locally with:
    streamlit run app.py
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ask_data import SUGGESTED_QUESTIONS, answer_question
from build_report import _compute_city_counterfactuals, build_all_reports
from experiment import run_experiment_analysis
from forecasting import run_forecast
from pipeline import DB_PATH, OUTPUTS_DIR, run_pipeline
from queries import export_answers

PROJECT_ROOT = Path(__file__).resolve().parent

# Consistent executive color palette
NAVY = "#152936"
NAVY_MID = "#284753"
INDIGO = "#177D78"
INDIGO_SOFT = "#7CB7A9"
SLATE = "#8294A0"
SLATE_LIGHT = "#DCE3E7"
EMERALD = "#13785E"
RED = "#B34048"
AMBER = "#B47C35"
BG_PAGE = "#F3F6F6"

PAGES = [
    "Executive Overview",
    "Profitability & Unit Economics",
    "Experiment Intelligence",
    "Growth & Retention",
    "Demand Forecast",
    "Data Quality",
    "Business Question Explorer",
    "Ask the Data",
    "CFO Decision Center",
]

st.set_page_config(
    page_title="Zippto Night Owl — Profitability & Growth Intelligence",
    page_icon="Z",
    layout="wide",
    initial_sidebar_state="expanded",
)


def inject_styles() -> None:
    """Use the same restrained visual language on all pages."""
    css = (PROJECT_ROOT / "dashboard_style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def page_heading(title: str, scope: str) -> None:
    st.title(title)
    st.markdown(f'<div class="scope-badge">{scope}</div>', unsafe_allow_html=True)


def kpi_card(label: str, value: str, sub: str = "", tone: str = "neutral") -> str:
    cls = f"kpi-value {tone}" if tone in {"pos", "neg", "accent"} else "kpi-value"
    sub_html = f'<div class="kpi-delta">{sub}</div>' if sub else ""
    return f'<div class="kpi-card"><div class="kpi-label">{label}</div><div class="{cls}">{value}</div>{sub_html}</div>'


def plotly_layout(fig: go.Figure, title: str = "", y_title: str = "", height: int = 340) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=NAVY), x=0.04, y=.96),
        height=height,
        margin=dict(l=54, r=32, t=66 if title else 35, b=46),
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font=dict(family="Arial, sans-serif", size=12, color=NAVY),
        yaxis_title=y_title,
        xaxis=dict(gridcolor="#F0F3F4", linecolor="#DCE3E7", automargin=True),
        yaxis=dict(gridcolor="#E9EEF0", linecolor="#DCE3E7", automargin=True,
                   zeroline=True, zerolinecolor="#ABB9BD"),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0,
                    font=dict(size=10)),
        hoverlabel=dict(bgcolor="#FFFFFF", font_color=NAVY),
    )
    # Labels outside bars can otherwise be clipped at axis boundaries.
    fig.update_traces(cliponaxis=False, selector=dict(type="bar"))
    return fig


CACHE_BUNDLE_PATH = PROJECT_ROOT / "data" / "processed" / "dashboard_bundle.pkl"
OPERATING_PAGES = frozenset({
    "Executive Overview", "Profitability & Unit Economics", "Growth & Retention",
})


def _cache_is_fresh() -> bool:
    """Return True if the precomputed dashboard bundle exists and is newer than key inputs."""
    if not (CACHE_BUNDLE_PATH.exists() and DB_PATH.exists()):
        return False
    cache_mtime = CACHE_BUNDLE_PATH.stat().st_mtime
    check_paths = [
        DB_PATH,
        PROJECT_ROOT / "data" / "raw" / "orders.csv",
        PROJECT_ROOT / "data" / "raw" / "cost_sheet.json",
        OUTPUTS_DIR / "data_quality.json",
        OUTPUTS_DIR / "unit_economics.csv",
        OUTPUTS_DIR / "CFO_Memo.pdf",
        OUTPUTS_DIR / "Zippto_Night_Owl_Report.pdf",
    ]
    return all(not p.exists() or p.stat().st_mtime <= cache_mtime for p in check_paths)


def _compact_delivered(delivered: pd.DataFrame) -> pd.DataFrame:
    """Keep only post-launch fields needed by interactive dashboard pages."""
    keep_cols = [
        "order_id", "customer_id", "store_id", "city", "hour", "hour_band", "time_band",
        "week_num", "experiment_group", "is_post_launch", "is_night", "is_on_time",
        "gmv", "net_gmv", "discount", "delivery_fee", "goods_margin_refund_adj",
        "net_revenue", "rider_cost", "packaging_cost", "variable_contribution",
        "allocated_night_store_cost",
    ]
    compact = delivered.loc[delivered["is_post_launch"], keep_cols].copy()
    for col in ["order_id", "customer_id", "store_id", "city", "hour_band", "time_band", "experiment_group"]:
        compact[col] = compact[col].astype("string[pyarrow]")
    return compact


@st.cache_resource(show_spinner="Loading dashboard data…")
def load_all_data() -> dict[str, Any]:
    """Load precomputed dashboard bundle (<1s) or rebuild via pipeline when missing/stale."""
    if _cache_is_fresh():
        try:
            with open(CACHE_BUNDLE_PATH, "rb") as fh:
                bundle = pickle.load(fh)
            if isinstance(bundle, dict) and {"data", "answers", "question_details", "experiment", "forecast"} <= bundle.keys():
                return bundle
        except Exception:
            pass  # Fall through cleanly to rebuild

    data = run_pipeline()
    answers_df, question_details = export_answers(DB_PATH, OUTPUTS_DIR)
    exp_results = run_experiment_analysis(
        delivered=data["delivered"],
        experiment=data["experiment"],
        customers=data["customers"],
        outputs_dir=OUTPUTS_DIR,
    )
    fc_results = run_forecast(data["delivered"], horizon=4, outputs_dir=OUTPUTS_DIR)
    memo_path = OUTPUTS_DIR / "CFO_Memo.pdf"
    report_path = OUTPUTS_DIR / "Zippto_Night_Owl_Report.pdf"
    if not memo_path.exists() or not report_path.exists():
        build_all_reports(data, answers_df, question_details, exp_results, fc_results, OUTPUTS_DIR)

    compact_data = {
        "delivered": _compact_delivered(data["delivered"]),
        **{k: data[k] for k in ("stores", "cost_sheet", "audit", "unit_economics", "store_night_calendar")},
    }
    bundle = {
        "data": compact_data,
        "answers": answers_df,
        "question_details": question_details,
        "experiment": exp_results,
        "forecast": fc_results,
    }
    try:
        CACHE_BUNDLE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CACHE_BUNDLE_PATH, "wb") as fh:
            pickle.dump(bundle, fh, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass
    return bundle


def apply_filters(
    delivered: pd.DataFrame,
    calendar: pd.DataFrame,
    cities: Sequence[str],
    hour_bands: Sequence[str],
    week_range: tuple[int, int],
    exp_groups: Sequence[str],
    stores_sel: Sequence[str],
    post_launch_only: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Filter operational orders and matching scheduled store-night calendar safely.

    Fixed store-night costs are NOT duplicated or distorted when filtering by experiment
    group: when a subset of experiment groups is selected, fixed cost is noted as
    shared store infrastructure and NOT re-counted twice.
    """
    df = delivered.loc[delivered["is_post_launch"].astype(bool)] if post_launch_only else delivered
    df = df.loc[
        df["city"].isin(cities)
        & df["hour_band"].isin(hour_bands)
        & df["week_num"].between(week_range[0], week_range[1])
        & df["experiment_group"].isin(exp_groups)
        & df["store_id"].isin(stores_sel)
    ]

    # Calendar applies only to night-enabled store-nights when night band is selected
    include_night = "Night (00-04)" in hour_bands
    cal = calendar.loc[
        calendar["city"].isin(cities)
        & calendar["store_id"].isin(stores_sel)
        & calendar["week_num"].between(week_range[0], week_range[1])
    ].copy() if include_night else calendar.iloc[0:0].copy()

    # Allocate active fixed costs by actual order shares in a single-group view.
    is_partial_group = len(exp_groups) == 1
    fixed_cost_total = float(cal["scheduled_cost"].sum()) if include_night else 0.0
    if not exp_groups:
        fixed_cost_eff = 0.0
    elif is_partial_group and include_night:
        # Use order-level allocated fixed cost share so partial-group views stay additive!
        fixed_cost_eff = float(df.loc[df["is_night"].astype(bool), "allocated_night_store_cost"].sum())
    else:
        fixed_cost_eff = fixed_cost_total
    return df, cal, fixed_cost_eff


def _empty_state(msg: str = "No records match the current filter selection. Broaden one or more sidebar filters.") -> None:
    st.markdown(f'<div class="callout warn">{msg}</div>', unsafe_allow_html=True)


@st.cache_resource(max_entries=4, show_spinner=False)
def operating_scope(
    cities: tuple[str, ...],
    bands: tuple[str, ...],
    weeks: tuple[int, int],
    groups: tuple[str, ...],
    stores: tuple[str, ...],
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Share recent filter results across reruns and visitors. Views treat them as read-only."""
    data = load_all_data()["data"]
    return apply_filters(
        data["delivered"], data["store_night_calendar"], cities, bands,
        weeks, groups, stores, post_launch_only=False,
    )


def page_executive_overview(bundle: dict[str, Any], f_orders: pd.DataFrame, f_cal: pd.DataFrame, fixed_cost: float, partial_grp: bool) -> None:
    page_heading("Night delivery economics", "Executive overview · Post-launch operating period · 28 Sep–22 Nov 2026 (IST)")
    if partial_grp:
        st.caption("Group slice: only the selected users’ share of active store-night cost is allocated. Unallocated empty-night costs remain in the full ledger.")

    if len(f_orders) == 0:
        _empty_state()
        return

    n_ord = len(f_orders)
    gross_gmv = float(f_orders["gmv"].sum())
    net_gmv = float(f_orders["net_gmv"].sum())
    aov = gross_gmv / n_ord
    var_cm = float(f_orders["variable_contribution"].sum())
    total_cm = var_cm - fixed_cost
    cm_per_ord = total_cm / n_ord
    on_time = float(f_orders["is_on_time"].mean()) * 100.0

    night_sub = f_orders.loc[f_orders["is_night"]]
    if len(night_sub) > 0:
        cust_cnt = night_sub.groupby("customer_id").size()
        repeat_rate = float((cust_cnt >= 2).mean()) * 100.0
        repeat_txt = f"{repeat_rate:.1f}%"
        repeat_sub = f"{int((cust_cnt >= 2).sum()):,} of {len(cust_cnt):,} night users"
    else:
        repeat_txt = "—"
        repeat_sub = "No night orders in filter"

    # Decision brief deliberately uses full post-launch study; cards/plots below use filters.
    ue = bundle["data"]["unit_economics"]
    n_all = ue.loc[(ue.time_band == "Night") & (ue.city == "All Cities")].iloc[0]
    d_all = ue.loc[(ue.time_band == "Day") & (ue.city == "All Cities")].iloc[0]
    effects = bundle["experiment"]["effects"]
    fee = effects.loc[effects.metric.str.contains("Variable Contribution")].iloc[0]
    freq = effects.loc[effects.metric.str.contains("Night Orders per Assigned")].iloc[0]
    st.markdown(
        f'<div class="decision-brief"><div class="decision-metric">'
        f'<div class="decision-label">Night CM per order</div>'
        f'<div class="decision-value">₹{float(n_all.cm_per_order):,.2f}</div>'
        f'<div class="decision-detail">Day: ₹{float(d_all.cm_per_order):,.2f} / order</div></div>'
        f'<div class="decision-content"><div class="decision-scope">FULL POST-LAUNCH STUDY</div>'
        f'<div class="decision-title">Modify the offer. Protect unit economics.</div>'
        f'<p>Night operations lost ₹{abs(float(n_all.contribution_margin)):,.0f}. '
        f'Free delivery increased order frequency by {float(freq.pct_lift):.2f}% but reduced variable contribution by ₹{abs(float(fee.abs_diff)):.2f} per assigned user. '
        f'Test targeted pricing in Bengaluru and Mumbai; review low-density markets before scaling.</p></div></div>',
        unsafe_allow_html=True,
    )
    with st.expander("How to interpret the recommendation"):
        st.write("The decision brief is intentionally fixed to the complete randomized study; the operating metrics below respond to all filters. City actions are proposals to test, not guaranteed savings.")

    st.markdown('<div class="section-label">Selected operating scope</div>', unsafe_allow_html=True)
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.markdown(kpi_card("Delivered orders", f"{n_ord:,}", f"{len(night_sub):,} night · {len(night_sub)/n_ord*100:.1f}%"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Net GMV", f"₹{net_gmv/1e6:.2f}m", f"Gross ₹{gross_gmv/1e6:.2f}m"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Average order value", f"₹{aov:,.2f}", "Gross GMV per order"), unsafe_allow_html=True)
    c4.markdown(kpi_card("Contribution margin", f"₹{total_cm/1e6:.2f}m", f"₹{cm_per_ord:,.2f} / order", "pos" if total_cm >= 0 else "neg"), unsafe_allow_html=True)
    c5.markdown(kpi_card("Night repeat rate", repeat_txt, repeat_sub, "accent"), unsafe_allow_html=True)
    c6.markdown(kpi_card("On-time delivery", f"{on_time:.1f}%", "Within promised minutes"), unsafe_allow_html=True)
    st.markdown('<div class="section-label">Profitability by band and city</div>', unsafe_allow_html=True)
    col_a, col_b = st.columns(2)
    with col_a:
        # Night vs Day profitability
        band_df = f_orders.groupby("time_band", as_index=False).agg(orders=("order_id", "size"), var_cm=("variable_contribution", "sum"))
        band_df["fixed"] = np.where(band_df["time_band"] == "Night", fixed_cost, 0.0)
        band_df["cm"] = band_df["var_cm"] - band_df["fixed"]
        band_df["cm_per_order"] = band_df["cm"] / band_df["orders"]
        band_df["color"] = np.where(band_df["cm_per_order"] >= 0, EMERALD, RED)
        fig1 = go.Figure(go.Bar(
            x=band_df["time_band"], y=band_df["cm_per_order"],
            marker_color=band_df["color"],
            text=[f"₹{v:,.2f}" for v in band_df["cm_per_order"]],
            textposition="outside",
        ))
        plotly_layout(fig1, "Contribution per order · Day vs night", "INR / order", height=315)
        vals = band_df["cm_per_order"]
        pad = max(abs(vals).max(), 1) * .25
        fig1.update_yaxes(range=[min(0, vals.min()) - pad, max(0, vals.max()) + pad])
        fig1.update_traces(width=.47, textfont=dict(size=13))
        st.plotly_chart(fig1, width="stretch")

    with col_b:
        # City Night CM/order ranking
        if len(night_sub) > 0:
            cn = night_sub.groupby("city", as_index=False).agg(orders=("order_id", "size"), var_cm=("variable_contribution", "sum"))
            if partial_grp:
                cf_map = night_sub.groupby("city")["allocated_night_store_cost"].sum()
                cn["fixed"] = cn["city"].map(cf_map).fillna(0.0)
            else:
                cf_map = f_cal.groupby("city")["scheduled_cost"].sum()
                cn["fixed"] = cn["city"].map(cf_map).fillna(0.0)
            cn["cm_per_order"] = (cn["var_cm"] - cn["fixed"]) / cn["orders"]
            cn = cn.sort_values("cm_per_order", ascending=True)
            fig2 = go.Figure(go.Bar(
                x=cn["cm_per_order"], y=cn["city"], orientation="h",
                marker_color=[EMERALD if v >= 0 else RED for v in cn["cm_per_order"]],
                text=[f"₹{v:,.2f}" for v in cn["cm_per_order"]],
                textposition="outside",
            ))
            plotly_layout(fig2, "Night contribution per order · by city", height=315)
            cv = cn["cm_per_order"]
            pad = max(abs(cv).max(), 1) * .30
            fig2.update_xaxes(range=[min(0, cv.min()) - pad, max(0, cv.max()) + pad], title_text="INR / order")
            fig2.update_yaxes(title_text=None, automargin=True)
            fig2.update_layout(margin=dict(l=110,r=30,t=65,b=48))
            st.plotly_chart(fig2, width="stretch")
        else:
            st.info("Select the Night (00-04) hour band to view city night profitability ranking.")

    # Weekly demand trend
    wk = f_orders.groupby(["week_num", "time_band"], as_index=False).size().rename(columns={"size": "orders"})
    fig3 = px.line(
        wk, x="week_num", y="orders", color="time_band", markers=True,
        color_discrete_map={"Night": INDIGO, "Day": SLATE},
        labels={"week_num": "Week Number (IST)", "orders": "Delivered Orders", "time_band": "Time Band"},
    )
    plotly_layout(fig3, "Weekly delivered orders", "Orders", height=310)
    fig3.update_xaxes(dtick=1, title_text="Week of dataset (IST)")
    fig3.update_layout(legend=dict(orientation="h",y=1.02,x=1,xanchor="right",yanchor="bottom"))
    st.plotly_chart(fig3, width="stretch")


def page_profitability(bundle: dict[str, Any], f_orders: pd.DataFrame, f_cal: pd.DataFrame, fixed_cost: float, partial_grp: bool) -> None:
    page_heading("Unit economics", "Filtered operating orders · Scheduled night-store costs · INR")

    if len(f_orders) == 0:
        _empty_state()
        return

    night_sub = f_orders.loc[f_orders["is_night"]]
    if partial_grp:
        st.caption("Experiment-group slice: costs are the selected users’ allocated share. Market-level break-even is not calculated from one group alone.")
    col_l, col_r = st.columns([1.25, 1])

    with col_l:
        # Waterfall for Night (if available) else all filtered
        wf_src = night_sub if len(night_sub) > 0 else f_orders
        wf_label = "Night Orders" if len(night_sub) > 0 else "Filtered Orders"
        wf_fixed = fixed_cost if len(night_sub) > 0 else 0.0
        n_wf = len(wf_src)
        gm_rate = float(bundle["data"]["cost_sheet"]["gross_margin_on_goods"])
        goods_margin = float(wf_src["goods_margin_refund_adj"].sum()) / n_wf
        del_fee = float(wf_src["delivery_fee"].sum()) / n_wf
        rider = -float(wf_src["rider_cost"].sum()) / n_wf
        pkg = -float(wf_src["packaging_cost"].sum()) / n_wf
        store_f = -(wf_fixed / n_wf) if n_wf else 0.0
        net_cm = goods_margin + del_fee + rider + pkg + store_f

        fig_wf = go.Figure(go.Waterfall(
            orientation="v",
            measure=["relative", "relative", "relative", "relative", "relative", "total"],
            x=[f"Goods margin<br>({gm_rate*100:.0f}%)", "Delivery<br>fee", "Rider", "Packaging", "Night store<br>cost", "CM/order"],
            y=[goods_margin, del_fee, rider, pkg, store_f, 0],
            text=[f"₹{v:+.1f}" for v in [goods_margin, del_fee, rider, pkg, store_f, net_cm]],
            textposition="outside",
            increasing=dict(marker=dict(color=EMERALD)),
            decreasing=dict(marker=dict(color=RED)),
            totals=dict(marker=dict(color=INDIGO if net_cm >= 0 else "#991B1B")),
        ))
        plotly_layout(fig_wf, f"Margin bridge · {wf_label.lower()}", "INR / order", height=350)
        st.plotly_chart(fig_wf, width="stretch")

    with col_r:
        ue_full = bundle["data"]["unit_economics"]
        st.subheader("Full-study city comparison")
        compact = ue_full.loc[(ue_full.time_band.eq("Night")) & (ue_full.city.ne("All Cities")),
                               ["city", "orders", "var_cm_per_order", "cm_per_order"]].copy()
        compact = compact.sort_values("cm_per_order",ascending=False)
        st.dataframe(compact.rename(columns={"city":"City","orders":"Night orders",
            "var_cm_per_order":"Variable CM/order", "cm_per_order":"Full CM/order"}).round(2),
            hide_index=True,width="stretch")
        st.caption("Full post-launch scope · INR per order. Variable contribution excludes night store charges.")
        with st.expander("Official day/night summary and refund sensitivity"):
            st.dataframe(ue_full[["time_band","city","orders","aov","var_cm_per_order",
                "cm_per_order","cm_per_order_literal_gross","breakeven_orders_per_store_night"]].round(2),
                hide_index=True,width="stretch")
            st.write("Refund-adjusted goods margin is the primary interpretation. The literal gross-GMV sensitivity leaves night contribution negative.")
    # Hourly profitability & city break-even
    c1, c2 = st.columns(2)
    with c1:
        hr = f_orders.groupby("hour", as_index=False).agg(orders=("order_id", "size"), var_cm=("variable_contribution", "sum"))
        hr["var_cm_per_order"] = hr["var_cm"] / hr["orders"]
        hr["band"] = np.where(hr["hour"] < 4, "Night (00-04)", "Day")
        fig_hr = go.Figure(go.Bar(
            x=hr["hour"], y=hr["var_cm_per_order"],
            marker_color=[INDIGO if b == "Night (00-04)" else SLATE for b in hr["band"]],
            hovertemplate="Hour %{x}:00 IST<br>₹%{y:.2f}/order<extra></extra>",
        ))
        plotly_layout(fig_hr, "Variable contribution by hour", "INR / order · excludes fixed cost")
        fig_hr.update_xaxes(dtick=1, title_text="Hour of Day (IST)")
        st.plotly_chart(fig_hr, width="stretch")

    with c2:
        if len(night_sub) > 0 and len(f_cal) > 0 and not partial_grp:
            be_rows = []
            for city in sorted(night_sub["city"].unique()):
                sub_c = night_sub.loc[night_sub["city"] == city]
                cal_c = f_cal.loc[f_cal["city"] == city]
                if len(cal_c) == 0:
                    continue
                actual_sn = len(sub_c) / len(cal_c)
                vcm = float(sub_c["variable_contribution"].mean())
                f_sn = float(cal_c["scheduled_cost"].mean())
                be_sn = f_sn / vcm if vcm > 0 else np.nan
                be_rows.append({"city": city, "Actual Orders / SN": actual_sn, "Break-Even Orders / SN": be_sn})
            be_df = pd.DataFrame(be_rows)
            fig_be = go.Figure()
            fig_be.add_bar(name="Actual Orders / Store-Night", x=be_df["city"], y=be_df["Actual Orders / SN"], marker_color=INDIGO)
            fig_be.add_bar(name="Break-Even Orders / Store-Night", x=be_df["city"], y=be_df["Break-Even Orders / SN"], marker_color=AMBER)
            fig_be.update_layout(barmode="group")
            plotly_layout(fig_be, "Actual vs Break-Even Demand per Store-Night", "Orders / Store-Night")
            st.plotly_chart(fig_be, width="stretch")
        else:
            st.info("Choose Night and both experiment groups to compare observed market demand with full store-night break-even.")

    # Store-level drilldown
    if len(night_sub) > 0 and len(f_cal) > 0:
        st.subheader("Store-Level Night Profitability Drill-Down")
        st_agg = night_sub.groupby(["city", "store_id"], as_index=False).agg(
            orders=("order_id", "size"),
            aov=("gmv", "mean"),
            var_cm=("variable_contribution", "sum"),
            on_time_pct=("is_on_time", "mean"),
        )
        cal_st = f_cal.groupby(["city", "store_id"], as_index=False).agg(
            store_nights=("order_date", "size"),
            fixed_cost=("scheduled_cost", "sum"),
        )
        st_df = cal_st.merge(st_agg.drop(columns=["city"]), on="store_id", how="left")
        st_df["orders"] = st_df["orders"].fillna(0).astype(int)
        st_df["var_cm"] = st_df["var_cm"].fillna(0.0)
        if partial_grp:
            active_share = night_sub.groupby("store_id")["allocated_night_store_cost"].sum()
            st_df["fixed_cost"] = st_df["store_id"].map(active_share).fillna(0.0)
        st.caption("Fixed cost is allocated to the selected experiment group when filtered; otherwise all scheduled store-nights are charged.")
        st_df["ord_per_sn"] = st_df["orders"] / st_df["store_nights"].replace(0, np.nan)
        st_df["total_cm"] = st_df["var_cm"] - st_df["fixed_cost"]
        st_df["cm_per_order"] = np.where(st_df["orders"] > 0, st_df["total_cm"] / st_df["orders"], np.nan)
        st_df["on_time_pct"] = st_df["on_time_pct"] * 100.0
        st.dataframe(
            st_df.sort_values("cm_per_order", ascending=False)[["city", "store_id", "store_nights", "orders", "ord_per_sn", "aov", "on_time_pct", "fixed_cost", "total_cm", "cm_per_order"]]
            .style.format({"ord_per_sn": "{:.1f}", "aov": "₹{:.1f}", "on_time_pct": "{:.1f}%", "fixed_cost": "₹{:,.0f}", "total_cm": "₹{:,.0f}", "cm_per_order": "₹{:.2f}"}),
            hide_index=True,
            width="stretch",
        )

    st.subheader("Contribution by city and hour band")
    # Night is the only cost-bearing band, so join its scheduled city cost once.
    daypart = f_orders.groupby(["city","hour_band"], as_index=False).agg(
        orders=("order_id","size"), gross_gmv=("gmv","sum"), net_gmv=("net_gmv","sum"),
        net_revenue=("net_revenue","sum"), rider_cost=("rider_cost","sum"),
        packaging_cost=("packaging_cost","sum"), variable_cm=("variable_contribution","sum"),
        allocated_cost=("allocated_night_store_cost","sum"))
    if not partial_grp:
        city_fixed = f_cal.groupby("city")["scheduled_cost"].sum()
        night_mask = daypart.hour_band.eq("Night (00-04)")
        daypart.loc[night_mask,"allocated_cost"] = daypart.loc[night_mask,"city"].map(city_fixed).fillna(0)
        missing = city_fixed.index.difference(daypart.loc[night_mask,"city"])
        if len(missing):
            # Preserve a scheduled city-night cost even when selected demand is zero.
            extra = pd.DataFrame({"city":missing,"hour_band":"Night (00-04)","orders":0,
                                  "gross_gmv":0.0,"net_gmv":0.0,"net_revenue":0.0,
                                  "rider_cost":0.0,"packaging_cost":0.0,"variable_cm":0.0,
                                  "allocated_cost":city_fixed.loc[missing].to_numpy()})
            daypart = pd.concat([daypart,extra],ignore_index=True)
    daypart["contribution"] = daypart.variable_cm - daypart.allocated_cost
    daypart["cm_per_order"] = daypart.contribution / daypart.orders.replace(0,np.nan)
    st.dataframe(daypart.rename(columns={"allocated_cost":"night_store_cost"}).round(2), hide_index=True, width="stretch")
    st.caption("Includes the full scheduled cost for Night (00–04) on all-group views; one-group views use the actual allocated share. Zero-order entries retain cost and have no per-order denominator.")

    # Interactive Scenario Simulator
    st.markdown("---")
    st.subheader("Scenario calculator")
    st.markdown(
        '<div class="callout warn"><b>SIMULATION ONLY:</b> Full-city, eight-week scenario. Assumes demand, basket mix and variable cost inputs specified here; not a prediction or observed saving. Filters above do not apply.</div>',
        unsafe_allow_html=True,
    )
    sc1, sc2, sc3, sc4 = st.columns(4)
    sim_fee = sc1.slider("Simulated Delivery Fee (₹)", 0, 50, 25, step=5)
    sim_vol_mult = sc2.slider("Demand Volume Multiplier", 0.5, 2.0, 1.0, step=0.05)
    sim_store_cost = sc3.slider("Night Store Cost / Store-Night (₹)", 1000, 4000, 2300, step=100)
    sim_stores = sc4.slider("Active Night Stores per City", 1, 4, 4, step=1)

    night_full = bundle["data"]["delivered"].loc[lambda d: d["is_post_launch"] & d["is_night"]]
    gm_rate = float(bundle["data"]["cost_sheet"]["gross_margin_on_goods"])
    pkg_cost = float(bundle["data"]["cost_sheet"]["packaging_cost_per_order"])
    sim_rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        sub = night_full.loc[night_full["city"] == city]
        base_rev_no_fee = float((gm_rate * (sub["net_gmv"] - sub["discount"])).mean())
        base_rider = float(sub["rider_cost"].mean())
        sim_vcm = base_rev_no_fee + sim_fee - base_rider - pkg_cost
        sim_orders = len(sub) * sim_vol_mult
        sim_sn = sim_stores * 56
        sim_fixed = sim_sn * sim_store_cost
        sim_tot_cm = sim_orders * sim_vcm - sim_fixed
        sim_rows.append({
            "City": city,
            "Sim Orders (8w)": round(sim_orders),
            "Sim Ord / SN": round(sim_orders / sim_sn, 1),
            "Sim Var CM / Ord (₹)": round(sim_vcm, 2),
            "Sim BE Ord / SN": round(sim_store_cost / sim_vcm, 1) if sim_vcm > 0 else None,
            "Sim 8-Wk CM (₹)": round(sim_tot_cm, 0),
            "Sim CM / Ord (₹)": round(sim_tot_cm / sim_orders, 2) if sim_orders > 0 else None,
            "Viable?": "Yes" if sim_tot_cm >= 0 else "No",
        })
    st.dataframe(pd.DataFrame(sim_rows), hide_index=True, width="stretch")


def page_experiment(bundle: dict[str, Any]) -> None:
    page_heading("Free-delivery experiment", "Fixed study scope · Intent-to-treat · All assigned users, including non-buyers · Weeks 9–16")
    exp = bundle["experiment"]
    rnd = exp["randomization"]
    effects = exp["effects"]
    weekly = exp["weekly"]
    nov = exp["novelty_summary"]

    fq = effects.loc[effects.metric.str.contains("Night Orders per Assigned")].iloc[0]
    vc = effects.loc[effects.metric.str.contains("Variable Contribution")].iloc[0]
    cv = effects.loc[effects.metric.str.contains("Night Conversion")].iloc[0]
    aov = effects.loc[effects.metric.str.contains("Night AOV")].iloc[0]
    st.markdown('<div class="section-label">Primary commercial outcomes</div>',unsafe_allow_html=True)
    a,b,c,d = st.columns(4)
    a.markdown(kpi_card("Order frequency lift",f"{fq.pct_lift:+.2f}%",f"95% CI: {fq.ci_low:+.3f} to {fq.ci_high:+.3f} orders/user","pos"),unsafe_allow_html=True)
    b.markdown(kpi_card("Variable contribution / user",f"₹{vc.abs_diff:+.2f}",f"95% CI: ₹{vc.ci_low:+.2f} to ₹{vc.ci_high:+.2f}","neg"),unsafe_allow_html=True)
    c.markdown(kpi_card("Conversion difference",f"{100*cv.abs_diff:+.2f} pp",f"p = {cv.p_value:.3f} · inconclusive"),unsafe_allow_html=True)
    d.markdown(kpi_card("AOV difference",f"₹{aov.abs_diff:+.2f}",f"p = {aov.p_value:.3f} · inconclusive"),unsafe_allow_html=True)
    # Treatment effects
    st.subheader("Treatment effects · free delivery versus control")
    disp_ef = effects.copy()
    disp_ef.loc[disp_ef.metric.str.contains("Night Conversion"),"metric"] = "Night conversion (fraction of assigned users)"
    disp_ef["p_value_fmt"] = disp_ef["p_value"].apply(lambda p: f"{p:.2e}" if p < 0.001 else f"{p:.4f}")
    st.dataframe(
        disp_ef[["metric", "treatment", "control", "abs_diff", "pct_lift", "ci_low", "ci_high", "p_value_fmt", "significant"]]
        .rename(columns={"metric": "Metric", "treatment": "Treatment", "control": "Control", "abs_diff": "Diff", "pct_lift": "Lift %", "ci_low": "CI Low", "ci_high": "CI High", "p_value_fmt": "p-value", "significant": "Sig (α=.05)", "method": "Method"}),
        hide_index=True,
        width="stretch",
    )

    with st.expander("Statistical methods and definitions"):
        st.dataframe(effects[["metric","unit","method","interpretation"]], hide_index=True, width="stretch")
    vc = effects.loc[effects["metric"].str.contains("Variable Contribution")].iloc[0]
    fq = effects.loc[effects["metric"].str.contains("Night Orders per Assigned")].iloc[0]
    col_a, col_b = st.columns(2)
    with col_a:
        fig_f = go.Figure(go.Bar(
            x=["Control", "Free delivery"],
            y=[fq["control"], fq["treatment"]],
            marker_color=[SLATE, INDIGO],
            text=[f"{fq['control']:.4f}", f"{fq['treatment']:.4f}"],
            textposition="outside",
        ))
        plotly_layout(fig_f, "Night orders per assigned user", "Orders / user", height=310)
        st.plotly_chart(fig_f, width="stretch")
    with col_b:
        fig_p = go.Figure(go.Bar(
            x=["Control", "Free delivery"],
            y=[vc["control"], vc["treatment"]],
            marker_color=[EMERALD, RED],
            text=[f"₹{vc['control']:.2f}", f"₹{vc['treatment']:.2f}"],
            textposition="outside",
        ))
        plotly_layout(fig_p, "Night variable contribution per user", "INR / user", height=310)
        st.plotly_chart(fig_p, width="stretch")

    st.markdown(
        '<div class="callout neg">'
        "<b>Commercial vs. Statistical Significance:</b> Free delivery produces a highly significant "
        f"<b>{fq['pct_lift']:+.2f}% demand lift</b>. Conversion and AOV differences were not statistically distinguishable from zero. "
        f"The assigned offer also produced a <b>₹{vc['abs_diff']:+.2f}/user ({vc['pct_lift']:+.1f}%) drop in variable contribution</b> consistent with fee waivers reducing "
        "margin on every infra-marginal order."
        "</div>",
        unsafe_allow_html=True,
    )

    # Novelty effect
    st.subheader("Novelty effect · weeks 9–16")
    n1, n2, n3 = st.columns(3)
    n1.markdown(kpi_card("Early Weeks (W9–W12)", f"+{nov['early_lift_pct']:.2f}%", f"Diff: {nov['early_abs_diff']:+.4f} orders/user", "accent"), unsafe_allow_html=True)
    n2.markdown(kpi_card("Late Weeks (W13–W16)", f"+{nov['late_lift_pct']:.2f}%", f"Diff: {nov['late_abs_diff']:+.4f} orders/user", "neg"), unsafe_allow_html=True)
    n3.markdown(kpi_card("Fade (Late − Early)", f"{nov['late_minus_early_diff']:+.4f}", f"p = {nov['late_minus_early_p']:.2e} (Significant fade)", "neg"), unsafe_allow_html=True)

    fig_nov = go.Figure()
    fig_nov.add_trace(go.Scatter(
        x=weekly["week_num"], y=weekly["pct_lift"], mode="lines+markers", name="Weekly % Lift",
        line=dict(color=INDIGO, width=2.5), marker=dict(size=8),
        text=[f"+{v:.1f}%" for v in weekly["pct_lift"]],
    ))
    fig_nov.add_hline(y=nov["early_lift_pct"], line_dash="dash", line_color=EMERALD, annotation_text=f"W9–12 avg (+{nov['early_lift_pct']:.1f}%)")
    fig_nov.add_hline(y=nov["late_lift_pct"], line_dash="dash", line_color=RED, annotation_text=f"W13–16 avg (+{nov['late_lift_pct']:.1f}%)")
    plotly_layout(fig_nov, "Weekly Free-Delivery Lift (%) — Fading Pattern", "% Lift vs Control", height=320)
    fig_nov.update_xaxes(dtick=1, title_text="Week Number")
    st.plotly_chart(fig_nov, width="stretch")

    # Frequency difference has a common absolute unit and valid confidence bands.
    fig_ci = go.Figure(go.Scatter(
        x=weekly["week_num"], y=weekly["abs_diff"], mode="lines+markers",
        marker=dict(color=INDIGO, size=7), line=dict(color=INDIGO, width=2),
        error_y=dict(type="data", symmetric=False,
                     array=weekly["ci_high"]-weekly["abs_diff"],
                     arrayminus=weekly["abs_diff"]-weekly["ci_low"],
                     color=SLATE, thickness=1.5)))
    fig_ci.add_hline(y=0, line_dash="dash", line_color="#8294A0")
    plotly_layout(fig_ci, "Weekly absolute effect · 95% confidence intervals", "Orders / assigned user", height=295)
    fig_ci.update_xaxes(dtick=1, title_text="Week")
    st.plotly_chart(fig_ci, width="stretch")
    st.caption("An interval crossing zero does not establish a durable lift. Weekly CIs are exploratory; the early-versus-late test accounts for repeated user observations.")
    # Randomization validation
    st.subheader("Randomization and baseline balance")
    r1, r2, r3, r4 = st.columns(4)
    r1.markdown(kpi_card("Free Delivery Group", f"{rnd['n_treatment']:,}", f"{rnd['treatment_share_pct']:.2f}% of assigned"), unsafe_allow_html=True)
    r2.markdown(kpi_card("Control Group", f"{rnd['n_control']:,}", f"{100-rnd['treatment_share_pct']:.2f}% of assigned"), unsafe_allow_html=True)
    r3.markdown(kpi_card("SRM Test (χ²)", f"p = {rnd['srm_p_value']:.4f}", "PASS (no ratio mismatch)" if rnd["srm_pass"] else "FAIL", "pos" if rnd["srm_pass"] else "neg"), unsafe_allow_html=True)
    r4.markdown(kpi_card("Assignment Coverage", f"{rnd['coverage_pct']:.1f}%", f"City balance p = {rnd['city_p_value']:.4f}", "pos"), unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        st.dataframe(rnd["pre_launch_balance"], hide_index=True, width="stretch")
    with c2:
        st.dataframe(rnd["city_balance"], hide_index=True, width="stretch")
    st.caption(rnd["caveat"])

    with st.expander("Methodological limitations"):
        for lim in exp["limitations"]:
            st.markdown(f"- {lim}")


def page_growth_retention(bundle: dict[str, Any], f_orders: pd.DataFrame) -> None:
    page_heading("Growth & retention", "Filtered night buying patterns · Full-study daytime spillover analysis")

    night_sub = f_orders.loc[f_orders["is_night"]]
    if len(night_sub) > 0:
        st.subheader("Night Customer Order Frequency Distribution (Filtered)")
        cust_cnt = night_sub.groupby("customer_id").size()
        rep_rate = float((cust_cnt >= 2).mean()) * 100.0
        avg_ord = float(cust_cnt.mean())
        m1, m2, m3 = st.columns(3)
        m1.markdown(kpi_card("Active Night Customers", f"{len(cust_cnt):,}", "≥1 delivered night order"), unsafe_allow_html=True)
        m2.markdown(kpi_card("Night Repeat Rate", f"{rep_rate:.2f}%", "Placed ≥2 night orders", "accent"), unsafe_allow_html=True)
        m3.markdown(kpi_card("Avg Night Orders / User", f"{avg_ord:.2f}", "Among active night customers"), unsafe_allow_html=True)

        bins = cust_cnt.clip(upper=10).value_counts().sort_index().reset_index()
        bins.columns = ["orders", "customers"]
        bins["label"] = bins["orders"].apply(lambda x: "10+" if x == 10 else str(x))
        fig_dist = go.Figure(go.Bar(x=bins["label"], y=bins["customers"], marker_color=INDIGO, text=bins["customers"], textposition="outside"))
        plotly_layout(fig_dist, "Distribution of Night Orders per Active Night Customer", "Customers", height=300)
        fig_dist.update_xaxes(title_text="Night Orders Placed")
        st.plotly_chart(fig_dist, width="stretch")
    else:
        st.info("Select the Night (00-04) hour band to inspect night customer retention patterns.")

    # Bonus 1 — Daytime spillover
    st.subheader("Bonus 1: Do Night Users Order More During the Day?")
    sp = bundle["experiment"]["spillover"]
    st.dataframe(sp["comparison_table"], hide_index=True, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        sp_melt = sp["comparison_table"].melt(
            id_vars="population",
            value_vars=["pre_launch_day_orders_per_user", "post_launch_day_orders_per_user"],
            var_name="period", value_name="orders_per_user",
        )
        sp_melt["period"] = sp_melt["period"].map({
            "pre_launch_day_orders_per_user": "Pre-Launch (W1–W8)",
            "post_launch_day_orders_per_user": "Post-Launch Day (W9–W16)",
        })
        fig_sp = px.bar(
            sp_melt, x="period", y="orders_per_user", color="population", barmode="group",
            color_discrete_sequence=[INDIGO, SLATE],
            labels={"orders_per_user": "Day Orders / User", "period": "", "population": ""},
        )
        plotly_layout(fig_sp, "Observational Comparison: Night vs Non-Night Users", "Day Orders / User", height=320)
        st.plotly_chart(fig_sp, width="stretch")
    with c2:
        cd = sp["causal_itt_day_orders"]
        st.markdown(
            f'<div class="callout">'
            f"<b>Descriptive Association vs. Causal Evidence</b><br/><br/>"
            f"• <b>Observational:</b> Night users placed almost the exact same daytime orders as non-night users both pre-launch "
            f"({sp['comparison_table'].iloc[0]['pre_launch_day_orders_per_user']:.4f} vs {sp['comparison_table'].iloc[1]['pre_launch_day_orders_per_user']:.4f}) "
            f"and post-launch ({sp['comparison_table'].iloc[0]['post_launch_day_orders_per_user']:.4f} vs {sp['comparison_table'].iloc[1]['post_launch_day_orders_per_user']:.4f}).<br/><br/>"
            f"• <b>Causal ITT Test (Free Delivery vs Control):</b> Daytime orders/user changed by "
            f"<b>{cd['abs_diff']:+.4f}</b> (95% CI [{cd['ci_low']:+.4f}, {cd['ci_high']:+.4f}], p = <b>{cd['p_value']:.4f}</b>). "
            f"There is <b>no statistically significant causal spillover</b> to daytime ordering."
            f"</div>",
            unsafe_allow_html=True,
        )


def page_forecast(bundle: dict[str, Any]) -> None:
    page_heading("Night demand forecast", "Full-study forecast · Weeks 17–20 · Historical training data: weeks 9–16")
    fc = bundle["forecast"]
    ft = fc["forecast_table"]
    hist = ft.loc[ft["type"] == "Historical"]
    fut = ft.loc[ft["type"] == "Forecast"]

    m1, m2, m3 = st.columns(3)
    m1.markdown(kpi_card("Selected Model", fc["selected_model"], "Lowest holdout MAE (W15–W16)", "accent"), unsafe_allow_html=True)
    m2.markdown(kpi_card("Forecast Avg / Week", f"{fut['night_orders'].mean():,.0f}", f"Total 4-wk: {fut['night_orders'].sum():,.0f} orders"), unsafe_allow_html=True)
    m3.markdown(kpi_card("Observed Weekly Slope", f"{fc['weekly_slope']:+.1f} / wk", "Flat-to-mildly declining trend"), unsafe_allow_html=True)

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hist["week_num"], y=hist["night_orders"], mode="lines+markers", name="Historical Night Orders", line=dict(color=NAVY, width=2.5), marker=dict(size=8)))
    # Connect last historical point cleanly
    conn_x = [hist["week_num"].iloc[-1]] + fut["week_num"].tolist()
    conn_y = [hist["night_orders"].iloc[-1]] + fut["night_orders"].tolist()
    fig.add_trace(go.Scatter(x=conn_x, y=conn_y, mode="lines+markers", name=f"Forecast ({fc['selected_model']})", line=dict(color=INDIGO, width=2.5, dash="dash"), marker=dict(size=8)))
    fig.add_trace(go.Scatter(
        x=fut["week_num"].tolist() + fut["week_num"].tolist()[::-1],
        y=fut["range_high"].tolist() + fut["range_low"].tolist()[::-1],
        fill="toself", fillcolor="rgba(79, 70, 229, 0.14)", line=dict(color="rgba(0,0,0,0)"),
        name="Heuristic Range (Not 95% PI)",
    ))
    plotly_layout(fig, "Weekly Night Order Demand: Historical & 4-Week Forecast", "Night Orders", height=360)
    fig.update_xaxes(dtick=1, title_text="Week Number (IST)")
    st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Chronological Holdout Model Comparison")
        st.dataframe(fc["evaluation"], hide_index=True, width="stretch")
    with c2:
        st.subheader("Weeks 17–20 Forecast Table")
        st.dataframe(fut[["week_num", "model", "night_orders", "range_low", "range_high"]], hide_index=True, width="stretch")

    st.markdown('<div class="callout warn"><b>Uncertainty & Assumptions</b></div>', unsafe_allow_html=True)
    for a in fc["assumptions"]:
        st.markdown(f"- {a}")


def page_data_quality(bundle: dict[str, Any]) -> None:
    page_heading("Data quality", "Full input dataset · Data integrity, reconciliation and financial completeness")
    audit = bundle["data"]["audit"]
    rec = audit["row_reconciliation"]
    fcr = audit["fixed_cost_reconciliation"]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.markdown(kpi_card("Raw Rows", f"{rec['raw_rows']:,}", "orders.csv"), unsafe_allow_html=True)
    k2.markdown(kpi_card("Duplicates Removed", f"{rec['duplicate_order_id_rows_removed']:,}", f"{rec['exact_row_duplicates_in_raw']:,} exact + variants", "accent"), unsafe_allow_html=True)
    k3.markdown(kpi_card("UTC Rows Converted", f"{audit['breakdown']['raw_utc_rows']:,}", "legacy_pos → IST (+05:30)", "accent"), unsafe_allow_html=True)
    k4.markdown(kpi_card("Refunds Linked", f"{rec['refund_events_linked']:,}", f"{audit['breakdown']['orphan_refunds']} orphan refunds", "pos"), unsafe_allow_html=True)
    k5.markdown(kpi_card("Final Delivered", f"{rec['delivered_orders_final']:,}", "PASS exact check" if rec["reconciles_exactly"] else "FAIL", "pos" if rec["reconciles_exactly"] else "neg"), unsafe_allow_html=True)

    st.subheader("Detected Issues & Cleaning Actions")
    st.dataframe(pd.DataFrame(audit["issues"]), hide_index=True, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Row Reconciliation Waterfall")
        rec_tbl = pd.DataFrame([
            {"Step": "Raw rows", "Rows": rec["raw_rows"]},
            {"Step": "Removed: duplicate order_ids", "Rows": -rec["duplicate_order_id_rows_removed"]},
            {"Step": "Removed: unique test orders", "Rows": -rec["unique_test_rows_removed"]},
            {"Step": "Excluded: cancelled orders", "Rows": -rec["cancelled_orders_excluded"]},
            {"Step": "Linked separately: refunds (-R)", "Rows": -rec["refund_events_linked"]},
            {"Step": "Final delivered orders", "Rows": rec["delivered_orders_final"]},
        ])
        st.dataframe(rec_tbl, hide_index=True, width="stretch")
    with c2:
        st.subheader("Scheduled Night Store Fixed-Cost Ledger")
        fc_tbl = pd.DataFrame([
            {"Check": "Night-enabled stores", "Value": f"{fcr['night_enabled_stores']}"},
            {"Check": "Scheduled nights (since 28 Sep)", "Value": f"{fcr['scheduled_nights']}"},
            {"Check": "Total store-nights", "Value": f"{fcr['total_store_nights']}"},
            {"Check": "Zero-order store-nights", "Value": f"{fcr['zero_order_store_nights']}"},
            {"Check": "Allocated fixed cost", "Value": f"₹{fcr['allocated_total_inr']:,.0f}"},
            {"Check": "Unallocated fixed cost (empty nights)", "Value": f"₹{fcr['unallocated_total_inr']:,.0f}"},
            {"Check": "Total scheduled cost", "Value": f"₹{fcr['scheduled_total_inr']:,.0f}"},
            {"Check": "Reconciles exactly?", "Value": "PASS" if fcr["reconciles"] else "FAIL"},
        ])
        st.dataframe(fc_tbl, hide_index=True, width="stretch")

    with st.expander("Full JSON Audit Log (City Aliases, Conflicts, Dimension Checks)"):
        st.json(audit)


def page_questions(bundle: dict[str, Any]) -> None:
    page_heading("12 business answers", "Competition definitions · Recomputed from the canonical SQLite database")
    answers = bundle["answers"]
    details = bundle["question_details"]

    st.dataframe(answers[["q_num", "question", "answer", "scope"]], hide_index=True, width="stretch")

    d1, d2 = st.columns(2)
    ans_csv = OUTPUTS_DIR / "answers.csv"
    ans_sql = OUTPUTS_DIR / "answers.sql"
    if ans_csv.exists():
        d1.download_button("Download answers.csv", ans_csv.read_bytes(), file_name="answers.csv", mime="text/csv")
    if ans_sql.exists():
        d2.download_button("Download answers.sql", ans_sql.read_bytes(), file_name="answers.sql", mime="text/plain")

    st.subheader("Expandable SQL & Query Output Details")
    for _, row in answers.iterrows():
        with st.expander(f"{row['q_num']}: {row['question']}  →  {row['answer']}"):
            st.markdown(f"**Definition:** {row['definition']}  \n**Scope:** {row['scope']}")
            st.code(row["sql_query"], language="sql")
            st.dataframe(details[row["q_num"]], hide_index=True, width="stretch")


def page_ask_data() -> None:
    page_heading("Ask the data", "Read-only, verified queries · Full-study scope · No external AI service")
    st.write("Ask a business question below or click a suggested prompt. Every response shows its verified SQL query or source artifact.")

    cols = st.columns(3)
    def choose_question(question: str) -> None:
        st.session_state["ask_question"] = question

    if "ask_question" not in st.session_state:
        st.session_state["ask_question"] = SUGGESTED_QUESTIONS[0]
    for idx, prompt in enumerate(SUGGESTED_QUESTIONS[:9]):
        cols[idx % 3].button(prompt, key=f"sug_{idx}", width="stretch",
                             on_click=choose_question, args=(prompt,))
    user_q = st.text_input("Business question", key="ask_question",
                           placeholder="e.g. What is the free-delivery experiment lift?")

    res = answer_question(user_q, DB_PATH, OUTPUTS_DIR)
    tone = "pos" if res["matched"] else "warn"
    with st.container(border=True):
        st.markdown(f"**{res['intent']}**")
        st.markdown(res["answer"])
    if res["metric"]:
        st.metric("Key Supporting Metric", res["metric"])
    st.markdown(f"**Interpretation:** {res['interpretation']}")
    if res["sql_or_source"]:
        st.markdown("**Source Query / Artifact:**")
        st.code(res["sql_or_source"], language="sql" if "SELECT" in res["sql_or_source"] or "WITH" in res["sql_or_source"] else "text")
    if isinstance(res["data"], pd.DataFrame):
        st.dataframe(res["data"], hide_index=True, width="stretch")


def page_cfo_decision(bundle: dict[str, Any]) -> None:
    page_heading("CFO decision", "Full-study recommendation · Observed outcomes separated from counterfactual estimates")

    st.markdown(
        '<div class="callout">'
        "<b>RECOMMENDATION: MODIFY NIGHT OWL — TARGETED CONTINUATION, NOT BLIND EXIT OR EXPANSION.</b><br/>"
        "Test ending blanket free night delivery. Retain <b>Bengaluru</b> at ₹25 fee, consolidate <b>Mumbai</b> "
        "(4 → 3 night stores or fee/MOV adjustment), and review a pause or consolidation in <b>Gurugram &amp; Hyderabad</b> pending density recovery."
        "</div>",
        unsafe_allow_html=True,
    )

    cf_df = _compute_city_counterfactuals(bundle["data"]["delivered"], bundle["data"]["store_night_calendar"])
    st.subheader("City-by-City Action Matrix")
    st.dataframe(
        cf_df.rename(columns={
            "city": "City", "orders": "Night Orders", "ord_per_sn": "Obs. Ord/SN",
            "obs_total_cm": "Observed 8w CM (₹)", "obs_cm_ord": "Obs. CM/Ord (₹)",
            "be_paid_sn": "Paid-Fee BE (Ord/SN)*", "cf_sn_paid": "Est. Paid Ord/SN*",
            "cf_cm_ord_paid": "Est. Paid CM/Ord*", "action": "Action",
        })[["City", "Night Orders", "Obs. Ord/SN", "Observed 8w CM (₹)", "Obs. CM/Ord (₹)", "Paid-Fee BE (Ord/SN)*", "Est. Paid Ord/SN*", "Est. Paid CM/Ord*", "Action"]]
        .style.format({
            "Obs. Ord/SN": "{:.1f}", "Observed 8w CM (₹)": "₹{:,.0f}", "Obs. CM/Ord (₹)": "₹{:.2f}",
            "Paid-Fee BE (Ord/SN)*": "{:.1f}", "Est. Paid Ord/SN*": "{:.1f}", "Est. Paid CM/Ord*": "₹{:+.2f}",
        }),
        hide_index=True,
        width="stretch",
    )
    st.caption("*Counterfactual estimate assumes all users pay INR 25 fee (using 2× control orders & control variable CM/order). Observed losses are realized historical figures; counterfactual estimates are NOT realized savings.")

    ue_full = bundle["data"]["unit_economics"]
    night_all_ue = ue_full.loc[(ue_full["time_band"] == "Night") & (ue_full["city"] == "All Cities")].iloc[0]
    day_all_ue = ue_full.loc[(ue_full["time_band"] == "Day") & (ue_full["city"] == "All Cities")].iloc[0]
    city_night_ue = ue_full.loc[(ue_full["time_band"] == "Night") & (ue_full["city"] != "All Cities")]
    gh_loss_ue = float(city_night_ue.loc[city_night_ue["city"].isin(["Gurugram", "Hyderabad"]), "contribution_margin"].sum())
    gh_share_ue = (abs(gh_loss_ue / float(night_all_ue["contribution_margin"])) * 100.0) if float(night_all_ue["contribution_margin"]) else 0.0
    vcm_min, vcm_max = float(city_night_ue["var_cm_per_order"].min()), float(city_night_ue["var_cm_per_order"].max())
    ef = bundle["experiment"]["effects"]
    fq_row = ef.loc[ef["metric"].str.contains("Night Orders per Assigned")].iloc[0]
    vc_row = ef.loc[ef["metric"].str.contains("Variable Contribution")].iloc[0]
    day_sp_row = ef.loc[ef["metric"].str.contains("Daytime Orders")].iloc[0]
    nov = bundle["experiment"]["novelty_summary"]
    n_cust_panel = bundle["experiment"]["panel"]
    active_n = n_cust_panel.loc[n_cust_panel["night_orders"] >= 1]
    rep_pct = float((active_n["night_orders"] >= 2).mean()) * 100.0 if len(active_n) else 0.0
    be_all = float(night_all_ue["breakeven_orders_per_store_night"])

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Evidence behind the recommendation")
        st.markdown(
            f"1. **Fixed-cost density drives losses:** Blended variable CM/order is ₹{vcm_min:.2f}–₹{vcm_max:.2f} across *all* 4 cities, "
            f"yet Gurugram & Hyderabad generate **{gh_share_ue:.1f}% of total losses** (~{float(city_night_ue.loc[city_night_ue['city'].isin(['Gurugram','Hyderabad']), 'actual_orders_per_store_night'].mean()):.1f} orders/store-night vs ~{be_all:.0f} break-even).\n"
            f"2. **Free delivery burns profit & fades:** {float(fq_row['pct_lift']):+.2f}% frequency lift (p < 0.001) comes with no statistically significant conversion/AOV difference, "
            f"**₹{float(vc_row['abs_diff']):+.2f}/user ({float(vc_row['pct_lift']):+.1f}%)** lower variable CM, and lift fading from "
            f"**{float(nov['early_lift_pct']):+.1f}% (W9–12) → {float(nov['late_lift_pct']):+.1f}% (W13–16)**.\n"
            f"3. **High repeat, unproven daytime spillover:** {rep_pct:.1f}% night repeat rate indicates high repeat ordering among active night customers, "
            f"but daytime order frequency shows **no significant causal spillover** (p = {float(day_sp_row['p_value']):.3f})."
        )
    with c2:
        st.subheader("Proposed decision gates and risks")
        st.markdown(
            "- **Keep store-night open:** ≥40 orders/store-night at ₹25 fee (30-day rolling).\n"
            "- **Promo guardrail:** Only MOV-gated promos (e.g., ₹699+ cart), never blanket fee waivers.\n"
            f"- **Refund target:** Bring night refund rate from **{float(night_all_ue['refund_rate_pct']):.2f}% → ≤{float(day_all_ue['refund_rate_pct']):.2f}%** (day parity).\n"
            f"- **Key risks:** Only {int(bundle['data']['audit']['fixed_cost_reconciliation']['scheduled_nights']//7)} post-launch weeks observed; shared rider capacity (SUTVA); no app session logs; daytime SLA at {float(day_all_ue['on_time_pct']):.1f}% warrants separate operational focus."
        )

    st.markdown("---")
    st.subheader("Download reports")
    d1, d2, d3 = st.columns(3)
    memo_p = OUTPUTS_DIR / "CFO_Memo.pdf"
    rep_p = OUTPUTS_DIR / "Zippto_Night_Owl_Report.pdf"
    dq_p = OUTPUTS_DIR / "data_quality.json"
    if memo_p.exists():
        d1.download_button("CFO memo · PDF", memo_p.read_bytes(), file_name="CFO_Memo.pdf", mime="application/pdf", width="stretch")
    if rep_p.exists():
        d2.download_button("Business report · PDF", rep_p.read_bytes(), file_name="Zippto_Night_Owl_Report.pdf", mime="application/pdf", width="stretch")
    if dq_p.exists():
        d3.download_button("Audit log · JSON", dq_p.read_bytes(), file_name="data_quality.json", mime="application/json", width="stretch")


def main() -> None:
    inject_styles()
    try:
        bundle = load_all_data()
    except RuntimeError as exc:
        st.error(str(exc))
        st.stop()

    with st.sidebar:
        st.markdown(
            '<div class="brand-card"><div class="brand-mark">Z</div><div>'
            '<div class="brand-title">Zippto</div>'
            '<div class="brand-sub">NIGHT OWL · BUSINESS INTELLIGENCE</div>'
            "</div></div>",
            unsafe_allow_html=True,
        )
        st.markdown('<div class="nav-label">Workspace</div>', unsafe_allow_html=True)
        labels = {"Executive Overview":"Overview", "Profitability & Unit Economics":"Unit economics",
                  "Experiment Intelligence":"Experiment", "Growth & Retention":"Growth & retention",
                  "Demand Forecast":"Demand forecast", "Data Quality":"Data quality",
                  "Business Question Explorer":"12 business answers", "Ask the Data":"Ask the data",
                  "CFO Decision Center":"CFO decision"}
        page = st.radio("Navigation", PAGES, format_func=lambda v: labels[v], label_visibility="collapsed")
        st.markdown("---")
        st.markdown('<div class="nav-label">Operating filters</div>', unsafe_allow_html=True)
        if page not in OPERATING_PAGES:
            st.caption("This page uses a fixed, full-study scope. Filters apply to the operating pages only.")

        def select_scope(label, options, all_label, key):
            chosen = st.multiselect(label, [all_label] + options, default=[all_label], key=key,
                                    help=f"Remove {all_label!r} to select a specific subset.")
            return options if all_label in chosen else chosen

        with st.expander("Filter selection", expanded=page in ["Executive Overview","Profitability & Unit Economics","Growth & Retention"]):
            all_cities = sorted(bundle["data"]["stores"]["city"].unique().tolist())
            sel_cities = select_scope("City", all_cities, "All cities", "scope_city")
            all_bands = [
                "Night (00-04)", "Early Morning (04-06)", "Morning (06-12)",
                "Afternoon (12-17)", "Evening (17-22)", "Late Night (22-24)",
            ]
            sel_bands = select_scope("Hour band", all_bands, "All hour bands", "scope_band")
            wk_range = st.slider("Week range", 9, 16, (9, 16))
            all_groups = ["free_delivery", "control"]
            sel_groups = select_scope("Experiment group", all_groups, "All groups", "scope_group")
            avail_stores = sorted(bundle["data"]["stores"].loc[bundle["data"]["stores"]["city"].isin(sel_cities), "store_id"].tolist())
            sel_stores = select_scope("Store drill-down", avail_stores, "All stores", "scope_store")
        st.caption("Weeks 9–16 · all timestamps IST.")

    if page in OPERATING_PAGES:
        f_orders, f_cal, fixed_cost = operating_scope(
            tuple(sorted(sel_cities)), tuple(sorted(sel_bands)), wk_range,
            tuple(sorted(sel_groups)), tuple(sorted(sel_stores)),
        )
        partial_grp = len(sel_groups) == 1

    if page == "Executive Overview":
        page_executive_overview(bundle, f_orders, f_cal, fixed_cost, partial_grp)
    elif page == "Profitability & Unit Economics":
        page_profitability(bundle, f_orders, f_cal, fixed_cost, partial_grp)
    elif page == "Experiment Intelligence":
        page_experiment(bundle)
    elif page == "Growth & Retention":
        page_growth_retention(bundle, f_orders)
    elif page == "Demand Forecast":
        page_forecast(bundle)
    elif page == "Data Quality":
        page_data_quality(bundle)
    elif page == "Business Question Explorer":
        page_questions(bundle)
    elif page == "Ask the Data":
        page_ask_data()
    elif page == "CFO Decision Center":
        page_cfo_decision(bundle)


if __name__ == "__main__":
    main()
