from __future__ import annotations

from typing import Dict, Any

import numpy as np
import pandas as pd


def calculate_metrics(trades: pd.DataFrame) -> Dict[str, Any]:
    if trades.empty:
        return {
            "total_trades": 0,
            "win_rate": 0,
            "total_r": 0,
            "avg_r": 0,
            "profit_factor": 0,
            "max_drawdown_r": 0,
            "longest_losing_streak": 0,
            "total_pnl_dollars": 0,
            "avg_pnl_dollars": 0,
            "best_trade_r": 0,
            "worst_trade_r": 0,
        }

    r = trades["r_multiple"].astype(float)
    pnl = trades["pnl_dollars"].astype(float)

    wins = r[r > 0]
    losses = r[r < 0]

    gross_profit = wins.sum()
    gross_loss = losses.sum()

    profit_factor = float(gross_profit / abs(gross_loss)) if gross_loss < 0 else float("inf")

    equity = r.cumsum()
    running_max = equity.cummax()
    drawdown = equity - running_max
    max_drawdown_r = float(drawdown.min()) if len(drawdown) else 0.0

    losing_streak = 0
    longest_losing_streak = 0
    for value in r:
        if value < 0:
            losing_streak += 1
            longest_losing_streak = max(longest_losing_streak, losing_streak)
        else:
            losing_streak = 0

    by_day = trades.groupby("date")["r_multiple"].sum().sort_values(ascending=False)
    top_3_day_r = float(by_day.head(3).sum()) if not by_day.empty else 0.0

    return {
        "total_trades": int(len(trades)),
        "win_rate": round(float((r > 0).mean()), 4),
        "total_r": round(float(r.sum()), 4),
        "avg_r": round(float(r.mean()), 4),
        "median_r": round(float(r.median()), 4),
        "profit_factor": round(profit_factor, 4) if np.isfinite(profit_factor) else "inf",
        "max_drawdown_r": round(max_drawdown_r, 4),
        "longest_losing_streak": int(longest_losing_streak),
        "total_pnl_dollars": round(float(pnl.sum()), 2),
        "avg_pnl_dollars": round(float(pnl.mean()), 2),
        "best_trade_r": round(float(r.max()), 4),
        "worst_trade_r": round(float(r.min()), 4),
        "top_3_day_r": round(top_3_day_r, 4),
        "num_trading_days": int(trades["date"].nunique()),
        "avg_trades_per_day": round(float(len(trades) / trades["date"].nunique()), 4)
        if trades["date"].nunique() else 0,
    }
