# File guide

## Project metadata

- `requirements.txt`: Python dependencies. Install this in PyCharm or a virtual environment.
- `pyproject.toml`: Makes `src/uc118` installable with `pip install -e .`.
- `.gitignore`: Ignores virtual environments, PyCharm settings, Python caches, and generated results.
- `README.md`: Setup and run instructions.

## Python package: `src/uc118`

- `__init__.py`: Marks `uc118` as a Python package.
- `config.py`: Scenario configuration. It defines `thermal`, `multienergy`, and `solar`, including input file names, cost switches, time limits, and default folders.
- `data.py`: Reads CSV files, converts MATLAB one-based bus IDs to Python zero-based indices, and reproduces MATLAB's daily reshape logic.
- `model.py`: Builds and solves the Gurobi MIQP unit commitment model for one day. This is the core replacement for YALMIP variables, objective, and constraints.
- `runner.py`: Command-line entry point. It loops over days, calls `model.solve_day`, and writes `power.csv`, `state.csv`, renewable output files, costs, solve times, and relaxation logs.
- `postprocess.py`: Calculates daily generation mix and renewable utilization from solver outputs.

## Scripts

- `scripts/run_thermal.py`: Convenience PyCharm script for the thermal-only scenario.
- `scripts/run_multienergy.py`: Convenience PyCharm script for the thermal + wind + solar scenario.
- `scripts/run_solar.py`: Convenience PyCharm script for the thermal + solar-only scenario.
- `scripts/postprocess.py`: Convenience PyCharm script for post-processing.

These scripts are thin wrappers. You can also run the package directly with `python -m uc118.runner`.

## Data

- `data/ieee118new/gen.csv`: Generator bus, min/max output, ramp rate, and min on/off data.
- `data/ieee118new/bus.csv`: IEEE 118-bus metadata.
- `data/ieee118new/branch.csv`: Transmission line limits and branch data.
- `data/ieee118new/all_busloads_144.csv`: Daily bus load profiles, 144 ten-minute intervals per day.
- `data/ieee118new/price.csv`: Quadratic/linear/fixed costs, carbon rate, and startup/shutdown cost.
- `data/ieee118new/ptdf.csv`: Precomputed PTDF matrix used in line flow constraints.
- `data/ieee118new/wind_production_high.csv`: Wind forecast input for the multienergy scenario.
- `data/ieee118new/solar_production_high.csv`: Solar forecast input for the multienergy scenario.
- `data/ieee118new/solar_production_only.csv`: Solar forecast input for the solar-only scenario.

## Output folders

- `results/`: Solver output CSV files are written here by scenario, such as `results/multienergy`, `results/solar`, and `results/thermal`.
- `docs/MATLAB_MAPPING.md`: Shows which original MATLAB scripts correspond to which Python commands.
