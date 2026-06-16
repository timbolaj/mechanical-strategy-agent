from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

import yaml

from run_experiments import generate_experiment_configs, run_experiments
from src.backtester import load_strategy, run_opening_range_backtest
from src.strategy_agent import score_experiment


ROOT = Path(__file__).resolve().parents[1]


class ExperimentTests(unittest.TestCase):
    def test_experiment_configs_are_generated_correctly(self) -> None:
        base = load_strategy(ROOT / "strategies" / "opening_range_breakout.yaml")

        configs = generate_experiment_configs(base, max_runs=3)

        self.assertEqual(len(configs), 3)
        self.assertEqual(configs[0]["strategy"]["exit"]["target_r"], 1.0)
        self.assertEqual(configs[0]["strategy"]["opening_range_minutes"], 5)
        self.assertEqual(configs[0]["strategy"]["risk"]["max_trades_per_day"], 1)
        self.assertEqual(configs[0]["strategy"]["risk"]["stop_after_losses"], 1)
        self.assertTrue(configs[0]["strategy"]["entry"]["use_vwap_filter"])
        self.assertEqual(configs[0]["strategy"]["session"]["end"], "10:30")
        self.assertEqual(configs[0]["strategy"]["strategy_type"], "opening_range_breakout")

        configs = generate_experiment_configs(base, max_runs=145)
        self.assertEqual(configs[-1]["strategy"]["strategy_type"], "opening_range_pullback")
        self.assertIn("pullback_points", configs[-1]["strategy"]["entry"])
        self.assertIn("stop_mode", configs[-1]["strategy"]["exit"])

    def test_quick_grid_and_family_filter(self) -> None:
        base = load_strategy(ROOT / "strategies" / "opening_range_breakout.yaml")

        quick_all = generate_experiment_configs(base, quick=True, max_runs=0)
        quick_breakout = generate_experiment_configs(
            base,
            quick=True,
            max_runs=0,
            strategy_family="opening_range_breakout",
        )
        quick_pullback = generate_experiment_configs(
            base,
            quick=True,
            max_runs=0,
            strategy_family="opening_range_pullback",
        )

        self.assertEqual(len(quick_breakout), 16)
        self.assertEqual(len(quick_pullback), 64)
        self.assertEqual(len(quick_all), 80)
        self.assertTrue(all(c["strategy"]["strategy_type"] == "opening_range_breakout" for c in quick_breakout))
        self.assertTrue(all(c["strategy"]["strategy_type"] == "opening_range_pullback" for c in quick_pullback))

    def test_experiment_configs_are_unique(self) -> None:
        base = load_strategy(ROOT / "strategies" / "opening_range_breakout.yaml")

        configs = generate_experiment_configs(base, quick=True, max_runs=0)
        keys = [yaml.safe_dump(config["strategy"], sort_keys=True) for config in configs]

        self.assertEqual(len(keys), len(set(keys)))

    def test_pullback_strategy_runs(self) -> None:
        strategy = load_strategy(ROOT / "strategies" / "opening_range_pullback.yaml")

        trades = run_opening_range_backtest(ROOT / "data" / "sample_mnq_5m.csv", strategy)

        self.assertIn("r_multiple", trades.columns)

    def test_scoring_penalizes_weak_strategies(self) -> None:
        score = score_experiment(
            {
                "total_r": -2.0,
                "profit_factor": 0.8,
                "avg_r": -0.03,
                "max_drawdown_r": -8.5,
                "longest_losing_streak": 7,
                "total_trades": 18,
                "top_3_day_r": 1.5,
            }
        )

        self.assertLess(score["robustness_score"], 0)
        self.assertIn("fewer than 50 trades", score["agent_warnings"])
        self.assertIn("profit factor below 1.1", score["agent_warnings"])
        self.assertIn("max drawdown worse than -6R", score["agent_warnings"])

    def test_scoring_rewards_robust_strategies(self) -> None:
        weak = score_experiment(
            {
                "total_r": 1.0,
                "profit_factor": 1.05,
                "avg_r": 0.02,
                "max_drawdown_r": -7.0,
                "longest_losing_streak": 6,
                "total_trades": 25,
                "top_3_day_r": 0.9,
            }
        )
        robust = score_experiment(
            {
                "total_r": 14.0,
                "profit_factor": 1.6,
                "avg_r": 0.12,
                "max_drawdown_r": -3.0,
                "longest_losing_streak": 3,
                "total_trades": 120,
                "top_3_day_r": 3.5,
            }
        )

        self.assertGreater(robust["robustness_score"], weak["robustness_score"])
        self.assertEqual(robust["agent_warnings"], "none")

    def test_experiment_summary_csv_is_created(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "experiments"
            result = run_experiments(
                data_path=ROOT / "data" / "sample_mnq_5m.csv",
                strategy_path=ROOT / "strategies" / "opening_range_breakout.yaml",
                out_dir=out_dir,
                max_runs=2,
            )

            summary_path = result["summary_path"]
            self.assertTrue(summary_path.exists())

            with open(summary_path, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))

            self.assertEqual(len(rows), 2)
            self.assertIn("strategy_type", rows[0])
            self.assertIn("robustness_score", rows[0])
            self.assertTrue((out_dir / "agent_report.md").exists())


if __name__ == "__main__":
    unittest.main()
