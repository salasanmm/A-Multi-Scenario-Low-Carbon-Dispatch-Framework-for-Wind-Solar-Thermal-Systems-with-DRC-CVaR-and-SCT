# Multi-Scenario Low-Carbon Dispatch Framework

Python implementation of an IEEE 118-bus unit-commitment and economic-dispatch model with renewable scenarios, dynamic reserve requirements, CVaR risk control, stepwise carbon trading, and PTDF-based line-flow constraints.

## What is included

- `src/uc118/`: the reusable data-loading, optimization, scenario, runner, and post-processing modules.
- `scripts/`: reproducible entry points for thermal, solar, multi-energy, innovation, and ablation runs.
- `data/ieee118new/`: the input data required by the model.
- `docs/`: file guide, MATLAB mapping, innovation-case notes, and ablation notes.

Generated figures, solver results, logs, IDE metadata, and Python bytecode are intentionally excluded from this source release.

## Requirements

Python 3.10+ and a working Gurobi installation/license are required. Install the Python dependencies with:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

## Examples

Run one day as a quick smoke test:

```powershell
python -m uc118.runner --mode multienergy --start-day 1 --end-day 1 --time-limit 60
```

Run the main scenarios:

```powershell
python scripts/run_thermal.py
python scripts/run_solar.py
python scripts/run_multienergy.py
python scripts/run_innovation.py
```

The solver writes generated CSV outputs to `results/`; that directory is ignored by Git.

## License

No license was added automatically. Add the license you want before redistributing the code under specific reuse terms.
