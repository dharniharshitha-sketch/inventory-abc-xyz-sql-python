import sqlite3
import random
import math
import pandas as pd
import matplotlib.pyplot as plt

# ---------------------------------------------------------
# 1. BUILD RELATIONAL SUPPLY CHAIN DATABASE (SQLite)
# ---------------------------------------------------------
conn = sqlite3.connect("supply_chain.db")
cursor = conn.cursor()

cursor.executescript("""
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS weekly_demand;

CREATE TABLE products (
    sku_id TEXT PRIMARY KEY,
    product_name TEXT,
    category TEXT,
    unit_cost_inr REAL,
    selling_price_inr REAL,
    lead_time_days INTEGER,
    current_stock INTEGER
);

CREATE TABLE weekly_demand (
    demand_id INTEGER PRIMARY KEY,
    sku_id TEXT,
    week_num INTEGER,
    units_sold INTEGER,
    FOREIGN KEY (sku_id) REFERENCES products(sku_id)
);
""")

# ---------------------------------------------------------
# 2. POPULATE REALISTIC SKU & 12-WEEK DEMAND DATA (80 SKUs)
# ---------------------------------------------------------
random.seed(2026)
categories = ["Electronics", "Personal Care", "Staples & Grocery", "Home Essentials"]

products_data = []
demand_data = []
demand_id = 1

for i in range(1, 81):
    sku = f"SKU-{100 + i}"
    cat = random.choice(categories)
    name = f"{cat[:4].upper()}-Item-{i:02d}"

    # Create realistic Pareto distribution (few high-value items, many low-value)
    if i <= 15:
        cost = round(random.uniform(1800, 5500), 2)
    elif i <= 45:
        cost = round(random.uniform(350, 1400), 2)
    else:
        cost = round(random.uniform(40, 280), 2)

    price = round(cost * random.uniform(1.25, 1.55), 2)
    lead_time = random.choice([2, 4, 7, 10])

    # Assign demand stability profile (Steady vs. Volatile)
    base_weekly_demand = random.randint(15, 120)
    volatility = random.choice(["Steady", "Moderate", "Erratic"])

    weekly_sales = []
    for wk in range(1, 13):
        if volatility == "Steady":
            sold = max(1, int(base_weekly_demand * random.uniform(0.90, 1.10)))
        elif volatility == "Moderate":
            sold = max(0, int(base_weekly_demand * random.uniform(0.65, 1.35)))
        else:
            sold = max(0, int(base_weekly_demand * random.uniform(0.10, 2.20)))

        weekly_sales.append(sold)
        demand_data.append((demand_id, sku, wk, sold))
        demand_id += 1

    # Simulate realistic stock levels (some understocked, some overstocked)
    avg_wk = sum(weekly_sales) / 12.0
    current_stock = int(avg_wk * random.uniform(0.2, 3.5))
    products_data.append((sku, name, cat, cost, price, lead_time, current_stock))

cursor.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?, ?, ?);", products_data)
cursor.executemany("INSERT INTO weekly_demand VALUES (?, ?, ?, ?);", demand_data)
conn.commit()

# ---------------------------------------------------------
# 3. SQL AGGREGATION & PARETO REVENUE SHARE (Window Functions)
# ---------------------------------------------------------
query_sku_metrics = """
WITH SkuSummary AS (
    SELECT 
        p.sku_id,
        p.product_name,
        p.category,
        p.unit_cost_inr,
        p.selling_price_inr,
        p.lead_time_days,
        p.current_stock,
        SUM(d.units_sold) AS total_units_12w,
        ROUND(AVG(d.units_sold), 2) AS avg_weekly_demand,
        ROUND(SUM(d.units_sold) * p.selling_price_inr, 2) AS total_revenue_inr
    FROM products p
    JOIN weekly_demand d ON p.sku_id = d.sku_id
    GROUP BY p.sku_id
),
RankedSkus AS (
    SELECT 
        *,
        ROUND(
            SUM(total_revenue_inr) OVER (ORDER BY total_revenue_inr DESC) * 100.0 /
            SUM(total_revenue_inr) OVER (), 2
        ) AS cumulative_rev_pct
    FROM SkuSummary
)
SELECT 
    *,
    CASE 
        WHEN cumulative_rev_pct <= 70.0 THEN 'A'
        WHEN cumulative_rev_pct <= 90.0 THEN 'B'
        ELSE 'C'
    END AS abc_class
FROM RankedSkus
ORDER BY total_revenue_inr DESC;
"""

df_skus = pd.read_sql_query(query_sku_metrics, conn)
df_raw_demand = pd.read_sql_query("SELECT sku_id, units_sold FROM weekly_demand;", conn)
conn.close()

# ---------------------------------------------------------
# 4. PYTHON DEMAND VOLATILITY (XYZ) & REORDER POINT MODELING
# ---------------------------------------------------------
# Calculate Coefficient of Variation (CV = StdDev / Mean) per SKU
volatility_stats = (
    df_raw_demand.groupby("sku_id")["units_sold"]
    .agg(std_demand="std", mean_demand="mean")
    .reset_index()
)
volatility_stats["cv"] = (volatility_stats["std_demand"] / volatility_stats["mean_demand"]).round(2)

df_master = pd.merge(df_skus, volatility_stats[["sku_id", "std_demand", "cv"]], on="sku_id")

def classify_xyz(cv):
    if cv <= 0.25:
        return "X"  # Highly predictable demand
    elif cv <= 0.55:
        return "Y"  # Moderate fluctuation
    return "Z"      # Erratic / spiky demand

df_master["xyz_class"] = df_master["cv"].apply(classify_xyz)
df_master["abc_xyz_matrix"] = df_master["abc_class"] + df_master["xyz_class"]

# Calculate Daily Demand, Safety Stock (95% service level, Z=1.65), and Reorder Point (ROP)
Z_SCORE = 1.65
df_master["avg_daily_demand"] = (df_master["avg_weekly_demand"] / 7.0).round(2)
df_master["daily_std"] = (df_master["std_demand"] / math.sqrt(7.0)).round(2)
df_master["safety_stock"] = (Z_SCORE * df_master["daily_std"] * df_master["lead_time_days"].apply(math.sqrt)).apply(math.ceil)
df_master["reorder_point"] = (df_master["avg_daily_demand"] * df_master["lead_time_days"] + df_master["safety_stock"]).apply(math.ceil)

def stock_action(row):
    if row["current_stock"] <= row["safety_stock"]:
        return "CRITICAL STOCKOUT RISK"
    elif row["current_stock"] <= row["reorder_point"]:
        return "REORDER NOW"
    elif row["current_stock"] > row["reorder_point"] * 2.5:
        return "OVERSTOCKED"
    return "HEALTHY"

df_master["inventory_status"] = df_master.apply(stock_action, axis=1)

# Summary aggregations
matrix_summary = (
    df_master.groupby("abc_class")
    .agg(
        SKU_Count=("sku_id", "count"),
        Total_Revenue_INR=("total_revenue_inr", "sum"),
        Avg_Stock=("current_stock", "mean")
    )
    .round(1)
    .reset_index()
)

status_counts = df_master["inventory_status"].value_counts()
urgent_reorders = df_master[df_master["inventory_status"].isin(["CRITICAL STOCKOUT RISK", "REORDER NOW"])].sort_values(
    by=["abc_class", "total_revenue_inr"], ascending=[True, False]
)

print("=== 1. ABC PARETO REVENUE CLASSIFICATION (SQL WINDOW FUNCTION) ===")
print(matrix_summary.to_string(index=False))

print("\n=== 2. INVENTORY HEALTH STATUS ACROSS 80 SKUs ===")
for status, cnt in status_counts.items():
    print(f"{status:<24} : {cnt} SKUs")

print(f"\n=== 3. TOP 10 URGENT REORDER ALERTS ({len(urgent_reorders)} Total SKUs Below ROP) ===")
cols = ["sku_id", "product_name", "abc_xyz_matrix", "current_stock", "reorder_point", "inventory_status"]
print(urgent_reorders[cols].head(10).to_string(index=False))

# ---------------------------------------------------------
# 5. EXPORT REPORTS & EXECUTIVE VISUALIZATION
# ---------------------------------------------------------
df_master.to_csv("inventory_abc_xyz_master.csv", index=False)
urgent_reorders.to_csv("urgent_reorder_alerts.csv", index=False)

fig, axes = plt.subplots(1, 2, figsize=(13, 5))

# Chart 1: Revenue Concentration by ABC Class
axes[0].bar(
    matrix_summary["abc_class"],
    matrix_summary["Total_Revenue_INR"] / 100000,
    color=["#1e8449", "#2874a6", "#95a5a6"],
    edgecolor="black"
)
axes[0].set_title("12-Week Revenue (INR Lakhs) by ABC Class")
axes[0].set_xlabel("ABC Pareto Class (A = Top 70% Revenue)")
axes[0].set_ylabel("Revenue (INR Lakhs)")

# Chart 2: SKU Inventory Status Breakdown
status_colors = {
    "CRITICAL STOCKOUT RISK": "#c0392b",
    "REORDER NOW": "#e67e22",
    "HEALTHY": "#27ae60",
    "OVERSTOCKED": "#8e44ad"
}
bar_colors = [status_colors.get(s, "#34495e") for s in status_counts.index]
axes[1].bar(status_counts.index, status_counts.values, color=bar_colors, edgecolor="black")
axes[1].set_title("SKU Count by Inventory Health Status")
axes[1].set_ylabel("Number of SKUs")
axes[1].tick_params(axis="x", rotation=15)

plt.tight_layout()
plt.savefig("inventory_optimization_dashboard.png", dpi=150)
print("\nGenerated SQLite DB, 2 CSV reports, and 'inventory_optimization_dashboard.png'.")