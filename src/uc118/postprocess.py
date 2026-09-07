import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .config import DEFAULT_DATA_DIR, DEFAULT_OUTPUT_DIR, get_scenario
from .data import load_renewable_data


def calculate_generation_mix(output_dir: Path = DEFAULT_OUTPUT_DIR) -> pd.DataFrame:
    thermal = _read_optional_result(output_dir / "power.csv")
    wind = _read_optional_result(output_dir / "wind_labels.csv")
    solar = _read_optional_result(output_dir / "solar_labels.csv")

    headers_source = _first_existing_frame(thermal, solar, wind)
    if headers_source is None:
        raise FileNotFoundError(
            f"No generation output files found in {output_dir}. Run the solver first to create power/state files."
        )
    headers = headers_source.columns

    rows = []
    for col in headers:
        day = _day_from_instance(col)
        thermal_total = _sum_column(thermal, col)
        wind_total = _sum_column(wind, col)
        solar_total = _sum_column(solar, col)
        total = thermal_total + wind_total + solar_total
        if total > 1e-6:
            thermal_share = thermal_total / total * 100.0
            wind_share = wind_total / total * 100.0
            solar_share = solar_total / total * 100.0
        else:
            thermal_share = wind_share = solar_share = 0.0
        rows.append(
            {
                "Day_Index": day,
                "Thermal_Share_Percent": thermal_share,
                "Wind_Share_Percent": wind_share,
                "Solar_Share_Percent": solar_share,
            }
        )

    result = pd.DataFrame(rows)
    result.to_csv(output_dir / "generation_mix_ratios_daily.csv", index=False)
    return result


def calculate_renewable_utilization(
    mode: str = "multienergy",
    data_dir: Path = DEFAULT_DATA_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> pd.DataFrame:
    config = get_scenario(mode)
    wind_result = _read_optional_result(output_dir / "wind_labels.csv")
    solar_result = _read_optional_result(output_dir / "solar_labels.csv")
    wind_forecast = load_renewable_data(data_dir, config.wind_file, "wind", config.time_steps)
    solar_forecast = load_renewable_data(data_dir, config.solar_file, "solar", config.time_steps)

    headers = None
    for frame in (wind_result, solar_result):
        if frame is not None:
            headers = frame.columns
            break
    if headers is None:
        raise FileNotFoundError(
            f"No renewable output files found in {output_dir}. Run the solver first to create wind_labels/solar_labels files."
        )

    rows = []
    for col in headers:
        day = _day_from_instance(col)
        scheduled_wind = _sum_column(wind_result, col)
        scheduled_solar = _sum_column(solar_result, col)
        forecast_wind = _forecast_sum(wind_forecast, day)
        forecast_solar = _forecast_sum(solar_forecast, day)
        rows.append(
            {
                "Day_Index": day,
                "Wind_Utilization_Percent": _ratio(scheduled_wind, forecast_wind),
                "Solar_Utilization_Percent": _ratio(scheduled_solar, forecast_solar),
                "Combined_Utilization_Percent": _ratio(
                    scheduled_wind + scheduled_solar,
                    forecast_wind + forecast_solar,
                ),
            }
        )

    result = pd.DataFrame(rows)
    result.to_csv(output_dir / "renewable_utilization_ratios_daily.csv", index=False)
    return result


def _read_optional_result(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path)


def _first_existing_frame(*frames: pd.DataFrame | None) -> pd.DataFrame | None:
    for frame in frames:
        if frame is not None:
            return frame
    return None


def _sum_column(frame: pd.DataFrame | None, col: str) -> float:
    if frame is None or col not in frame:
        return 0.0
    return float(np.nansum(frame[col].to_numpy(dtype=float)))


def _forecast_sum(resource, day: int) -> float:
    if resource is None:
        return 0.0
    return float(np.nansum(resource.forecast_all_days[:, day - 1]))


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator * 100.0 if denominator > 1e-6 else 0.0


def _day_from_instance(name: str) -> int:
    match = re.search(r"\d+", name)
    if not match:
        raise ValueError(f"Cannot parse day index from column {name!r}.")
    return int(match.group(0))


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Post-process unit commitment outputs.")
    parser.add_argument("--task", choices=["mix", "utilization", "all"], default="all")
    parser.add_argument("--mode", choices=["thermal", "multienergy", "solar", "innovation"], default="multienergy")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser


def main() -> None:
    args = build_arg_parser().parse_args()
    output_dir = DEFAULT_OUTPUT_DIR / args.mode if args.output_dir is None else args.output_dir
    if args.task in {"mix", "all"}:
        mix = calculate_generation_mix(output_dir)
        print(mix.tail())
    if args.task in {"utilization", "all"} and args.mode != "thermal":
        utilization = calculate_renewable_utilization(args.mode, args.data_dir, output_dir)
        print(utilization.tail())


if __name__ == "__main__":
    main()
