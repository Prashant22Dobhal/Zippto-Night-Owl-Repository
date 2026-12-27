-- ============================================================================
-- M1: Zippto Night Owl — Data Quality Audit & Cleaning Pipeline (DuckDB SQL)
-- Assumes raw CSV/JSON files are located in ./data/
-- ============================================================================

-- 1. Load raw tables
CREATE OR REPLACE TABLE raw_orders AS SELECT * FROM read_csv_auto('data/orders.csv');
CREATE OR REPLACE TABLE stores AS SELECT * FROM read_csv_auto('data/stores.csv');
CREATE OR REPLACE TABLE customers AS SELECT * FROM read_csv_auto('data/customers.csv');
CREATE OR REPLACE TABLE riders AS SELECT * FROM read_csv_auto('data/riders.csv');
CREATE OR REPLACE TABLE experiment_assignment AS SELECT * FROM read_csv_auto('data/experiment_assignment.csv');
CREATE OR REPLACE TABLE cost_rider_by_hour AS SELECT * FROM read_csv_auto('data/cost_rider_by_hour.csv');

-- 2. M1 Audit Counts (Before Cleaning)
SELECT '0_raw_rows' AS step, COUNT(*) AS row_count FROM raw_orders
UNION ALL
SELECT '1_utc_raw_rows', COUNT(*) FROM raw_orders WHERE source_system = 'legacy_pos'
UNION ALL
SELECT '2_test_rows_raw', COUNT(*) FROM raw_orders WHERE is_test = TRUE
UNION ALL
SELECT '3_duplicate_rows_all',
       COUNT(*) - COUNT(DISTINCT order_id || '|' || status)
FROM raw_orders;

-- 3. Standardize Timestamps (UTC -> IST) & City Spellings
CREATE OR REPLACE TABLE staged_orders AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city AS raw_city,
    CASE LOWER(TRIM(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE TRIM(city)
    END AS city_clean,
    source_system,
    CASE
        WHEN source_system = 'legacy_pos'
            THEN (CAST(created_at AS TIMESTAMPTZ) AT TIME ZONE 'Asia/Kolkata')
        ELSE CAST(created_at AS TIMESTAMP)
    END AS created_at_ist,
    status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    promo_code,
    CAST(promised_minutes AS DOUBLE) AS promised_minutes,
    CAST(delivered_minutes AS DOUBLE) AS delivered_minutes,
    CAST(is_test AS BOOLEAN) AS is_test
FROM raw_orders;

-- 4. Deduplicate on (order_id, status) and remove test orders
CREATE OR REPLACE TABLE dedup_orders AS
SELECT * EXCLUDE (rn)
FROM (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY order_id, status ORDER BY created_at_ist, source_system) AS rn
    FROM staged_orders
)
WHERE rn = 1
  AND is_test = FALSE;

-- 5. Extract & aggregate refund rows (strip '-R' suffix to match delivered order_id)
CREATE OR REPLACE TABLE refunds_agg AS
SELECT
    REGEXP_REPLACE(order_id, '-R$', '') AS base_order_id,
    SUM(-gmv) AS refund_amount
FROM dedup_orders
WHERE status = 'REFUNDED'
GROUP BY 1;

-- 6. Final cleaned DELIVERED orders table with unit economics fields
-- Cost sheet constants: gross_margin = 0.22, packaging = 7.0 INR/order
CREATE OR REPLACE TABLE clean_delivered_orders AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city_clean AS city,
    o.created_at_ist,
    EXTRACT(HOUR FROM o.created_at_ist) AS order_hour,
    CAST(o.created_at_ist AS DATE) AS order_date,
    EXTRACT(HOUR FROM o.created_at_ist) IN (0, 1, 2, 3) AS is_night,
    o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch,
    o.gmv,
    o.discount,
    o.delivery_fee,
    COALESCE(r.refund_amount, 0.0) AS refund_amount,
    o.gmv - COALESCE(r.refund_amount, 0.0) AS net_gmv,
    o.promised_minutes,
    o.delivered_minutes,
    (o.delivered_minutes <= o.promised_minutes) AS on_time,
    c.rider_cost_per_order,
    7.0 AS packaging_cost,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee) - c.rider_cost_per_order - 7.0 AS var_margin,
    e.experiment_group
FROM dedup_orders o
LEFT JOIN refunds_agg r
    ON o.order_id = r.base_order_id
LEFT JOIN cost_rider_by_hour c
    ON EXTRACT(HOUR FROM o.created_at_ist) = c.hour
LEFT JOIN experiment_assignment e
    ON o.customer_id = e.customer_id
WHERE o.status = 'DELIVERED';

-- 7. Convenience view for post-launch orders
CREATE OR REPLACE VIEW post_launch_orders AS
SELECT
    *,
    CAST(FLOOR(DATE_DIFF('day', TIMESTAMP '2026-09-28 00:00:00', created_at_ist) / 7) + 1 AS INT) AS week_post
FROM clean_delivered_orders
WHERE since_launch = TRUE;
