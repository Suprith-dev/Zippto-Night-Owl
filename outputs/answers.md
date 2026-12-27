# Zippto Night Owl business questions

## Q1. How many delivered orders are there after cleaning (all 16 weeks)?

**316,981 delivered orders**

All 16 weeks (2026-08-03 to 2026-11-22 IST)

Count of unique, non-test orders with status = 'DELIVERED' after deduplication and refund separation.

```sql
SELECT COUNT(*) AS delivered_orders
FROM delivered_orders;
```

## Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.

**#1 Bengaluru: INR 32,123,771.74 | #2 Mumbai: INR 29,164,027.49 | #3 Gurugram: INR 17,017,372.66 | #4 Hyderabad: INR 16,815,852.52**

Since launch (>= 2026-09-28 00:00 IST), delivered orders

SUM(gmv - linked refund_amount) per city, ordered descending.

```sql
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunds,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY city
ORDER BY net_gmv DESC;
```

## Q3. What share of orders since launch are night orders (%)?

**16.8904% (29,343 / 173,726)**

Since launch (>= 2026-09-28 00:00 IST), delivered orders

Night orders (00:00-03:59 IST) divided by total delivered orders since launch, times 100.

```sql
SELECT
    SUM(is_night) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(is_night) / COUNT(*), 4) AS night_share_pct
FROM delivered_orders
WHERE is_post_launch = 1;
```

## Q4. What is the average order value (GMV) of night orders and of day orders since launch?

**Night: INR 475.08 | Day: INR 575.30**

Since launch (>= 2026-09-28 00:00 IST), delivered orders

AVG(gmv) on original delivered orders grouped by time_band (Night vs Day).

```sql
SELECT
    time_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(net_gmv), 2) AS net_aov_inr
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;
```

## Q5. What is the on-time % (delivered within promised minutes) for night and for day orders since launch?

**Night: 80.31% | Day: 66.58%**

Since launch (>= 2026-09-28 00:00 IST), delivered orders

Percentage of delivered orders where delivered_minutes <= promised_minutes.

```sql
SELECT
    time_band,
    COUNT(*) AS orders,
    SUM(is_on_time) AS on_time_orders,
    ROUND(100.0 * SUM(is_on_time) / COUNT(*), 2) AS on_time_pct
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;
```

## Q6. What is the contribution margin per order for night and for day orders since launch?

**Night: INR -24.36 | Day: INR 94.88**

Since launch (>= 2026-09-28 00:00 IST), refund-adjusted net revenue

(SUM(variable_contribution) - SUM(scheduled night store cost incl. zero-order store-nights)) / COUNT(orders).

```sql
WITH fixed_cost AS (
    SELECT SUM(scheduled_cost) AS total_night_store_cost
    FROM store_night_calendar
),
band_totals AS (
    SELECT
        time_band,
        COUNT(*) AS orders,
        SUM(variable_contribution) AS var_cm
    FROM delivered_orders
    WHERE is_post_launch = 1
    GROUP BY time_band
)
SELECT
    b.time_band,
    b.orders,
    ROUND(b.var_cm, 2) AS variable_contribution,
    ROUND(CASE WHEN b.time_band = 'Night' THEN f.total_night_store_cost ELSE 0.0 END, 2) AS night_store_cost,
    ROUND((b.var_cm - CASE WHEN b.time_band = 'Night' THEN f.total_night_store_cost ELSE 0.0 END) / b.orders, 2) AS cm_per_order_inr
FROM band_totals b
CROSS JOIN fixed_cost f
ORDER BY CASE b.time_band WHEN 'Night' THEN 1 ELSE 2 END;
```

## Q7. Which city has the most negative contribution margin per night order?

**Hyderabad (INR -54.67/order) — All: Hyderabad (INR -54.67), Gurugram (INR -53.49), Mumbai (INR -12.34), Bengaluru (INR -4.69)**

Since launch (>= 2026-09-28 00:00 IST), night orders & complete store-night calendar

City with lowest (SUM(night variable_contribution) - SUM(scheduled city night store cost)) / night orders.

```sql
WITH city_night AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(variable_contribution) AS var_cm
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY city
),
city_fixed AS (
    SELECT
        city,
        SUM(scheduled_cost) AS fixed_cost
    FROM store_night_calendar
    GROUP BY city
)
SELECT
    n.city,
    n.night_orders,
    ROUND(n.var_cm / n.night_orders, 2) AS var_cm_per_order_inr,
    ROUND(f.fixed_cost, 2) AS night_store_cost_inr,
    ROUND((n.var_cm - f.fixed_cost) / n.night_orders, 2) AS cm_per_order_inr
FROM city_night n
JOIN city_fixed f ON n.city = f.city
ORDER BY cm_per_order_inr ASC;
```

## Q8. What is the night repeat rate (% of night customers with >= 2 night orders since launch)?

**85.7159% (7,687 / 8,968)**

Since launch (>= 2026-09-28 00:00 IST), delivered night orders

Customers with >= 2 delivered night orders divided by customers with >= 1 delivered night order, times 100.

```sql
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM delivered_orders
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY customer_id
)
SELECT
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    COUNT(*) AS total_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_repeat_rate_pct
FROM cust_night;
```

## Q9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?

**Night: 2.7188% | Day: 1.8104%**

Since launch (>= 2026-09-28 00:00 IST), delivered orders with linked -R refunds

100 * SUM(linked refund_amount) / SUM(original delivered GMV), attributed to original order's time band.

```sql
SELECT
    time_band,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4) AS refund_rate_pct
FROM delivered_orders
WHERE is_post_launch = 1
GROUP BY time_band
ORDER BY CASE time_band WHEN 'Night' THEN 1 ELSE 2 END;
```

## Q10. How many duplicate order rows did you remove?

**3,702 duplicate rows removed**

Full raw orders.csv (340,249 rows)

Extra duplicate rows removed after normalizing city spellings and UTC->IST timestamps, deduplicated on canonical order_id.

```sql
SELECT CAST(value AS INTEGER) AS duplicate_rows_removed
FROM data_audit_metrics
WHERE metric = 'duplicate_order_id_rows_removed';
```

## Q11. How many raw rows have timestamps stamped in UTC?

**102,224 raw UTC-stamped rows**

Full raw orders.csv (340,249 rows)

Count of raw orders.csv rows from legacy_pos with trailing 'Z' UTC timestamps.

```sql
SELECT CAST(value AS INTEGER) AS raw_utc_rows
FROM data_audit_metrics
WHERE metric = 'raw_utc_rows';
```

## Q12. Experiment: night orders per assigned user in free-delivery vs control since launch, and % lift?

**Free delivery: 0.746706 orders/user | Control: 0.650129 orders/user | Lift: +14.8550%**

All 42,000 assigned users; night orders since 2026-09-28 00:00 IST

Intent-to-treat: total delivered night orders divided by ALL assigned users (incl. zero-order users).

```sql
WITH user_counts AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(o.night_orders, 0) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS night_orders
        FROM delivered_orders
        WHERE is_post_launch = 1 AND is_night = 1
        GROUP BY customer_id
    ) o ON e.customer_id = o.customer_id
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS night_orders,
        1.0 * SUM(night_orders) / COUNT(*) AS orders_per_user
    FROM user_counts
    GROUP BY experiment_group
)
SELECT
    g.experiment_group,
    g.assigned_users,
    g.night_orders,
    ROUND(g.orders_per_user, 6) AS orders_per_user,
    ROUND(100.0 * (
        (SELECT orders_per_user FROM grp WHERE experiment_group = 'free_delivery') /
        (SELECT orders_per_user FROM grp WHERE experiment_group = 'control') - 1.0
    ), 4) AS pct_lift_vs_control
FROM grp g
ORDER BY CASE g.experiment_group WHEN 'free_delivery' THEN 1 ELSE 2 END;
```
