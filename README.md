# Zippto Night Owl — Midnight-to-4 AM Delivery Analysis

Settling the **CFO vs. Growth** debate on Zippto's midnight-to-4 AM grocery delivery pilot across Bengaluru, Mumbai, Gurugram, and Hyderabad.

## Executive Verdict
* **Decision:** End the free-delivery subsidy immediately, restrict night operations to **00:00–02:00 IST in Bengaluru and Mumbai**, and pause night delivery in **Hyderabad and Gurugram**.
* **Unit Economics (M2):** Night orders lose **-₹21.52/order** overall (vs. **+₹97.17/order** daytime), driven by low order density against ₹2,300/store-night fixed costs. However, **00:00–01:00 IST is already profitable (+₹6.90/order)**, while **03:00–04:00 IST loses -₹124.64/order**.
* **Experiment Readout (M4):** Free delivery passed randomization (SRM p = 0.3389) and lifted overall night orders/user by **+14.85%**, but **cut variable margin/user by -30.96%** (-₹12.48/user) with **zero significant conversion lift** (p = 0.377) and **zero daytime halo** (p = 0.275). Weekly lift decayed monotonically from **+36.57% in Week 1 to -0.03% in Week 8** (pure novelty effect).

## Live Deliverables
* **Report / CFO Memo:** `report/cfo_memo_and_ai_judgment.md` *(export to PDF or Google Doc for public link)*
* **12 Business Questions (M3):** `answers/answer_table.md`
* **Live Dashboard (M5):** Deploy `dashboard/app.py` on [Streamlit Community Cloud](https://share.streamlit.io)

## Repository Structure
```text
zippto-night-owl/
├── README.md
├── requirements.txt
├── .gitignore
├── data/                                    # Place extracted Zippto CSV/JSON files here
├── sql/
│   ├── 01_data_cleaning.sql                 # M1: Cleaning pipeline & audit counts (DuckDB)
│   ├── 02_12_business_questions.sql         # M3: All 12 business questions (DuckDB)
│   └── 03_unit_economics_and_experiment.sql # M2 & M4: Hour bands, cities, A/B test & novelty
├── notebooks/
│   └── zippto_night_owl_analysis.ipynb      # End-to-end Python notebook (M1–M4 + Bonus)
├── answers/
│   └── answer_table.md                      # M3: Verified answers + exact SQL queries
├── report/
│   └── cfo_memo_and_ai_judgment.md          # M6: 1-page CFO Memo & M7: AI Judgment
└── dashboard/
    └── app.py                               # M5: Interactive Streamlit dashboard
```

## Quick Start & Reproduction

### 1. Place Dataset Files
Extract the Zippto Night Owl v1.1 dataset (`orders.csv`, `stores.csv`, `customers.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`) into the `data/` directory.

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run SQL Pipeline (DuckDB)
```bash
duckdb zippto.duckdb < sql/01_data_cleaning.sql
duckdb zippto.duckdb < sql/02_12_business_questions.sql
duckdb zippto.duckdb < sql/03_unit_economics_and_experiment.sql
```

### 4. Run Jupyter Notebook
```bash
jupyter notebook notebooks/zippto_night_owl_analysis.ipynb
```

### 5. Launch Interactive Dashboard
```bash
streamlit run dashboard/app.py
```
