import json
import os
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

DB_PATH = Path(os.getenv("BTC_SIM_DB", "paper_trading.sqlite3"))
STARTING_CASH = 1000.0
PRODUCT_ID = "BTC-GBP"
BASE_URL = "https://api.coinbase.com/api/v3/brokerage/market"

MODELS = {
    "A": {
        "name": "A · Micro trend",
        "description": "Fast EMA trend alignment with a modest ATR-based target. High activity is not forced; the cost gate may block it.",
        "target": 0.0060, "stop": 0.0040, "max_hold": 18,
    },
    "B": {
        "name": "B · RSI pullback",
        "description": "Looks for oversold pullbacks that begin recovering, with a volatility-scaled exit.",
        "target": 0.0090, "stop": 0.0055, "max_hold": 36,
    },
    "C": {
        "name": "C · Breakout momentum",
        "description": "Looks for a close above a recent range with volume confirmation.",
        "target": 0.0120, "stop": 0.0065, "max_hold": 24,
    },
    "D": {
        "name": "D · Bollinger rebound",
        "description": "Looks for a lower-band rejection and improving short-term momentum.",
        "target": 0.0090, "stop": 0.0055, "max_hold": 30,
    },
    "E": {
        "name": "E · Volatility adaptive",
        "description": "Adjusts target and stop distances using recent realised volatility and follows the short trend.",
        "target": 0.0100, "stop": 0.0060, "max_hold": 30,
    },
    "F": {
        "name": "F · Signal consensus",
        "description": "Trades only when several independent trend and momentum signals agree.",
        "target": 0.0100, "stop": 0.0060, "max_hold": 30,
    },
}

def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            payload TEXT NOT NULL
        )
    """)
    return conn

def _blank_state():
    return {
        "accounts": {
            k: {
                "cash": STARTING_CASH, "btc": 0.0, "entry_price": None,
                "entry_time": None, "entry_cost": 0.0, "target_price": None,
                "stop_price": None, "bars_held": 0, "trades": [],
                "equity_history": [], "status": "Waiting for signal",
            } for k in MODELS
        },
        "last_processed_candle": None,
    }

def load_state():
    with _connect() as conn:
        row = conn.execute("SELECT payload FROM state WHERE id=1").fetchone()
    if not row:
        state = _blank_state()
        save_state(state)
        return state
    try:
        state = json.loads(row[0])
        for key in MODELS:
            if key not in state.get("accounts", {}):
                state.setdefault("accounts", {})[key] = _blank_state()["accounts"][key]
        return state
    except Exception:
        return _blank_state()

def save_state(state):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO state (id, payload) VALUES (1, ?) "
            "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
            (json.dumps(state),)
        )

def reset_state():
    save_state(_blank_state())

def cost_summary(fee_pct, slippage_pct, spread_pct):
    # Two fee legs + two slippage legs + one full spread crossing.
    return 2 * fee_pct + 2 * slippage_pct + spread_pct

def fetch_coinbase_data(product_id=PRODUCT_ID):
    """Read-only public Coinbase Advanced Trade market-data endpoints."""
    now = int(time.time())
    start = now - 350 * 60
    headers = {"Accept": "application/json", "User-Agent": "BTC-Scalper-Lab/0.1"}
    candle_url = f"{BASE_URL}/products/{product_id}/candles"
    params = {"start": str(start), "end": str(now), "granularity": "ONE_MINUTE", "limit": "350"}
    r = requests.get(candle_url, params=params, headers=headers, timeout=15)
    r.raise_for_status()
    payload = r.json()
    raw = payload.get("candles", [])
    if not raw:
        raise RuntimeError(f"No candles returned for {product_id}. Check that the Coinbase spot pair is available.")
    df = pd.DataFrame(raw)
    for col in ["start", "low", "high", "open", "close", "volume"]:
        if col not in df:
            raise RuntimeError(f"Unexpected Coinbase candle response: missing {col}")
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna().drop_duplicates(subset=["start"]).sort_values("start").reset_index(drop=True)
    df = df.rename(columns={"start": "time"})
    # Public product-book endpoint provides current best bid/ask without credentials.
    book_url = f"{BASE_URL}/product_book"
    br = requests.get(
        book_url, params={"product_id": product_id, "limit": "1"},
        headers=headers, timeout=15
    )
    br.raise_for_status()
    book_payload = br.json()
    book = book_payload.get("pricebook", book_payload)
    bids = book.get("bids", [])
    asks = book.get("asks", [])
    ticker = {
        "bid": bids[0].get("price") if bids else None,
        "ask": asks[0].get("price") if asks else None,
    }
    if ticker["bid"] is None or ticker["ask"] is None:
        ticker["bid"] = float(df.iloc[-1]["close"])
        ticker["ask"] = float(df.iloc[-1]["close"])
    else:
        ticker["bid"] = float(ticker["bid"])
        ticker["ask"] = float(ticker["ask"])
    return df, ticker

def _indicators(df):
    x = df.copy()
    c = x["close"]
    x["ema_fast"] = c.ewm(span=5, adjust=False).mean()
    x["ema_mid"] = c.ewm(span=12, adjust=False).mean()
    x["ema_slow"] = c.ewm(span=26, adjust=False).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    x["rsi"] = 100 - (100 / (1 + rs))
    x["rsi"] = x["rsi"].fillna(50)
    x["sma20"] = c.rolling(20).mean()
    x["std20"] = c.rolling(20).std()
    x["lower"] = x["sma20"] - 2 * x["std20"]
    x["upper"] = x["sma20"] + 2 * x["std20"]
    prev = c.shift(1)
    tr = pd.concat([
        x["high"] - x["low"],
        (x["high"] - prev).abs(),
        (x["low"] - prev).abs(),
    ], axis=1).max(axis=1)
    x["atr"] = tr.rolling(14).mean()
    x["vol_avg"] = x["volume"].rolling(20).mean()
    x["range_high"] = x["high"].shift(1).rolling(20).max()
    x["return_5"] = c.pct_change(5)
    return x

def _signal(key, row, prev):
    if any(pd.isna(row.get(k, np.nan)) for k in ["ema_fast", "ema_mid", "ema_slow", "rsi", "atr", "sma20"]):
        return False
    if key == "A":
        return row.ema_fast > row.ema_mid > row.ema_slow and row.return_5 > 0
    if key == "B":
        return prev.rsi < 35 and row.rsi > prev.rsi and row.close > row.open
    if key == "C":
        return row.close > row.range_high and row.volume > row.vol_avg
    if key == "D":
        return prev.close < prev.lower and row.close > row.lower and row.close > row.open
    if key == "E":
        vol_pct = row.atr / row.close
        return row.ema_fast > row.ema_mid and row.return_5 > max(0.001, vol_pct * 0.25)
    if key == "F":
        votes = sum([
            row.ema_fast > row.ema_mid,
            row.ema_mid > row.ema_slow,
            row.rsi > 50,
            row.return_5 > 0,
            row.close > row.sma20,
        ])
        return votes >= 4
    return False

def process_models(candles, state, fee_pct, slippage_pct, spread_pct):
    data = _indicators(candles)
    if len(data) < 3:
        return state, []
    # Process only the latest fully formed candle once per timestamp.
    row = data.iloc[-2]
    prev = data.iloc[-3]
    candle_time = int(row.time)
    if state.get("last_processed_candle") == candle_time:
        return state, []
    price = float(row.close)
    cost_rate = 2 * fee_pct + 2 * slippage_pct + spread_pct
    events = []
    for key, model in MODELS.items():
        acct = state["accounts"][key]
        if acct["btc"] > 0:
            acct["bars_held"] += 1
            gross_exit = price
            reason = None
            if price >= acct["target_price"]:
                reason = "Take profit"
            elif price <= acct["stop_price"]:
                reason = "Stop loss"
            elif acct["bars_held"] >= model["max_hold"]:
                reason = "Time exit"
            if reason:
                # Approximate sell execution at bid minus slippage.
                exit_price = gross_exit * (1 - spread_pct / 2 - slippage_pct)
                gross_proceeds = acct["btc"] * exit_price
                exit_fee = gross_proceeds * fee_pct
                proceeds = gross_proceeds - exit_fee
                pnl = proceeds - acct["entry_cost"]
                invested = acct["entry_cost"]
                ret = (pnl / invested * 100) if invested else 0.0
                acct["cash"] += proceeds
                acct["trades"].append({
                    "time": candle_time, "net_pnl": pnl, "return_pct": ret,
                    "reason": reason, "entry_price": acct["entry_price"],
                    "exit_price": exit_price,
                })
                events.append(f"{model['name']}: closed trade ({reason}), net P/L £{pnl:+.2f}")
                acct.update({
                    "btc": 0.0, "entry_price": None, "entry_time": None,
                    "entry_cost": 0.0, "target_price": None, "stop_price": None,
                    "bars_held": 0, "status": "Waiting for signal",
                })
        else:
            # Cost-aware filter: planned gross target must exceed costs + 0.10% safety buffer.
            planned_target = model["target"]
            if key == "E" and price > 0 and not pd.isna(row.atr):
                planned_target = max(0.006, min(0.02, 1.8 * float(row.atr) / price))
            if planned_target <= cost_rate + 0.001:
                acct["status"] = f"Blocked by cost gate ({cost_rate*100:.2f}% estimated round trip)"
            elif _signal(key, row, prev):
                # Conservative buy fill: mid + half spread + slippage.
                entry_price = price * (1 + spread_pct / 2 + slippage_pct)
                budget = acct["cash"] * 0.25  # keep 75% cash reserve
                fee = budget * fee_pct
                spend = budget
                btc_qty = (spend - fee) / entry_price
                if btc_qty > 0 and spend <= acct["cash"]:
                    acct["cash"] -= spend
                    acct["btc"] = btc_qty
                    acct["entry_price"] = entry_price
                    acct["entry_time"] = candle_time
                    acct["entry_cost"] = spend
                    acct["target_price"] = entry_price * (1 + planned_target)
                    acct["stop_price"] = entry_price * (1 - model["stop"])
                    acct["bars_held"] = 0
                    acct["status"] = "Long position open"
                    events.append(f"{model['name']}: opened simulated long position")
            else:
                acct["status"] = "Watching for entry signal"
        equity = acct["cash"] + acct["btc"] * price
        hist = acct["equity_history"]
        if not hist or hist[-1]["time"] != candle_time:
            hist.append({"time": candle_time, "equity": equity})
            acct["equity_history"] = hist[-3000:]
    state["last_processed_candle"] = candle_time
    return state, events
