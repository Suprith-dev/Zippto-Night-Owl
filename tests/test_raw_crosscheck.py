"""Independent v1.1 cross-check. No pipeline functions, SQL or derived tables."""
import json
from pathlib import Path

import pandas as pd


def test_export_against_source_files():
    root = Path(__file__).resolve().parents[1]
    raw = root / "data/raw"
    answers = pd.read_csv(root / "outputs/answers.csv").set_index("q_num").answer
    orders = pd.read_csv(raw / "orders.csv")
    assert answers.Q11 == f"{orders.created_at.str.endswith('Z').sum():,} raw UTC-stamped rows"
    assert answers.Q10 == f"{orders.order_id.duplicated().sum():,} duplicate rows removed"
    orders = orders.drop_duplicates("order_id")
    orders = orders[~orders.is_test]
    refunds = orders[orders.status == "REFUNDED"].copy()
    refunds.index = refunds.order_id.str.removesuffix("-R")
    d = orders[orders.status == "DELIVERED"].copy()
    assert answers.Q1 == f"{len(d):,} delivered orders"
    # Interpret naive stamps as local by attaching the explicit Indian offset.
    stamps = d.created_at.where(d.created_at.str.endswith("Z"), d.created_at + "+05:30")
    d["local"] = pd.to_datetime(stamps, format="mixed", utc=True).dt.tz_convert("Asia/Kolkata")
    d = d[d.local >= "2026-09-28"].copy()
    stores = pd.read_csv(raw / "stores.csv").set_index("store_id")
    d["city"] = stores.city.loc[d.store_id].to_numpy()
    d["refund"] = -d.order_id.map(refunds.gmv).fillna(0)
    d["net"] = d.gmv - d.refund
    totals = d.groupby("city").net.sum().sort_values(ascending=False)
    assert answers.Q2 == " | ".join(
        f"#{i} {city}: INR {value:,.2f}" for i, (city, value) in enumerate(totals.items(), 1)
    )
    rates = pd.read_csv(raw / "cost_rider_by_hour.csv").set_index("hour")
    cost = json.loads((raw / "cost_sheet.json").read_text())
    d["variable"] = ((d.net - d.discount) * cost["gross_margin_on_goods"]
                     + d.delivery_fee - cost["packaging_cost_per_order"]
                     - d.local.dt.hour.map(rates.rider_cost_per_order))
    fixed = (stores.groupby("city").night_enabled.sum() * 56
             * cost["night_store_cost_per_store_per_night_inr"])
    night = d[d.local.dt.hour < 4]
    day = d[d.local.dt.hour >= 4]
    assert answers.Q3 == f"{100*len(night)/len(d):.4f}% ({len(night):,} / {len(d):,})"
    for name, frame, overhead in [("Night", night, fixed.sum()), ("Day", day, 0)]:
        assert f"{name}: INR {frame.gmv.mean():.2f}" in answers.Q4
        assert f"{name}: {100*(frame.delivered_minutes <= frame.promised_minutes).mean():.2f}%" in answers.Q5
        assert f"{name}: INR {(frame.variable.sum()-overhead)/len(frame):.2f}" in answers.Q6
        assert f"{name}: {100*frame.refund.sum()/frame.gmv.sum():.4f}%" in answers.Q9
    cities = night.groupby("city").variable
    cm = (cities.sum() - fixed) / cities.size()
    assert answers.Q7.startswith(f"{cm.idxmin()} (INR {cm.min():.2f}/order)")
    counts = night.customer_id.value_counts()
    repeat = counts.ge(2)
    assert answers.Q8 == f"{100*repeat.mean():.4f}% ({repeat.sum():,} / {len(counts):,})"
    users = pd.read_csv(raw / "experiment_assignment.csv")
    means = users.customer_id.map(counts).fillna(0).groupby(users.experiment_group).mean()
    assert answers.Q12 == (f"Free delivery: {means.free_delivery:.6f} orders/user | "
                           f"Control: {means.control:.6f} orders/user | "
                           f"Lift: {100*(means.free_delivery/means.control-1):+.4f}%")
