from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional
import datetime as dt

import numpy as np
import pandas as pd
import yaml


def load_strategy(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_ohlcv_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing required columns: {sorted(missing)}")

    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["timestamp", "open", "high", "low", "close", "volume"])
    df["date"] = df["timestamp"].dt.date
    df["time"] = df["timestamp"].dt.time
    return df


def add_session_vwap(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    typical = (df["high"] + df["low"] + df["close"]) / 3.0
    pv = typical * df["volume"]

    df["cum_pv"] = pv.groupby(df["date"]).cumsum()
    df["cum_volume"] = df["volume"].groupby(df["date"]).cumsum()
    df["vwap"] = df["cum_pv"] / df["cum_volume"].replace(0, np.nan)
    return df.drop(columns=["cum_pv", "cum_volume"])


def add_atr(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    df = df.copy()
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    df["atr"] = tr.groupby(df["date"]).transform(
        lambda s: s.rolling(period, min_periods=1).mean()
    )
    return df


def parse_time(value: str) -> dt.time:
    return dt.datetime.strptime(value, "%H:%M").time()


@dataclass
class TradeResult:
    exit_index: int
    exit_time: pd.Timestamp
    exit_price: float
    exit_reason: str
    pnl_dollars: float
    r_multiple: float


TRADE_COLUMNS = [
    "date",
    "entry_time",
    "exit_time",
    "instrument",
    "strategy",
    "signal",
    "direction",
    "contracts",
    "opening_range_high",
    "opening_range_low",
    "opening_range_points",
    "pullback_mode",
    "pullback_points",
    "confirmation",
    "stop_mode",
    "vwap_at_entry",
    "entry_price",
    "stop_price",
    "target_price",
    "exit_price",
    "exit_reason",
    "pnl_dollars",
    "r_multiple",
]


def _trades_frame(trades: list[Dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(trades).reindex(columns=TRADE_COLUMNS)


def _simulate_trade(
    df: pd.DataFrame,
    start_index: int,
    session_end_time: dt.time,
    direction: int,
    entry_price: float,
    stop_price: float,
    target_price: float,
    risk_points: float,
    contracts: int,
    tick_size: float,
    tick_value: float,
    slippage_ticks: float,
    commission_round_turn: float,
) -> TradeResult:
    # direction: +1 long, -1 short.
    # Conservative rule: if stop and target touch in same candle, assume stop first.
    slippage_points = slippage_ticks * tick_size
    if len(df) == 0:
        raise ValueError("Cannot simulate trade on an empty dataframe.")

    # If the signal appears on the final usable candle, there is no future bar
    # to inspect. In that case, exit at the last available close as session_end.
    last_valid_idx = min(max(start_index, 0), len(df) - 1)

    for i in range(last_valid_idx, len(df)):
        row = df.iloc[i]
        if row["timestamp"].time() > session_end_time:
            break

        last_valid_idx = i

        if direction == 1:
            stop_hit = row["low"] <= stop_price
            target_hit = row["high"] >= target_price

            if stop_hit:
                exit_price = stop_price - slippage_points
                return _make_trade_result(
                    df, i, exit_price, "stop", direction, entry_price, risk_points,
                    contracts, tick_size, tick_value, commission_round_turn
                )
            if target_hit:
                exit_price = target_price - slippage_points
                return _make_trade_result(
                    df, i, exit_price, "target", direction, entry_price, risk_points,
                    contracts, tick_size, tick_value, commission_round_turn
                )
        else:
            stop_hit = row["high"] >= stop_price
            target_hit = row["low"] <= target_price

            if stop_hit:
                exit_price = stop_price + slippage_points
                return _make_trade_result(
                    df, i, exit_price, "stop", direction, entry_price, risk_points,
                    contracts, tick_size, tick_value, commission_round_turn
                )
            if target_hit:
                exit_price = target_price + slippage_points
                return _make_trade_result(
                    df, i, exit_price, "target", direction, entry_price, risk_points,
                    contracts, tick_size, tick_value, commission_round_turn
                )

    row = df.iloc[last_valid_idx]
    exit_price = row["close"] - slippage_points if direction == 1 else row["close"] + slippage_points

    return _make_trade_result(
        df, last_valid_idx, exit_price, "session_end", direction, entry_price, risk_points,
        contracts, tick_size, tick_value, commission_round_turn
    )


def _make_trade_result(
    df: pd.DataFrame,
    exit_index: int,
    exit_price: float,
    exit_reason: str,
    direction: int,
    entry_price: float,
    risk_points: float,
    contracts: int,
    tick_size: float,
    tick_value: float,
    commission_round_turn: float,
) -> TradeResult:
    gross_points = direction * (exit_price - entry_price)
    gross_dollars = (gross_points / tick_size) * tick_value * contracts
    total_commission = commission_round_turn * contracts
    pnl_dollars = gross_dollars - total_commission

    risk_dollars = (risk_points / tick_size) * tick_value * contracts
    r_multiple = pnl_dollars / risk_dollars if risk_dollars > 0 else 0.0

    return TradeResult(
        exit_index=exit_index,
        exit_time=df.iloc[exit_index]["timestamp"],
        exit_price=round(float(exit_price), 4),
        exit_reason=exit_reason,
        pnl_dollars=round(float(pnl_dollars), 2),
        r_multiple=round(float(r_multiple), 4),
    )


def run_opening_range_backtest(
    data_path: str | Path,
    strategy: Dict[str, Any],
) -> pd.DataFrame:
    strategy_type = strategy.get("strategy_type")
    if strategy_type == "opening_range_breakout":
        return _run_opening_range_breakout(data_path, strategy)
    if strategy_type == "opening_range_pullback":
        return _run_opening_range_pullback(data_path, strategy)
    raise ValueError(f"Unsupported strategy_type for this research runner: {strategy_type}")


def _run_opening_range_breakout(
    data_path: str | Path,
    strategy: Dict[str, Any],
) -> pd.DataFrame:

    df = load_ohlcv_csv(data_path)
    df = add_session_vwap(df)
    df = add_atr(df)

    session_start = parse_time(strategy["session"]["start"])
    session_end = parse_time(strategy["session"]["end"])
    opening_range_minutes = int(strategy["opening_range_minutes"])

    use_vwap_filter = bool(strategy["entry"].get("use_vwap_filter", True))
    target_r = float(strategy["exit"].get("target_r", 1.5))

    filters = strategy.get("filters", {})
    min_atr_points = float(filters.get("min_atr_points", 0) or 0)
    max_opening_range_points = float(filters.get("max_opening_range_points", 10000) or 10000)

    risk_cfg = strategy.get("risk", {})
    contracts = int(risk_cfg.get("contracts", 1))
    max_trades_per_day = int(risk_cfg.get("max_trades_per_day", 2))
    stop_after_losses = int(risk_cfg.get("stop_after_losses", 2))
    max_daily_loss_r = float(risk_cfg.get("max_daily_loss_r", 3.0))
    one_trade_per_direction = bool(risk_cfg.get("one_trade_per_direction", True))

    costs = strategy.get("costs", {})
    tick_size = float(costs.get("tick_size", 0.25))
    tick_value = float(costs.get("tick_value", 0.50))
    slippage_ticks = float(costs.get("slippage_ticks_per_side", 1))
    commission_round_turn = float(costs.get("commission_per_contract_round_turn", 0))

    trades = []

    for trade_date, day_df in df.groupby("date", sort=True):
        day_df = day_df.reset_index(drop=True)
        day_df = day_df[
            (day_df["timestamp"].dt.time >= session_start)
            & (day_df["timestamp"].dt.time <= session_end)
        ].reset_index(drop=True)

        if day_df.empty:
            continue

        session_dt = dt.datetime.combine(trade_date, session_start)
        or_end_dt = session_dt + dt.timedelta(minutes=opening_range_minutes)

        opening_df = day_df[
            (day_df["timestamp"] >= pd.Timestamp(session_dt))
            & (day_df["timestamp"] < pd.Timestamp(or_end_dt))
        ]

        if opening_df.empty:
            continue

        or_high = float(opening_df["high"].max())
        or_low = float(opening_df["low"].min())
        opening_range_points = or_high - or_low

        if opening_range_points <= 0:
            continue

        if opening_range_points > max_opening_range_points:
            continue

        trades_today = 0
        losses_today = 0
        daily_r = 0.0
        long_taken = False
        short_taken = False

        scan_start = day_df.index[day_df["timestamp"] >= pd.Timestamp(or_end_dt)]
        if len(scan_start) == 0:
            continue

        i = int(scan_start[0])
        while i < len(day_df):
            row = day_df.iloc[i]

            if row["timestamp"].time() > session_end:
                break
            if trades_today >= max_trades_per_day:
                break
            if losses_today >= stop_after_losses:
                break
            if daily_r <= -abs(max_daily_loss_r):
                break

            if min_atr_points > 0 and float(row.get("atr", 0)) < min_atr_points:
                i += 1
                continue

            close = float(row["close"])
            vwap = float(row["vwap"])

            direction: Optional[int] = None
            signal = ""

            long_ok = close > or_high
            short_ok = close < or_low

            if use_vwap_filter:
                long_ok = long_ok and close > vwap
                short_ok = short_ok and close < vwap

            if one_trade_per_direction and long_taken:
                long_ok = False
            if one_trade_per_direction and short_taken:
                short_ok = False

            if long_ok:
                direction = 1
                signal = "long_breakout"
            elif short_ok:
                direction = -1
                signal = "short_breakout"
            else:
                i += 1
                continue

            slippage_points = slippage_ticks * tick_size

            if direction == 1:
                entry_price = close + slippage_points
                stop_price = or_low
                risk_points = entry_price - stop_price
                target_price = entry_price + (risk_points * target_r)
                long_taken = True
            else:
                entry_price = close - slippage_points
                stop_price = or_high
                risk_points = stop_price - entry_price
                target_price = entry_price - (risk_points * target_r)
                short_taken = True

            if risk_points <= 0:
                if direction == 1:
                    long_taken = False
                else:
                    short_taken = False
                i += 1
                continue

            result = _simulate_trade(
                day_df,
                start_index=i + 1,
                session_end_time=session_end,
                direction=direction,
                entry_price=entry_price,
                stop_price=stop_price,
                target_price=target_price,
                risk_points=risk_points,
                contracts=contracts,
                tick_size=tick_size,
                tick_value=tick_value,
                slippage_ticks=slippage_ticks,
                commission_round_turn=commission_round_turn,
            )

            trades_today += 1
            daily_r += result.r_multiple
            if result.r_multiple < 0:
                losses_today += 1

            trades.append(
                {
                    "date": trade_date.isoformat(),
                    "entry_time": row["timestamp"],
                    "exit_time": result.exit_time,
                    "instrument": strategy.get("instrument", ""),
                    "strategy": strategy.get("name", ""),
                    "signal": signal,
                    "direction": "long" if direction == 1 else "short",
                    "contracts": contracts,
                    "opening_range_high": round(or_high, 4),
                    "opening_range_low": round(or_low, 4),
                    "opening_range_points": round(opening_range_points, 4),
                    "vwap_at_entry": round(vwap, 4),
                    "entry_price": round(float(entry_price), 4),
                    "stop_price": round(float(stop_price), 4),
                    "target_price": round(float(target_price), 4),
                    "exit_price": result.exit_price,
                    "exit_reason": result.exit_reason,
                    "pnl_dollars": result.pnl_dollars,
                    "r_multiple": result.r_multiple,
                }
            )

            i = max(result.exit_index + 1, i + 1)

    return _trades_frame(trades)


def _pullback_threshold(opening_range_points: float, mode: str, value: float) -> float:
    if mode == "percent":
        return opening_range_points * (value / 100.0)
    return value


def _confirmed_pullback(row: pd.Series, prior_row: pd.Series, direction: int, confirmation: str) -> bool:
    close = float(row["close"])
    open_price = float(row["open"])

    if confirmation == "prior_candle_break":
        if direction == 1:
            return close > float(prior_row["high"])
        return close < float(prior_row["low"])

    if direction == 1:
        return close > open_price
    return close < open_price


def _run_opening_range_pullback(
    data_path: str | Path,
    strategy: Dict[str, Any],
) -> pd.DataFrame:
    df = load_ohlcv_csv(data_path)
    df = add_session_vwap(df)
    df = add_atr(df)

    session_start = parse_time(strategy["session"]["start"])
    session_end = parse_time(strategy["session"]["end"])
    opening_range_minutes = int(strategy["opening_range_minutes"])

    entry_cfg = strategy.get("entry", {})
    use_vwap_filter = bool(entry_cfg.get("use_vwap_filter", True))
    pullback_mode = str(entry_cfg.get("pullback_mode", "points"))
    pullback_points = float(entry_cfg.get("pullback_points", 10))
    confirmation = str(entry_cfg.get("confirmation", "bullish_close"))

    exit_cfg = strategy.get("exit", {})
    target_r = float(exit_cfg.get("target_r", 1.5))
    stop_mode = str(exit_cfg.get("stop_mode", "pullback_extreme"))

    filters = strategy.get("filters", {})
    min_atr_points = float(filters.get("min_atr_points", 0) or 0)
    max_opening_range_points = float(filters.get("max_opening_range_points", 10000) or 10000)

    risk_cfg = strategy.get("risk", {})
    contracts = int(risk_cfg.get("contracts", 1))
    max_trades_per_day = int(risk_cfg.get("max_trades_per_day", 2))
    stop_after_losses = int(risk_cfg.get("stop_after_losses", 2))
    max_daily_loss_r = float(risk_cfg.get("max_daily_loss_r", 3.0))
    one_trade_per_direction = bool(risk_cfg.get("one_trade_per_direction", True))

    costs = strategy.get("costs", {})
    tick_size = float(costs.get("tick_size", 0.25))
    tick_value = float(costs.get("tick_value", 0.50))
    slippage_ticks = float(costs.get("slippage_ticks_per_side", 1))
    commission_round_turn = float(costs.get("commission_per_contract_round_turn", 0))

    trades = []

    for trade_date, day_df in df.groupby("date", sort=True):
        day_df = day_df.reset_index(drop=True)
        day_df = day_df[
            (day_df["timestamp"].dt.time >= session_start)
            & (day_df["timestamp"].dt.time <= session_end)
        ].reset_index(drop=True)

        if day_df.empty:
            continue

        session_dt = dt.datetime.combine(trade_date, session_start)
        or_end_dt = session_dt + dt.timedelta(minutes=opening_range_minutes)

        opening_df = day_df[
            (day_df["timestamp"] >= pd.Timestamp(session_dt))
            & (day_df["timestamp"] < pd.Timestamp(or_end_dt))
        ]

        if opening_df.empty:
            continue

        or_high = float(opening_df["high"].max())
        or_low = float(opening_df["low"].min())
        or_midpoint = (or_high + or_low) / 2.0
        opening_range_points = or_high - or_low

        if opening_range_points <= 0:
            continue
        if opening_range_points > max_opening_range_points:
            continue

        threshold = _pullback_threshold(opening_range_points, pullback_mode, pullback_points)

        trades_today = 0
        losses_today = 0
        daily_r = 0.0
        long_taken = False
        short_taken = False
        long_broke_out = False
        short_broke_out = False
        long_in_pullback = False
        short_in_pullback = False
        long_pullback_low: Optional[float] = None
        short_pullback_high: Optional[float] = None

        scan_start = day_df.index[day_df["timestamp"] >= pd.Timestamp(or_end_dt)]
        if len(scan_start) == 0:
            continue

        i = max(int(scan_start[0]), 1)
        while i < len(day_df):
            row = day_df.iloc[i]
            prior_row = day_df.iloc[i - 1]

            if row["timestamp"].time() > session_end:
                break
            if trades_today >= max_trades_per_day:
                break
            if losses_today >= stop_after_losses:
                break
            if daily_r <= -abs(max_daily_loss_r):
                break

            if min_atr_points > 0 and float(row.get("atr", 0)) < min_atr_points:
                i += 1
                continue

            close = float(row["close"])
            low = float(row["low"])
            high = float(row["high"])
            vwap = float(row["vwap"])

            if close > or_high:
                long_broke_out = True
            if close < or_low:
                short_broke_out = True

            if long_broke_out and not long_taken:
                within_long_zone = (or_high - threshold) <= low <= (or_high + threshold)
                if within_long_zone:
                    long_in_pullback = True
                    long_pullback_low = low if long_pullback_low is None else min(long_pullback_low, low)
                elif long_in_pullback:
                    long_pullback_low = low if long_pullback_low is None else min(long_pullback_low, low)

            if short_broke_out and not short_taken:
                within_short_zone = (or_low - threshold) <= high <= (or_low + threshold)
                if within_short_zone:
                    short_in_pullback = True
                    short_pullback_high = high if short_pullback_high is None else max(short_pullback_high, high)
                elif short_in_pullback:
                    short_pullback_high = high if short_pullback_high is None else max(short_pullback_high, high)

            direction: Optional[int] = None
            signal = ""

            long_ok = (
                long_in_pullback
                and not long_taken
                and _confirmed_pullback(row, prior_row, 1, confirmation)
            )
            short_ok = (
                short_in_pullback
                and not short_taken
                and _confirmed_pullback(row, prior_row, -1, confirmation)
            )

            if use_vwap_filter:
                long_ok = long_ok and close > vwap
                short_ok = short_ok and close < vwap

            if one_trade_per_direction and long_taken:
                long_ok = False
            if one_trade_per_direction and short_taken:
                short_ok = False

            if long_ok:
                direction = 1
                signal = "long_pullback"
            elif short_ok:
                direction = -1
                signal = "short_pullback"
            else:
                i += 1
                continue

            slippage_points = slippage_ticks * tick_size

            if direction == 1:
                entry_price = close + slippage_points
                if stop_mode == "opposite_side_of_opening_range":
                    stop_price = or_low
                elif stop_mode == "opening_range_midpoint":
                    stop_price = or_midpoint
                else:
                    stop_price = float(long_pullback_low if long_pullback_low is not None else low)
                risk_points = entry_price - stop_price
                target_price = entry_price + (risk_points * target_r)
                long_taken = True
                long_in_pullback = False
            else:
                entry_price = close - slippage_points
                if stop_mode == "opposite_side_of_opening_range":
                    stop_price = or_high
                elif stop_mode == "opening_range_midpoint":
                    stop_price = or_midpoint
                else:
                    stop_price = float(short_pullback_high if short_pullback_high is not None else high)
                risk_points = stop_price - entry_price
                target_price = entry_price - (risk_points * target_r)
                short_taken = True
                short_in_pullback = False

            if risk_points <= 0:
                if direction == 1:
                    long_taken = False
                    long_in_pullback = True
                else:
                    short_taken = False
                    short_in_pullback = True
                i += 1
                continue

            result = _simulate_trade(
                day_df,
                start_index=i + 1,
                session_end_time=session_end,
                direction=direction,
                entry_price=entry_price,
                stop_price=stop_price,
                target_price=target_price,
                risk_points=risk_points,
                contracts=contracts,
                tick_size=tick_size,
                tick_value=tick_value,
                slippage_ticks=slippage_ticks,
                commission_round_turn=commission_round_turn,
            )

            trades_today += 1
            daily_r += result.r_multiple
            if result.r_multiple < 0:
                losses_today += 1

            trades.append(
                {
                    "date": trade_date.isoformat(),
                    "entry_time": row["timestamp"],
                    "exit_time": result.exit_time,
                    "instrument": strategy.get("instrument", ""),
                    "strategy": strategy.get("name", ""),
                    "signal": signal,
                    "direction": "long" if direction == 1 else "short",
                    "contracts": contracts,
                    "opening_range_high": round(or_high, 4),
                    "opening_range_low": round(or_low, 4),
                    "opening_range_points": round(opening_range_points, 4),
                    "pullback_mode": pullback_mode,
                    "pullback_points": pullback_points,
                    "confirmation": confirmation,
                    "stop_mode": stop_mode,
                    "vwap_at_entry": round(vwap, 4),
                    "entry_price": round(float(entry_price), 4),
                    "stop_price": round(float(stop_price), 4),
                    "target_price": round(float(target_price), 4),
                    "exit_price": result.exit_price,
                    "exit_reason": result.exit_reason,
                    "pnl_dollars": result.pnl_dollars,
                    "r_multiple": result.r_multiple,
                }
            )

            i = max(result.exit_index + 1, i + 1)

    return _trades_frame(trades)
