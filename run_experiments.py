from __future__ import annotations

import argparse
import copy
import csv
import itertools
import json
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd
import yaml

from src.backtester import load_strategy, run_opening_range_backtest
from src.metrics import calculate_metrics
from src.strategy_agent import rank_experiments, write_agent_report


BREAKOUT_EXPERIMENT_SPACE = {
    "exit.target_r": [1.0, 1.5, 2.0],
    "opening_range_minutes": [5, 15, 30],
    "risk.max_trades_per_day": [1, 2],
    "risk.stop_after_losses": [1, 2],
    "entry.use_vwap_filter": [True, False],
    "session.end": ["10:30", "11:00"],
}

PULLBACK_EXPERIMENT_SPACE = {
    "exit.target_r": [1.0, 1.5, 2.0],
    "opening_range_minutes": [5, 15, 30],
    "risk.max_trades_per_day": [1, 2],
    "risk.stop_after_losses": [1, 2],
    "entry.use_vwap_filter": [True, False],
    "session.end": ["10:30", "11:00"],
    "entry.pullback_mode": ["points", "percent"],
    "entry.pullback_points": [10, 20, 30],
    "entry.confirmation": ["bullish_close", "prior_candle_break"],
    "exit.stop_mode": [
        "pullback_extreme",
        "opposite_side_of_opening_range",
        "opening_range_midpoint",
    ],
}

QUICK_BREAKOUT_EXPERIMENT_SPACE = {
    "exit.target_r": [1.0, 1.5],
    "opening_range_minutes": [5, 15],
    "risk.max_trades_per_day": [1],
    "risk.stop_after_losses": [1],
    "entry.use_vwap_filter": [True, False],
    "session.end": ["10:30", "11:00"],
}

QUICK_PULLBACK_EXPERIMENT_SPACE = {
    **QUICK_BREAKOUT_EXPERIMENT_SPACE,
    "entry.pullback_mode": ["points"],
    "entry.pullback_points": [10, 20],
    "entry.confirmation": ["bullish_close"],
    "exit.stop_mode": ["pullback_extreme", "opening_range_midpoint"],
}

STRATEGY_FAMILIES = [
    "opening_range_breakout",
    "opening_range_pullback",
]


def set_nested(strategy: Dict[str, Any], path: str, value: Any) -> None:
    keys = path.split(".")
    current = strategy
    for key in keys[:-1]:
        current = current.setdefault(key, {})
    current[keys[-1]] = value


def _strategy_family_template(base_strategy: Dict[str, Any], strategy_type: str) -> Dict[str, Any]:
    strategy = copy.deepcopy(base_strategy)
    strategy["strategy_type"] = strategy_type

    if strategy_type == "opening_range_breakout":
        strategy["name"] = "MNQ Opening Range Breakout"
        strategy.setdefault("entry", {})["trigger"] = "close_breakout"
        strategy.setdefault("exit", {})["stop"] = "opposite_side_of_opening_range"
        strategy["exit"].pop("stop_mode", None)
    elif strategy_type == "opening_range_pullback":
        strategy["name"] = "MNQ Opening Range Pullback"
        strategy.setdefault("entry", {})["trigger"] = "breakout_pullback_confirmation"
        strategy["entry"].setdefault("pullback_mode", "points")
        strategy["entry"].setdefault("pullback_points", 10)
        strategy["entry"].setdefault("confirmation", "bullish_close")
        strategy.setdefault("exit", {})["stop_mode"] = "pullback_extreme"
        strategy["exit"].pop("stop", None)
    else:
        raise ValueError(f"Unsupported experiment strategy_type: {strategy_type}")

    return strategy


def generate_experiment_configs(
    base_strategy: Dict[str, Any],
    max_runs: Optional[int] = None,
    quick: bool = False,
    strategy_family: str = "all",
) -> List[Dict[str, Any]]:
    configs = []
    seen = set()

    if strategy_family == "all":
        families = STRATEGY_FAMILIES
    elif strategy_family in STRATEGY_FAMILIES:
        families = [strategy_family]
    else:
        raise ValueError(f"Unsupported strategy_family: {strategy_family}")

    full_spaces = {
        "opening_range_breakout": BREAKOUT_EXPERIMENT_SPACE,
        "opening_range_pullback": PULLBACK_EXPERIMENT_SPACE,
    }
    quick_spaces = {
        "opening_range_breakout": QUICK_BREAKOUT_EXPERIMENT_SPACE,
        "opening_range_pullback": QUICK_PULLBACK_EXPERIMENT_SPACE,
    }
    spaces = quick_spaces if quick else full_spaces

    for strategy_type in families:
        experiment_space = spaces[strategy_type]
        keys = list(experiment_space.keys())
        for combo in itertools.product(*(experiment_space[key] for key in keys)):
            params = {"strategy_type": strategy_type, **dict(zip(keys, combo))}
            strategy = _strategy_family_template(base_strategy, strategy_type)
            for path, value in params.items():
                if path != "strategy_type":
                    set_nested(strategy, path, value)

            dedupe_key = yaml.safe_dump(strategy, sort_keys=True)
            if dedupe_key in seen:
                continue

            seen.add(dedupe_key)
            configs.append({"params": params, "strategy": strategy})

            if max_runs and max_runs > 0 and len(configs) >= max_runs:
                return configs

    return configs


def filter_data_by_date(
    data_path: str | Path,
    out_dir: Path,
    label: str,
    start: Optional[str],
    end: Optional[str],
) -> Path:
    if not start and not end:
        return Path(data_path)

    df = pd.read_csv(data_path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    if start:
        df = df[df["timestamp"].dt.date >= pd.to_datetime(start).date()]
    if end:
        df = df[df["timestamp"].dt.date <= pd.to_datetime(end).date()]

    filtered_dir = out_dir / "_filtered_data"
    filtered_dir.mkdir(parents=True, exist_ok=True)
    filtered_path = filtered_dir / f"{label}.csv"
    df.to_csv(filtered_path, index=False)
    return filtered_path


def _json_safe_metrics(metrics: Dict[str, Any]) -> Dict[str, Any]:
    safe = {}
    for key, value in metrics.items():
        if value == float("inf"):
            safe[key] = "inf"
        else:
            safe[key] = value
    return safe


def run_single_experiment(
    data_path: str | Path,
    run_dir: Path,
    run_name: str,
    strategy: Dict[str, Any],
    params: Dict[str, Any],
) -> Dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)

    strategy_path = run_dir / "strategy.yaml"
    trades_path = run_dir / "trades.csv"
    metrics_path = run_dir / "metrics.json"

    strategy_path.write_text(yaml.safe_dump(strategy, sort_keys=False), encoding="utf-8")

    trades = run_opening_range_backtest(data_path, strategy)
    metrics = calculate_metrics(trades)

    trades.to_csv(trades_path, index=False)
    metrics_path.write_text(json.dumps(_json_safe_metrics(metrics), indent=2), encoding="utf-8")

    return {
        "run": run_name,
        "run_dir": str(run_dir),
        "strategy_type": strategy.get("strategy_type", ""),
        **params,
        **metrics,
    }


def write_summary_csv(rows: Iterable[Dict[str, Any]], path: Path) -> None:
    rows = list(rows)
    if not rows:
        return

    fieldnames = list(rows[0].keys())
    for row in rows[1:]:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _print_progress(current: int, total: int, strategy_type: str, started_at: float) -> None:
    elapsed = time.monotonic() - started_at
    avg_seconds = elapsed / current if current else 0
    remaining = avg_seconds * max(total - current, 0)
    print(
        f"Progress {current}/{total} | "
        f"strategy_type={strategy_type} | "
        f"elapsed={_format_duration(elapsed)} | "
        f"eta={_format_duration(remaining)}",
        flush=True,
    )


def run_experiments(
    data_path: str | Path,
    strategy_path: str | Path,
    out_dir: str | Path,
    max_runs: Optional[int] = 300,
    quick: bool = False,
    strategy_family: str = "all",
    train_start: Optional[str] = None,
    train_end: Optional[str] = None,
    test_start: Optional[str] = None,
    test_end: Optional[str] = None,
) -> Dict[str, Any]:
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    base_strategy = load_strategy(strategy_path)
    configs = generate_experiment_configs(
        base_strategy,
        max_runs=max_runs,
        quick=quick,
        strategy_family=strategy_family,
    )

    use_oos = any([train_start, train_end, test_start, test_end])
    train_data = filter_data_by_date(data_path, out_path, "train", train_start, train_end) if use_oos else Path(data_path)
    test_data = (
        filter_data_by_date(data_path, out_path, "test", test_start, test_end)
        if use_oos and (test_start or test_end)
        else None
    )

    rows = []
    total_configs = len(configs)
    started_at = time.monotonic()
    for idx, config in enumerate(configs, start=1):
        run_name = f"exp_{idx:03d}"
        row = run_single_experiment(
            train_data,
            out_path / run_name,
            run_name,
            config["strategy"],
            config["params"],
        )
        rows.append(row)
        if idx % 25 == 0:
            _print_progress(idx, total_configs, str(row.get("strategy_type", "")), started_at)

    ranked = rank_experiments(rows)
    summary_path = out_path / "experiment_summary.csv"
    write_summary_csv(ranked, summary_path)

    test_result = None
    if test_data is not None and ranked:
        best = ranked[0]
        best_config = configs[int(best["run"].split("_")[1]) - 1]
        test_row = run_single_experiment(
            test_data,
            out_path / "best_test",
            "best_test",
            best_config["strategy"],
            best_config["params"],
        )
        test_result = rank_experiments([test_row])[0]

    report_path = out_path / "agent_report.md"
    write_agent_report(
        ranked,
        report_path,
        train_window=(train_start, train_end) if use_oos else None,
        test_window=(test_start, test_end) if test_result else None,
        test_result=test_result,
    )

    return {
        "summary_path": summary_path,
        "report_path": report_path,
        "ranked": ranked,
        "test_result": test_result,
        "completed": len(rows),
        "total_configs": total_configs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run controlled mechanical strategy experiments.")
    parser.add_argument("--data", required=True, help="Path to OHLCV CSV.")
    parser.add_argument("--strategy", required=True, help="Path to base strategy YAML.")
    parser.add_argument("--out", default="results/experiments", help="Output directory.")
    parser.add_argument("--max-runs", type=int, default=300, help="Cap on experiment count. Use 0 for all.")
    parser.add_argument("--quick", action="store_true", help="Run a smaller curated experiment grid.")
    parser.add_argument(
        "--strategy-family",
        choices=["all", "opening_range_breakout", "opening_range_pullback"],
        default="all",
        help="Strategy family to run.",
    )
    parser.add_argument("--train-start", default=None, help="Inclusive training start date, YYYY-MM-DD.")
    parser.add_argument("--train-end", default=None, help="Inclusive training end date, YYYY-MM-DD.")
    parser.add_argument("--test-start", default=None, help="Inclusive test start date, YYYY-MM-DD.")
    parser.add_argument("--test-end", default=None, help="Inclusive test end date, YYYY-MM-DD.")
    args = parser.parse_args()

    result = run_experiments(
        data_path=args.data,
        strategy_path=args.strategy,
        out_dir=args.out,
        max_runs=args.max_runs,
        quick=args.quick,
        strategy_family=args.strategy_family,
        train_start=args.train_start,
        train_end=args.train_end,
        test_start=args.test_start,
        test_end=args.test_end,
    )

    best = result["ranked"][0] if result["ranked"] else None

    print("\nExperiment sweep complete.")
    print(f"Experiments completed: {result['completed']}")
    if best:
        print(
            "Best variant:",
            best["run"],
            "strategy=", best.get("strategy_type"),
            "score=", best["robustness_score"],
            "total_r=", best["total_r"],
            "pf=", best["profit_factor"],
            "trades=", best["total_trades"],
        )
    else:
        print("Best variant: none")
    print(f"Experiment summary: {result['summary_path']}")
    print(f"Agent report: {result['report_path']}")


if __name__ == "__main__":
    main()
