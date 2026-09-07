# Ablation experiments

All ablation scenarios use the tuned paper `innovation` parameters as the base:

- wind file: `wind_production_high.csv`
- solar file: `solar_production_high.csv`
- uncertainty probabilities: `(0.2, 0.6, 0.2)`
- wind factors: `(0.8, 1.0, 1.2)`
- solar factors: `(0.8, 1.0, 1.2)`
- load factors: `(1.05, 1.0, 0.95)`
- wind curtailment cost: `8.0`
- solar curtailment cost: `35.0`
- flow relaxation penalty: `3000.0`
- time limit: `420.0`

Only the three innovation modules are switched on/off:

| Mode | Dynamic reserve | CVaR | Step carbon | Need to run |
|---|---:|---:|---:|---:|
| `ablation_none` | 0 | 0 | 0 | 0 |
| `ablation_reserve` | 1 | 0 | 0 | 1 |
| `ablation_cvar` | 0 | 1 | 0 | 1 |
| `ablation_carbon` | 0 | 0 | 1 | 1 |
| `ablation_reserve_cvar` | 1 | 1 | 0 | 1 |
| `ablation_reserve_carbon` | 1 | 0 | 1 | 1 |
| `ablation_cvar_carbon` | 0 | 1 | 1 | 1 |
| `ablation_all` | 1 | 1 | 1 | 0 |

`ablation_none` corresponds to the no-innovation reference under the same wind/PV/load scenario setting.
The paper already has the standard `multienergy` comparison result, so it normally does not need to be rerun.

`ablation_all` corresponds to the tuned `innovation` / Proposed result and normally does not need to be rerun.

Run the six required new ablation modes:

```powershell
conda activate wzxx1
cd C:\Users\Lenovo\Documents\Codex\2026-06-22\zhe\outputs\uc118_python
C:\Users\Lenovo\.conda\envs\wzxx1\python.exe scripts\run_ablation.py --start-day 1 --end-day 365
```

Resume from a specific day:

```powershell
C:\Users\Lenovo\.conda\envs\wzxx1\python.exe scripts\run_ablation.py --start-day 207 --end-day 365
```

Run only one ablation mode:

```powershell
C:\Users\Lenovo\.conda\envs\wzxx1\python.exe scripts\run_ablation.py --modes ablation_reserve_carbon --start-day 1 --end-day 365
```
