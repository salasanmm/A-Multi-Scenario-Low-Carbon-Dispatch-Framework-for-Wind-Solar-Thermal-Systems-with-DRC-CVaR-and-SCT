# Proposed Wind-Solar-Thermal UC-ED

`proposed_core.py` implements the Proposed model used in the paper on low-carbon unit commitment and economic dispatch for wind-solar-thermal power systems. Based on the modified IEEE 118-bus system, it coordinates thermal-unit commitment with scenario-dependent dispatch, renewable-energy accommodation, dynamic reserve, transmission flows, CVaR risk control, and stepped carbon trading.

The model uses three representative wind, PV, and load scenarios with probabilities 0.2, 0.6, and 0.2. Wind and PV are scaled by 0.8, 1.0, and 1.2; load is scaled by 1.05, 1.0, and 0.95. A common thermal-unit commitment is shared across scenarios, while dispatch and reserve decisions are optimized by scenario at 10-minute intervals. Network flows are represented by a PTDF matrix. Line-flow exceedances and reserve shortfalls are represented by penalized slack variables. The objective combines probability-weighted operating costs, risk-weighted CVaR (`alpha = 0.95`, `beta = 0.2`), and quota-based stepped carbon-trading cost.

Model inputs comprise generator parameters, network and PTDF data, initial unit states, and baseline wind, PV, and load profiles. The code reports daily operating costs, emissions, VaR thresholds, and CVaR results in `daily_results.csv`.
