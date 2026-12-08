import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_autorefresh import st_autorefresh

import engine

PRODUCTS = ("BTC-GBP", "ETH-GBP", "SOL-GBP")
STARTING_CASH = 1000.0

st.set_page_config(page_title="Multi-Asset Scalper Lab", page_icon="📊", layout="wide")
st.title("📊 Multi-Asset Scalper Lab")
st.caption(
    "Coinbase public market data · BTC / ETH / SOL · paper trading only · "
    "18 independent virtual accounts · no exchange login or real orders"
)

with st.sidebar:
    st.header("Simulation settings")
    fee_pct = st.number_input(
        "Estimated taker fee per side (%)", min_value=0.0, max_value=2.0,
        value=0.40, step=0.05,
        help="Placeholder only. Set this to the actual fee applicable to your account."
    )
    slippage_pct = st.number_input(
        "Estimated slippage per side (%)", min_value=0.0, max_value=1.0,
        value=0.03, step=0.01
    )
    spread_pct = st.number_input(
        "Estimated full bid/ask spread (%)", min_value=0.0, max_value=1.0,
        value=0.02, step=0.01,
        help="This estimate is used for simulated fills; observed bid/ask is displayed separately."
    )
    refresh = st.selectbox(
        "Refresh interval", [30, 60, 120], index=1,
        format_func=lambda x: f"{x} seconds"
    )
    st.divider()
    st.caption(
        "Each asset has six separate £1,000 virtual accounts. "
        "Total starting virtual capital: £18,000. Long-only spot; no leverage."
    )
    if st.button("Reset all 18 simulated accounts", type="secondary"):
        for product in PRODUCTS:
            engine.DB_PATH = Path(f"paper_{product.lower().replace('-', '_')}.sqlite3")
            engine.reset_state()
        st.success("All 18 virtual accounts reset to £1,000 each.")
        st.rerun()

st_autorefresh(interval=refresh * 1000, key="multi_asset_refresh")

@st.cache_data(ttl=20, show_spinner=False)
def get_market(product_id):
    return engine.fetch_coinbase_data(product_id)

market_data = {}
states = {}
errors = {}
events_by_product = {}

for product in PRODUCTS:
    try:
        candles, ticker = get_market(product)
        if candles.empty or len(candles) < 40:
            raise RuntimeError("Not enough recent one-minute candles.")
        engine.DB_PATH = Path(f"paper_{product.lower().replace('-', '_')}.sqlite3")
        state = engine.load_state()
        state, events = engine.process_models(
            candles=candles,
            state=state,
            fee_pct=fee_pct / 100,
            slippage_pct=slippage_pct / 100,
            spread_pct=spread_pct / 100,
        )
        engine.save_state(state)
        # Use the last completed candle for account valuation, matching the engine.
        last = candles.iloc[-2]
        price = float(last["close"])
        bid = float(ticker.get("bid") or price)
        ask = float(ticker.get("ask") or price)
        observed_spread = (
            (ask - bid) / ((ask + bid) / 2) * 100
            if ask > 0 and bid > 0 else None
        )
        market_data[product] = {
            "candles": candles, "price": price, "bid": bid, "ask": ask,
            "observed_spread": observed_spread, "last_time": int(last["time"])
        }
        states[product] = state
        events_by_product[product] = events
    except Exception as exc:
        errors[product] = f"{type(exc).__name__}: {exc}"

if errors:
    for product, message in errors.items():
        st.warning(f"{product}: market data or simulation update failed — {message}")

if not market_data:
    st.error("No market data could be loaded. The dashboard will retry on the next refresh.")
    st.stop()

round_trip = engine.cost_summary(fee_pct, slippage_pct, spread_pct)
st.subheader("Live market snapshot")
cols = st.columns(len(market_data))
for col, (product, info) in zip(cols, market_data.items()):
    col.metric(product, f"£{info['price']:,.4f}")
    col.caption(
        f"Bid / ask £{info['bid']:,.4f} / £{info['ask']:,.4f}"
    )
    col.caption(
        f"Observed spread: {info['observed_spread']:.3f}%"
        if info["observed_spread"] is not None else "Observed spread unavailable"
    )
st.caption(
    f"Estimated round-trip costs: {round_trip:.3f}% "
    f"(2 × fee + 2 × slippage + estimated full spread). "
    "A further 0.10 percentage-point safety buffer is used by the entry cost gate."
)

# Build one combined leaderboard for all 18 independent accounts.
all_rows = []
for product, state in states.items():
    price = market_data[product]["price"]
    for key, model in engine.MODELS.items():
        acct = state["accounts"][key]
        equity = acct["cash"] + acct["btc"] * price
        trades = acct["trades"]
        all_rows.append({
            "Asset": product,
            "Model": model["name"],
            "Virtual equity": equity,
            "Net P/L": equity - STARTING_CASH,
            "Return": equity / STARTING_CASH - 1,
            "Closed trades": len(trades),
            "Win rate": (
                sum(1 for trade in trades if trade["net_pnl"] > 0) / len(trades)
                if trades else None
            ),
            "Position": "Long" if acct["btc"] > 0 else "Cash",
            "Status": acct.get("status", "Watching"),
        })

st.subheader("Combined strategy leaderboard — 18 accounts")
leaderboard = pd.DataFrame(all_rows).sort_values("Net P/L", ascending=False)
formatted = leaderboard.copy()
formatted["Virtual equity"] = formatted["Virtual equity"].map(lambda x: f"£{x:,.2f}")
formatted["Net P/L"] = formatted["Net P/L"].map(lambda x: f"£{x:+,.2f}")
formatted["Return"] = formatted["Return"].map(lambda x: f"{x:+.2%}")
formatted["Win rate"] = formatted["Win rate"].map(
    lambda x: "—" if pd.isna(x) else f"{x:.1%}"
)
st.dataframe(formatted, use_container_width=True, hide_index=True)

tabs = st.tabs(list(market_data.keys()))
for tab, (product, info) in zip(tabs, market_data.items()):
    with tab:
        state = states[product]
        st.subheader(f"{product} — account performance")
        asset_rows = []
        chart_rows = []
        trade_rows = []
        for key, model in engine.MODELS.items():
            acct = state["accounts"][key]
            equity = acct["cash"] + acct["btc"] * info["price"]
            trades = acct["trades"]
            asset_rows.append({
                "Model": model["name"],
                "Virtual equity": equity,
                "Net P/L": equity - STARTING_CASH,
                "Closed trades": len(trades),
                "Position": "Long" if acct["btc"] > 0 else "Cash",
                "Status": acct.get("status", "Watching"),
            })
            for point in acct.get("equity_history", [])[-500:]:
                chart_rows.append({
                    "Time": pd.to_datetime(point["time"], unit="s", utc=True),
                    "Equity (£)": point["equity"],
                    "Model": model["name"],
                })
            for trade in trades[-8:]:
                trade_rows.append({
                    "Model": model["name"],
                    "Closed (UTC)": datetime.fromtimestamp(
                        trade["time"], tz=timezone.utc
                    ).strftime("%d %b %H:%M"),
                    "Net P/L": trade["net_pnl"],
                    "Return": trade["return_pct"],
                    "Reason": trade["reason"],
                })

        asset_df = pd.DataFrame(asset_rows).sort_values("Net P/L", ascending=False)
        asset_display = asset_df.copy()
        asset_display["Virtual equity"] = asset_display["Virtual equity"].map(
            lambda x: f"£{x:,.2f}"
        )
        asset_display["Net P/L"] = asset_display["Net P/L"].map(
            lambda x: f"£{x:+,.2f}"
        )
        st.dataframe(asset_display, use_container_width=True, hide_index=True)

        if chart_rows:
            chart = px.line(
                pd.DataFrame(chart_rows), x="Time", y="Equity (£)", color="Model"
            )
            chart.add_hline(y=STARTING_CASH, line_dash="dash", line_color="gray")
            st.plotly_chart(chart, use_container_width=True)
        else:
            st.info("Equity curves will appear as completed one-minute candles are processed.")

        with st.expander(f"{product} model definitions"):
            for model in engine.MODELS.values():
                st.markdown(f"**{model['name']}**")
                st.caption(model["description"])

        st.markdown("**Recent simulated trades**")
        if trade_rows:
            trades_df = pd.DataFrame(trade_rows).sort_values(
                "Closed (UTC)", ascending=False
            )
            trades_df["Net P/L"] = trades_df["Net P/L"].map(
                lambda x: f"£{x:+,.2f}"
            )
            trades_df["Return"] = trades_df["Return"].map(
                lambda x: f"{x:+.3f}%"
            )
            st.dataframe(trades_df, use_container_width=True, hide_index=True)
        else:
            st.info("No completed paper trades yet. The models will wait for qualifying signals.")

        if events_by_product.get(product):
            with st.expander("Latest simulation events"):
                for event in events_by_product[product]:
                    st.write("• " + event)

with st.expander("Methodology, safety and limitations"):
    st.markdown("""
    - This is a paper-trading research prototype. It does not connect to a Coinbase account and cannot place real orders.
    - It reads public Coinbase market data for BTC-GBP, ETH-GBP and SOL-GBP. If a pair is unavailable or an endpoint fails, that asset is shown as unavailable and retried on refresh.
    - Each of the six strategy models has a separate £1,000 virtual account for each asset: 18 accounts and £18,000 total virtual starting capital.
    - All strategies are long-only spot simulations. No leverage, short selling or derivatives are used.
    - The default fee (0.40% per side), slippage (0.03% per side) and estimated full spread (0.02%) are placeholders, not verified fee quotes or measured pair-specific costs. Use conservative assumptions.
    - The entry cost gate requires the planned target to exceed estimated round-trip costs plus a 0.10 percentage-point safety margin. It does not guarantee a profitable outcome.
    - Simulated fills use one-minute candle data and simplified spread/slippage assumptions. They do not model order-book depth, queue position, latency, partial fills or intrabar price paths.
    - The app processes the last completed one-minute candle on page refresh. It is not tick-level or high-frequency trading.
    - Streamlit Community Cloud may sleep when inactive, and local SQLite files may not survive app rebuilds/restarts. This is not a guaranteed 24/7 service or durable trading database.
    - Paper results are not evidence of future returns. Test over multiple market regimes and use out-of-sample validation before drawing conclusions.
    """)

st.caption("Multi-asset replacement build · paper trading only · no API keys or private credentials")
