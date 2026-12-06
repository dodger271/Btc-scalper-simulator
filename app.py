import time
from datetime import datetime, timezone

import pandas as pd
import streamlit as st
import plotly.express as px
from streamlit_autorefresh import st_autorefresh

from engine import (
    MODELS, fetch_coinbase_data, process_models, load_state, save_state,
    reset_state, cost_summary
)

st.set_page_config(page_title="BTC Scalper Lab", page_icon="₿", layout="wide")

st.title("₿ BTC Scalper Lab")
st.caption("Coinbase BTC-GBP · paper trading only · no account connection or trading permissions")

with st.sidebar:
    st.header("Simulation settings")
    fee_pct = st.number_input(
        "Estimated taker fee per side (%)", min_value=0.0, max_value=2.0,
        value=0.40, step=0.05,
        help="Replace this placeholder with your actual Coinbase Advanced fee tier."
    )
    slippage_pct = st.number_input(
        "Estimated slippage per side (%)", min_value=0.0, max_value=1.0,
        value=0.03, step=0.01
    )
    spread_pct = st.number_input(
        "Estimated full bid/ask spread (%)", min_value=0.0, max_value=1.0,
        value=0.02, step=0.01,
        help="The app also displays Coinbase's observed bid/ask spread when available. This estimate is used conservatively in the paper fills."
    )
    refresh = st.selectbox("Refresh interval", [30, 60, 120], index=1, format_func=lambda x: f"{x} seconds")
    st.divider()
    st.caption("Each strategy has its own virtual £1,000 account. Long-only spot simulation; no leverage or short selling.")
    if st.button("Reset all simulated accounts", type="secondary"):
        reset_state()
        st.success("Simulation accounts reset to £1,000.")
        st.rerun()

st_autorefresh(interval=refresh * 1000, key="market_refresh")

@st.cache_data(ttl=25, show_spinner=False)
def get_market():
    return fetch_coinbase_data("BTC-GBP")

try:
    candles, ticker = get_market()
except Exception as exc:
    st.error(f"Could not retrieve Coinbase public market data: {exc}")
    st.info("The simulator needs internet access to Coinbase's public market-data API. No API key is required.")
    st.stop()

if candles.empty or len(candles) < 40:
    st.warning("Not enough recent candle data yet. Please refresh in a minute.")
    st.stop()

last = candles.iloc[-1]
price = float(last["close"])
bid = float(ticker.get("bid", price))
ask = float(ticker.get("ask", price))
observed_spread = ((ask - bid) / ((ask + bid) / 2) * 100) if ask > 0 and bid > 0 else None
round_trip = cost_summary(fee_pct, slippage_pct, spread_pct)

state = load_state()
state, events = process_models(
    candles=candles,
    state=state,
    fee_pct=fee_pct / 100,
    slippage_pct=slippage_pct / 100,
    spread_pct=spread_pct / 100,
)
save_state(state)

c1, c2, c3, c4 = st.columns(4)
c1.metric("BTC-GBP last price", f"£{price:,.2f}")
c2.metric("Coinbase bid / ask", f"£{bid:,.2f} / £{ask:,.2f}")
c3.metric("Observed spread", f"{observed_spread:.3f}%" if observed_spread is not None else "Unavailable")
c4.metric("Estimated round-trip cost", f"{round_trip:.3f}%")

st.caption(f"Last market candle: {pd.to_datetime(last['time'], unit='s', utc=True).strftime('%d %b %Y %H:%M:%S UTC')} · Page refreshes every {refresh}s.")

st.subheader("Strategy leaderboard")
rows = []
for key, model in MODELS.items():
    acct = state["accounts"][key]
    rows.append({
        "Model": model["name"],
        "Virtual equity": acct["cash"] + acct["btc"] * price,
        "Net P/L": acct["cash"] + acct["btc"] * price - 1000,
        "Return": (acct["cash"] + acct["btc"] * price) / 1000 - 1,
        "Closed trades": len(acct["trades"]),
        "Win rate": (
            sum(1 for t in acct["trades"] if t["net_pnl"] > 0) / len(acct["trades"])
            if acct["trades"] else None
        ),
        "Position": "Long" if acct["btc"] > 0 else "Cash",
        "Status": acct.get("status", "Watching"),
    })

df = pd.DataFrame(rows).sort_values("Net P/L", ascending=False)
display = df.copy()
display["Virtual equity"] = display["Virtual equity"].map(lambda x: f"£{x:,.2f}")
display["Net P/L"] = display["Net P/L"].map(lambda x: f"£{x:+,.2f}")
display["Return"] = display["Return"].map(lambda x: f"{x:+.2%}")
display["Win rate"] = display["Win rate"].map(lambda x: "—" if pd.isna(x) else f"{x:.1%}")
st.dataframe(display, use_container_width=True, hide_index=True)

st.subheader("Account performance")
chart_rows = []
for key, model in MODELS.items():
    acct = state["accounts"][key]
    history = acct.get("equity_history", [])
    if history:
        for item in history[-500:]:
            chart_rows.append({"Time": pd.to_datetime(item["time"], unit="s", utc=True), "Equity (£)": item["equity"], "Model": model["name"]})
if chart_rows:
    chart = px.line(pd.DataFrame(chart_rows), x="Time", y="Equity (£)", color="Model")
    chart.add_hline(y=1000, line_dash="dash", line_color="gray")
    st.plotly_chart(chart, use_container_width=True)
else:
    st.info("Equity curves will appear as the simulation records market updates.")

st.subheader("Model definitions")
model_cols = st.columns(2)
for i, (key, model) in enumerate(MODELS.items()):
    with model_cols[i % 2]:
        st.markdown(f"**{model['name']}**")
        st.caption(model["description"])

st.subheader("Recent simulated trades")
trade_rows = []
for key, model in MODELS.items():
    for trade in state["accounts"][key].get("trades", [])[-8:]:
        trade_rows.append({
            "Model": model["name"],
            "Closed (UTC)": datetime.fromtimestamp(trade["time"], tz=timezone.utc).strftime("%d %b %H:%M"),
            "Net P/L": trade["net_pnl"],
            "Return": trade["return_pct"],
            "Reason": trade["reason"],
        })
if trade_rows:
    trades_df = pd.DataFrame(trade_rows).sort_values("Closed (UTC)", ascending=False)
    trades_df["Net P/L"] = trades_df["Net P/L"].map(lambda x: f"£{x:+,.2f}")
    trades_df["Return"] = trades_df["Return"].map(lambda x: f"{x:+.3f}%")
    st.dataframe(trades_df, use_container_width=True, hide_index=True)
else:
    st.info("No completed paper trades yet. Models will wait until their signals clear the cost and risk filters.")

with st.expander("Important methodology and limitations"):
    st.markdown("""
    - This is a research prototype, not a profit-making claim or investment recommendation.
    - Public Coinbase market data is read-only. The app has no Coinbase account connection and cannot place real orders.
    - Each of the six strategies starts with a separate £1,000 virtual account.
    - The models are long-only spot simulations. They do not short Bitcoin or use leverage.
    - The fee, slippage and spread inputs are estimates. Confirm your own Coinbase Advanced fee tier and use conservative assumptions.
    - The cost gate blocks a new entry unless the model's planned take-profit distance exceeds estimated round-trip costs plus a safety margin. It does not guarantee the trade will reach its target.
    - One-minute candle OHLC data cannot reproduce queue position, partial fills, latency or the exact path within a candle. Results will differ from real execution.
    - Streamlit Community Cloud is not a guaranteed 24/7 trading server, and its local SQLite storage may reset on app rebuild/restart. Treat this as an initial prototype, not a persistent production service.
    - No strategy should be considered validated from a short paper-trading period. Use out-of-sample backtests and several market regimes.
    """)

st.caption("Build 0.1 · Paper trading only · No private keys or API secrets requested")
