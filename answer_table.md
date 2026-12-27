# M3: Zippto Night Owl — The 12 Business Questions (Answer Table)

All answers are computed on **cleaned, delivered orders** (duplicates removed, test orders excluded, city spellings normalized, `legacy_pos` UTC timestamps converted to IST, and `-R` refund rows linked to their base `order_id`).
* **Night:** `00:00–04:00 IST` | **Day:** `04:00–24:00 IST`
* **Since launch:** `>= 2026-09-28 00:00 IST` (56 nights across 8 weeks; 16 night-enabled stores = 896 store-nights)

| # | Business Question | Verified Answer | SQL Query (DuckDB) |
| :-: | :--- | :--- | :--- |
| **1** | Delivered orders after cleaning (all 16 weeks) | **316,981** | `SELECT COUNT(*) FROM clean_delivered_orders;` |
| **2** | Net GMV (GMV minus refunds) by city since launch, ranked | **1. Bengaluru:** ₹32,123,771.74<br>**2. Mumbai:** ₹29,164,027.49<br>**3. Gurugram:** ₹17,017,372.66<br>**4. Hyderabad:** ₹16,815,852.52 | `SELECT city, ROUND(SUM(net_gmv), 2) AS net_gmv FROM post_launch_orders GROUP BY city ORDER BY net_gmv DESC;` |
| **3** | Share of orders since launch that are night orders (%) | **16.89%** *(29,343 / 173,726)* | `SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) FROM post_launch_orders;` |
| **4** | Average order value (GMV) of night and day orders since launch | **Night:** ₹475.08<br>**Day:** ₹575.30 | `SELECT is_night, ROUND(AVG(gmv), 2) AS aov FROM post_launch_orders GROUP BY 1;` |
| **5** | On-time % (delivered ≤ promised minutes) for night and day since launch | **Night:** 80.31%<br>**Day:** 66.58% | `SELECT is_night, ROUND(100.0 * AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END), 2) FROM post_launch_orders GROUP BY 1;` |
| **6** | Contribution margin per order for night and day since launch (incl. zero-order store-nights) | **Night:** **-₹21.52**<br>**Day:** **+₹97.17** | `WITH spine AS (SELECT COUNT(*)*2300.0 AS sc FROM stores CROSS JOIN generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) WHERE night_enabled) SELECT is_night, ROUND((SUM(var_margin) - CASE WHEN is_night THEN MAX(sc) ELSE 0 END)/COUNT(*), 2) FROM post_launch_orders CROSS JOIN spine GROUP BY 1;` |
| **7** | City with the most negative contribution margin per night order | **Hyderabad (-₹52.14)** *(Gurugram: -₹50.65, Mumbai: -₹9.41, Bengaluru: -₹1.77)* | `WITH c_cost AS (SELECT city, COUNT(*)*56*2300.0 AS sc FROM stores WHERE night_enabled GROUP BY 1) SELECT o.city, ROUND((SUM(o.var_margin)-MAX(c.sc))/COUNT(*), 2) AS cm FROM post_launch_orders o JOIN c_cost c ON o.city=c.city WHERE o.is_night GROUP BY 1 ORDER BY cm ASC;` |
| **8** | Night repeat rate (% of night customers with ≥2 night orders since launch) | **85.72%** *(7,687 / 8,968)* | `WITH cn AS (SELECT customer_id, COUNT(*) AS n FROM post_launch_orders WHERE is_night GROUP BY 1) SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2)/COUNT(*), 2) FROM cn;` |
| **9** | Refund rate (refunded GMV as % of GMV) for night and day since launch | **Night:** 2.72%<br>**Day:** 1.81% | `SELECT is_night, ROUND(100.0 * SUM(refund_amount)/SUM(gmv), 2) FROM post_launch_orders GROUP BY 1;` |
| **10** | Duplicate order rows removed | **3,702** *(3,579 non-refund + 123 refund rows)* | `SELECT COUNT(*) - COUNT(DISTINCT order_id \|\| '\|' \|\| status) FROM raw_orders;` |
| **11** | Raw rows with timestamps in UTC | **102,224** | `SELECT COUNT(*) FROM raw_orders WHERE source_system = 'legacy_pos';` |
| **12** | Experiment: night orders per assigned user & % lift | **Free Delivery:** 0.7467<br>**Control:** 0.6501<br>**Lift:** **+14.85%** | `WITH u AS (SELECT e.experiment_group, e.customer_id, COUNT(o.order_id) AS n FROM experiment_assignment e LEFT JOIN post_launch_orders o ON e.customer_id=o.customer_id AND o.is_night GROUP BY 1,2) SELECT experiment_group, ROUND(AVG(n), 4) FROM u GROUP BY 1;` |
