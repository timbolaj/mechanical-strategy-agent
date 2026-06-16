import argparse
import json
from pathlib import Path

from src.backtester import run_opening_range_backtest, load_strategy
from src.metrics import calculate_metrics
from src.agent_reviewer import write_review
from src.plotting import plot_equity_curve


def main() -> None:
    parser = argparse.ArgumentParser(description="Run mechanical strategy backtest.")
    parser.add_argument("--data", required=True, help="Path to OHLCV CSV.")
    parser.add_argument("--strategy", required=True, help="Path to strategy YAML.")
    parser.add_argument("--out", default="results/run", help="Output directory.")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    strategy = load_strategy(args.strategy)
    trades = run_opening_range_backtest(args.data, strategy)
    metrics = calculate_metrics(trades)

    trades_path = out_dir / "trades.csv"
    metrics_path = out_dir / "metrics.json"
    review_path = out_dir / "review.md"
    chart_path = out_dir / "equity_curve.png"

    trades.to_csv(trades_path, index=False)

    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    write_review(metrics, trades, review_path)
    plot_equity_curve(trades, chart_path)

    print("\nBacktest complete.")
    print(f"Trades:  {trades_path}")
    print(f"Metrics: {metrics_path}")
    print(f"Review:  {review_path}")
    print(f"Chart:   {chart_path}")

    print("\nSummary:")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
