import argparse
from pathlib import Path

import gurobipy as gp
import numpy as np
import pandas as pd

from .config import DEFAULT_DATA_DIR, DEFAULT_OUTPUT_DIR, SCENARIOS, get_scenario
from .data import get_daily_load, get_daily_renewable, load_scenario_data
from .model import UnitCommitmentResult, solve_day


def run_scenario(
    mode: str,
    data_dir: Path = DEFAULT_DATA_DIR,
    output_dir: Path | None = None,
    start_day: int = 1,
    end_day: int = 365,
    time_limit: float | None = None,
    verbose: bool = False,
) -> None:
    config = get_scenario(mode)
    output_dir = DEFAULT_OUTPUT_DIR / config.name if output_dir is None else output_dir
    scenario_data = load_scenario_data(data_dir, config)
    output_dir.mkdir(parents=True, exist_ok=True)

    if end_day > scenario_data.day_count:
        raise ValueError(f"end_day={end_day} exceeds available days={scenario_data.day_count}.")

    power_columns = _load_existing_columns(output_dir / "power.csv")
    state_columns = _load_existing_columns(output_dir / "state.csv")
    wind_columns = _load_existing_columns(output_dir / "wind_labels.csv")
    solar_columns = _load_existing_columns(output_dir / "solar_labels.csv")
    costs = _load_existing_columns(output_dir / config.output_cost_file)
    solve_times = _load_existing_columns(output_dir / config.output_solve_time_file)

    relax_path = output_dir / config.output_relax_file
    if relax_path.exists():
        with relax_path.open("a", encoding="utf-8") as f:
            f.write("\nNew run appended below. Repeated days supersede older CSV columns.\n\n")

    for day in range(start_day, end_day + 1):
        day_load = get_daily_load(scenario_data, day)
        wind_forecast = get_daily_renewable(scenario_data.wind, day, scenario_data.time_steps)
        solar_forecast = get_daily_renewable(scenario_data.solar, day, scenario_data.time_steps)

        print(f"Day {day}: solving {mode} unit commitment...")
        result = solve_day(
            scenario_data,
            config,
            day_load,
            wind_forecast=wind_forecast,
            solar_forecast=solar_forecast,
            time_limit=time_limit,
            verbose=verbose,
        )
        objective_text = f"{result.objective:,.2f}" if result.has_solution else "N/A"
        print(
            f"Day {day}: status={result.status_name}, objective={objective_text}, "
            f"solve_time={result.solve_time:.2f}s"
        )
        _record_result(day, result, power_columns, state_columns, wind_columns, solar_columns, costs, solve_times)
        _write_current_outputs(
            output_dir,
            config.output_cost_file,
            config.output_solve_time_file,
            power_columns,
            state_columns,
            wind_columns,
            solar_columns,
            costs,
            solve_times,
        )
        if result.has_solution:
            _append_relax_flow(relax_path, day, result.relax_flow)

    _write_result_csv(output_dir / "power.csv", power_columns)
    _write_result_csv(output_dir / "state.csv", state_columns)
    if scenario_data.wind is not None:
        _write_result_csv(output_dir / "wind_labels.csv", wind_columns)
    if scenario_data.solar is not None:
        _write_result_csv(output_dir / "solar_labels.csv", solar_columns)
    _write_result_csv(output_dir / config.output_cost_file, costs)
    _write_result_csv(output_dir / config.output_solve_time_file, solve_times)


def _write_current_outputs(
    output_dir: Path,
    cost_file: str,
    solve_time_file: str,
    power_columns: dict[str, np.ndarray],
    state_columns: dict[str, np.ndarray],
    wind_columns: dict[str, np.ndarray],
    solar_columns: dict[str, np.ndarray],
    costs: dict[str, list[float]],
    solve_times: dict[str, list[float]],
) -> None:
    _write_result_csv(output_dir / "power.csv", power_columns)
    _write_result_csv(output_dir / "state.csv", state_columns)
    if wind_columns:
        _write_result_csv(output_dir / "wind_labels.csv", wind_columns)
    if solar_columns:
        _write_result_csv(output_dir / "solar_labels.csv", solar_columns)
    _write_result_csv(output_dir / cost_file, costs)
    _write_result_csv(output_dir / solve_time_file, solve_times)


def _record_result(
    day: int,
    result: UnitCommitmentResult,
    power_columns: dict[str, np.ndarray],
    state_columns: dict[str, np.ndarray],
    wind_columns: dict[str, np.ndarray],
    solar_columns: dict[str, np.ndarray],
    costs: dict[str, list[float]],
    solve_times: dict[str, list[float]],
) -> None:
    name = f"instance{day}"
    if not result.has_solution:
        if _has_valid_existing_cost(costs, name):
            print(f"Day {day}: no usable new solution; keeping existing saved result.")
        else:
            print(f"Day {day}: no usable solution; skipping saved result.")
        return
    power_columns[name] = result.power.reshape(-1, order="F")
    state_columns[name] = result.state.reshape(-1, order="F")
    if result.wind is not None:
        wind_columns[name] = result.wind.reshape(-1, order="F")
    if result.solar is not None:
        solar_columns[name] = result.solar.reshape(-1, order="F")
    costs[name] = [result.objective if result.has_solution else np.nan]
    solve_times[name] = [result.solve_time]


def _write_result_csv(path: Path, columns: dict[str, np.ndarray | list[float]]) -> None:
    pd.DataFrame(columns).to_csv(path, index=False)


def _load_existing_columns(path: Path) -> dict[str, np.ndarray]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    frame = pd.read_csv(path)
    return {column: frame[column].to_numpy() for column in frame.columns}


def _has_valid_existing_cost(costs: dict[str, np.ndarray | list[float]], name: str) -> bool:
    if name not in costs:
        return False
    value = np.asarray(costs[name], dtype=float).reshape(-1)
    return bool(value.size and np.isfinite(value[0]) and value[0] >= 0.0)


def _append_relax_flow(path: Path, day: int, relax_flow: np.ndarray) -> None:
    rows, cols = np.nonzero(np.abs(relax_flow) > 1e-9)
    with path.open("a", encoding="utf-8") as f:
        f.write(f"Day {day} results\n")
        for col in range(relax_flow.shape[1]):
            f.write(f"Column {col + 1}:\n")
            in_col = rows[cols == col]
            if len(in_col) == 0:
                f.write("No nonzero relaxation.\n")
            else:
                for row in in_col:
                    f.write(f"Row {row + 1}, Value: {relax_flow[row, col]:.2f}\n")
            f.write("\n")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run IEEE 118-bus unit commitment optimization.")
    parser.add_argument("--mode", choices=sorted(SCENARIOS), default="multienergy")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--start-day", type=int, default=1)
    parser.add_argument("--end-day", type=int, default=365)
    parser.add_argument("--time-limit", type=float, default=None)
    parser.add_argument("--verbose", action="store_true", help="Show Gurobi solver log.")
    return parser


def main() -> None:
    args = build_arg_parser().parse_args()
    try:
        run_scenario(
            mode=args.mode,
            data_dir=args.data_dir,
            output_dir=args.output_dir,
            start_day=args.start_day,
            end_day=args.end_day,
            time_limit=args.time_limit,
            verbose=args.verbose,
        )
    except gp.GurobiError as exc:
        if "Model too large for size-limited license" in str(exc):
            raise SystemExit(
                "Gurobi license error: the IEEE 118-bus unit commitment model is too large for the current "
                "size-limited license. Install/configure a full Gurobi academic/commercial license, then rerun."
            ) from exc
        raise


if __name__ == "__main__":
    main()
