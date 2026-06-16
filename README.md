# Mechanical Strategy Agent

A local MVP for researching mechanical futures strategies.

This project does **not** promise profitability and does **not** place live trades. It is a strategy lab:

1. Load OHLCV candle data.
2. Load a mechanical strategy spec from YAML.
3. Run a backtest.
4. Export trades, metrics, equity curve, and an agent-style review.
5. Use the review to decide the next refinement to test.

The included strategy families are Opening Range Breakout and Opening Range Pullback. Both are deterministic research strategies with optional VWAP filters.

---

## Project structure

```text
mechanical_strategy_agent/
  data/
    sample_mnq_5m.csv              # generated sample data
  strategies/
    opening_range_breakout.yaml    # editable breakout strategy spec
    opening_range_pullback.yaml    # editable pullback strategy spec
  src/
    backtester.py
    metrics.py
    agent_reviewer.py
    strategy_agent.py
    plotting.py
  generate_sample_data.py
  run_backtest.py
  run_experiments.py
  requirements.txt
```

---

## Setup

```bash
cd mechanical_strategy_agent
python -m venv .venv
source .venv/bin/activate  # Mac/Linux
# .venv\Scripts\activate   # Windows

pip install -r requirements.txt
```

---

## Generate sample data

The sample data is fake random-walk data so you can test that the system runs.

```bash
python generate_sample_data.py
```

This creates:

```text
data/sample_mnq_5m.csv
```

Expected CSV format for real data:

```csv
timestamp,open,high,low,close,volume
2026-01-02 09:30:00,17400.0,17420.0,17390.0,17410.0,1234
```

For this MVP, timestamps should be in the market/session timezone you set in the YAML file, usually `America/New_York`.

---

## Using TopstepX / ProjectX historical data

This importer is for historical market data only. It does not place orders, manage positions, read trading accounts, or connect strategy signals to execution.

In TopstepX, enable API Access from your account settings, then generate an API key. Store credentials only in environment variables. On macOS/zsh:

```bash
export PROJECT_X_USERNAME="your_username"
export PROJECT_X_API_KEY="your_api_key"
```

You can run a safe smoke test that authenticates and searches contracts without fetching historical bars:

```bash
python fetch_projectx_data.py --search MNQ --timeframe 5m --start 2025-01-01 --end 2025-01-02 --out data/mnq_5m.csv --smoke-test
```

Fetch contracts and historical bars:

```bash
python fetch_projectx_data.py --search MNQ --timeframe 5m --start 2025-01-01 --end 2025-03-31 --out data/mnq_5m.csv
```

If multiple contracts match, the script prints the available contracts. Rerun with a specific contract ID when you want to force the exact contract:

```bash
python fetch_projectx_data.py --contract-id CON.F.US.MNQ.U25 --timeframe 5m --start 2025-01-01 --end 2025-03-31 --out data/mnq_5m.csv
```

The saved CSV is normalized to the backtester format:

```csv
timestamp,open,high,low,close,volume
2025-01-02 09:30:00,17400.0,17420.0,17390.0,17410.0,1234
```

ProjectX timestamps are converted to `America/New_York` and saved as timezone-naive strings so the existing backtester can read them.

Run experiments on fetched data:

```bash
python run_experiments.py --data data/mnq_5m.csv --strategy strategies/opening_range_breakout.yaml --out results/real_mnq_experiments --quick
```

Do not commit `.env` files or credentials. This project intentionally keeps ProjectX tokens in memory only.

---

## Caching market data locally

Use the ProjectX API only to download historical data. Backtests should run against local CSV files so repeated experiments do not keep calling the API.

Prepare a cached dataset:

```bash
python prepare_data.py --source projectx --symbol MNQ --timeframe 5m --start 2025-01-01 --end 2025-03-31
```

If the cache exists, the script prints the cached CSV path and does not call ProjectX. If the cache is missing, it downloads historical bars, normalizes them, saves:

```text
data/cache/projectx_MNQ_5m_2025-01-01_2025-03-31.csv
```

Then run backtests against that local file:

```bash
python run_experiments.py --data data/cache/projectx_MNQ_5m_2025-01-01_2025-03-31.csv --strategy strategies/opening_range_breakout.yaml --out results/real_mnq_experiments --quick
```

You can also use caching directly from the ProjectX fetcher:

```bash
python fetch_projectx_data.py --search MNQ --timeframe 5m --start 2025-01-01 --end 2025-03-31 --cache
```

Use `--force-refresh` only when you intentionally want to redownload data:

```bash
python prepare_data.py --source projectx --symbol MNQ --timeframe 5m --start 2025-01-01 --end 2025-03-31 --force-refresh
```

Do not commit large market-data CSVs to GitHub unless they are tiny sample files. Cached CSVs under `data/cache/` are ignored by default.

---

## Run the backtest

```bash
python run_backtest.py --data data/sample_mnq_5m.csv --strategy strategies/opening_range_breakout.yaml --out results/orb_run
```

You can also run the pullback strategy directly:

```bash
python run_backtest.py --data data/sample_mnq_5m.csv --strategy strategies/opening_range_pullback.yaml --out results/pullback_run
```

Outputs:

```text
results/orb_run/trades.csv
results/orb_run/metrics.json
results/orb_run/review.md
results/orb_run/equity_curve.png
```

---

## Edit the strategy

Open:

```text
strategies/opening_range_breakout.yaml
```

or:

```text
strategies/opening_range_pullback.yaml
```

Example things to test:

- `opening_range_minutes: 5`, `15`, or `30`
- `target_r: 1.0`, `1.5`, or `2.0`
- `use_vwap_filter: true` / `false`
- `max_trades_per_day: 1` or `2`
- `stop_after_losses: 1` or `2`
- pullback-only: `pullback_mode: points` or `percent`
- pullback-only: `pullback_points: 10`, `20`, or `30`
- pullback-only: `confirmation: bullish_close` or `prior_candle_break`
- pullback-only: `stop_mode: pullback_extreme`, `opposite_side_of_opening_range`, or `opening_range_midpoint`
- `min_atr_points`
- `max_opening_range_points`

Only change one or two variables per test. Otherwise you will not know what helped.

---

## What the “agent” does in this MVP

The file `src/agent_reviewer.py` acts like a first-pass review agent. It reads the backtest metrics and trade list, then writes a review with:

- whether the sample size is too small,
- whether profit factor is weak,
- whether drawdown is too large,
- whether results depend on only a few good days,
- what to test next.

Later, this can be replaced or extended with an LLM agent that can read reports, create new YAML strategy variants, and run controlled experiments.

---

## Run controlled experiments

This tests a controlled grid of strategy variants and writes one folder per experiment, a summary CSV, and a conservative agent report.

```bash
python run_experiments.py --data data/sample_mnq_5m.csv --strategy strategies/opening_range_breakout.yaml --out results/experiments
```

Output:

```text
results/experiments/experiment_summary.csv
results/experiments/agent_report.md
results/experiments/exp_001/strategy.yaml
results/experiments/exp_001/trades.csv
results/experiments/exp_001/metrics.json
```

The experiment runner compares both strategy families:

- `opening_range_breakout`
- `opening_range_pullback`

Both families test:

- `target_r`: `1.0`, `1.5`, `2.0`
- `opening_range_minutes`: `5`, `15`, `30`
- `max_trades_per_day`: `1`, `2`
- `stop_after_losses`: `1`, `2`
- `use_vwap_filter`: `true`, `false`
- session end: `10:30`, `11:00`

The pullback family also tests:

- `pullback_mode`: `points`, `percent`
- `pullback_points`: `10`, `20`, `30`
- `confirmation`: `bullish_close`, `prior_candle_break`
- `stop_mode`: `pullback_extreme`, `opposite_side_of_opening_range`, `opening_range_midpoint`

By default, the runner caps work at 300 experiments for quicker iteration. Pass a different `--max-runs` value to change that cap, or `--max-runs 0` to run the full grid.

Use `--quick` for a smaller curated grid:

```bash
python run_experiments.py --data data/sample_mnq_5m.csv --strategy strategies/opening_range_breakout.yaml --out results/experiments --quick
```

Use `--strategy-family` to focus the run:

```bash
python run_experiments.py --data data/sample_mnq_5m.csv --strategy strategies/opening_range_breakout.yaml --out results/experiments --quick --strategy-family opening_range_pullback
```

Do not blindly choose the highest backtest result. The file `src/strategy_agent.py` ranks variants with a robustness score that considers total R, profit factor, average R, max drawdown, losing streak, trade count, and whether profits are concentrated in the top 3 days.

---

## Out-of-sample experiments

For a more realistic workflow, rank variants on a training period and then evaluate the selected variant on a held-out test period:

```bash
python run_experiments.py \
  --data data/sample_mnq_5m.csv \
  --strategy strategies/opening_range_breakout.yaml \
  --out results/experiments \
  --train-start 2026-01-02 \
  --train-end 2026-03-15 \
  --test-start 2026-03-16 \
  --test-end 2026-04-23
```

The runner ranks strategies on the training period only. It then runs the best training variant once on the test period and includes both results in `results/experiments/agent_report.md`.

---

## Read the agent report

Open:

```text
results/experiments/agent_report.md
```

The report includes:

- the top 5 variants by robustness score,
- a comparison of breakout versus pullback strategy families,
- why the best variant was selected,
- warnings about overfitting,
- a recommended next experiment,
- a conservative paper-trading readiness assessment.

The default answer is intentionally cautious. Even a good-looking backtest still needs real historical data, out-of-sample validation, and slippage stress tests before paper trading.

---

## Fake sample data vs real historical data

The included `data/sample_mnq_5m.csv` is fake random-walk data. It is useful for checking that code, reports, plots, and CSV outputs work.

It is **not** evidence that a strategy is profitable.

Before drawing strategy conclusions, use real historical OHLCV data with:

- correct session timestamps,
- realistic futures tick size and tick value,
- commissions and slippage,
- enough trades to avoid tiny-sample conclusions,
- locked out-of-sample periods that are not used during refinement.

---

## Important safety notes

This project is for research and educational purposes only. It is not financial advice. It does not guarantee profitability and does not execute live trades.

This is research software only. It should not connect to Topstep, a broker, or any live execution API.

Do not add live trading yet. The current project is for deterministic backtesting and research, and live execution would require a separate risk system, broker reconciliation, market-data reliability checks, order-state handling, and kill-switch controls.

Do not connect it to live trading until:

1. You have tested on real historical data.
2. You have included commissions and realistic slippage.
3. You have done out-of-sample testing.
4. You have forward-tested in paper mode.
5. You have hard live-trading risk controls.

Live automation should include a kill switch, daily loss limit, max contracts, max trades per day, mandatory stop loss, and full logging.
