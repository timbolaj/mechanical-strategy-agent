from __future__ import annotations

import argparse
import sys

from fetch_projectx_data import fetch_and_write
from src.data_cache import cache_exists, get_cache_path, load_cached_data
from src.projectx_client import ProjectXError, TIMEFRAME_MAP


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare local historical data for backtesting.")
    parser.add_argument("--source", choices=["projectx"], default="projectx")
    parser.add_argument("--symbol", required=True, help="Symbol to prepare, e.g. MNQ.")
    parser.add_argument("--timeframe", default="5m", choices=sorted(TIMEFRAME_MAP))
    parser.add_argument("--start", required=True, help="Start date, e.g. 2025-01-01.")
    parser.add_argument("--end", required=True, help="End date, e.g. 2025-03-31.")
    parser.add_argument("--force-refresh", action="store_true", help="Redownload even if cache exists.")
    args = parser.parse_args()

    cache_path = get_cache_path(args.symbol, args.timeframe, args.start, args.end, args.source)

    try:
        if cache_exists(args.symbol, args.timeframe, args.start, args.end, args.source) and not args.force_refresh:
            print("Using cached data:")
            print(cache_path)
            load_cached_data(args.symbol, args.timeframe, args.start, args.end, args.source)
        else:
            print("Cached data not found or refresh requested. Downloading from ProjectX API.")
            fetch_and_write(
                search=args.symbol,
                contract_id=None,
                timeframe=args.timeframe,
                start=args.start,
                end=args.end,
                live=False,
                out_path=cache_path,
                use_cache=True,
                force_refresh=True,
            )

        print("")
        print("Run backtest with:")
        print(
            "python run_experiments.py "
            f"--data {cache_path} "
            "--strategy strategies/opening_range_breakout.yaml "
            "--out results/real_mnq_experiments "
            "--quick"
        )
    except (ProjectXError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
