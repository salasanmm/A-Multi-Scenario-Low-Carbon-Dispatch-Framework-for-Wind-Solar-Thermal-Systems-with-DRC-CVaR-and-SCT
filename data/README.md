# Data directory

The original MATLAB input dataset has been copied here:

```text
data\ieee118new
```

Only the CSV files required by the converted Python model are kept:

```text
all_busloads_144.csv
branch.csv
bus.csv
gen.csv
price.csv
ptdf.csv
wind_production_high.csv
solar_production_high.csv
solar_production_only.csv
```

The Python code uses this project-local path by default. You can still point to
another dataset folder explicitly:

```powershell
python -m uc118.runner --mode multienergy --data-dir E:\generate118\ieee118new --output-dir .\results
```
