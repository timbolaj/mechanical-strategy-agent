from __future__ import annotations

import re
from pathlib import Path

import pandas as pd


CACHE_DIR = Path("data/cache")
REQUIRED_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


def build_cache_key(
    symbol: str,
    timeframe: str,
    start: str,
    end: str,
    source: str = "projectx",
) -> str:
    parts = [
        source.lower(),
        symbol.upper(),
        timeframe,
        start,
        end,
    ]
    return "_".join(_safe_part(part) for part in parts)


def get_cache_path(
    symbol: str,
    timeframe: str,
    start: str,
    end: str,
    source: str = "projectx",
) -> Path:
    return CACHE_DIR / f"{build_cache_key(symbol, timeframe, start, end, source)}.csv"


def cache_exists(
    symbol: str,
    timeframe: str,
    start: str,
    end: str,
    source: str = "projectx",
) -> bool:
    return get_cache_path(symbol, timeframe, start, end, source).exists()


def load_cached_data(
    symbol: str,
    timeframe: str,
    start: str,
    end: str,
    source: str = "projectx",
) -> pd.DataFrame:
    path = get_cache_path(symbol, timeframe, start, end, source)
    df = pd.read_csv(path)
    df = validate_cached_data(df)
    _print_cache_summary(df, path)
    return df


def save_cached_data(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    start: str,
    end: str,
    source: str = "projectx",
) -> Path:
    path = get_cache_path(symbol, timeframe, start, end, source)
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = validate_cached_data(df)
    cleaned.to_csv(path, index=False)
    _print_cache_summary(cleaned, path)
    return path


def validate_cached_data(df: pd.DataFrame) -> pd.DataFrame:
    missing = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"Cached data is missing required columns: {sorted(missing)}")

    cleaned = df[REQUIRED_COLUMNS].copy()
    parsed = pd.to_datetime(cleaned["timestamp"], errors="coerce")
    if parsed.isna().any():
        bad_count = int(parsed.isna().sum())
        raise ValueError(f"Cached data has {bad_count} unparseable timestamp(s).")

    for column in ["open", "high", "low", "close", "volume"]:
        cleaned[column] = pd.to_numeric(cleaned[column], errors="coerce")

    before = len(cleaned)
    cleaned = cleaned.dropna(subset=REQUIRED_COLUMNS)
    dropped = before - len(cleaned)
    if dropped:
        print(f"Warning: dropped {dropped} cached row(s) with missing OHLCV values.")

    cleaned["timestamp"] = parsed.loc[cleaned.index].dt.strftime("%Y-%m-%d %H:%M:%S")
    cleaned = cleaned.sort_values("timestamp")

    before = len(cleaned)
    cleaned = cleaned.drop_duplicates(subset=["timestamp"], keep="last")
    duplicates = before - len(cleaned)
    if duplicates:
        print(f"Warning: removed {duplicates} duplicate cached timestamp row(s).")

    return cleaned.reset_index(drop=True)


def _print_cache_summary(df: pd.DataFrame, path: Path) -> None:
    if df.empty:
        print(f"Cache file: {path} | rows=0 | date range=n/a")
        return

    print(
        f"Cache file: {path} | rows={len(df)} | "
        f"date range={df['timestamp'].iloc[0]} to {df['timestamp'].iloc[-1]}"
    )


def _safe_part(value: str) -> str:
    value = str(value).strip()
    value = value.replace("/", "-").replace(":", "-").replace(" ", "")
    return re.sub(r"[^A-Za-z0-9_.-]", "-", value)
