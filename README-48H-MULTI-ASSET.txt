# BTC / ETH / SOL — 48-hour paper comparison add-on

This add-on is for the existing `dodger271/Btc-scalper-simulator` repository.

## What it tests
- BTC-GBP, ETH-GBP and SOL-GBP using Coinbase public market-data endpoints.
- Six existing strategy models on each asset: 18 independent virtual accounts.
- Each account starts with £1,000 virtual cash.
- Long-only spot simulation; no leverage, shorting, account connection, API keys or real orders.
- Separate SQLite database per asset, passed between chained GitHub Actions sessions.

## Important correction about the test design
GitHub-hosted jobs have a six-hour maximum. The workflow chains nine sessions of 320 minutes (5 hours 20 minutes) each, intended to provide 48 hours of worker runtime. The queue/start gaps between jobs mean this is NOT exactly 48 wall-clock hours of uninterrupted processing. Jobs may be delayed, canceled or fail. Monitor all nine jobs.

The repository is public. GitHub documents standard hosted runners as free for public repositories, but artifact storage has plan limits and billing terms can change. Check GitHub Billing before starting. Artifacts are retained for seven days. This workflow is manually started and does not auto-start a second trial.

## Installation on GitHub mobile
1. Extract this ZIP on your phone.
2. In the repository `dodger271/Btc-scalper-simulator`, upload `worker_multi.py` to the repository root.
3. Create a new file with this exact path:
   `.github/workflows/48-hour-multi-asset-paper-test.yml`
4. Paste the contents of the matching YAML file from this ZIP and commit it.
5. Open the repository's **Actions** tab.
6. Select **BTC ETH SOL — 48-hour paper comparison**.
7. Tap **Run workflow** once. Do not start duplicate runs.
8. Monitor the nine chained jobs. If a job fails, stop and inspect its log before rerunning anything.

## Results
Each session creates an artifact named `paper-state-1` through `paper-state-9`, containing:
- `paper_btc_gbp.sqlite3`
- `paper_eth_gbp.sqlite3`
- `paper_sol_gbp.sqlite3`

Download `paper-state-9` when the final session finishes. The existing Streamlit dashboard is still BTC-only and does not automatically display ETH/SOL or read these workflow artifacts. These results are downloadable research data, not live dashboard integration.

## Assumptions and limitations
- The fee/slippage/spread assumptions remain the prototype placeholders: 0.40% fee per side, 0.03% slippage per side and 0.02% estimated full spread. They are not verified actual fees and may not reflect each pair's actual spread/liquidity.
- The same assumptions are used across all three assets for an initial controlled comparison. A proper comparison should later use pair-specific measured spreads and fee assumptions.
- Coinbase public market-data endpoints are read-only and require no API key. A product pair can be unavailable or temporarily return errors; failed polls are logged and retried on the next cycle.
- The worker polls once per minute and processes the engine's latest completed one-minute candle. This is not tick-level high-frequency trading.
- Existing engine strategy logic and simulated fill assumptions are unchanged. This is an experiment, not evidence of profitability.
- Do not upload database files into the repository; they are generated and saved as workflow artifacts.
