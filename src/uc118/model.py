from dataclasses import dataclass
from time import perf_counter

import numpy as np

from .config import ScenarioConfig
from .data import ScenarioData


@dataclass
class UnitCommitmentResult:
    status: int
    status_name: str
    objective: float
    solve_time: float
    power: np.ndarray
    state: np.ndarray
    wind: np.ndarray | None
    solar: np.ndarray | None
    relax_flow: np.ndarray

    @property
    def has_solution(self) -> bool:
        return np.isfinite(self.objective) and self.status_name in {
            "OPTIMAL",
            "TIME_LIMIT_WITH_SOLUTION",
            "SUBOPTIMAL",
        }


def solve_day(
    data: ScenarioData,
    config: ScenarioConfig,
    day_load: np.ndarray,
    wind_forecast: np.ndarray | None = None,
    solar_forecast: np.ndarray | None = None,
    time_limit: float | None = None,
    verbose: bool = False,
) -> UnitCommitmentResult:
    if config.use_uncertainty_scenarios:
        return _solve_day_uncertainty(
            data=data,
            config=config,
            day_load=day_load,
            wind_forecast=wind_forecast,
            solar_forecast=solar_forecast,
            time_limit=time_limit,
            verbose=verbose,
        )

    try:
        import gurobipy as gp
        from gurobipy import GRB
    except ImportError as exc:
        raise RuntimeError(
            "gurobipy is not installed. Install requirements and make sure a Gurobi license is configured."
        ) from exc

    static = data.static
    gen_count = static.gen.shape[0]
    bus_count = static.bus.shape[0]
    branch_count = static.branch.shape[0]
    time_steps = data.time_steps
    wind_count = 0 if data.wind is None else data.wind.count
    solar_count = 0 if data.solar is None else data.solar.count

    if day_load.shape != (bus_count, time_steps):
        raise ValueError(f"day_load must have shape {(bus_count, time_steps)}, got {day_load.shape}.")
    if data.wind is not None and (wind_forecast is None or wind_forecast.shape != (wind_count, time_steps)):
        raise ValueError(f"wind_forecast must have shape {(wind_count, time_steps)}.")
    if data.solar is not None and (solar_forecast is None or solar_forecast.shape != (solar_count, time_steps)):
        raise ValueError(f"solar_forecast must have shape {(solar_count, time_steps)}.")

    model = gp.Model(f"uc118_{config.name}")
    model.Params.OutputFlag = 1 if verbose else 0
    model.Params.TimeLimit = float(config.time_limit if time_limit is None else time_limit)

    u = model.addVars(gen_count, time_steps, vtype=GRB.BINARY, name="u")
    v = model.addVars(gen_count, time_steps, vtype=GRB.BINARY, name="v")
    w = model.addVars(gen_count, time_steps, vtype=GRB.BINARY, name="w")
    power = model.addVars(gen_count, time_steps, lb=0.0, name="P")
    relax = model.addVars(branch_count, time_steps, lb=0.0, name="relax_flow")
    reserve_up_shortage = None
    reserve_down_shortage = None
    if config.reserve_shortage_penalty > 0.0:
        reserve_up_shortage = model.addVars(time_steps, lb=0.0, name="reserve_up_shortage")
        reserve_down_shortage = model.addVars(time_steps, lb=0.0, name="reserve_down_shortage")

    wind = None
    if data.wind is not None:
        wind_ub = {(r, t): float(wind_forecast[r, t]) for r in range(wind_count) for t in range(time_steps)}
        wind = model.addVars(wind_count, time_steps, lb=0.0, ub=wind_ub, name="wind")

    solar = None
    if data.solar is not None:
        solar_ub = {(r, t): float(solar_forecast[r, t]) for r in range(solar_count) for t in range(time_steps)}
        solar = model.addVars(solar_count, time_steps, lb=0.0, ub=solar_ub, name="solar")

    for i in range(gen_count):
        for t in range(time_steps):
            model.addConstr(power[i, t] >= static.pg_min[i] * u[i, t], name=f"pg_min[{i},{t}]")
            model.addConstr(power[i, t] <= static.pg_max[i] * u[i, t], name=f"pg_max[{i},{t}]")

    for i in range(gen_count):
        for t in range(1, time_steps):
            model.addConstr(u[i, t] - u[i, t - 1] == v[i, t] - w[i, t], name=f"logic[{i},{t}]")
            model.addConstr(
                power[i, t] - power[i, t - 1]
                <= static.ramp_up[i] * u[i, t - 1] + static.pg_min[i] * v[i, t],
                name=f"ramp_up[{i},{t}]",
            )
            model.addConstr(
                power[i, t - 1] - power[i, t]
                <= static.ramp_down[i] * u[i, t - 1] + static.pg_min[i] * w[i, t],
                name=f"ramp_down[{i},{t}]",
            )

    for i in range(gen_count):
        min_on = max(1, int(static.min_on[i]))
        min_off = max(1, int(static.min_off[i]))
        for t in range(min_on - 1, time_steps):
            model.addConstr(
                gp.quicksum(v[i, tau] for tau in range(t - min_on + 1, t + 1)) <= u[i, t],
                name=f"min_on[{i},{t}]",
            )
        for t in range(min_off - 1, time_steps):
            model.addConstr(
                gp.quicksum(w[i, tau] for tau in range(t - min_off + 1, t + 1)) <= 1 - u[i, t],
                name=f"min_off[{i},{t}]",
            )
        model.addConstr(
            gp.quicksum(v[i, t] + w[i, t] for t in range(time_steps)) <= 1,
            name=f"switch_count[{i}]",
        )

    h_gen = static.ptdf[:, static.gen_bus_idx]
    h_wind = static.ptdf[:, data.wind.bus_idx] if data.wind is not None else None
    h_solar = static.ptdf[:, data.solar.bus_idx] if data.solar is not None else None
    ptdf_load = static.ptdf @ day_load

    for t in range(time_steps):
        balance = gp.quicksum(power[i, t] for i in range(gen_count))
        if wind is not None:
            balance += gp.quicksum(wind[r, t] for r in range(wind_count))
        if solar is not None:
            balance += gp.quicksum(solar[r, t] for r in range(solar_count))
        model.addConstr(balance == float(day_load[:, t].sum()), name=f"balance[{t}]")

        if reserve_up_shortage is not None and reserve_down_shortage is not None:
            total_load_t = float(day_load[:, t].sum())
            total_renewable_t = 0.0
            if wind_forecast is not None:
                total_renewable_t += float(np.sum(wind_forecast[:, t]))
            if solar_forecast is not None:
                total_renewable_t += float(np.sum(solar_forecast[:, t]))
            reserve_need_t = config.reserve_load_rate * total_load_t + config.reserve_renewable_rate * total_renewable_t
            reserve_up = gp.quicksum(static.pg_max[i] * u[i, t] - power[i, t] for i in range(gen_count))
            reserve_down = gp.quicksum(power[i, t] - static.pg_min[i] * u[i, t] for i in range(gen_count))
            model.addConstr(
                reserve_up + reserve_up_shortage[t] >= reserve_need_t,
                name=f"reserve_up[{t}]",
            )
            model.addConstr(
                reserve_down + reserve_down_shortage[t] >= reserve_need_t,
                name=f"reserve_down[{t}]",
            )

        for line in range(branch_count):
            flow = gp.LinExpr(-float(ptdf_load[line, t]))
            flow.addTerms([float(h_gen[line, i]) for i in range(gen_count)], [power[i, t] for i in range(gen_count)])
            if wind is not None:
                flow.addTerms([float(h_wind[line, r]) for r in range(wind_count)], [wind[r, t] for r in range(wind_count)])
            if solar is not None:
                flow.addTerms([float(h_solar[line, r]) for r in range(solar_count)], [solar[r, t] for r in range(solar_count)])
            model.addConstr(flow <= static.pl_max[line] + relax[line, t], name=f"flow_max[{line},{t}]")
            model.addConstr(flow >= static.pl_min[line] - relax[line, t], name=f"flow_min[{line},{t}]")

    objective = gp.QuadExpr()
    objective += float(static.fixed_cost.sum())
    time_interval_hours = 24.0 / time_steps
    carbon_coeff = (
        static.carbon_rate * config.carbon_price * time_interval_hours if config.include_carbon_cost else np.zeros(gen_count)
    )

    for i in range(gen_count):
        linear_coeff = float(static.cost_b[i] + carbon_coeff[i])
        for t in range(time_steps):
            objective += float(static.cost_a[i]) * power[i, t] * power[i, t]
            objective += linear_coeff * power[i, t]
            if config.include_start_stop_cost:
                objective += float(static.start_stop_cost[i]) * (v[i, t] + w[i, t])

    for line in range(branch_count):
        for t in range(time_steps):
            objective += config.flow_relax_penalty * relax[line, t]

    if reserve_up_shortage is not None and reserve_down_shortage is not None:
        for t in range(time_steps):
            objective += config.reserve_shortage_penalty * (reserve_up_shortage[t] + reserve_down_shortage[t])

    if wind is not None:
        objective += config.wind_curtailment_cost * float(np.sum(wind_forecast))
        for r in range(wind_count):
            for t in range(time_steps):
                objective += -config.wind_curtailment_cost * wind[r, t]

    if solar is not None:
        objective += config.solar_curtailment_cost * float(np.sum(solar_forecast))
        for r in range(solar_count):
            for t in range(time_steps):
                objective += -config.solar_curtailment_cost * solar[r, t]

    model.setObjective(objective, GRB.MINIMIZE)

    started = perf_counter()
    model.optimize()
    elapsed = perf_counter() - started

    status_name = _status_name(model.Status, model.SolCount)
    if model.SolCount > 0:
        power_value = _extract_matrix(power, gen_count, time_steps)
        state_value = _extract_matrix(u, gen_count, time_steps)
        wind_value = _extract_matrix(wind, wind_count, time_steps) if wind is not None else None
        solar_value = _extract_matrix(solar, solar_count, time_steps) if solar is not None else None
        relax_value = _extract_matrix(relax, branch_count, time_steps)
        objective_value = float(model.ObjVal)
    else:
        power_value = -np.ones((gen_count, time_steps))
        state_value = -np.ones((gen_count, time_steps))
        wind_value = -np.ones((wind_count, time_steps)) if data.wind is not None else None
        solar_value = -np.ones((solar_count, time_steps)) if data.solar is not None else None
        relax_value = -np.ones((branch_count, time_steps))
        objective_value = -1.0

    return UnitCommitmentResult(
        status=int(model.Status),
        status_name=status_name,
        objective=objective_value,
        solve_time=elapsed,
        power=power_value,
        state=state_value,
        wind=wind_value,
        solar=solar_value,
        relax_flow=relax_value,
    )


def _solve_day_uncertainty(
    data: ScenarioData,
    config: ScenarioConfig,
    day_load: np.ndarray,
    wind_forecast: np.ndarray | None,
    solar_forecast: np.ndarray | None,
    time_limit: float | None,
    verbose: bool,
) -> UnitCommitmentResult:
    try:
        import gurobipy as gp
        from gurobipy import GRB
    except ImportError as exc:
        raise RuntimeError(
            "gurobipy is not installed. Install requirements and make sure a Gurobi license is configured."
        ) from exc

    static = data.static
    gen_count = static.gen.shape[0]
    bus_count = static.bus.shape[0]
    branch_count = static.branch.shape[0]
    time_steps = data.time_steps
    wind_count = 0 if data.wind is None else data.wind.count
    solar_count = 0 if data.solar is None else data.solar.count

    probabilities = np.asarray(config.scenario_probabilities, dtype=float)
    probabilities = probabilities / probabilities.sum()
    wind_factors = np.asarray(config.wind_scenario_factors, dtype=float)
    solar_factors = np.asarray(config.solar_scenario_factors, dtype=float)
    load_factors = np.asarray(config.load_scenario_factors, dtype=float)
    scenario_count = len(probabilities)
    if not (len(wind_factors) == len(solar_factors) == len(load_factors) == scenario_count):
        raise ValueError("Scenario probabilities and factor arrays must have the same length.")

    if day_load.shape != (bus_count, time_steps):
        raise ValueError(f"day_load must have shape {(bus_count, time_steps)}, got {day_load.shape}.")
    if data.wind is not None and (wind_forecast is None or wind_forecast.shape != (wind_count, time_steps)):
        raise ValueError(f"wind_forecast must have shape {(wind_count, time_steps)}.")
    if data.solar is not None and (solar_forecast is None or solar_forecast.shape != (solar_count, time_steps)):
        raise ValueError(f"solar_forecast must have shape {(solar_count, time_steps)}.")

    load_scenarios = np.array([factor * day_load for factor in load_factors])
    wind_scenarios = None if wind_forecast is None else np.array([factor * wind_forecast for factor in wind_factors])
    solar_scenarios = None if solar_forecast is None else np.array([factor * solar_forecast for factor in solar_factors])

    model = gp.Model(f"uc118_{config.name}")
    model.Params.OutputFlag = 1 if verbose else 0
    model.Params.TimeLimit = float(config.time_limit if time_limit is None else time_limit)

    u = model.addVars(gen_count, time_steps, vtype=GRB.BINARY, name="u")
    v = model.addVars(gen_count, time_steps, vtype=GRB.BINARY, name="v")
    w = model.addVars(gen_count, time_steps, vtype=GRB.BINARY, name="w")
    power = model.addVars(scenario_count, gen_count, time_steps, lb=0.0, name="P")
    relax = model.addVars(scenario_count, branch_count, time_steps, lb=0.0, name="relax_flow")
    reserve_up_shortage = model.addVars(scenario_count, time_steps, lb=0.0, name="reserve_up_shortage")
    reserve_down_shortage = model.addVars(scenario_count, time_steps, lb=0.0, name="reserve_down_shortage")

    wind = None
    if data.wind is not None:
        wind_ub = {
            (s, r, t): float(wind_scenarios[s, r, t])
            for s in range(scenario_count)
            for r in range(wind_count)
            for t in range(time_steps)
        }
        wind = model.addVars(scenario_count, wind_count, time_steps, lb=0.0, ub=wind_ub, name="wind")

    solar = None
    if data.solar is not None:
        solar_ub = {
            (s, r, t): float(solar_scenarios[s, r, t])
            for s in range(scenario_count)
            for r in range(solar_count)
            for t in range(time_steps)
        }
        solar = model.addVars(scenario_count, solar_count, time_steps, lb=0.0, ub=solar_ub, name="solar")

    scenario_cost = model.addVars(scenario_count, lb=-GRB.INFINITY, name="scenario_cost")
    eta = model.addVar(lb=-GRB.INFINITY, name="cvar_eta")
    z = model.addVars(scenario_count, lb=0.0, name="cvar_excess")
    expected_emission = model.addVar(lb=0.0, name="expected_emission")
    carbon_excess = model.addVar(lb=0.0, name="carbon_excess")
    carbon_seg_1 = model.addVar(lb=0.0, ub=config.carbon_step_size, name="carbon_segment_1")
    carbon_seg_2 = model.addVar(lb=0.0, ub=config.carbon_step_size, name="carbon_segment_2")
    carbon_seg_3 = model.addVar(lb=0.0, name="carbon_segment_3")

    for s in range(scenario_count):
        for i in range(gen_count):
            for t in range(time_steps):
                model.addConstr(power[s, i, t] >= static.pg_min[i] * u[i, t], name=f"pg_min[{s},{i},{t}]")
                model.addConstr(power[s, i, t] <= static.pg_max[i] * u[i, t], name=f"pg_max[{s},{i},{t}]")

    for i in range(gen_count):
        for t in range(1, time_steps):
            model.addConstr(u[i, t] - u[i, t - 1] == v[i, t] - w[i, t], name=f"logic[{i},{t}]")
            for s in range(scenario_count):
                model.addConstr(
                    power[s, i, t] - power[s, i, t - 1]
                    <= static.ramp_up[i] * u[i, t - 1] + static.pg_min[i] * v[i, t],
                    name=f"ramp_up[{s},{i},{t}]",
                )
                model.addConstr(
                    power[s, i, t - 1] - power[s, i, t]
                    <= static.ramp_down[i] * u[i, t - 1] + static.pg_min[i] * w[i, t],
                    name=f"ramp_down[{s},{i},{t}]",
                )

    for i in range(gen_count):
        min_on = max(1, int(static.min_on[i]))
        min_off = max(1, int(static.min_off[i]))
        for t in range(min_on - 1, time_steps):
            model.addConstr(
                gp.quicksum(v[i, tau] for tau in range(t - min_on + 1, t + 1)) <= u[i, t],
                name=f"min_on[{i},{t}]",
            )
        for t in range(min_off - 1, time_steps):
            model.addConstr(
                gp.quicksum(w[i, tau] for tau in range(t - min_off + 1, t + 1)) <= 1 - u[i, t],
                name=f"min_off[{i},{t}]",
            )
        model.addConstr(
            gp.quicksum(v[i, t] + w[i, t] for t in range(time_steps)) <= 1,
            name=f"switch_count[{i}]",
        )

    h_gen = static.ptdf[:, static.gen_bus_idx]
    h_wind = static.ptdf[:, data.wind.bus_idx] if data.wind is not None else None
    h_solar = static.ptdf[:, data.solar.bus_idx] if data.solar is not None else None

    for s in range(scenario_count):
        ptdf_load = static.ptdf @ load_scenarios[s]
        for t in range(time_steps):
            balance = gp.quicksum(power[s, i, t] for i in range(gen_count))
            if wind is not None:
                balance += gp.quicksum(wind[s, r, t] for r in range(wind_count))
            if solar is not None:
                balance += gp.quicksum(solar[s, r, t] for r in range(solar_count))
            model.addConstr(balance == float(load_scenarios[s, :, t].sum()), name=f"balance[{s},{t}]")

            total_load_t = float(load_scenarios[s, :, t].sum())
            total_renewable_t = 0.0
            if wind_scenarios is not None:
                total_renewable_t += float(np.sum(wind_scenarios[s, :, t]))
            if solar_scenarios is not None:
                total_renewable_t += float(np.sum(solar_scenarios[s, :, t]))
            reserve_need_t = config.reserve_load_rate * total_load_t + config.reserve_renewable_rate * total_renewable_t
            reserve_up = gp.quicksum(static.pg_max[i] * u[i, t] - power[s, i, t] for i in range(gen_count))
            reserve_down = gp.quicksum(power[s, i, t] - static.pg_min[i] * u[i, t] for i in range(gen_count))
            model.addConstr(
                reserve_up + reserve_up_shortage[s, t] >= reserve_need_t,
                name=f"reserve_up[{s},{t}]",
            )
            model.addConstr(
                reserve_down + reserve_down_shortage[s, t] >= reserve_need_t,
                name=f"reserve_down[{s},{t}]",
            )

            for line in range(branch_count):
                flow = gp.LinExpr(-float(ptdf_load[line, t]))
                flow.addTerms(
                    [float(h_gen[line, i]) for i in range(gen_count)],
                    [power[s, i, t] for i in range(gen_count)],
                )
                if wind is not None:
                    flow.addTerms(
                        [float(h_wind[line, r]) for r in range(wind_count)],
                        [wind[s, r, t] for r in range(wind_count)],
                    )
                if solar is not None:
                    flow.addTerms(
                        [float(h_solar[line, r]) for r in range(solar_count)],
                        [solar[s, r, t] for r in range(solar_count)],
                    )
                model.addConstr(flow <= static.pl_max[line] + relax[s, line, t], name=f"flow_max[{s},{line},{t}]")
                model.addConstr(flow >= static.pl_min[line] - relax[s, line, t], name=f"flow_min[{s},{line},{t}]")

    time_interval_hours = 24.0 / time_steps
    fixed_cost_expr = float(static.fixed_cost.sum())
    scenario_cost_exprs = []
    emission_exprs = []
    for s in range(scenario_count):
        expr = gp.QuadExpr()
        expr += fixed_cost_expr
        emission = gp.LinExpr()
        for i in range(gen_count):
            for t in range(time_steps):
                expr += float(static.cost_a[i]) * power[s, i, t] * power[s, i, t]
                expr += float(static.cost_b[i]) * power[s, i, t]
                if config.include_start_stop_cost:
                    expr += float(static.start_stop_cost[i]) * (v[i, t] + w[i, t])
                emission += float(static.carbon_rate[i] * time_interval_hours) * power[s, i, t]
        for line in range(branch_count):
            for t in range(time_steps):
                expr += config.flow_relax_penalty * relax[s, line, t]
        for t in range(time_steps):
            expr += config.reserve_shortage_penalty * (
                reserve_up_shortage[s, t] + reserve_down_shortage[s, t]
            )
        if wind is not None:
            expr += config.wind_curtailment_cost * float(np.sum(wind_scenarios[s]))
            for r in range(wind_count):
                for t in range(time_steps):
                    expr += -config.wind_curtailment_cost * wind[s, r, t]
        if solar is not None:
            expr += config.solar_curtailment_cost * float(np.sum(solar_scenarios[s]))
            for r in range(solar_count):
                for t in range(time_steps):
                    expr += -config.solar_curtailment_cost * solar[s, r, t]
        model.addConstr(scenario_cost[s] == expr, name=f"scenario_cost_def[{s}]")
        model.addConstr(z[s] >= scenario_cost[s] - eta, name=f"cvar_excess_def[{s}]")
        scenario_cost_exprs.append(expr)
        emission_exprs.append(emission)

    expected_emission_expr = gp.quicksum(float(probabilities[s]) * emission_exprs[s] for s in range(scenario_count))
    base_emission_expr = emission_exprs[1 if scenario_count > 1 else 0]
    model.addConstr(expected_emission == expected_emission_expr, name="expected_emission_def")
    model.addConstr(carbon_excess >= expected_emission - config.carbon_quota_ratio * base_emission_expr, name="carbon_excess_def")
    model.addConstr(carbon_excess == carbon_seg_1 + carbon_seg_2 + carbon_seg_3, name="carbon_segments_def")
    carbon_prices = list(config.carbon_step_prices)
    while len(carbon_prices) < 3:
        carbon_prices.append(carbon_prices[-1])
    carbon_cost = carbon_prices[0] * carbon_seg_1 + carbon_prices[1] * carbon_seg_2 + carbon_prices[2] * carbon_seg_3

    expected_cost = gp.quicksum(float(probabilities[s]) * scenario_cost[s] for s in range(scenario_count))
    cvar = eta + (1.0 / (1.0 - config.cvar_alpha)) * gp.quicksum(
        float(probabilities[s]) * z[s] for s in range(scenario_count)
    )
    objective = expected_cost + carbon_cost + config.cvar_weight * cvar
    model.setObjective(objective, GRB.MINIMIZE)

    started = perf_counter()
    model.optimize()
    elapsed = perf_counter() - started

    status_name = _status_name(model.Status, model.SolCount)
    nominal_idx = 1 if scenario_count > 1 else 0
    if model.SolCount > 0:
        power_value = _extract_3d_slice(power, nominal_idx, gen_count, time_steps)
        state_value = _extract_matrix(u, gen_count, time_steps)
        wind_value = _extract_3d_slice(wind, nominal_idx, wind_count, time_steps) if wind is not None else None
        solar_value = _extract_3d_slice(solar, nominal_idx, solar_count, time_steps) if solar is not None else None
        relax_value = _extract_3d_slice(relax, nominal_idx, branch_count, time_steps)
        objective_value = float(model.ObjVal)
    else:
        power_value = -np.ones((gen_count, time_steps))
        state_value = -np.ones((gen_count, time_steps))
        wind_value = -np.ones((wind_count, time_steps)) if data.wind is not None else None
        solar_value = -np.ones((solar_count, time_steps)) if data.solar is not None else None
        relax_value = -np.ones((branch_count, time_steps))
        objective_value = -1.0

    return UnitCommitmentResult(
        status=int(model.Status),
        status_name=status_name,
        objective=objective_value,
        solve_time=elapsed,
        power=power_value,
        state=state_value,
        wind=wind_value,
        solar=solar_value,
        relax_flow=relax_value,
    )


def _extract_matrix(var, rows: int, cols: int) -> np.ndarray:
    return np.array([[var[i, t].X for t in range(cols)] for i in range(rows)], dtype=float)


def _extract_3d_slice(var, scenario: int, rows: int, cols: int) -> np.ndarray:
    return np.array([[var[scenario, i, t].X for t in range(cols)] for i in range(rows)], dtype=float)


def _status_name(status: int, solution_count: int) -> str:
    try:
        from gurobipy import GRB
    except ImportError:
        return str(status)

    if status == GRB.OPTIMAL:
        return "OPTIMAL"
    if status == GRB.TIME_LIMIT and solution_count > 0:
        return "TIME_LIMIT_WITH_SOLUTION"
    if status == GRB.TIME_LIMIT:
        return "TIME_LIMIT"
    if status == GRB.INFEASIBLE:
        return "INFEASIBLE"
    if status == GRB.INF_OR_UNBD:
        return "INF_OR_UNBD"
    if status == GRB.UNBOUNDED:
        return "UNBOUNDED"
    if status == GRB.SUBOPTIMAL:
        return "SUBOPTIMAL"
    return f"STATUS_{status}"
