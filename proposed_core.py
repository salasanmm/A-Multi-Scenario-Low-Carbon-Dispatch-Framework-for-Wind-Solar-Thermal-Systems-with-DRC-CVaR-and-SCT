"""Core Proposed stochastic UC-ED model from the accompanying manuscript.

Input: compressed NumPy archive (.npz). Required arrays and shapes:
  p_min, p_max, ramp_up, ramp_down, fuel_a, fuel_b, event_cost,
      emission_factor: (generators,)
  gen_bus, wind_bus, pv_bus: zero-based bus index arrays
  ptdf: (lines, buses); line_limit: (lines,)
  wind_base: (days, periods, wind farms)
  pv_base: (days, periods, PV plants)
  load_base: (days, periods, buses)
  initial_on, initial_p: (generators,) or (days, generators)
Fuel coefficients are already scaled to the 10-minute interval as described in
the manuscript. Flow-penalty coefficient is supplied via --flow-penalty because
the manuscript does not report its numerical value. Requires NumPy and Gurobi
(gurobipy) with a valid license.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

import numpy as np


# Manuscript settings for the Proposed case.
SCENARIO_PROB = np.array([0.20, 0.60, 0.20], dtype=float)
WIND_FACTOR = np.array([0.80, 1.00, 1.20], dtype=float)
PV_FACTOR = np.array([0.80, 1.00, 1.20], dtype=float)
LOAD_FACTOR = np.array([1.05, 1.00, 0.95], dtype=float)
DT_H = 1.0 / 6.0
ALPHA = 0.95
BETA = 0.20
RHO_LOAD = 0.02
RHO_RENEWABLE = 0.03
RESERVE_SHORTAGE_PENALTY = 15000.0  # USD/MW per dispatch interval
WIND_CURTAILMENT_PENALTY = 5.0      # USD/MWh
PV_CURTAILMENT_PENALTY = 25.0       # USD/MWh
CARBON_QUOTA_FRACTION = 0.90
CARBON_SEGMENT_WIDTH = 1000.0       # tCO2
CARBON_PRICES = (20.0, 40.0, 80.0)  # USD/tCO2


REQUIRED_ARRAYS = (
    "p_min", "p_max", "ramp_up", "ramp_down", "fuel_a", "fuel_b",
    "event_cost", "emission_factor", "gen_bus", "wind_bus", "pv_bus",
    "ptdf", "line_limit", "wind_base", "pv_base", "load_base",
    "initial_on", "initial_p",
)


def load_and_validate(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as archive:
        missing = [name for name in REQUIRED_ARRAYS if name not in archive]
        if missing:
            raise ValueError(f"Input archive is missing arrays: {', '.join(missing)}")
        data = {name: np.asarray(archive[name]) for name in REQUIRED_ARRAYS}

    # Normalize integer-valued indices and binary initial states.
    for name in ("gen_bus", "wind_bus", "pv_bus"):
        data[name] = np.asarray(data[name], dtype=int).reshape(-1)
    for name in ("p_min", "p_max", "ramp_up", "ramp_down", "fuel_a", "fuel_b",
                 "event_cost", "emission_factor", "ptdf", "line_limit", "wind_base",
                 "pv_base", "load_base", "initial_on", "initial_p"):
        data[name] = np.asarray(data[name], dtype=float)

    n_gen = data["p_min"].size
    if n_gen == 0:
        raise ValueError("At least one thermal generator is required.")
    for name in ("p_max", "ramp_up", "ramp_down", "fuel_a", "fuel_b", "event_cost",
                 "emission_factor"):
        if data[name].shape != (n_gen,):
            raise ValueError(f"{name} must have shape ({n_gen},), got {data[name].shape}.")

    load = data["load_base"]
    wind = data["wind_base"]
    pv = data["pv_base"]
    if load.ndim != 3:
        raise ValueError("load_base must have shape (days, periods, buses).")
    n_days, n_periods, n_bus = load.shape
    if wind.ndim != 3 or wind.shape[:2] != (n_days, n_periods):
        raise ValueError("wind_base must have shape (days, periods, wind_farms).")
    if pv.ndim != 3 or pv.shape[:2] != (n_days, n_periods):
        raise ValueError("pv_base must have shape (days, periods, PV_plants).")
    if wind.shape[2] != data["wind_bus"].size or pv.shape[2] != data["pv_bus"].size:
        raise ValueError("Renewable profile counts must match wind_bus and pv_bus.")
    if data["ptdf"].ndim != 2 or data["ptdf"].shape[1] != n_bus:
        raise ValueError("ptdf must have shape (lines, buses).")
    if data["line_limit"].shape != (data["ptdf"].shape[0],):
        raise ValueError("line_limit length must equal the number of PTDF rows.")
    if data["initial_on"].shape not in ((n_gen,), (n_days, n_gen)):
        raise ValueError("initial_on must have shape (generators,) or (days, generators).")
    if data["initial_p"].shape not in ((n_gen,), (n_days, n_gen)):
        raise ValueError("initial_p must have shape (generators,) or (days, generators).")
    if np.any(data["initial_on"] < 0) or np.any(data["initial_on"] > 1):
        raise ValueError("initial_on values must be binary (0 or 1).")
    for name in ("gen_bus", "wind_bus", "pv_bus"):
        if np.any(data[name] < 0) or np.any(data[name] >= n_bus):
            raise ValueError(f"{name} contains bus indices outside [0, {n_bus-1}].")
    for name in ("p_min", "p_max", "ramp_up", "ramp_down", "line_limit"):
        if np.any(data[name] < 0):
            raise ValueError(f"{name} cannot contain negative values.")
    return data


def value_by_day(a: np.ndarray, day: int, n_days: int, n_gen: int) -> np.ndarray:
    return a if a.shape == (n_gen,) else a[day]


def solve_day(data: dict[str, np.ndarray], day: int, flow_penalty: float,
              time_limit: float, mip_gap: float, output_flag: int) -> dict[str, Any]:
    try:
        import gurobipy as gp
        from gurobipy import GRB
    except ImportError as exc:
        raise RuntimeError("gurobipy is required to solve the Proposed MIQP.") from exc

    pmin, pmax = data["p_min"], data["p_max"]
    ru, rd = data["ramp_up"], data["ramp_down"]
    fuel_a, fuel_b = data["fuel_a"], data["fuel_b"]
    event_cost, emission_factor = data["event_cost"], data["emission_factor"]
    gen_bus, wind_bus, pv_bus = data["gen_bus"], data["wind_bus"], data["pv_bus"]
    ptdf, line_limit = data["ptdf"], data["line_limit"]
    n_gen = pmin.size
    n_period = data["load_base"].shape[1]
    n_bus = data["load_base"].shape[2]
    n_wind, n_pv = data["wind_base"].shape[2], data["pv_base"].shape[2]
    n_line = ptdf.shape[0]
    initial_on = value_by_day(data["initial_on"], day, data["load_base"].shape[0], n_gen)
    initial_p = value_by_day(data["initial_p"], day, data["load_base"].shape[0], n_gen)

    load = np.stack([data["load_base"][day] * k for k in LOAD_FACTOR])
    wind_avail = np.stack([data["wind_base"][day] * k for k in WIND_FACTOR])
    pv_avail = np.stack([data["pv_base"][day] * k for k in PV_FACTOR])

    model = gp.Model(f"Proposed_day_{day+1:03d}")
    model.Params.TimeLimit = time_limit
    model.Params.MIPGap = mip_gap
    model.Params.OutputFlag = output_flag

    # First-stage unit commitment is shared across all three scenarios.
    on = model.addVars(n_gen, n_period, vtype=GRB.BINARY, name="on")
    start = model.addVars(n_gen, n_period, vtype=GRB.BINARY, name="start")
    stop = model.addVars(n_gen, n_period, vtype=GRB.BINARY, name="stop")

    # Scenario-dependent dispatch and soft-constraint variables.
    p = model.addVars(3, n_gen, n_period, lb=0.0, name="thermal_MW")
    w = model.addVars(3, n_wind, n_period, lb=0.0, name="wind_MW")
    solar = model.addVars(3, n_pv, n_period, lb=0.0, name="pv_MW")
    flow_slack = model.addVars(3, n_line, n_period, lb=0.0, name="line_slack_MW")
    reserve_up = model.addVars(3, n_gen, n_period, lb=0.0, name="reserve_up_MW")
    reserve_down = model.addVars(3, n_gen, n_period, lb=0.0, name="reserve_down_MW")
    shortage_up = model.addVars(3, n_period, lb=0.0, name="reserve_shortage_up_MW")
    shortage_down = model.addVars(3, n_period, lb=0.0, name="reserve_shortage_down_MW")

    scenario_cost = []
    scenario_emissions = []
    scenario_components = []

    # First-stage commitment transitions are imposed once and shared by all scenarios.
    for i in range(n_gen):
        for t in range(n_period):
            u_prev = float(initial_on[i]) if t == 0 else on[i, t-1]
            model.addConstr(on[i, t] - u_prev == start[i, t] - stop[i, t],
                            name=f"commitment_{i}_{t}")
            model.addConstr(start[i, t] + stop[i, t] <= 1,
                            name=f"exclusive_event_{i}_{t}")

    for s in range(3):
        for i in range(n_gen):
            for t in range(n_period):
                p_prev = float(initial_p[i]) if t == 0 else p[s, i, t-1]
                model.addConstr(p[s, i, t] >= pmin[i] * on[i, t])
                model.addConstr(p[s, i, t] <= pmax[i] * on[i, t])
                model.addConstr(p[s, i, t] - p_prev <= ru[i])
                model.addConstr(p_prev - p[s, i, t] <= rd[i])

                model.addConstr(reserve_up[s, i, t] <= pmax[i] * on[i, t] - p[s, i, t])
                model.addConstr(reserve_up[s, i, t] <= ru[i])
                model.addConstr(reserve_down[s, i, t] <= p[s, i, t] - pmin[i] * on[i, t])
                model.addConstr(reserve_down[s, i, t] <= rd[i])

        for r in range(n_wind):
            for t in range(n_period):
                model.addConstr(w[s, r, t] <= float(wind_avail[s, t, r]))
        for q in range(n_pv):
            for t in range(n_period):
                model.addConstr(solar[s, q, t] <= float(pv_avail[s, t, q]))

        for t in range(n_period):
            model.addConstr(gp.quicksum(p[s, i, t] for i in range(n_gen))
                            + gp.quicksum(w[s, r, t] for r in range(n_wind))
                            + gp.quicksum(solar[s, q, t] for q in range(n_pv))
                            == float(load[s, t].sum()), name=f"balance_{s}_{t}")

            req = (RHO_LOAD * float(load[s, t].sum())
                   + RHO_RENEWABLE * (float(wind_avail[s, t].sum())
                                       + float(pv_avail[s, t].sum())))
            model.addConstr(gp.quicksum(reserve_up[s, i, t] for i in range(n_gen))
                            + shortage_up[s, t] >= req)
            model.addConstr(gp.quicksum(reserve_down[s, i, t] for i in range(n_gen))
                            + shortage_down[s, t] >= req)

            net = [gp.LinExpr() for _ in range(n_bus)]
            for i in range(n_gen):
                net[int(gen_bus[i])] += p[s, i, t]
            for r in range(n_wind):
                net[int(wind_bus[r])] += w[s, r, t]
            for q in range(n_pv):
                net[int(pv_bus[q])] += solar[s, q, t]
            for b in range(n_bus):
                net[b] -= float(load[s, t, b])
            for l in range(n_line):
                line_flow = gp.quicksum(float(ptdf[l, b]) * net[b] for b in range(n_bus))
                model.addConstr(line_flow <= float(line_limit[l]) + flow_slack[s, l, t])
                model.addConstr(-line_flow <= float(line_limit[l]) + flow_slack[s, l, t])

        fuel = gp.quicksum(float(fuel_a[i]) * p[s, i, t] * p[s, i, t]
                           + float(fuel_b[i]) * p[s, i, t]
                           for i in range(n_gen) for t in range(n_period))
        startup_shutdown = gp.quicksum(float(event_cost[i]) * (start[i, t] + stop[i, t])
                                       for i in range(n_gen) for t in range(n_period))
        curtail = gp.quicksum(DT_H * WIND_CURTAILMENT_PENALTY
                              * (float(wind_avail[s, t, r]) - w[s, r, t])
                              for r in range(n_wind) for t in range(n_period))
        curtail += gp.quicksum(DT_H * PV_CURTAILMENT_PENALTY
                               * (float(pv_avail[s, t, q]) - solar[s, q, t])
                               for q in range(n_pv) for t in range(n_period))
        flow_cost = gp.quicksum(flow_penalty * DT_H * flow_slack[s, l, t]
                                for l in range(n_line) for t in range(n_period))
        reserve_cost = gp.quicksum(RESERVE_SHORTAGE_PENALTY
                                   * (shortage_up[s, t] + shortage_down[s, t])
                                   for t in range(n_period))
        total = fuel + startup_shutdown + curtail + flow_cost + reserve_cost
        scenario_cost.append(total)
        scenario_components.append((fuel, startup_shutdown, curtail, flow_cost, reserve_cost))
        scenario_emissions.append(gp.quicksum(
            DT_H * float(emission_factor[i]) * p[s, i, t]
            for i in range(n_gen) for t in range(n_period)))

    # CVaR of scenario operating cost (carbon cost is accounted separately).
    eta = model.addVar(lb=-GRB.INFINITY, name="VaR_eta")
    excess = model.addVars(3, lb=0.0, name="CVaR_excess")
    for s in range(3):
        model.addConstr(excess[s] >= scenario_cost[s] - eta)
    cvar = eta + gp.quicksum(float(SCENARIO_PROB[s]) * excess[s] for s in range(3)) / (1.0 - ALPHA)

    expected_emissions = gp.quicksum(float(SCENARIO_PROB[s]) * scenario_emissions[s]
                                     for s in range(3))
    quota = CARBON_QUOTA_FRACTION * expected_emissions
    carbon_excess = model.addVar(lb=0.0, name="carbon_excess_tCO2")
    seg1 = model.addVar(lb=0.0, ub=CARBON_SEGMENT_WIDTH, name="carbon_segment_1_tCO2")
    seg2 = model.addVar(lb=0.0, ub=CARBON_SEGMENT_WIDTH, name="carbon_segment_2_tCO2")
    seg3 = model.addVar(lb=0.0, name="carbon_segment_3_tCO2")
    model.addConstr(carbon_excess >= expected_emissions - quota)
    model.addConstr(carbon_excess == seg1 + seg2 + seg3)
    carbon_cost = (CARBON_PRICES[0] * seg1 + CARBON_PRICES[1] * seg2
                   + CARBON_PRICES[2] * seg3)

    expected_operating_cost = gp.quicksum(float(SCENARIO_PROB[s]) * scenario_cost[s]
                                          for s in range(3))
    model.setObjective(expected_operating_cost + BETA * cvar + carbon_cost, GRB.MINIMIZE)
    model.optimize()

    if model.SolCount == 0:
        raise RuntimeError(f"Day {day+1}: solver ended with status {model.Status} and no feasible incumbent.")

    def x(expr: Any) -> float:
        return float(expr.getValue() if hasattr(expr, "getValue") else expr.X)

    costs = np.array([x(v) for v in scenario_cost], dtype=float)
    emissions = np.array([x(v) for v in scenario_emissions], dtype=float)
    comp_values = np.array([[x(v) for v in comp] for comp in scenario_components], dtype=float)
    beta_cvar = BETA * x(cvar)
    weighted_expected = float(np.dot(SCENARIO_PROB, costs))
    carbon_value = x(carbon_cost)

    result: dict[str, Any] = {
        "day": day + 1,
        "status": int(model.Status),
        "objective_usd": float(model.ObjVal),
        "expected_operating_cost_usd": weighted_expected,
        "carbon_cost_usd": carbon_value,
        "expected_emissions_tco2": float(np.dot(SCENARIO_PROB, emissions)),
        "VaR_eta_usd": x(eta),
        "CVaR_usd": x(cvar),
        "beta_CVaR_usd": beta_cvar,
        "scenario_cost_1_usd": costs[0],
        "scenario_cost_2_usd": costs[1],
        "scenario_cost_3_usd": costs[2],
    }
    component_names = ("fuel", "start_stop", "curtailment", "flow_violation", "reserve_shortage")
    for j, name in enumerate(component_names):
        result[f"expected_{name}_cost_usd"] = float(np.dot(SCENARIO_PROB, comp_values[:, j]))
    for s in range(3):
        result[f"emissions_s{s+1}_tco2"] = emissions[s]
    result["mip_gap"] = float(model.MIPGap) if model.IsMIP else 0.0
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Solve the Proposed three-scenario UC-ED core model.")
    parser.add_argument("--data", required=True, type=Path,
                        help="NPZ input archive; required arrays and shapes are listed in the module docstring.")
    parser.add_argument("--out", type=Path, default=Path("results"), help="Output directory (default: results).")
    parser.add_argument("--flow-penalty", required=True, type=float,
                        help="Line-flow slack penalty coefficient in USD/MWh; paper value must be supplied.")
    parser.add_argument("--time-limit", type=float, default=420.0, help="Gurobi time limit per day in seconds.")
    parser.add_argument("--mip-gap", type=float, default=0.01, help="Relative MIP gap target (default: 1%%).")
    parser.add_argument("--first-day", type=int, default=1, help="First 1-based day to solve.")
    parser.add_argument("--last-day", type=int, default=None, help="Last 1-based day to solve (default: all days).")
    parser.add_argument("--quiet", action="store_true", help="Suppress Gurobi console log.")
    args = parser.parse_args()

    if args.flow_penalty <= 0 or args.time_limit <= 0 or not (0 <= args.mip_gap < 1):
        parser.error("flow-penalty and time-limit must be positive; mip-gap must be in [0, 1).")
    data = load_and_validate(args.data)
    n_days = data["load_base"].shape[0]
    last_day = n_days if args.last_day is None else args.last_day
    if args.first_day < 1 or last_day > n_days or args.first_day > last_day:
        parser.error(f"Day range must satisfy 1 <= first-day <= last-day <= {n_days}.")

    args.out.mkdir(parents=True, exist_ok=True)
    output_csv = args.out / "daily_results.csv"
    rows = []
    for day in range(args.first_day - 1, last_day):
        print(f"Solving day {day+1}/{n_days} ...", flush=True)
        rows.append(solve_day(data, day, args.flow_penalty, args.time_limit,
                              args.mip_gap, 0 if args.quiet else 1))
        # Persist after each day so long annual runs retain completed results.
        with output_csv.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Saved {len(rows)} daily result rows to {output_csv}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
