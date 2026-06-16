from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from src.data_cache import cache_exists, get_cache_path, load_cached_data, save_cached_data
from src.projectx_client import ProjectXClient, ProjectXError, TIMEFRAME_MAP


OUTPUT_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


def print_contracts(contracts: Iterable[Dict[str, Any]]) -> None:
    print("\nMatching contracts:")
    for contract in contracts:
        print(
            "id={id} | name={name} | description={description} | "
            "tickSize={tickSize} | tickValue={tickValue} | "
            "activeContract={activeContract} | symbolId={symbolId}".format(
                id=contract.get("id", ""),
                name=contract.get("name", ""),
                description=contract.get("description", ""),
                tickSize=contract.get("tickSize", ""),
                tickValue=contract.get("tickValue", ""),
                activeContract=contract.get("activeContract", ""),
                symbolId=contract.get("symbolId", ""),
            )
        )


def choose_contract(contracts: List[Dict[str, Any]], search_text: str) -> Optional[Dict[str, Any]]:
    if not contracts:
        return None

    desired = search_text.strip().upper()
    active = [c for c in contracts if bool(c.get("activeContract"))]
    candidates = active or contracts

    for contract in candidates:
        name = str(contract.get("name", "")).upper()
        symbol_id = str(contract.get("symbolId", "")).upper()
        contract_id = str(contract.get("id", "")).upper()
        if desired and (
            name.startswith(desired)
            or symbol_id.endswith(f".{desired}")
            or f".{desired}." in contract_id
        ):
            return contract

    return candidates[0]


def normalize_bars(bars: List[Dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(bars)
    if df.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    rename = {
        "t": "timestamp",
        "o": "open",
        "h": "high",
        "l": "low",
        "c": "close",
        "v": "volume",
    }
    df = df.rename(columns=rename)
    missing = set(OUTPUT_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"ProjectX bars are missing required fields: {sorted(missing)}")

    df = df[OUTPUT_COLUMNS].copy()
    parsed = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
    if parsed.isna().any():
        bad_count = int(parsed.isna().sum())
        raise ValueError(f"{bad_count} bar timestamp(s) could not be parsed.")

    df["timestamp"] = (
        parsed.dt.tz_convert("America/New_York")
        .dt.tz_localize(None)
        .dt.strftime("%Y-%m-%d %H:%M:%S")
    )

    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    before = len(df)
    df = df.dropna(subset=OUTPUT_COLUMNS)
    dropped = before - len(df)
    if dropped:
        print(f"Warning: dropped {dropped} row(s) with missing OHLCV values.")

    df = df.sort_values("timestamp")
    before = len(df)
    df = df.drop_duplicates(subset=["timestamp"], keep="last")
    duplicates = before - len(df)
    if duplicates:
        print(f"Warning: removed {duplicates} duplicate timestamp row(s).")

    return df.reset_index(drop=True)


def validate_output(df: pd.DataFrame, timeframe: str) -> None:
    missing = set(OUTPUT_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"Output CSV is missing required columns: {sorted(missing)}")

    timestamps = pd.to_datetime(df["timestamp"], errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Output CSV contains unparseable timestamps.")

    if not timestamps.is_monotonic_increasing:
        raise ValueError("Output CSV timestamps are not sorted ascending.")

    duplicate_count = int(timestamps.duplicated().sum())
    if duplicate_count:
        raise ValueError(f"Output CSV still has {duplicate_count} duplicate timestamp(s).")

    if timeframe in TIMEFRAME_MAP and len(timestamps) > 1:
        expected_delta = TIMEFRAME_MAP[timeframe][2]
        gaps = timestamps.diff().dropna()
        missing_like = gaps[gaps > expected_delta * 1.5]
        if not missing_like.empty:
            first_gap = missing_like.index[0]
            print(
                "Warning: detected "
                f"{len(missing_like)} timestamp gap(s). First gap ends at "
                f"{timestamps.loc[first_gap]} with delta {missing_like.loc[first_gap]}."
            )


def fetch_and_write(
    search: Optional[str],
    contract_id: Optional[str],
    timeframe: str,
    start: str,
    end: str,
    live: bool,
    out_path: str | Path | None,
    smoke_test: bool = False,
    use_cache: bool = False,
    force_refresh: bool = False,
) -> Path:
    cache_symbol = (search or _symbol_from_contract_id(contract_id) or "UNKNOWN").upper()
    cache_path = get_cache_path(cache_symbol, timeframe, start, end)
    final_out_path = Path(out_path) if out_path is not None else cache_path

    if out_path is None and not use_cache and not smoke_test:
        raise ValueError("Provide --out unless --cache is enabled.")

    if use_cache and not force_refresh and cache_exists(cache_symbol, timeframe, start, end):
        df = load_cached_data(cache_symbol, timeframe, start, end)
        if final_out_path != cache_path:
            final_out_path.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(final_out_path, index=False)
            print(f"Data source: local cache. Copied cached data to {final_out_path}")
            return final_out_path
        print("Data source: local cache.")
        return cache_path

    client = ProjectXClient()
    client.authenticate()
    print("Authenticated with ProjectX Gateway API.")

    selected_contract_id = contract_id
    if selected_contract_id is None:
        if not search:
            raise ValueError("Provide --search when --contract-id is not set.")
        contracts = client.search_contracts(search, live=live)
        print_contracts(contracts)
        chosen = choose_contract(contracts, search)
        if not chosen:
            raise ValueError(f"No ProjectX contracts found for search text '{search}'.")
        selected_contract_id = str(chosen["id"])
        print(f"\nSelected contract id: {selected_contract_id}")
        if len(contracts) > 1:
            print("Tip: rerun with --contract-id to force a specific contract.")

    if smoke_test:
        print("Smoke test complete: environment, authentication, and contract lookup succeeded.")
        return final_out_path

    bars = client.retrieve_bars(
        contract_id=selected_contract_id,
        start=start,
        end=end,
        timeframe=timeframe,
        live=live,
        include_partial_bar=False,
    )
    print(f"Retrieved {len(bars)} raw bar(s).")

    df = normalize_bars(bars)
    validate_output(df, timeframe)

    if use_cache:
        cache_path = save_cached_data(df, cache_symbol, timeframe, start, end)
        print(f"Data source: ProjectX API. Saved cache to {cache_path}")
        if out_path is None:
            return cache_path

    final_out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(final_out_path, index=False)
    print(f"Saved {len(df)} normalized candle(s) to {final_out_path}")
    return final_out_path


def _symbol_from_contract_id(contract_id: Optional[str]) -> Optional[str]:
    if not contract_id:
        return None
    parts = contract_id.upper().split(".")
    if len(parts) >= 4:
        return parts[3]
    return None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch ProjectX historical bars for local backtesting only."
    )
    parser.add_argument("--search", help="Contract search text, e.g. MNQ or MES.")
    parser.add_argument("--contract-id", help="Explicit ProjectX contract id.")
    parser.add_argument("--timeframe", default="5m", choices=sorted(TIMEFRAME_MAP))
    parser.add_argument("--start", required=True, help="Start date/time, e.g. 2025-01-01.")
    parser.add_argument("--end", required=True, help="End date/time, e.g. 2025-12-31.")
    parser.add_argument("--live", action="store_true", help="Use live data subscription instead of sim.")
    parser.add_argument("--out", help="Output CSV path. Optional when --cache is enabled.")
    parser.add_argument("--cache", action="store_true", help="Use local data/cache CSVs when available.")
    parser.add_argument("--force-refresh", action="store_true", help="Ignore cache and download again.")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Authenticate and search/select a contract without retrieving historical bars.",
    )
    args = parser.parse_args()

    try:
        fetch_and_write(
            search=args.search,
            contract_id=args.contract_id,
            timeframe=args.timeframe,
            start=args.start,
            end=args.end,
            live=args.live,
            out_path=args.out,
            smoke_test=args.smoke_test,
            use_cache=args.cache,
            force_refresh=args.force_refresh,
        )
    except (ProjectXError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
