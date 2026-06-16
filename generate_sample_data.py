from pathlib import Path
import numpy as np
import pandas as pd


def generate_sample_data(
    out_path: str = "data/sample_mnq_5m.csv",
    start_date: str = "2026-01-02",
    business_days: int = 80,
    seed: int = 7,
) -> None:
    # Generate fake 5-minute OHLCV data for development/testing.
    # This is not real market data and should not be used to judge profitability.
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start=start_date, periods=business_days)

    rows = []
    price = 17000.0

    for day in dates:
        timestamps = pd.date_range(
            f"{day.date()} 09:30:00",
            f"{day.date()} 16:00:00",
            freq="5min",
            inclusive="left",
        )

        day_drift = rng.normal(0, 0.03)
        day_vol = max(8, rng.normal(18, 5))

        for ts in timestamps:
            open_ = price
            move = rng.normal(day_drift, day_vol)
            close = open_ + move
            high = max(open_, close) + abs(rng.normal(0, day_vol * 0.45))
            low = min(open_, close) - abs(rng.normal(0, day_vol * 0.45))
            volume = int(max(100, rng.normal(1200, 400)))

            rows.append(
                {
                    "timestamp": ts,
                    "open": round(open_, 2),
                    "high": round(high, 2),
                    "low": round(low, 2),
                    "close": round(close, 2),
                    "volume": volume,
                }
            )
            price = close

    df = pd.DataFrame(rows)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    print(f"Wrote {len(df):,} fake candles to {path}")


if __name__ == "__main__":
    generate_sample_data()
