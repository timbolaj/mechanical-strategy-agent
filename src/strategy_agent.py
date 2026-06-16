from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _as_float(value: Any, default: float = 0.0) -> float:
    if value == "inf":
        return 10.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _top_3_concentration(metrics: Dict[str, Any]) -> float:
    total_r = _as_float(metrics.get("total_r"))
    top_3_day_r = _as_float(metrics.get("top_3_day_r"))
    if total_r <= 0:
        return 1.0 if top_3_day_r > 0 else 0.0
    return max(0.0, top_3_day_r / total_r)


def score_experiment(metrics: Dict[str, Any]) -> Dict[str, Any]:
    total_r = _as_float(metrics.get("total_r"))
    profit_factor = _as_float(metrics.get("profit_factor"))
    avg_r = _as_float(metrics.get("avg_r"))
    max_drawdown_r = _as_float(metrics.get("max_drawdown_r"))
    longest_losing_streak = int(_as_float(metrics.get("longest_losing_streak")))
    total_trades = int(_as_float(metrics.get("total_trades")))
    concentration = _top_3_concentration(metrics)

    score = 0.0
    reasons: List[str] = []
    warnings: List[str] = []

    if total_r > 0:
        score += min(total_r, 30.0) * 2.0
        reasons.append("positive total R")
    else:
        score += total_r * 3.0
        warnings.append("total R is not positive")

    score += max(0.0, min(profit_factor, 3.0) - 1.0) * 18.0
    if profit_factor >= 1.3:
        reasons.append("acceptable profit factor")

    score += max(0.0, min(avg_r, 0.5)) * 60.0
    if avg_r >= 0.05:
        reasons.append("positive average R")

    score += max(max_drawdown_r, -12.0) * 2.0
    score -= max(0, longest_losing_streak - 3) * 2.5
    score += min(total_trades, 150) * 0.08

    if total_trades < 50:
        penalty = (50 - total_trades) * 0.6
        score -= penalty
        warnings.append("fewer than 50 trades")

    if profit_factor < 1.1:
        score -= 18.0
        warnings.append("profit factor below 1.1")

    if max_drawdown_r < -6.0:
        score -= (abs(max_drawdown_r) - 6.0) * 4.0 + 10.0
        warnings.append("max drawdown worse than -6R")

    if concentration > 0.45:
        score -= (concentration - 0.45) * 50.0
        warnings.append("profits are concentrated in the top 3 days")

    if avg_r < 0.05:
        score -= (0.05 - avg_r) * 120.0
        warnings.append("average R below 0.05")

    if not reasons:
        reasons.append("no positive robustness signals")

    if not warnings:
        reasons.append("no major robustness penalties triggered")

    return {
        "robustness_score": round(score, 4),
        "top_3_day_concentration": round(concentration, 4),
        "agent_reasons": "; ".join(reasons),
        "agent_warnings": "; ".join(warnings) if warnings else "none",
    }


def rank_experiments(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    scored = []
    for row in rows:
        enriched = dict(row)
        enriched.update(score_experiment(row))
        scored.append(enriched)

    return sorted(
        scored,
        key=lambda row: (
            _as_float(row.get("robustness_score")),
            _as_float(row.get("total_r")),
            _as_float(row.get("profit_factor")),
        ),
        reverse=True,
    )


def _format_params(row: Dict[str, Any]) -> str:
    params = [
        "strategy_type",
        "exit.target_r",
        "opening_range_minutes",
        "risk.max_trades_per_day",
        "risk.stop_after_losses",
        "entry.use_vwap_filter",
        "session.end",
        "entry.pullback_mode",
        "entry.pullback_points",
        "entry.confirmation",
        "exit.stop_mode",
    ]
    return ", ".join(f"`{key}={row.get(key)}`" for key in params if key in row)


def _family_summary(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    families = {}
    for row in rows:
        family = str(row.get("strategy_type") or "unknown")
        families.setdefault(family, []).append(row)

    summary = []
    for family, family_rows in families.items():
        ranked_by_score = sorted(family_rows, key=lambda row: _as_float(row.get("robustness_score")), reverse=True)
        ranked_by_total_r = sorted(family_rows, key=lambda row: _as_float(row.get("total_r")), reverse=True)
        best_score = ranked_by_score[0]
        best_total_r = ranked_by_total_r[0]
        positive_count = sum(1 for row in family_rows if _as_float(row.get("total_r")) > 0)
        avg_score = sum(_as_float(row.get("robustness_score")) for row in family_rows) / len(family_rows)
        summary.append(
            {
                "strategy_type": family,
                "variants": len(family_rows),
                "positive_variants": positive_count,
                "best_score_run": best_score.get("run"),
                "best_score": best_score.get("robustness_score"),
                "best_score_total_r": best_score.get("total_r"),
                "best_total_r_run": best_total_r.get("run"),
                "best_total_r": best_total_r.get("total_r"),
                "best_warnings": best_score.get("agent_warnings", "none"),
                "avg_score": round(avg_score, 4),
            }
        )

    return sorted(summary, key=lambda item: _as_float(item.get("best_score")), reverse=True)


def _all_families_negative(rows: List[Dict[str, Any]]) -> bool:
    summaries = _family_summary(rows)
    return bool(summaries) and all(_as_float(item.get("best_total_r")) <= 0 for item in summaries)


def _readiness_line(
    best: Optional[Dict[str, Any]],
    test_result: Optional[Dict[str, Any]],
    ranked_rows: Optional[List[Dict[str, Any]]] = None,
) -> str:
    if not best:
        return "Not ready for paper trading. No experiments were run."

    if ranked_rows and _all_families_negative(ranked_rows):
        return (
            "Not ready for paper trading. Both strategy families are non-positive in this run, "
            "so the research conclusion is to gather better historical evidence or test a different idea."
        )

    warnings = str(best.get("agent_warnings", ""))
    test_total = _as_float(test_result.get("total_r")) if test_result else None

    if test_result and test_total is not None and test_total <= 0:
        return (
            "Not ready for paper trading. The best training variant did not remain positive "
            "on the test period."
        )

    if warnings and warnings != "none":
        return (
            "Not ready for paper trading. The best variant still has robustness warnings, "
            "and it needs real historical data plus out-of-sample testing."
        )

    return (
        "Not ready for paper trading yet. Even though this variant is the best in this batch, "
        "it still needs real historical data, out-of-sample validation, and slippage stress tests."
    )


def write_agent_report(
    ranked_rows: List[Dict[str, Any]],
    out_path: str | Path,
    train_window: Optional[Tuple[Optional[str], Optional[str]]] = None,
    test_window: Optional[Tuple[Optional[str], Optional[str]]] = None,
    test_result: Optional[Dict[str, Any]] = None,
) -> None:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    lines: List[str] = []
    lines.append("# Experiment Agent Report")
    lines.append("")
    lines.append("This report is deterministic research output. It does not claim profitability and does not authorize live trading.")
    lines.append("")

    if train_window:
        lines.append(f"Training window: `{train_window[0] or 'start'}` to `{train_window[1] or 'end'}`.")
    if test_window:
        lines.append(f"Test window: `{test_window[0] or 'start'}` to `{test_window[1] or 'end'}`.")
    if train_window or test_window:
        lines.append("")

    lines.append("## Top 5 Experiment Variants")
    lines.append("")
    if not ranked_rows:
        lines.append("No experiment rows were produced.")
    else:
        for idx, row in enumerate(ranked_rows[:5], start=1):
            lines.append(
                f"{idx}. **{row['run']}**: score `{row['robustness_score']}`, "
                f"total R `{row.get('total_r')}`, avg R `{row.get('avg_r')}`, "
                f"profit factor `{row.get('profit_factor')}`, max DD `{row.get('max_drawdown_r')}`, "
                f"trades `{row.get('total_trades')}`."
            )
            lines.append(f"   Params: {_format_params(row)}.")
            lines.append(f"   Warnings: {row.get('agent_warnings', 'none')}.")

    lines.append("")
    lines.append("## Strategy Family Comparison")
    lines.append("")
    family_rows = _family_summary(ranked_rows)
    if not family_rows:
        lines.append("No strategy families were available to compare.")
    else:
        for family in family_rows:
            lines.append(
                f"- **{family['strategy_type']}**: {family['positive_variants']} of "
                f"{family['variants']} variants positive; best robustness run "
                f"`{family['best_score_run']}` scored `{family['best_score']}` with total R "
                f"`{family['best_score_total_r']}`; highest-total-R run "
                f"`{family['best_total_r_run']}` produced `{family['best_total_r']}`; "
                f"average score `{family['avg_score']}`."
            )
            lines.append(f"  Best-run warnings: {family['best_warnings']}.")

        if _all_families_negative(ranked_rows):
            lines.append("")
            lines.append(
                "Both `opening_range_breakout` and `opening_range_pullback` are non-positive "
                "on their best variants in this run. No strategy family is ready for paper trading."
            )

    best = ranked_rows[0] if ranked_rows else None
    lines.append("")
    lines.append("## Selected Variant")
    lines.append("")
    if best:
        lines.append(f"Selected `{best['run']}` because it had the strongest robustness score, not simply the highest total profit.")
        lines.append(f"Main positives: {best.get('agent_reasons', 'n/a')}.")
        lines.append(f"Main warnings: {best.get('agent_warnings', 'none')}.")
        lines.append(f"Top 3 day concentration: `{best.get('top_3_day_concentration')}`.")
    else:
        lines.append("No variant was selected.")

    if test_result:
        lines.append("")
        lines.append("## Out-of-Sample Check")
        lines.append("")
        lines.append(
            f"The selected training variant produced test total R `{test_result.get('total_r')}`, "
            f"avg R `{test_result.get('avg_r')}`, profit factor `{test_result.get('profit_factor')}`, "
            f"max DD `{test_result.get('max_drawdown_r')}`, and `{test_result.get('total_trades')}` trades."
        )
        lines.append(f"Test warnings: {test_result.get('agent_warnings', 'none')}.")

    lines.append("")
    lines.append("## Overfitting Warnings")
    lines.append("")
    lines.append("- This grid tests many parameter combinations, so the best result may be curve-fit to this sample.")
    lines.append("- Fake sample data is only useful for checking software behavior, not strategy quality.")
    lines.append("- Do not keep widening the grid until a good-looking result appears.")
    lines.append("- Lock an out-of-sample period before comparing variants, and preserve it until the end.")

    lines.append("")
    lines.append("## Recommended Next Experiment")
    lines.append("")
    if best and int(_as_float(best.get("total_trades"))) < 50:
        lines.append("Run the same grid on a larger real historical dataset before changing strategy logic.")
    elif best and _as_float(best.get("max_drawdown_r")) < -6:
        lines.append("Test tighter risk controls first: `max_trades_per_day=1` and `stop_after_losses=1`.")
    elif not test_result:
        lines.append("Run a train/test split with `--train-start`, `--train-end`, `--test-start`, and `--test-end`.")
    else:
        lines.append("Repeat the test on a different market regime and run a slippage stress test.")

    lines.append("")
    lines.append("## Paper Trading Readiness")
    lines.append("")
    lines.append(_readiness_line(best, test_result, ranked_rows))

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
