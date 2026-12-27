-- ============================================================================
-- M2 & M4: Unit Economics by Hour Band/City + Experiment Weekly Novelty Effect
-- ============================================================================

-- M2: Unit Economics by Hour Band (allocating 1/4 of ₹2,300 = ₹575/store-hour)
WITH night_cost AS (
    SELECT COUNT(*) * 56 * 575.0 AS store_cost_per_hour_band
    FROM stores
    WHERE night_enabled = TRUE
),
banded AS (
    SELECT
        CASE order_hour
            WHEN 0 THEN '00:00-01:00'
            WHEN 1 THEN '01:00-02:00'
            WHEN 2 THEN '02:00-03:00'
            WHEN 3 THEN '03:00-04:00'
            ELSE 'Day (04:00-24:00)'
        END AS hour_band,
        is_night,
        gmv,
        net_revenue,
        rider_cost_per_order,
        packaging_cost,
        var_margin
    FROM post_launch_orders
)
SELECT
    b.hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(b.gmv), 2) AS aov_inr,
    ROUND(AVG(b.net_revenue), 2) AS net_rev_po,
    ROUND(AVG(b.rider_cost_per_order), 2) AS rider_cost_po,
    ROUND(AVG(b.var_margin), 2) AS var_margin_po,
    ROUND(CASE WHEN b.is_night THEN MAX(n.store_cost_per_hour_band) / COUNT(*) ELSE 0.0 END, 2) AS store_cost_po,
    ROUND(
        (SUM(b.var_margin) - CASE WHEN b.is_night THEN MAX(n.store_cost_per_hour_band) ELSE 0.0 END)
        / COUNT(*),
        2
    ) AS cm_per_order_inr
FROM banded b
CROSS JOIN night_cost n
GROUP BY b.hour_band, b.is_night
ORDER BY b.hour_band;

-- M4: Weekly Novelty Effect (Night orders per assigned user & % lift, Weeks 1-8)
WITH grp_sizes AS (
    SELECT experiment_group, COUNT(*) AS n_users
    FROM experiment_assignment
    GROUP BY 1
),
weekly_orders AS (
    SELECT
        week_post,
        experiment_group,
        COUNT(*) AS night_orders
    FROM post_launch_orders
    WHERE is_night = TRUE
    GROUP BY 1, 2
),
pivoted AS (
    SELECT
        w.week_post,
        MAX(CASE WHEN w.experiment_group = 'control' THEN 1.0 * w.night_orders / g.n_users END) AS ctrl_per_u,
        MAX(CASE WHEN w.experiment_group = 'free_delivery' THEN 1.0 * w.night_orders / g.n_users END) AS treat_per_u
    FROM weekly_orders w
    JOIN grp_sizes g ON w.experiment_group = g.experiment_group
    GROUP BY w.week_post
)
SELECT
    week_post,
    ROUND(ctrl_per_u, 4) AS control_orders_per_user,
    ROUND(treat_per_u, 4) AS free_delivery_orders_per_user,
    ROUND(100.0 * (treat_per_u - ctrl_per_u) / ctrl_per_u, 2) AS weekly_lift_pct
FROM pivoted
ORDER BY week_post;
