-- ============================================================================
-- M3: The 12 Business Questions (DuckDB SQL)
-- Run sql/01_data_cleaning.sql first.
-- ============================================================================

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_16w
FROM clean_delivered_orders;

-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked.
SELECT
    ROW_NUMBER() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr
FROM post_launch_orders
GROUP BY city
ORDER BY net_gmv_inr DESC;

-- Q3: Share of orders since launch that are night orders (%).
SELECT
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) AS night_share_pct
FROM post_launch_orders;

-- Q4: Average order value (GMV) of night and of day orders since launch.
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    ROUND(AVG(gmv), 2) AS aov_inr
FROM post_launch_orders
GROUP BY 1;

-- Q5: On-time % (delivered within promised minutes) for night and day orders since launch.
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    ROUND(100.0 * AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM post_launch_orders
GROUP BY 1;

-- Q6: Contribution margin per order for night and day orders since launch
--     (including store-nights with no orders: 16 night-enabled stores x 56 nights x ₹2,300).
WITH date_spine AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
night_store_cost AS (
    SELECT COUNT(*) * 2300.0 AS total_store_cost
    FROM stores s
    CROSS JOIN date_spine d
    WHERE s.night_enabled = TRUE
)
SELECT
    CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS period,
    COUNT(*) AS orders,
    ROUND(
        (SUM(o.var_margin) - CASE WHEN o.is_night THEN MAX(n.total_store_cost) ELSE 0.0 END)
        / COUNT(*),
        2
    ) AS contribution_margin_per_order_inr
FROM post_launch_orders o
CROSS JOIN night_store_cost n
GROUP BY o.is_night;

-- Q7: Which city has the most negative contribution margin per night order?
WITH date_spine AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
city_store_cost AS (
    SELECT
        s.city,
        COUNT(*) * 2300.0 AS total_store_cost
    FROM stores s
    CROSS JOIN date_spine d
    WHERE s.night_enabled = TRUE
    GROUP BY s.city
)
SELECT
    o.city,
    COUNT(*) AS night_orders,
    ROUND((SUM(o.var_margin) - MAX(c.total_store_cost)) / COUNT(*), 2) AS night_cm_per_order_inr
FROM post_launch_orders o
JOIN city_store_cost c ON o.city = c.city
WHERE o.is_night = TRUE
GROUP BY o.city
ORDER BY night_cm_per_order_inr ASC;

-- Q8: Night repeat rate (% of customers with >=1 night order who placed >=2).
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM post_launch_orders
    WHERE is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    COUNT(*) AS total_night_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM post_launch_orders
GROUP BY 1;

-- Q10: How many duplicate order rows did you remove?
SELECT
    COUNT(*) - COUNT(DISTINCT order_id || '|' || status) AS duplicate_rows_removed_all,
    COUNT(*) FILTER (WHERE status <> 'REFUNDED')
      - COUNT(DISTINCT order_id) FILTER (WHERE status <> 'REFUNDED') AS duplicate_rows_removed_non_refund
FROM raw_orders;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT COUNT(*) AS raw_utc_rows
FROM raw_orders
WHERE source_system = 'legacy_pos';

-- Q12: Experiment — night orders per assigned user (free_delivery vs control) and % lift.
WITH user_night AS (
    SELECT
        e.experiment_group,
        e.customer_id,
        COUNT(o.order_id) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN post_launch_orders o
        ON e.customer_id = o.customer_id
       AND o.is_night = TRUE
    GROUP BY 1, 2
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS orders_per_user
    FROM user_night
    GROUP BY 1
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(orders_per_user, 4) AS night_orders_per_user,
    ROUND(
        100.0 * (
            MAX(CASE WHEN experiment_group = 'free_delivery' THEN orders_per_user END) OVER ()
            - MAX(CASE WHEN experiment_group = 'control' THEN orders_per_user END) OVER ()
        ) / MAX(CASE WHEN experiment_group = 'control' THEN orders_per_user END) OVER (),
        2
    ) AS pct_lift
FROM grp
ORDER BY experiment_group;
