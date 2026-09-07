import argparse

import _bootstrap  # noqa: F401

from uc118.runner import run_scenario


DEFAULT_ABLATION_MODES = [
    "ablation_reserve",
    "ablation_cvar",
    "ablation_carbon",
    "ablation_reserve_cvar",
    "ablation_reserve_carbon",
    "ablation_cvar_carbon",
]

ALL_ABLATION_MODES = [
    "ablation_none",
    *DEFAULT_ABLATION_MODES,
    "ablation_all",
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run UC-ED ablation experiments.")
    parser.add_argument(
        "--modes",
        nargs="+",
        default=DEFAULT_ABLATION_MODES,
        choices=ALL_ABLATION_MODES,
        help=(
            "Ablation modes to run. Default skips ablation_none and ablation_all because "
            "they correspond to existing multienergy and innovation/Proposed results."
        ),
    )
    parser.add_argument("--start-day", type=int, default=1)
    parser.add_argument("--end-day", type=int, default=365)
    parser.add_argument("--time-limit", type=float, default=None)
    parser.add_argument("--verbose", action="store_true")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    for mode in args.modes:
        print(f"\n=== Running {mode} ===")
        run_scenario(
            mode,
            start_day=args.start_day,
            end_day=args.end_day,
            time_limit=args.time_limit,
            verbose=args.verbose,
        )


if __name__ == "__main__":
    main()
