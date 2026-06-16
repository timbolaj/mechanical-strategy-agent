from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def plot_equity_curve(trades: pd.DataFrame, out_path: str | Path) -> None:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    plt.figure(figsize=(10, 5))

    if trades.empty:
        plt.plot([0], [0])
        plt.title("Equity Curve - No Trades")
        plt.xlabel("Trade")
        plt.ylabel("Cumulative R")
    else:
        equity = trades["r_multiple"].astype(float).cumsum()
        plt.plot(range(1, len(equity) + 1), equity)
        plt.title("Equity Curve")
        plt.xlabel("Trade Number")
        plt.ylabel("Cumulative R")

    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()
