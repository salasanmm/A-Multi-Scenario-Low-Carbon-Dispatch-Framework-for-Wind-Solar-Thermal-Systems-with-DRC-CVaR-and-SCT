from __future__ import annotations

import argparse
import csv
from pathlib import Path

import _bootstrap  # noqa: F401


DEFAULT_MODES = [
    "ablation_reserve",
    "ablation_cvar",
    "ablation_carbon",
    "ablation_reserve_cvar",
    "ablation_reserve_carbon",
    "ablation_cvar_carbon",
]


def parse_day(label: str) -> int | None:
    if not label.startswith("instance"):
        return None
    try:
        return int(label.replace("instance", "", 1))
    except ValueError:
        return None


def read_daily_costs(path: Path) -> tuple[list[int], list[float]]:
    if not path.exists():
        return [], []

    with path.open("r", newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    if len(rows) < 2:
        return [], []

    days: list[int] = []
    costs: list[float] = []
    for label, value in zip(rows[0], rows[1]):
        day = parse_day(label.strip())
        if day is None:
            continue
        try:
            cost = float(value)
        except ValueError:
            continue
        days.append(day)
        costs.append(cost)
    return days, costs


def summarize_mode(results_dir: Path, mode: str, annual_days: int) -> dict[str, float | int | str]:
    days, costs = read_daily_costs(results_dir / mode / "daily_costs.csv")
    solved_days = len(costs)
    total_valid_cost = sum(costs)
    avg_daily_cost = total_valid_cost / solved_days if solved_days else 0.0
    annualized_cost = avg_daily_cost * annual_days if solved_days else 0.0

    return {
        "mode": mode,
        "solved_days": solved_days,
        "first_solved_day": min(days) if days else "",
        "last_solved_day": max(days) if days else "",
        "valid_cost_sum": total_valid_cost,
        "avg_daily_cost": avg_daily_cost,
        "annualized_cost": annualized_cost,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Summarize ablation results using valid-day averages. "
            "Annualized cost = average valid daily cost x annual days."
        )
    )
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--output", default="results/ablation_summary_annualized.csv")
    parser.add_argument("--annual-days", type=int, default=365)
    parser.add_argument("--modes", nargs="+", default=DEFAULT_MODES)
    args = parser.parse_args()

    results_dir = Path(args.results_dir)
    rows = [summarize_mode(results_dir, mode, args.annual_days) for mode in args.modes]

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "mode",
                "solved_days",
                "first_solved_day",
                "last_solved_day",
                "valid_cost_sum",
                "avg_daily_cost",
                "annualized_cost",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {output}")
    for row in rows:
        print(
            f"{row['mode']}: solved_days={row['solved_days']}, "
            f"avg_daily_cost={row['avg_daily_cost']:,.2f}, "
            f"annualized_cost={row['annualized_cost']:,.2f}"
        )


if __name__ == "__main__":
    main()
