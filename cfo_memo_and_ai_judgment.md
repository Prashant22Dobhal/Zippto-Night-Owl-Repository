# M6: CFO Decision Memo — Zippto Night Owl

**To:** Chief Financial Officer & VP of Growth, Zippto  
**From:** Data Analytics  
**Subject:** Recommendation on Midnight–4 AM Delivery & Free-Delivery Experiment  

---

## Decision
**Keep night delivery selectively, but restructure it immediately:**
1. **End the free-delivery subsidy** across all 4 cities.
2. **Trim operating hours to 00:00–02:00 IST** in **Bengaluru and Mumbai** (cutting the deeply unprofitable 02:00–04:00 window).
3. **Pause night operations in Hyderabad and Gurugram** until dark-store order density can support fixed staffing costs.

---

## 3 Pieces of Evidence

### 1. Profitability Is Strictly a Function of Hour & City Density
Overall night contribution margin is **-₹21.52/order** (vs. **+₹97.17/order** daytime), losing ₹6.3L over 8 weeks. However, the losses are heavily concentrated:
* **By Hour:** `00:00–01:00 IST` is already profitable (**+₹6.90/order** on 12,281 orders), while `02:00–03:00` loses **-₹48.22/order** and `03:00–04:00` loses **-₹124.64/order** as fixed store costs (₹575/store-hour) spread over thin demand.
* **By City:** **Bengaluru (-₹1.77/order)** and **Mumbai (-₹9.41/order)** are near break-even even with the 02:00–04:00 drag and free-delivery subsidy, whereas **Hyderabad (-₹52.14/order)** and **Gurugram (-₹50.65/order)** bleed cash due to half the order volume across the same 4 night-enabled stores per city.

### 2. Free Delivery Burns Margin Without Building a Lasting Habit
The 50/50 randomized experiment passed balance checks (SRM p = 0.3389; 21,098 Treatment vs. 20,902 Control) and proves Growth's "habit" thesis is a novelty effect:
* **Margin Destruction:** Waiving delivery fees cut variable margin per assigned user by **-30.96%** (₹27.82 vs. ₹40.30, p = 5.5e-48) and did **not** statistically lift night conversion (21.53% vs. 21.18%, p = 0.377) or AOV (₹475.54 vs. ₹474.54, p = 0.707).
* **Novelty Decay:** Weekly lift in night orders per user fell monotonically from **+36.57% in Week 1** to **+12.05% in Week 3**, **+7.47% in Week 7**, and **-0.03% in Week 8**.
* **No Daytime Halo:** Post-launch daytime orders per user were statistically unchanged (3.45 vs. 3.42, +0.95%, p = 0.275).

### 3. Organic Night Demand Is Sticky Without Subsidies
Even in the Control group paying full delivery fees, night users ordered consistently (~0.08 orders/user/week across all 8 weeks), overall night repeat rate reached **85.72%**, and on-time delivery hit **80.31%** (outperforming daytime's 66.58%). Ending the free-delivery subsidy immediately restores **+₹24.73/order** in variable margin, pushing 00:00–02:00 in Bengaluru and Mumbai firmly into profit.

---

## Key Risks & Mitigations
* **Customer Churn in Paused Cities:** Pausing Hyderabad and Gurugram risks losing ~3,100 active night customers to quick-commerce rivals. *Mitigation:* Offer scheduled morning delivery promos to affected users and re-open 00:00–01:00 only on Friday/Saturday peaks if density warrants.
* **Elevated Night Refund Rate (2.72% vs. 1.81% Day):** Night orders suffer 50% higher refund rates, likely from dark-store inventory mismatches or late-night picking errors. *Mitigation:* Audit night-shift SKU stockouts before scaling 00:00–02:00.
* **Softening Baseline Demand:** Overall weekly night volume trended down slightly (-52 orders/week, forecasting ~3,280–3,440 orders/week over the next 4 weeks) as the launch novelty faded; fixed store staffing should be flexed dynamically rather than locked into 4-hour blocks.

---

# M7: AI Judgment — How AI Helped, Verification, and Where It Was Wrong

* **Where AI Helped:** Accelerated boilerplate code for the DuckDB SQL pipeline, vectorized timestamp conversion (`UTC -> Asia/Kolkata`), Welch's t-tests / SRM Chi-square checks, and the interactive Streamlit dashboard layout.
* **How We Checked It:** Reconciled every intermediate row count against raw totals (`340,249` raw → `316,981` clean delivered), verified timezone conversion boundaries around `2026-09-28 00:00 IST` (confirming `legacy_pos` rows shifted by +5h30m), and cross-checked Q1–Q12 outputs independently across both Pandas and SQL.
* **One Concrete Place AI Was Wrong:** In the initial cleaning pass, AI assumed `REFUNDED` rows shared the exact same `order_id` as `DELIVERED` rows and left-joined on `order_id` directly—producing a **0.00% refund rate** for both Night and Day (Q9) and overstating Net GMV (Q2). By inspecting sample `REFUNDED` rows directly, we caught that refund IDs carry a `-R` suffix (e.g., `O0306630-R`). Stripping `-R` before joining matched **100% (10,005 / 10,005)** of refund rows and corrected Q9 to **2.72% (Night)** and **1.81% (Day)**.
