# Submission notes — HSK Chain Horizon Hackathon (Seoul)

- **Competition page:** https://dorahacks.io/hackathon/hskchainseoul/detail
- **Track:** 1 — AI Agent Trading
- **Prize (track 1):** 1st 3,000 / 2nd 2,000 / 3rd 1,000 USDT (total pool 12,000 USDT)
- **Registration & submission deadline:** 2026-12-03 12:00 CST (Beijing)
  = 13:00 KST / 12:00 SGT
- **Demo Day:** 2026-12-05, Seoul (on-site). Winners announced 2026-12-06.
  Prizes paid within 14 working days.

## Rules that matter (from the competition page)

- Original work, built or rebuilt during the hackathon; built on HSK Chain;
  aligned to one track.
- **Smart contracts must be deployed on HSK Chain mainnet — projects without
  a mainnet deployment are automatically ineligible for demo selection.**
- Teams that can pitch on-site in Seoul get priority in demo selection;
  online presenters must attend at their assigned time or lose the slot.
- Using the official recommended products/frameworks earns bonus points.

## What this project is

MilkFrog Trader — an AI trading agent for HSKSwap (USDT↔WHSK rotation) with
funds in a guard-railed on-chain vault and a chat dashboard. One sentence:
"An AI agent that trades WHSK on HSKSwap from an on-chain vault that caps
its own risk, with a chat UI to watch positions and pause it."

## Current status (2026-11-24 evening)

- [x] Vault contract written, 11/11 tests pass on a real mainnet fork
      (including live swaps against the USDT/WHSK pool)
- [x] Python agent: market data, signal engine, risk manager, executor,
      optional LLM advisor, chat interface, Flask dashboard, backtest
- [x] Backtest on 26,411 real swaps (Feb–Nov 2026): -6.8% vs buy&hold -52%
- [x] Deploy script (`forge script`), README, demo script
- [ ] Testnet deployment (needs tHSK from the faucet — reCAPTCHA, browser)
- [ ] Mainnet deployment (needs ~0.001 HSK bought on an exchange)
- [ ] GitHub public repo + DoraHacks BUIDL submission
- [ ] Demo video (script in `demo/DEMO.md`)

## Links

- Competition: https://dorahacks.io/hackathon/hskchainseoul/detail
- HSK mainnet explorer: https://hashkey.blockscout.com
- HSKSwap subgraph: https://graphnode.hashkeychain.net/subgraphs/name/hskswap
- Faucet: https://faucet.hskchain.net/faucet
