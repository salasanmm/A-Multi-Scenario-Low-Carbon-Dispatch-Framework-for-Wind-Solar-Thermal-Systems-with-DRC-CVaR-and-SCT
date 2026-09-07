# Innovation Case

The new `innovation` scenario is intended as a paper comparison case:

```text
thermal       baseline thermal-only case
solar         thermal + solar case
multienergy   traditional thermal + wind + solar case
innovation    improved thermal + wind + solar case
```

The innovation case keeps the same wind and solar input files as `multienergy`
and adds four mechanisms:

1. Wind/solar/load uncertainty through three scenarios.
2. Dynamic up/down reserve chance-constraint approximation.
3. CVaR risk cost for high-cost tail scenarios.
4. Ladder carbon trading cost for excess thermal emissions.

Important parameters are in `src/uc118/config.py`:

```text
wind_curtailment_cost = 8.0
solar_curtailment_cost = 35.0
reserve_load_rate = 0.03
reserve_renewable_rate = 0.05
reserve_shortage_penalty = 50000.0
scenario_probabilities = (0.2, 0.6, 0.2)
wind_scenario_factors = (0.8, 1.0, 1.2)
solar_scenario_factors = (0.8, 1.0, 1.2)
load_scenario_factors = (1.05, 1.0, 0.95)
cvar_alpha = 0.95
cvar_weight = 0.05
carbon_quota_ratio = 0.90
carbon_step_size = 1000.0
carbon_step_prices = (20.0, 40.0, 80.0)
```

Run:

```powershell
python scripts/run_innovation.py
python scripts/postprocess.py --mode innovation
```

Outputs are written to:

```text
results/innovation
```

Paper interpretation:

```text
The model introduces wind/solar/load uncertainty, dynamic reserve chance
constraints, CVaR tail-risk cost, and ladder carbon trading. Compare it with
traditional multienergy dispatch by reporting expected cost, renewable
utilization, carbon emissions, CVaR/risk cost, reserve shortage, and flow
relaxation.
```
