"""MilkFrog Trader — configuration.

Chain addresses are verified live facts (2026-11-24):
- HSKSwap is a Uniswap V3 fork. Addresses come from the official
  @hskswap/sdk-core@1.0.3 npm package and the HSKSwap subgraph.
- Mainnet pools verified via the subgraph: USDT/WHSK 0.3% has real liquidity.
"""
import os

# ---------------------------------------------------------------- networks
NETWORKS = {
    "mainnet": {
        "chain_id": 177,
        "rpc": "https://mainnet.hsk.xyz",
        "explorer": "https://hashkey.blockscout.com",
        "subgraph": "https://graphnode.hashkeychain.net/subgraphs/name/hskswap",
        "factory": "0x972cA9D1662F5e029cD18327D29026532E84c742",
        "router": "0x2c16f75b95Cf1390c328aB70e2CEE7f4b80bD8F3",  # NOT used: reverts on fork, see docs/ROUTER_NOTE.md
        "quoter": "0x603f70466fDdbE3F238220B9a74FFF419a2BbFDD",
        "tokens": {
            "USDT": {"address": "0xF1B50eD67A9e2CC94Ad3c477779E2d4cBfFf9029", "decimals": 6},
            "WHSK": {"address": "0xB210D2120d57b758EE163cFfb43e73728c471Cf1", "decimals": 18},
            "WETH": {"address": "0xefd4bc9afd210517803f293ababd701caeecdfd0", "decimals": 18},
            "WBTC": {"address": "0x6119CA49A79f5825c8b345f8d7ac36b272565b14", "decimals": 8},
        },
        "pools": {
            # USDT/WHSK, fee 3000 (0.3%) — the market the agent trades.
            "USDT/WHSK": {"pool": "0x4ff515761864e7838B0AdB8b5b2B8B7A068905dC", "fee": 3000},
            "USDT/WETH": {"pool": "0xb92b79ed6b370d5cfee2e14b1d0983c258304c16", "fee": 3000},
            "USDT/WBTC": {"pool": "0xd9ea2ce468957ba49ccc38c4758ed6ecd561449a", "fee": 3000},
        },
    },
    "testnet": {
        "chain_id": 133,
        "rpc": "https://testnet.hsk.xyz",
        "explorer": "https://testnet-explorer.hskchain.net",
        "subgraph": "https://graphnode-testnet.hashkeychain.net/subgraphs/name/uniswap-v3/hsk-test",
        "factory": "0x2dC2c21D1049F786C535bF9d45F999dB5474f3A0",
        "router": "0xa6914E66690c6794244B5f66a09eAEbf66254237",
        "quoter": "0x73820d9eE5Bf1BfcD429580320FC7A374E8fa1cC",
        "tokens": {
            "USDT": {"address": "0x98b6173a8b7dfc52ce8bc88f1184a918a1ccaa4f", "decimals": 18},
            "WHSK": {"address": "0xCA8aAceEC5Db1e91B9Ed3a344bA026c4a2B3ebF6", "decimals": 18},
        },
        "pools": {
            # USDT/WHSK, fee 3000 (0.3%) on testnet — has real liquidity.
            "USDT/WHSK": {"pool": "0xc076fb478b77633736738579c7f48d2539604a50", "fee": 3000},
        },
    },
}

NETWORK = os.environ.get("HSK_NETWORK", "testnet")
CFG = NETWORKS[NETWORK]

# ---------------------------------------------------------------- strategy
STRATEGY = {
    "base": "USDT",          # quote / safe asset
    "asset": "WHSK",         # volatile asset we rotate into
    "pair": "USDT/WHSK",
    "fee": 3000,
    "short_ma_hours": 6,     # short moving-average window
    "long_ma_hours": 24,     # long moving-average window
    "signal_threshold": 0.005,  # 0.5% MA gap needed to trade
    "trade_fraction": 0.25,  # trade 25% of the side's balance per signal
    "stop_loss": 0.08,       # exit if position down 8% from entry
    "extreme_z": 3.0,        # hold if price is >3 std away from 24h mean
    "poll_seconds": 300,     # main loop interval
}

# ---------------------------------------------------------------- risk
RISK = {
    "max_slippage_bps": 100,   # 1% — matches the vault's on-chain cap
    "daily_loss_cap": 0.05,    # stop trading if down 5% in a day
    "max_position_fraction": 0.50,  # never hold >50% of vault value in WHSK
    "min_trade_interval_seconds": 900,  # 15 min between trades (off-chain)
}

# ---------------------------------------------------------------- runtime
VAULT_ADDRESS = os.environ.get("VAULT_ADDRESS", "")
AGENT_PRIVATE_KEY = os.environ.get("AGENT_PRIVATE_KEY", "")
OWNER_ADDRESS = os.environ.get("OWNER_ADDRESS", "")
STATE_DIR = os.environ.get("STATE_DIR", "state")
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"

# LLM advisor (optional — the agent works without any key).
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get(
    "LLM_BASE_URL", "https://maas.qianwenaiapi.com/compatible-mode/v1"
)
LLM_MODEL = os.environ.get("LLM_MODEL", "deepseek-v4.1-flash-1017")
