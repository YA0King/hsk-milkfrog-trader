# 🐸 MilkFrog Trader — AI Agent Trading on HSK Chain

**DoraHacks HSK Chain Horizon Hackathon · Seoul — Track 1: AI Agent Trading**

An AI trading agent that rotates between USDT and WHSK on **HSKSwap** (HashKey
Chain's Uniswap V3 fork). User funds live in an on-chain **guard-railed vault**
(`MilkFrogVault`) — the contract itself enforces per-trade caps, daily caps,
cooldowns and a max-slippage rule, so even a buggy agent cannot drain it.
A chat dashboard lets the user watch positions and P&L live and pause the
agent in one word.

## How it works

```
HSKSwap pool (USDT/WHSK) ──slot0 / subgraph──▶ signal engine (MA trend + z-guard)
        ▲                                              │
        │ executeSwap via vault                        ▼
        │                                     risk manager (off-chain)
        └────────────── MilkFrogVault ◀────────  (daily loss cap, cooldown)
              (on-chain caps + slippage check + ring buffer of trades)
```

- **Strategy** — trend-following rotation: short (6h) vs long (24h) moving
  average of log price from real HSKSwap swap history; z-score guard (hold on
  extreme moves); 8% stop-loss on the open position; 25% of the side's balance
  per trade.
- **Vault** — `contracts/src/MilkFrogVault.sol`. Owner/agent roles, token
  allowlist, per-trade and daily caps, 48 trades/day max, 5-min cooldown,
  1% max slippage enforced **on-chain** from the pool's own spot price, pause
  switch, and a 100-trade on-chain ring buffer + `TradeExecuted` events.
- **Execution** — the agent calls the vault, which swaps **directly against
  the pool** (`pool.swap` + `uniswapV3SwapCallback`). See
  [`docs/ROUTER_NOTE.md`](docs/ROUTER_NOTE.md): the HSKSwap router's
  `exactInputSingle` reverts with empty data on a mainnet fork — we found it,
  proved it, and routed around it.
- **Chat** — ask in Chinese or English: 持仓 / 盈亏 / 行情 / 交易记录 /
  暂停 / 恢复 / 风险低·中·高. An optional LLM advisor (DeepSeek-compatible
  API) explains signals in plain language; the agent works fully without it.

## Backtest (real HSKSwap history)

`python agent/simulate.py --days 0` — 26,411 real swaps, Feb → Nov 2026,
2,454 hourly closes, WHSK fell from $0.168 to $0.081 (-52% market):

| | strategy | buy & hold |
|---|---|---|
| final (from $1,000) | **$932 (-6.8%)** | $480 (-52.0%) |
| trades | 70 | — |
| max drawdown | 30.2% | 52.0% |

The strategy does not claim to print money in a -52% market — it claims to
preserve capital by staying in USDT when the trend is down, and it did.
Backtest sizes full rotations to show signal quality; the live agent trades
25% of the side's balance per signal. Fees: 0.3% pool fee per trade, applied.

## Quickstart

```bash
# 1. Contracts (Foundry)
cd contracts && forge build
forge test --fork-url https://mainnet.hsk.xyz --fork-block-number 30589351
# 11/11 pass on a real mainnet fork, including two live swaps on USDT/WHSK.

# 2. Deploy (testnet first — needs tHSK from the faucet, see below)
export FACTORY=0x2dC2c21D1049F786C535bF9d45F999dB5474f3A0 \
       OWNER=<your wallet> AGENT=<agent wallet> \
       USDT=0x98b6173a8b7dfc52ce8bc88f1184a918a1ccaa4f \
       WHSK=0xCA8aAceEC5Db1e91B9Ed3a344bA026c4a2B3ebF6 \
       MAX_TRADE_USDT=1000000000 MAX_TRADE_WHSK=1000000000000000000000
forge script script/Deploy.s.sol --rpc-url https://testnet.hsk.xyz --broadcast

# 3. Agent
cd ../agent && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp ../.env.example ../.env   # fill in VAULT_ADDRESS etc. — never commit .env
.venv/bin/python run.py --once            # dry-run: reads the real pool, trades nothing
.venv/bin/python run.py --once --live     # real trade through the vault
.venv/bin/python run.py --loop            # loop every 5 minutes
.venv/bin/python server.py                # dashboard + chat at http://127.0.0.1:5000
```

## Chain facts (verified 2026-11-24)

- HSK mainnet: chain 177, RPC https://mainnet.hsk.xyz, explorer
  https://hashkey.blockscout.com. Testnet: chain 133, https://testnet.hsk.xyz.
- HSKSwap = Uniswap V3 fork. Mainnet Factory
  `0x972cA9D1662F5e029cD18327D29026532E84c742`; USDT/WHSK 0.3% pool
  `0x4ff515761864e7838B0AdB8b5b2B8B7A068905dC`, spot ≈ **0.0809 USDT/WHSK**.
- Testnet faucet https://faucet.hskchain.net/faucet — needs a reCAPTCHA solve
  (cannot be done from the CLI; do it in a browser). Mainnet has no faucet:
  deploying to mainnet needs ~0.001 HSK of gas, bought on an exchange.
- Mainnet gas price measured at **500 gwei**; a vault deployment (~1.5M gas)
  costs ≈ 0.00075 HSK — a few cents.

## What is still missing before submission

1. **Testnet HSK** — get tHSK from the faucet (browser, reCAPTCHA) → deploy
   the vault to testnet → fund it with test USDT/WHSK → run the agent live.
2. **Mainnet HSK** — buy ~0.001 HSK (Bybit lists HSK) → deploy the vault to
   mainnet. **Mainnet deployment is a hard requirement for demo eligibility.**
3. Push this repo to GitHub (public) and submit the BUIDL on DoraHacks.
4. Record the demo video (script in [`demo/DEMO.md`](demo/DEMO.md)).

Full submission notes: [`docs/SUBMISSION.md`](docs/SUBMISSION.md).

## Security

- No private keys or credentials are in this repo. Keys live only in `.env`
  (gitignored) and in the operator's environment.
- The agent key holds **no funds** — it can only call `executeSwap` within the
  vault's on-chain limits. The owner key holds the funds and can pause or
  withdraw at any time.
