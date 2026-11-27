# Demo script (for the submission video, ~2 minutes)

Record the screen while doing the following, in order. No editing tricks —
everything shown is the real code running.

## 0:00–0:15 — What it is

Show the README top + the vault contract header. Say (in Chinese or English):
"MilkFrog Trader is an AI trading agent on HSK Chain. It rotates between
USDT and WHSK on HSKSwap, and the money sits in an on-chain vault that caps
the agent's own risk."

## 0:15–0:45 — The vault is real

```bash
cd contracts
forge test --fork-url https://mainnet.hsk.xyz --fork-block-number 30589351
```

Show the output: **11 passed, 0 failed** — including two live swaps against
the real mainnet USDT/WHSK pool. Point at `testSwapUsdtToWhsk` and
`testReverseSwapWhskToUsdt`, and at `testFakeCallbackReverts` (a fake
callback cannot drain the vault).

## 0:45–1:15 — The agent thinks

```bash
cd ../agent
HSK_NETWORK=mainnet .venv/bin/python run.py --once
```

Show: live WHSK price read from the pool, the signal (BUY/SELL/HOLD) with
its reason, vault balances, and the `[dry-run] would trade …` line.
Then show the backtest:

```bash
HSK_NETWORK=mainnet .venv/bin/python simulate.py --days 0
```

Show: 2,454 hourly closes from 26,411 real swaps; strategy -6.8% vs
buy-and-hold -52% in a market that fell by half.

## 1:15–2:00 — Talk to it

```bash
.venv/bin/python server.py
```

Open http://127.0.0.1:5000. Show the dashboard (price, signal, vault value,
recent trades), then type in the chat box:

- 「持仓」→ vault balances
- 「行情」→ price + signal
- 「暂停」→ agent paused; 「恢复」→ resumed

Close with: "The vault is deployed on HSK Chain testnet/mainnet at
<address> — the agent trades, the contract keeps it honest."
