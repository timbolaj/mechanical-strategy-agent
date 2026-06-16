from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


def write_review(metrics: Dict[str, Any], trades: pd.DataFrame, out_path: str | Path) -> None:
    review = review_backtest(metrics, trades)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(review, encoding="utf-8")


def review_backtest(metrics: Dict[str, Any], trades: pd.DataFrame) -> str:
    lines: List[str] = []
    lines.append("# Backtest Review")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    for key, value in metrics.items():
        lines.append(f"- **{key}**: {value}")

    lines.append("")
    lines.append("## Agent-style assessment")
    lines.append("")

    total_trades = int(metrics.get("total_trades", 0))
    total_r = float(metrics.get("total_r", 0) or 0)
    avg_r = float(metrics.get("avg_r", 0) or 0)
    max_dd = float(metrics.get("max_drawdown_r", 0) or 0)

    pf_raw = metrics.get("profit_factor", 0)
    profit_factor = 999.0 if pf_raw == "inf" else float(pf_raw or 0)

    if total_trades < 30:
        lines.append("- Sample size is too small. Treat this as a software test, not a strategy conclusion.")
    elif total_trades < 100:
        lines.append("- Sample size is usable for early research, but still too small for confidence.")
    else:
        lines.append("- Sample size is large enough for an initial read, but still needs out-of-sample testing.")

    if total_r <= 0:
        lines.append("- The strategy is not profitable in this test. Do not refine toward live execution yet.")
    elif avg_r < 0.05:
        lines.append("- Average R is positive but thin. Slippage or a few bad fills could erase the edge.")
    else:
        lines.append("- Average R is positive enough to justify a deeper robustness check.")

    if profit_factor < 1.1:
        lines.append("- Profit factor is weak. The strategy likely needs a better filter or exit logic.")
    elif profit_factor < 1.3:
        lines.append("- Profit factor is acceptable for research, but not strong enough by itself.")
    else:
        lines.append("- Profit factor is promising. Check whether results are concentrated in only a few days.")

    if max_dd < 0 and abs(max_dd) > max(3.0, abs(total_r) * 0.5):
        lines.append("- Drawdown is large relative to total return. Risk rules may need to be tighter.")

    if not trades.empty:
        by_day = trades.groupby("date")["r_multiple"].sum().sort_values(ascending=False)
        top_3 = float(by_day.head(3).sum())
        if total_r > 0 and top_3 / total_r > 0.5:
            lines.append("- More than half of profits came from the top 3 days. Check robustness and regime dependence.")

        losing_days = int((trades.groupby("date")["r_multiple"].sum() < 0).sum())
        total_days = int(trades["date"].nunique())
        if total_days:
            losing_day_rate = losing_days / total_days
            lines.append(f"- Losing day rate: {losing_day_rate:.1%}.")

    lines.append("")
    lines.append("## Suggested next experiments")
    lines.append("")
    suggestions = suggest_next_experiments(metrics, trades)
    for suggestion in suggestions:
        lines.append(f"- {suggestion}")

    lines.append("")
    lines.append("## Guardrail")
    lines.append("")
    lines.append(
        "Only change one or two parameters per experiment. Keep a locked out-of-sample period "
        "that you do not touch during strategy development."
    )

    return "\n".join(lines) + "\n"


def suggest_next_experiments(metrics: Dict[str, Any], trades: pd.DataFrame) -> List[str]:
    total_trades = int(metrics.get("total_trades", 0))
    total_r = float(metrics.get("total_r", 0) or 0)
    avg_r = float(metrics.get("avg_r", 0) or 0)
    win_rate = float(metrics.get("win_rate", 0) or 0)
    max_dd = float(metrics.get("max_drawdown_r", 0) or 0)

    pf_raw = metrics.get("profit_factor", 0)
    profit_factor = 999.0 if pf_raw == "inf" else float(pf_raw or 0)

    suggestions: List[str] = []

    if total_trades < 30:
        suggestions.append("Run on a larger real historical dataset before making strategy decisions.")
        suggestions.append("Verify that timestamps, session windows, tick size, tick value, slippage, and commissions are correct.")
        return suggestions

    if total_r <= 0:
        suggestions.append("Test `use_vwap_filter: true` versus `false` to see whether trend filtering helps.")
        suggestions.append("Test smaller session windows such as 09:30–10:30 and compare against 09:30–11:00.")
        suggestions.append("Test `stop_after_losses: 1` to reduce damage on choppy days.")
        return suggestions

    if avg_r < 0.05:
        suggestions.append("Increase target from 1.5R to 2.0R and compare expectancy/drawdown.")
        suggestions.append("Reduce target from 1.5R to 1.0R and compare win rate/expectancy.")
        suggestions.append("Increase slippage by 1–2 ticks and check if edge survives.")

    if profit_factor < 1.3:
        suggestions.append("Add a volatility filter with `min_atr_points` to avoid dead/choppy sessions.")
        suggestions.append("Add `max_opening_range_points` to skip unusually wide opening ranges.")

    if max_dd < -5:
        suggestions.append("Reduce `max_trades_per_day` to 1 and compare drawdown.")
        suggestions.append("Set `stop_after_losses: 1` and compare total R versus drawdown.")

    if win_rate < 0.35:
        suggestions.append("Try a closer target such as `target_r: 1.0` to improve hit rate.")
    elif win_rate > 0.60 and avg_r < 0.10:
        suggestions.append("Try a larger target such as `target_r: 2.0` to see if winners are being cut too early.")

    if not suggestions:
        suggestions.append("Run out-of-sample testing on a date range not used for refinement.")
        suggestions.append("Run slippage stress tests before considering paper trading.")

    return suggestions
