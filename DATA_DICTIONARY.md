# Night Owl data dictionary

The v1.1 inputs live in data/raw. Run python analyze.py to create data/processed/zippto.db. Monetary values are INR. All reporting uses India time.

| Table or file | Grain and interpretation |
|---|---|
| orders.csv | One source row, possibly duplicated. A terminal Z indicates UTC. App timestamps are local. Test rows are excluded after resolving repeated order IDs. |
| delivered_orders | One delivered order per order_id. customer_id, store_id and rider_id link to the respective dimension tables. |
| customers, stores, riders | One record per entity. Store city is the independent location check. night_enabled determines scheduled cost. |
| cancelled_orders | One excluded cancellation per order ID. |
| refunds | One negative event with an -R suffix. orig_order_id links to the delivery. Refunds inherit the original order's reporting period. |
| experiment_assignment | One randomized user per customer_id. experiment_group is control or free_delivery. Include users with zero orders. |
| cost_rider_by_hour | INR per delivery by local hour. |
| store_night_calendar | One enabled store per date for 56 nights. scheduled_cost includes any unallocated_cost on empty nights. |
| data_audit_metrics | One named cleaning count per row. See outputs/data_quality.json for the full audit. |

| Derived field | Definition |
|---|---|
| week_num | Monday-based weeks starting 3 August 2026. Week 9 begins 28 September. |
| is_post_launch, is_night | At or after launch midnight, and local hour 0 through 3 respectively. |
| is_on_time | Delivered minutes at or below promised minutes. |
| net_gmv | Gross merchandise value less positive refund_amount. AOV uses gross GMV. |
| variable_contribution | 22% of net GMV less discount inside the margin calculation, plus fee, less rider cost and INR 7 packaging. |
| allocated_night_store_cost | INR 2,300 divided equally across a store's deliveries that night. For total profitability subtract scheduled cost from variable contribution once. |
| experiment.csv abs_diff, ci_low, ci_high | Treatment minus control and 95% limits in the metric's units. pct_lift is relative percent when meaningful. |
| forecast.csv range_low, range_high | Heuristic planning limits around projected weekly night orders. |
