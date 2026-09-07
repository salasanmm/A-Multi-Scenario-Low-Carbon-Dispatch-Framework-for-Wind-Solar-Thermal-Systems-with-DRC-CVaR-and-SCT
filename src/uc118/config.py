from dataclasses import dataclass, replace
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "ieee118new"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "results"


@dataclass(frozen=True)
class ScenarioConfig:
    name: str
    load_file: str = "all_busloads_144.csv"
    wind_file: str | None = None
    solar_file: str | None = None
    output_relax_file: str = "relaxflow.txt"
    output_cost_file: str = "daily_costs.csv"
    output_solve_time_file: str = "daily_solvetimes.csv"
    carbon_price: float = 20.0
    include_carbon_cost: bool = False
    include_start_stop_cost: bool = False
    wind_curtailment_cost: float = 5.0
    solar_curtailment_cost: float = 25.0
    reserve_load_rate: float = 0.0
    reserve_renewable_rate: float = 0.0
    reserve_shortage_penalty: float = 0.0
    use_uncertainty_scenarios: bool = False
    scenario_probabilities: tuple[float, ...] = (1.0,)
    wind_scenario_factors: tuple[float, ...] = (1.0,)
    solar_scenario_factors: tuple[float, ...] = (1.0,)
    load_scenario_factors: tuple[float, ...] = (1.0,)
    cvar_alpha: float = 0.95
    cvar_weight: float = 0.0
    carbon_quota_ratio: float = 1.0
    carbon_step_size: float = 1000.0
    carbon_step_prices: tuple[float, ...] = (20.0, 40.0, 80.0)
    flow_relax_penalty: float = 10000.0
    time_limit: float = 300.0
    time_steps: int = 144


SCENARIOS: dict[str, ScenarioConfig] = {
    "thermal": ScenarioConfig(
        name="thermal",
        output_relax_file="relaxflow.txt",
        output_cost_file="cost.csv",
        output_solve_time_file="solve_times.csv",
        time_limit=300.0,
    ),
    "multienergy": ScenarioConfig(
        name="multienergy",
        wind_file="wind_production_high.csv",
        solar_file="solar_production_high.csv",
        output_relax_file="relaxflow_with_renewables.txt",
        include_carbon_cost=True,
        include_start_stop_cost=True,
        time_limit=420.0,
    ),
    "solar": ScenarioConfig(
        name="solar",
        solar_file="solar_production_only.csv",
        output_relax_file="relaxflow_with_renewables.txt",
        include_carbon_cost=True,
        include_start_stop_cost=True,
        time_limit=100.0,
    ),
    "innovation": ScenarioConfig(
        name="innovation",
        wind_file="wind_production_high.csv",
        solar_file="solar_production_high.csv",
        output_relax_file="relaxflow_with_renewables.txt",
        include_carbon_cost=True,
        include_start_stop_cost=True,
        carbon_price=20.0,
        wind_curtailment_cost=8.0,
        solar_curtailment_cost=35.0,
        reserve_load_rate=0.02,
        reserve_renewable_rate=0.03,
        reserve_shortage_penalty=15000.0,
        use_uncertainty_scenarios=True,
        scenario_probabilities=(0.2, 0.6, 0.2),
        wind_scenario_factors=(0.8, 1.0, 1.2),
        solar_scenario_factors=(0.8, 1.0, 1.2),
        load_scenario_factors=(1.05, 1.0, 0.95),
        cvar_alpha=0.95,
        cvar_weight=0.017,
        carbon_quota_ratio=0.90,
        carbon_step_size=1000.0,
        carbon_step_prices=(20.0, 40.0, 80.0),
        flow_relax_penalty=3000.0,
        time_limit=420.0,
    ),
}


def _ablation_config(
    name: str,
    *,
    reserve: bool,
    cvar: bool,
    carbon: bool,
) -> ScenarioConfig:
    """Create an ablation scenario from the tuned paper Proposed parameters."""

    base = SCENARIOS["innovation"]
    return replace(
        base,
        name=name,
        include_carbon_cost=carbon,
        reserve_load_rate=base.reserve_load_rate if reserve else 0.0,
        reserve_renewable_rate=base.reserve_renewable_rate if reserve else 0.0,
        reserve_shortage_penalty=base.reserve_shortage_penalty if reserve else 0.0,
        cvar_weight=base.cvar_weight if cvar else 0.0,
        carbon_quota_ratio=base.carbon_quota_ratio if carbon else 1.0,
        carbon_step_prices=base.carbon_step_prices if carbon else (0.0, 0.0, 0.0),
    )


SCENARIOS.update(
    {
        "ablation_none": _ablation_config(
            "ablation_none",
            reserve=False,
            cvar=False,
            carbon=False,
        ),
        "ablation_reserve": _ablation_config(
            "ablation_reserve",
            reserve=True,
            cvar=False,
            carbon=False,
        ),
        "ablation_cvar": _ablation_config(
            "ablation_cvar",
            reserve=False,
            cvar=True,
            carbon=False,
        ),
        "ablation_carbon": _ablation_config(
            "ablation_carbon",
            reserve=False,
            cvar=False,
            carbon=True,
        ),
        "ablation_reserve_cvar": _ablation_config(
            "ablation_reserve_cvar",
            reserve=True,
            cvar=True,
            carbon=False,
        ),
        "ablation_reserve_carbon": _ablation_config(
            "ablation_reserve_carbon",
            reserve=True,
            cvar=False,
            carbon=True,
        ),
        "ablation_cvar_carbon": _ablation_config(
            "ablation_cvar_carbon",
            reserve=False,
            cvar=True,
            carbon=True,
        ),
        "ablation_all": _ablation_config(
            "ablation_all",
            reserve=True,
            cvar=True,
            carbon=True,
        ),
    }
)


def get_scenario(name: str) -> ScenarioConfig:
    try:
        return SCENARIOS[name]
    except KeyError as exc:
        valid = ", ".join(sorted(SCENARIOS))
        raise ValueError(f"Unknown scenario {name!r}. Valid values: {valid}") from exc
