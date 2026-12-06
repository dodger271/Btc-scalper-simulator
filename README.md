# BTC Scalper Lab — Build 0.1

A mobile-friendly, **paper-trading-only** research prototype for Coinbase BTC-GBP public market data.

## What it does

- Reads public Coinbase Advanced Trade market data. No API key is required.
- Runs six independent, long-only spot strategies.
- Gives each model its own £1,000 virtual account.
- Estimates trading fees, spread and slippage.
- Blocks entries when the planned target does not exceed estimated round-trip costs plus a 0.10 percentage-point safety margin.
- Records simulated positions, closed trades and equity curves in SQLite.
- Includes a Streamlit dashboard designed to work in a phone browser.

## Important limitations

This is an experimental prototype, not a validated trading system.

- It cannot place real trades and does not connect to your Coinbase account.
- It does not short Bitcoin or use leverage.
- Set the fee input to your actual Coinbase Advanced fee tier. The default 0.40% per side is only a placeholder, not a statement of your fee.
- Candle-based fills are approximations. Real fills can differ because of order-book depth, queue position, latency, partial fills and intrabar price paths.
- The app processes the last completed one-minute candle when the page refreshes. It is not a tick-by-tick or high-frequency system.
- SQLite on a free hosted app may not be durable across restarts/redeployments. A persistent database and always-on worker are needed before treating this as a continuous 24/7 experiment.
- Do not use paper results as evidence of future returns. Backtest with out-of-sample data and test across multiple market regimes.

## Run locally

Requires Python 3.10+.

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy from a phone (one possible route)

1. Create a GitHub account if you do not already have one.
2. Create a new repository and upload `app.py`, `engine.py`, `requirements.txt`, and `README.md` from this ZIP.
3. In Streamlit Community Cloud, create an app from that repository and choose `app.py`.
4. Open the generated app URL on your phone.

Streamlit Community Cloud may sleep when inactive and its local file storage is not a durable database. This route is suitable for an initial prototype, not guaranteed 24/7 operation. For a persistent continuous test, the next iteration should use an always-on worker plus durable storage (for example, a small cloud VM and managed PostgreSQL).

## Data source

Coinbase Advanced Trade public market-data endpoints:
- `GET https://api.coinbase.com/api/v3/brokerage/market/products/BTC-GBP`
- `GET https://api.coinbase.com/api/v3/brokerage/market/products/BTC-GBP/candles`

See Coinbase's official API reference:
https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/rest-api/public/get-public-product-candles

No private keys, account credentials, or trading permissions are requested.
