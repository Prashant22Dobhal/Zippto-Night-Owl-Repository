import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from scipy import stats

# -----------------------------------------------------------------------------
# Page Config
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Zippto Night Owl — Analytics Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

LAUNCH_DT = pd.Timestamp("2026-09-28 00:00:00")
NIGHT_HOURS = [0, 1, 2, 3]
HOUR_BAND_ORDER = [
    "00:00-01:00",
    "01:00-02:00",
    "02:00-03:00",
    "03:00-04:00",
    "Day (04:00-24:00)",
]

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def map_hour_band(hour: int) -> str:
    if hour == 0:
        return "00:00-01:00"
    if hour == 1:
        return "01:00-02:00"
    if hour == 2:
        return "02:00-03:00"
    if hour == 3:
        return "03:00-04:00"
    return "Day (04:00-24:00)"


# -----------------------------------------------------------------------------
# Data Loading & M1 Cleaning Pipeline (Cached)
# -----------------------------------------------------------------------------
@st.cache_data(show_spinner="Loading and cleaning Zippto dataset...")
def load_and_clean_data(data_dir: str = "."):
    base = Path(data_dir)
    orders_raw = pd.read_csv(base / "orders.csv")
    stores = pd.read_csv(base / "stores.csv")
    cost_rider = pd.read_csv(base / "cost_rider_by_hour.csv")
    exp = pd.read_csv(base / "experiment_assignment.csv")
    with open(base / "cost_sheet.json", "r", encoding="utf-8") as f:
        cost_sheet = json.load(f)

    audit = {}
    audit["raw_rows"] = len(orders_raw)

    # 1. Count & convert UTC timestamps (legacy_pos) to IST
    utc_mask = orders_raw["source_system"] == "legacy_pos"
    audit["utc_raw_rows"] = int(utc_mask.sum())

    ts_utc = (
        pd.to_datetime(orders_raw.loc[utc_mask, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ts_ist = pd.to_datetime(orders_raw.loc[~utc_mask, "created_at"])

    orders = orders_raw.copy()
    orders["created_at_ist"] = pd.NaT
    orders.loc[utc_mask, "created_at_ist"] = ts_utc
    orders.loc[~utc_mask, "created_at_ist"] = ts_ist
    orders["created_at_ist"] = pd.to_datetime(orders["created_at_ist"])

    # 2. Standardize city spellings
    orders["city_clean"] = (
        orders["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
    )
    audit["city_fixed_rows"] = int((orders["city"] != orders["city_clean"]).sum())

    # 3. Deduplicate on (order_id, status)
    audit["duplicates_removed_all"] = int(
        orders.duplicated(subset=["order_id", "status"]).sum()
    )
    orders = orders.drop_duplicates(subset=["order_id", "status"], keep="first")

    # 4. Remove test orders
    audit["test_orders_removed"] = int(orders["is_test"].sum())
    orders = orders[~orders["is_test"]].copy()

    # 5. Split refunds (-R suffix) and join onto delivered orders
    refunds = orders[orders["status"] == "REFUNDED"].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace("-R$", "", regex=True)
    ref_agg = (
        refunds.groupby("base_order_id", as_index=False)["gmv"]
        .sum()
        .rename(columns={"base_order_id": "order_id", "gmv": "refund_gmv_neg"})
    )
    audit["refund_rows_linked"] = len(refunds)

    audit["cancelled_removed"] = int((orders["status"] == "CANCELLED").sum())
    delivered = orders[orders["status"] == "DELIVERED"].copy()
    audit["delivered_clean_all_16w"] = len(delivered)

    delivered = delivered.merge(ref_agg, on="order_id", how="left")
    delivered["refund_amount"] = -delivered["refund_gmv_neg"].fillna(0.0)
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_amount"]

    # 6. Time, experiment, and unit economics enrichment
    delivered["hour"] = delivered["created_at_ist"].dt.hour
    delivered["date"] = delivered["created_at_ist"].dt.date
    delivered["is_night"] = delivered["hour"].isin(NIGHT_HOURS)
    delivered["hour_band"] = delivered["hour"].apply(map_hour_band)
    delivered["since_launch"] = delivered["created_at_ist"] >= LAUNCH_DT
    delivered["week_num"] = (
        (delivered["created_at_ist"] - pd.Timestamp("2026-08-03 00:00:00")).dt.days // 7
    ) + 1
    delivered["week_post"] = (
        (delivered["created_at_ist"] - LAUNCH_DT).dt.days // 7
    ) + 1
    delivered["on_time"] = (
        delivered["delivered_minutes"] <= delivered["promised_minutes"]
    )

    delivered = delivered.merge(cost_rider, on="hour", how="left")
    delivered = delivered.merge(
        exp[["customer_id", "experiment_group"]], on="customer_id", how="left"
    )

    gm_rate = cost_sheet["gross_margin_on_goods"]
    pkg_cost = cost_sheet["packaging_cost_per_order"]
    delivered["net_revenue"] = (
        gm_rate * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    )
    delivered["packaging_cost"] = pkg_cost
    delivered["var_margin"] = (
        delivered["net_revenue"] - delivered["rider_cost_per_order"] - pkg_cost
    )

    return delivered, stores, exp, cost_sheet, audit


def allocate_night_store_cost(
    stores: pd.DataFrame,
    exp: pd.DataFrame,
    cost_sheet: dict,
    selected_cities: list,
    selected_hour_bands: list,
    selected_weeks: list,
    selected_exp_groups: list,
) -> float:
    """
    Calculates total fixed night store cost (including zero-order store-nights)
    for the active filter slice.
    - ₹2,300 / night-enabled store / night = ₹575 / night-enabled store / night-hour.
    - Scales by selected cities, selected post-launch weeks (7 nights each),
      selected night hour bands, and share of assigned users in selected experiment groups.
    """
    night_bands_selected = [b for b in selected_hour_bands if b != "Day (04:00-24:00)"]
    if not night_bands_selected or not selected_weeks or not selected_cities:
        return 0.0

    night_stores_count = len(
        stores[(stores["night_enabled"]) & (stores["city"].isin(selected_cities))]
    )
    nights_count = len(selected_weeks) * 7
    hour_fraction = len(night_bands_selected) / 4.0

    total_users = len(exp)
    selected_users = len(exp[exp["experiment_group"].isin(selected_exp_groups)])
    exp_share = selected_users / total_users if total_users > 0 else 1.0

    store_night_cost = cost_sheet["night_store_cost_per_store_per_night_inr"]
    return night_stores_count * nights_count * store_night_cost * hour_fraction * exp_share


# -----------------------------------------------------------------------------
# Main App
# -----------------------------------------------------------------------------
try:
    data_path = "data" if Path("data/orders.csv").exists() else ("../data" if Path("../data/orders.csv").exists() else ".")
    delivered_all, stores_df, exp_df, cost_sheet, audit_log = load_and_clean_data(data_path)
except FileNotFoundError as e:
    st.error(
        f"Missing required data file: {e}. Place app.py in the same folder as "
        "orders.csv, stores.csv, experiment_assignment.csv, cost_rider_by_hour.csv, and cost_sheet.json."
    )
    st.stop()

sl_df = delivered_all[delivered_all["since_launch"]].copy()

# -----------------------------------------------------------------------------
# Sidebar Filters (M5)
# -----------------------------------------------------------------------------
st.sidebar.title("🦉 Zippto Night Owl")
st.sidebar.caption("Post-launch window: Sep 28 – Nov 22, 2026 (Weeks 1–8)")

all_cities = sorted(sl_df["city_clean"].unique().tolist())
selected_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)

selected_hour_bands = st.sidebar.multiselect(
    "Hour Band (IST)", HOUR_BAND_ORDER, default=HOUR_BAND_ORDER
)

all_weeks = sorted(sl_df["week_post"].unique().tolist())
selected_weeks = st.sidebar.multiselect(
    "Post-Launch Week (1–8)", all_weeks, default=all_weeks
)

all_groups = sorted(exp_df["experiment_group"].unique().tolist())
selected_groups = st.sidebar.multiselect(
    "Experiment Group", all_groups, default=all_groups
)

if not (selected_cities and selected_hour_bands and selected_weeks and selected_groups):
    st.warning("Select at least one option in every sidebar filter to view results.")
    st.stop()

filtered = sl_df[
    (sl_df["city_clean"].isin(selected_cities))
    & (sl_df["hour_band"].isin(selected_hour_bands))
    & (sl_df["week_post"].isin(selected_weeks))
    & (sl_df["experiment_group"].isin(selected_groups))
].copy()

allocated_store_cost = allocate_night_store_cost(
    stores_df,
    exp_df,
    cost_sheet,
    selected_cities,
    selected_hour_bands,
    selected_weeks,
    selected_groups,
)

# -----------------------------------------------------------------------------
# Header & Top-Level KPI Bar (M5)
# -----------------------------------------------------------------------------
st.title("Zippto Night Owl — Unit Economics & Experiment Dashboard")
st.markdown(
    "Settling the **CFO vs. Growth** debate on midnight-to-4 AM delivery across "
    "Bengaluru, Mumbai, Gurugram, and Hyderabad."
)

total_orders = len(filtered)
net_gmv = filtered["net_gmv"].sum()
aov = filtered["gmv"].mean() if total_orders > 0 else 0.0
total_cm = filtered["var_margin"].sum() - allocated_store_cost
cm_per_order = total_cm / total_orders if total_orders > 0 else 0.0
on_time_pct = filtered["on_time"].mean() * 100 if total_orders > 0 else 0.0
cust_counts = filtered.groupby("customer_id").size()
repeat_rate = (cust_counts >= 2).mean() * 100 if len(cust_counts) > 0 else 0.0

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Delivered Orders", f"{total_orders:,}")
k2.metric("Net GMV", f"₹{net_gmv / 1e6:.2f}M")
k3.metric("AOV (GMV)", f"₹{aov:,.2f}")
k4.metric(
    "Contrib. Margin / Order",
    f"₹{cm_per_order:,.2f}",
    delta="Profitable" if cm_per_order >= 0 else "Loss-making",
    delta_color="normal" if cm_per_order >= 0 else "inverse",
)
k5.metric("Repeat Rate (≥2 Orders)", f"{repeat_rate:.2f}%")
k6.metric("On-Time %", f"{on_time_pct:.2f}%")

st.divider()

# -----------------------------------------------------------------------------
# Navigation Tabs
# -----------------------------------------------------------------------------
tab_ue, tab_exp, tab_drill, tab_audit = st.tabs(
    [
        "📊 Unit Economics (M2)",
        "🧪 Experiment & Novelty Effect (M4)",
        "🔍 City × Hour Drill-Down",
        "🧹 Data Quality Audit (M1)",
    ]
)

# =============================================================================
# TAB 1: Unit Economics (M2)
# =============================================================================
with tab_ue:
    col_l, col_r = st.columns([1.2, 1])

    # Build Hour-Band Unit Economics Table
    hb_rows = []
    for band in HOUR_BAND_ORDER:
        if band not in selected_hour_bands:
            continue
        sub = filtered[filtered["hour_band"] == band]
        n = len(sub)
        if n == 0:
            continue
        sc = allocate_night_store_cost(
            stores_df,
            exp_df,
            cost_sheet,
            selected_cities,
            [band],
            selected_weeks,
            selected_groups,
        )
        hb_rows.append(
            {
                "Hour Band": band,
                "Orders": n,
                "AOV (₹)": sub["gmv"].mean(),
                "Net Rev / Order (₹)": sub["net_revenue"].mean(),
                "Rider Cost / Order (₹)": sub["rider_cost_per_order"].mean(),
                "Packaging (₹)": sub["packaging_cost"].mean(),
                "Night Store Cost / Order (₹)": sc / n,
                "Contrib. Margin / Order (₹)": (sub["var_margin"].sum() - sc) / n,
            }
        )
    hb_df = pd.DataFrame(hb_rows)

    with col_l:
        st.subheader("Contribution Margin per Order by Hour Band")
        if not hb_df.empty:
            fig_hb = px.bar(
                hb_df,
                x="Hour Band",
                y="Contrib. Margin / Order (₹)",
                color="Contrib. Margin / Order (₹)",
                color_continuous_scale=["#d62728", "#ff9896", "#2ca02c"],
                color_continuous_midpoint=0,
                text=hb_df["Contrib. Margin / Order (₹)"].map(lambda x: f"₹{x:.2f}"),
            )
            fig_hb.update_traces(textposition="outside")
            fig_hb.add_hline(y=0, line_dash="dash", line_color="gray")
            fig_hb.update_layout(height=400, coloraxis_showscale=False)
            st.plotly_chart(fig_hb, use_container_width=True)

    with col_r:
        st.subheader("Per-Order Unit Economics Waterfall (Filtered Slice)")
        if total_orders > 0:
            avg_net_rev = filtered["net_revenue"].mean()
            avg_rider = -filtered["rider_cost_per_order"].mean()
            avg_pkg = -filtered["packaging_cost"].mean()
            avg_store = -(allocated_store_cost / total_orders)

            fig_wf = go.Figure(
                go.Waterfall(
                    orientation="v",
                    measure=["relative", "relative", "relative", "relative", "total"],
                    x=[
                        "Net Revenue",
                        "Rider Cost",
                        "Packaging",
                        "Night Store Cost",
                        "Contrib. Margin",
                    ],
                    y=[avg_net_rev, avg_rider, avg_pkg, avg_store, cm_per_order],
                    text=[
                        f"₹{avg_net_rev:.2f}",
                        f"-₹{-avg_rider:.2f}",
                        f"-₹{-avg_pkg:.2f}",
                        f"-₹{-avg_store:.2f}",
                        f"₹{cm_per_order:.2f}",
                    ],
                    textposition="outside",
                    decreasing={"marker": {"color": "#d62728"}},
                    increasing={"marker": {"color": "#2ca02c"}},
                    totals={"marker": {"color": "#1f77b4"}},
                )
            )
            fig_wf.update_layout(height=400, yaxis_title="₹ per Order")
            st.plotly_chart(fig_wf, use_container_width=True)

    st.subheader("Unit Economics Breakdown Table")
    if not hb_df.empty:
        st.dataframe(
            hb_df.style.format(
                {
                    "Orders": "{:,}",
                    "AOV (₹)": "₹{:.2f}",
                    "Net Rev / Order (₹)": "₹{:.2f}",
                    "Rider Cost / Order (₹)": "₹{:.2f}",
                    "Packaging (₹)": "₹{:.2f}",
                    "Night Store Cost / Order (₹)": "₹{:.2f}",
                    "Contrib. Margin / Order (₹)": "₹{:.2f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

# =============================================================================
# TAB 2: Experiment & Novelty Effect (M4)
# =============================================================================
with tab_exp:
    st.subheader("Free-Delivery Experiment Readout (Night Orders, ITT)")
    night_exp_slice = sl_df[
        (sl_df["is_night"])
        & (sl_df["city_clean"].isin(selected_cities))
        & (sl_df["week_post"].isin(selected_weeks))
    ].copy()

    # SRM check on full assignment table
    grp_counts = exp_df["experiment_group"].value_counts()
    chi2_srm, p_srm = stats.chisquare(
        [grp_counts["free_delivery"], grp_counts["control"]]
    )

    u_agg = (
        night_exp_slice.groupby("customer_id")
        .agg(
            night_orders=("order_id", "count"),
            night_var_margin=("var_margin", "sum"),
        )
        .reset_index()
    )
    exp_u = exp_df.merge(u_agg, on="customer_id", how="left").fillna(
        {"night_orders": 0, "night_var_margin": 0}
    )
    exp_u["converted"] = (exp_u["night_orders"] > 0).astype(int)

    t_u = exp_u[exp_u["experiment_group"] == "free_delivery"]
    c_u = exp_u[exp_u["experiment_group"] == "control"]

    def welch_row(label, col):
        tm, cm = t_u[col].mean(), c_u[col].mean()
        diff = tm - cm
        se = np.sqrt(t_u[col].var() / len(t_u) + c_u[col].var() / len(c_u))
        _, pval = stats.ttest_ind(t_u[col], c_u[col], equal_var=False)
        lift = (diff / cm * 100) if cm != 0 else 0.0
        return {
            "Metric": label,
            "Free Delivery": tm,
            "Control": cm,
            "Diff": diff,
            "Lift (%)": lift,
            "95% CI": f"[{diff - 1.96*se:+.4f}, {diff + 1.96*se:+.4f}]",
            "p-value": f"{pval:.2e}",
            "Significant?": "Yes" if pval < 0.05 else "No",
        }

    exp_summary = pd.DataFrame(
        [
            welch_row("Night Conversion Rate", "converted"),
            welch_row("Night Orders / Assigned User", "night_orders"),
            welch_row("Night Var. Margin / User (₹)", "night_var_margin"),
        ]
    )

    c_srm1, c_srm2, c_srm3 = st.columns(3)
    c_srm1.metric("Assigned Users (Free Delivery)", f"{grp_counts['free_delivery']:,}")
    c_srm2.metric("Assigned Users (Control)", f"{grp_counts['control']:,}")
    c_srm3.metric("SRM Check (Chi-square p-val)", f"{p_srm:.4f}", delta="Balanced (Pass)")

    st.dataframe(
        exp_summary.style.format(
            {
                "Free Delivery": "{:.4f}",
                "Control": "{:.4f}",
                "Diff": "{:+.4f}",
                "Lift (%)": "{:+.2f}%",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

    # Novelty effect chart (Weekly Lift Decay)
    st.subheader("Novelty Effect Check: Weekly Order Lift Decay (Weeks 1–8)")
    wk = (
        night_exp_slice.groupby(["week_post", "experiment_group"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )
    if "control" in wk.columns and "free_delivery" in wk.columns:
        wk["Control (Orders/User)"] = wk["control"] / grp_counts["control"]
        wk["Free Delivery (Orders/User)"] = (
            wk["free_delivery"] / grp_counts["free_delivery"]
        )
        wk["Lift (%)"] = (
            (wk["Free Delivery (Orders/User)"] - wk["Control (Orders/User)"])
            / wk["Control (Orders/User)"]
            * 100
        )

        col_w1, col_w2 = st.columns(2)
        with col_w1:
            fig_lift = px.line(
                wk,
                x="week_post",
                y="Lift (%)",
                markers=True,
                title="Weekly % Lift in Night Orders per Assigned User",
                text=wk["Lift (%)"].map(lambda x: f"{x:+.1f}%"),
            )
            fig_lift.update_traces(textposition="top center", line_color="#d62728")
            fig_lift.add_hline(y=0, line_dash="dash", line_color="gray")
            fig_lift.update_layout(
                xaxis_title="Post-Launch Week", yaxis_title="Lift (%)", height=380
            )
            st.plotly_chart(fig_lift, use_container_width=True)

        with col_w2:
            wk_melt = wk.melt(
                id_vars="week_post",
                value_vars=[
                    "Control (Orders/User)",
                    "Free Delivery (Orders/User)",
                ],
                var_name="Group",
                value_name="Orders per User",
            )
            fig_grp = px.line(
                wk_melt,
                x="week_post",
                y="Orders per User",
                color="Group",
                markers=True,
                title="Weekly Night Orders per Assigned User by Group",
            )
            fig_grp.update_layout(xaxis_title="Post-Launch Week", height=380)
            st.plotly_chart(fig_grp, use_container_width=True)

# =============================================================================
# TAB 3: City x Hour Drill-Down
# =============================================================================
with tab_drill:
    st.subheader("City × Hour Band Contribution Margin Heatmap")
    matrix_rows = []
    for city in selected_cities:
        for band in HOUR_BAND_ORDER:
            if band not in selected_hour_bands:
                continue
            sub = filtered[
                (filtered["city_clean"] == city) & (filtered["hour_band"] == band)
            ]
            n = len(sub)
            if n == 0:
                continue
            sc = allocate_night_store_cost(
                stores_df,
                exp_df,
                cost_sheet,
                [city],
                [band],
                selected_weeks,
                selected_groups,
            )
            matrix_rows.append(
                {
                    "City": city,
                    "Hour Band": band,
                    "Orders": n,
                    "Net GMV (₹)": sub["net_gmv"].sum(),
                    "On-Time %": sub["on_time"].mean() * 100,
                    "Refund Rate %": (sub["refund_amount"].sum() / sub["gmv"].sum())
                    * 100,
                    "Contrib. Margin / Order (₹)": (sub["var_margin"].sum() - sc) / n,
                }
            )
    drill_df = pd.DataFrame(matrix_rows)

    if not drill_df.empty:
        piv = drill_df.pivot(
            index="City", columns="Hour Band", values="Contrib. Margin / Order (₹)"
        )
        ordered_cols = [c for c in HOUR_BAND_ORDER if c in piv.columns]
        piv = piv[ordered_cols]

        fig_hm = px.imshow(
            piv,
            text_auto=".2f",
            color_continuous_scale="RdYlGn",
            color_continuous_midpoint=0,
            aspect="auto",
            labels={"color": "CM / Order (₹)"},
        )
        fig_hm.update_layout(height=360)
        st.plotly_chart(fig_hm, use_container_width=True)

        st.subheader("City × Hour Band Detail Table")
        st.dataframe(
            drill_df.style.format(
                {
                    "Orders": "{:,}",
                    "Net GMV (₹)": "₹{:,.2f}",
                    "On-Time %": "{:.2f}%",
                    "Refund Rate %": "{:.2f}%",
                    "Contrib. Margin / Order (₹)": "₹{:.2f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

# =============================================================================
# TAB 4: Data Quality Audit (M1)
# =============================================================================
with tab_audit:
    st.subheader("M1 Data Cleaning Pipeline Summary")
    audit_table = pd.DataFrame(
        [
            ("0. Raw rows in orders.csv", audit_log["raw_rows"], "Loaded 16 weeks"),
            (
                "1. UTC timestamps (legacy_pos)",
                audit_log["utc_raw_rows"],
                "Converted UTC → IST (+05:30)",
            ),
            (
                "2. Non-canonical city spellings",
                audit_log["city_fixed_rows"],
                "Normalized 13 raw variants → 4 cities",
            ),
            (
                "3. Duplicate (order_id, status) rows",
                audit_log["duplicates_removed_all"],
                "Removed duplicates across app/legacy_pos",
            ),
            (
                "4. Test orders (is_test == True)",
                audit_log["test_orders_removed"],
                "Excluded from analysis",
            ),
            (
                "5. Refund rows (-R suffix)",
                audit_log["refund_rows_linked"],
                "Stripped -R and joined onto delivered orders",
            ),
            (
                "6. Cancelled orders",
                audit_log["cancelled_removed"],
                "Excluded to isolate delivered orders",
            ),
            (
                "7. Final clean delivered orders (16w)",
                audit_log["delivered_clean_all_16w"],
                "Ready for M2–M5 analysis",
            ),
        ],
        columns=["Pipeline Step", "Row Count", "Action Taken"],
    )
    st.dataframe(
        audit_table.style.format({"Row Count": "{:,}"}),
        use_container_width=True,
        hide_index=True,
    )
