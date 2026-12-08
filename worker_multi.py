"""
Multi-asset paper-trading worker for BTC-GBP, ETH-GBP and SOL-GBP.
Uses the repository's existing engine.py and maintains a separate SQLite
paper account database for each asset (six strategies per asset = 18 accounts).
No Coinbase credentials or trading permissions are used.
"""
import argparse
import time
from datetime import datetime, timezone
from pathlib import Path

import engine

PRODUCTS = ("BTC-GBP", "ETH-GBP", "SOL-GBP")

# Assumptions from the existing dashboard. These are placeholders, not verified
# Coinbase fee quotes. They are applied identically to all assets for comparison.
FEE_PER_SIDE = 0.0040
SLIPPAGE_PER_SIDE = 0.0003
ESTIMATED_FULL_SPREAD = 0.0002
POLL_SECONDS = 60


def database_for(product_id):
    return Path(f"paper_{product_id.lower().replace('-', '_')}.sqlite3")


def run_cycle(product_id):
    engine.DB_PATH = database_for(product_id)
    candles, ticker = engine.fetch_coinbase_data(product_id)
    state = engine.load_state()
    state, events = engine.process_models(
        candles=candles,
        state=state,
        fee_pct=FEE_PER_SIDE,
        slippage_pct=SLIPPAGE_PER_SIDE,
        spread_pct=ESTIMATED_FULL_SPREAD,
    )
    engine.save_state(state)
    last = candles.iloc[-1]
    return state, events, float(last["close"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=int, default=320)
    args = parser.parse_args()

    deadline = time.monotonic() + args.minutes * 60
    cycles = {p: 0 for p in PRODUCTS}
    errors = {p: 0 for p in PRODUCTS}

    print("Multi-asset paper worker started:", datetime.now(timezone.utc).isoformat(),
          flush=True)
    print("Assets:", ", ".join(PRODUCTS), flush=True)
    print("Six independent strategies per asset; 18 virtual accounts total.",
          flush=True)

    while time.monotonic() < deadline:
        cycle_start = time.monotonic()
        for product_id in PRODUCTS:
            try:
                state, events, price = run_cycle(product_id)
                cycles[product_id] += 1
                print(
                    f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} "
                    f"| {product_id} £{price:,.4f} "
                    f"| cycle={cycles[product_id]} errors={errors[product_id]}",
                    flush=True,
                )
                for event in events:
                    print(f"{product_id} PAPER EVENT: {event}", flush=True)
            except Exception as exc:
                errors[product_id] += 1
                print(
                    f"{product_id} DATA/PROCESS ERROR "
                    f"({errors[product_id]}): {type(exc).__name__}: {exc}",
                    flush=True,
                )

        remaining = POLL_SECONDS - (time.monotonic() - cycle_start)
        if remaining > 0:
            time.sleep(min(remaining, max(0, deadline - time.monotonic())))

    print("SESSION FINISHED:", datetime.now(timezone.utc).isoformat(), flush=True)
    for product_id in PRODUCTS:
        engine.DB_PATH = database_for(product_id)
        state = engine.load_state()
        for key, model in engine.MODELS.items():
            acct = state["accounts"][key]
            equity = acct["cash"] + acct["btc"] * (
                float(acct.get("last_price") or 0.0)
            )
            print(
                f"{product_id} | Model {key} {model['name']} | "
                f"cash=£{acct['cash']:.2f} | BTC={acct['btc']:.8f} | "
                f"closed_trades={len(acct['trades'])} | "
                f"status={acct.get('status')}",
                flush=True,
            )
    print("State databases:", ", ".join(str(database_for(p)) for p in PRODUCTS),
          flush=True)


if __name__ == "__main__":
    main()
