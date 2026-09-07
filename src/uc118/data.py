from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ScenarioConfig


@dataclass(frozen=True)
class StaticSystemData:
    gen: np.ndarray
    bus: np.ndarray
    branch: np.ndarray
    load: np.ndarray
    price: np.ndarray
    ptdf: np.ndarray

    gen_bus_idx: np.ndarray
    pg_min: np.ndarray
    pg_max: np.ndarray
    ramp_up: np.ndarray
    ramp_down: np.ndarray
    min_off: np.ndarray
    min_on: np.ndarray
    pl_min: np.ndarray
    pl_max: np.ndarray
    cost_a: np.ndarray
    cost_b: np.ndarray
    fixed_cost: np.ndarray
    carbon_rate: np.ndarray
    start_stop_cost: np.ndarray


@dataclass(frozen=True)
class RenewableData:
    name: str
    raw: np.ndarray
    bus_idx: np.ndarray
    forecast_all_days: np.ndarray

    @property
    def count(self) -> int:
        return len(self.bus_idx)


@dataclass(frozen=True)
class ScenarioData:
    static: StaticSystemData
    wind: RenewableData | None
    solar: RenewableData | None
    time_steps: int

    @property
    def day_count(self) -> int:
        return self.static.load.shape[1]


def _read_csv_matrix(path: Path, header: int | None = 0) -> np.ndarray:
    frame = pd.read_csv(path, header=header)
    return frame.apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)


def _matlab_daily_matrix(column: np.ndarray, row_count: int, time_steps: int) -> np.ndarray:
    """Equivalent to MATLAB: reshape(column, time_steps, row_count)'."""
    expected = row_count * time_steps
    if column.size != expected:
        raise ValueError(f"Expected {expected} values, got {column.size}.")
    return np.asarray(column, dtype=float).reshape((row_count, time_steps), order="C")


def load_static_data(data_dir: Path, config: ScenarioConfig) -> StaticSystemData:
    gen = _read_csv_matrix(data_dir / "gen.csv")
    bus = _read_csv_matrix(data_dir / "bus.csv")
    branch = _read_csv_matrix(data_dir / "branch.csv")
    load = _read_csv_matrix(data_dir / config.load_file)
    price = _read_csv_matrix(data_dir / "price.csv")
    ptdf = _read_csv_matrix(data_dir / "ptdf.csv", header=None)

    time_interval_hours = 24.0 / config.time_steps
    return StaticSystemData(
        gen=gen,
        bus=bus,
        branch=branch,
        load=load,
        price=price,
        ptdf=ptdf,
        gen_bus_idx=gen[:, 1].astype(int) - 1,
        pg_min=gen[:, 2],
        pg_max=gen[:, 3],
        ramp_up=gen[:, 4],
        ramp_down=gen[:, 5],
        min_off=gen[:, 6].astype(int),
        min_on=gen[:, 7].astype(int),
        pl_min=-branch[:, 7],
        pl_max=branch[:, 7],
        cost_a=price[:, 0] * time_interval_hours,
        cost_b=price[:, 1] * time_interval_hours,
        fixed_cost=price[:, 2],
        carbon_rate=price[:, 3] if price.shape[1] > 3 else np.zeros(gen.shape[0]),
        start_stop_cost=price[:, 4] if price.shape[1] > 4 else np.zeros(gen.shape[0]),
    )


def load_renewable_data(data_dir: Path, filename: str | None, name: str, time_steps: int) -> RenewableData | None:
    if filename is None:
        return None
    raw = _read_csv_matrix(data_dir / filename)
    bus_idx = raw[::time_steps, 1].astype(int) - 1
    forecast_all_days = raw[:, 2:]
    return RenewableData(name=name, raw=raw, bus_idx=bus_idx, forecast_all_days=forecast_all_days)


def load_scenario_data(data_dir: Path, config: ScenarioConfig) -> ScenarioData:
    static = load_static_data(data_dir, config)
    wind = load_renewable_data(data_dir, config.wind_file, "wind", config.time_steps)
    solar = load_renewable_data(data_dir, config.solar_file, "solar", config.time_steps)
    return ScenarioData(static=static, wind=wind, solar=solar, time_steps=config.time_steps)


def get_daily_load(data: ScenarioData, day: int) -> np.ndarray:
    column = data.static.load[:, day - 1]
    return _matlab_daily_matrix(column, data.static.bus.shape[0], data.time_steps)


def get_daily_renewable(resource: RenewableData | None, day: int, time_steps: int) -> np.ndarray | None:
    if resource is None:
        return None
    column = resource.forecast_all_days[:, day - 1]
    return _matlab_daily_matrix(column, resource.count, time_steps)
