# MATLAB to Python mapping

| MATLAB file | Python equivalent | Notes |
| --- | --- | --- |
| `generate.m` | `python -m uc118.runner --mode thermal` | Thermal-only unit commitment. |
| `generate_multienergy.m` | `python -m uc118.runner --mode multienergy` | Thermal + wind + solar, with carbon, startup/shutdown, curtailment, and flow relaxation costs. |
| `generate_solar.m` | `python -m uc118.runner --mode solar` | Thermal + solar-only case. |
| `cal1.m` | `python -m uc118.postprocess --task mix` | Daily thermal/wind/solar generation share. |
| `cal.m` | `python -m uc118.postprocess --task utilization --mode multienergy` | Daily renewable utilization. |
| `cal_solar.m` | `python -m uc118.postprocess --task utilization --mode solar` | Solar utilization. |
| `ptdf.m` | Keep using existing `ptdf.csv` | The Python project consumes the precomputed PTDF matrix. |

Important indexing detail:

MATLAB used one-based bus IDs and `reshape(column, T_num, item_num)'`.
The Python loader converts bus IDs to zero-based indices and uses an equivalent
reshape so the time series layout matches the original scripts.
