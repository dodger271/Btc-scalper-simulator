# Multi-Asset Scalper Lab — replacement dashboard

A mobile-friendly, paper-trading-only research prototype for Coinbase public spot market data.

## Markets and accounts

- BTC-GBP, ETH-GBP and SOL-GBP.
- Six independent strategy models per market (18 virtual accounts total).
- Each model/market account starts with £1,000 virtual cash (£18,000 total virtual starting capital).
- Long-only spot simulation; no leverage, short selling, derivatives, real orders or Coinbase account connection.
- Combined leaderboard plus separate BTC, ETH and SOL performance tabs.

## Costs and risk controls

The default assumptions are placeholders: 0.40% taker fee per side, 0.03% slippage per side and 0.02% estimated full spread. The entry gate requires a model's planned target to exceed estimated round-trip costs plus a 0.10 percentage-point safety margin. These assumptions are not verified Coinbase fee quotes or pair-specific measured spreads. Configure them conservatively.

## Deploy

The Streamlit app entry point is `app.py`.

```bash
pip install -r requirements.txt
streamlit run app.py
```

For Streamlit Community Cloud, select this repository and set the main file path to `app.py`.

## Important limitations

- Public Coinbase market data only; no private credentials or trading permissions are needed.
- The app processes the last completed one-minute candle when the page refreshes. It is not tick-level or high-frequency trading.
- Candle-based fills are approximations and do not reproduce order-book depth, queue position, latency, partial fills or intrabar price paths.
- Local SQLite databases are named `paper_btc_gbp.sqlite3`, `paper_eth_gbp.sqlite3` and `paper_sol_gbp.sqlite3`. Hosted ephemeral storage may reset on rebuild/restart.
- Streamlit Community Cloud can sleep when inactive; this is not a guaranteed always-on 24/7 worker.
- Paper results do not demonstrate future profitability. Validate across multiple market regimes and out-of-sample data.

## Files

- `app.py` — multi-asset Streamlit dashboard (this replaces the old BTC-only dashboard).
- `engine.py` — shared six-strategy paper-trading engine.
- `requirements.txt` — Python dependencies.
- `worker_multi.py` — optional command-line worker for separate research runs; the dashboard does not require it.
