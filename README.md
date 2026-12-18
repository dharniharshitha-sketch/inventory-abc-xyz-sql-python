# Supply Chain Inventory Optimization & ABC-XYZ Forecasting (SQL + Python)

An end-to-end Supply Chain & Operations Analytics pipeline built with **SQLite (SQL)** and **Python (Pandas, Matplotlib)**. The project models 80 SKUs across 12 weeks of demand logs to classify inventory by revenue impact (**ABC Pareto analysis**) and demand volatility (**XYZ Coefficient of Variation**), computing dynamic **Safety Stock** and **Reorder Points (ROP)**.

## Analytical Methodology
1. **ABC Pareto Revenue Ranking (SQL Window Functions):** Uses cumulative window sums (`SUM() OVER (ORDER BY ...)`) to segment SKUs into Class **A** (top 70% revenue), Class **B** (next 20%), and Class **C** (bottom 10%).
2. **XYZ Demand Volatility Scoring (Python):** Calculates each SKU's Coefficient of Variation ($CV = \sigma / \mu$) across 12 weeks to separate steady-demand items (**X**) from erratic, spiky items (**Z**).
3. **Safety Stock & Reorder Point Engine:** Applies a 95% service-level Z-score ($Z = 1.65$) adjusted for supplier lead times to flag `CRITICAL STOCKOUT RISK`, `REORDER NOW`, and `OVERSTOCKED` SKUs into `urgent_reorder_alerts.csv`.

## Database Schema (`supply_chain.db`)
- **`products`**: `sku_id` (PK), `product_name`, `category`, `unit_cost_inr`, `selling_price_inr`, `lead_time_days`, `current_stock`
- **`weekly_demand`**: `demand_id` (PK), `sku_id` (FK), `week_num`, `units_sold`

## Tech Stack
- **SQL (SQLite3):** Multi-CTE queries, running total window functions (`SUM() OVER`), `JOIN`s, and `CASE` tiering.
- **Python (Pandas, Math, Matplotlib):** Statistical dispersion ($CV$), safety stock formulas, automated exception reporting, and executive charts.

## How to Run
```bash
pip install pandas matplotlib
python inventory_pipeline.py