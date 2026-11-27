"""Market data: on-chain pool state (slot0, TWAP) + subgraph price history."""
import math
import time

import requests
from web3 import Web3

from config import CFG

Q96 = 2 ** 96

POOL_ABI = [
    {
        "inputs": [],
        "name": "slot0",
        "outputs": [
            {"name": "sqrtPriceX96", "type": "uint160"},
            {"name": "tick", "type": "int24"},
            {"name": "observationIndex", "type": "uint16"},
            {"name": "observationCardinality", "type": "uint16"},
            {"name": "observationCardinalityNext", "type": "uint16"},
            {"name": "feeProtocol", "type": "uint8"},
            {"name": "unlocked", "type": "bool"},
        ],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [{"name": "secondsAgos", "type": "uint32[]"}],
        "name": "observe",
        "outputs": [
            {"name": "tickCumulatives", "type": "int56[]"},
            {"name": "secondsPerLiquidityCumulativeX128s", "type": "uint160[]"},
        ],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [{"name": "account", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
]

QUOTER_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "amountIn", "type": "uint256"},
                    {"name": "fee", "type": "uint24"},
                    {"name": "sqrtPriceLimitX96", "type": "uint160"},
                ],
                "name": "params",
                "type": "tuple",
            }
        ],
        "name": "quoteExactInputSingle",
        "outputs": [
            {"name": "amountOut", "type": "uint256"},
            {"name": "sqrtPriceX96After", "type": "uint160"},
            {"name": "initializedTicksCrossed", "type": "uint32"},
            {"name": "gasEstimate", "type": "uint256"},
        ],
        "stateMutability": "nonpayable",
        "type": "function",
    }
]

VAULT_ABI = [
    {
        "inputs": [{"name": "token", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [],
        "name": "tradeCount",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [{"name": "id", "type": "uint256"}],
        "name": "getTrade",
        "outputs": [
            {
                "components": [
                    {"name": "timestamp", "type": "uint64"},
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "fee", "type": "uint24"},
                    {"name": "amountIn", "type": "uint256"},
                    {"name": "amountOut", "type": "uint256"},
                ],
                "name": "",
                "type": "tuple",
            }
        ],
        "stateMutability": "view",
        "type": "function",
    },
]


def connect(rpc_url=None):
    return Web3(Web3.HTTPProvider(rpc_url or CFG["rpc"], request_kwargs={"timeout": 30}))


def token_info(symbol):
    return CFG["tokens"][symbol]


def pool_contract(w3, pair="USDT/WHSK"):
    return w3.eth.contract(
        address=Web3.to_checksum_address(CFG["pools"][pair]["pool"]), abi=POOL_ABI
    )


def price_from_sqrt(sqrt_price_x96, dec0, dec1):
    """Human price of token0 in token1 units from sqrtPriceX96."""
    raw = (sqrt_price_x96 / Q96) ** 2  # raw token1 per raw token0
    return raw * 10 ** (dec0 - dec1)


def tick_to_price(tick, dec0, dec1):
    """Human price of token0 in token1 units from a TWAP tick."""
    raw = 1.0001 ** tick
    return raw * 10 ** (dec0 - dec1)


def get_spot_price(w3, pair="USDT/WHSK"):
    """Current spot price of the ASSET (WHSK) in BASE (USDT), human units."""
    pool = pool_contract(w3, pair)
    sqrt_price, tick, *_ = pool.functions.slot0().call()
    base, asset = "USDT", "WHSK"
    dec_base = token_info(base)["decimals"]
    dec_asset = token_info(asset)["decimals"]
    # token0 is the lower address; price_from_sqrt gives token0 in token1.
    t0 = CFG["tokens"]
    # figure out which token is token0 by address order
    addr = {s: t0[s]["address"].lower() for s in t0}
    if addr[asset] < addr[base]:
        # asset is token0: price(token0 in token1) is what we want
        return price_from_sqrt(sqrt_price, dec_asset, dec_base), tick
    else:
        # asset is token1: invert
        p = price_from_sqrt(sqrt_price, dec_base, dec_asset)
        return 1.0 / p, tick


def get_twap_price(w3, seconds_ago, pair="USDT/WHSK"):
    """TWAP price of the asset over the last `seconds_ago` seconds (on-chain observe)."""
    pool = pool_contract(w3, pair)
    try:
        cums, _ = pool.functions.observe([seconds_ago, 0]).call()
    except Exception:
        return None
    if len(cums) != 2:
        return None
    twap_tick = (cums[1] - cums[0]) // seconds_ago
    dec_base = token_info("USDT")["decimals"]
    dec_asset = token_info("WHSK")["decimals"]
    addr = {s: CFG["tokens"][s]["address"].lower() for s in CFG["tokens"]}
    if addr["WHSK"] < addr["USDT"]:
        return tick_to_price(twap_tick, dec_asset, dec_base)
    return 1.0 / tick_to_price(twap_tick, dec_base, dec_asset)


def quote_out(w3, token_in, token_out, fee, amount_in):
    """Off-chain quote via QuoterV2 (eth_call). Returns amountOut or None."""
    quoter = w3.eth.contract(
        address=Web3.to_checksum_address(CFG["quoter"]), abi=QUOTER_ABI
    )
    try:
        out = quoter.functions.quoteExactInputSingle(
            (
                Web3.to_checksum_address(token_in),
                Web3.to_checksum_address(token_out),
                amount_in,
                fee,
                0,
            )
        ).call()
        return out[0]
    except Exception:
        return None


def fetch_swap_history(pair="USDT/WHSK", limit=1000):
    """Recent price series from the subgraph (last `limit` swaps).

    Returns a list of (timestamp, price) sorted ascending, price = asset in base.
    Cheap enough for the live loop (one query).
    """
    pool_id = CFG["pools"][pair]["pool"].lower()
    query = """
    { swaps(first: %d, orderBy: timestamp, orderDirection: desc,
             where: { pool: "%s" }) {
        timestamp sqrtPriceX96
      } }
    """ % (
        limit,
        pool_id,
    )
    try:
        r = requests.post(CFG["subgraph"], json={"query": query}, timeout=30)
        swaps = r.json()["data"]["swaps"]
    except Exception:
        return []
    dec_base = token_info("USDT")["decimals"]
    dec_asset = token_info("WHSK")["decimals"]
    addr = {s: CFG["tokens"][s]["address"].lower() for s in CFG["tokens"]}
    asset_is_token0 = addr["WHSK"] < addr["USDT"]
    series = []
    for s in swaps:
        sqrt_price = int(s["sqrtPriceX96"])
        if asset_is_token0:
            price = price_from_sqrt(sqrt_price, dec_asset, dec_base)
        else:
            price = 1.0 / price_from_sqrt(sqrt_price, dec_base, dec_asset)
        series.append((int(s["timestamp"]), price))
    series.sort()
    return series


def fetch_swap_history_full(pair="USDT/WHSK", max_swaps=100_000):
    """Full pool history (paginated, ascending). For backtests only."""
    pool_id = CFG["pools"][pair]["pool"].lower()
    dec_base = token_info("USDT")["decimals"]
    dec_asset = token_info("WHSK")["decimals"]
    addr = {s: CFG["tokens"][s]["address"].lower() for s in CFG["tokens"]}
    asset_is_token0 = addr["WHSK"] < addr["USDT"]
    series = []
    skip = 0
    while len(series) < max_swaps:
        query = """
        { swaps(first: 1000, skip: %d, orderBy: timestamp, orderDirection: asc,
                 where: { pool: "%s" }) {
            timestamp sqrtPriceX96
          } }
        """ % (
            skip,
            pool_id,
        )
        try:
            r = requests.post(CFG["subgraph"], json={"query": query}, timeout=60)
            swaps = r.json()["data"]["swaps"]
        except Exception:
            break
        for s in swaps:
            sqrt_price = int(s["sqrtPriceX96"])
            if asset_is_token0:
                price = price_from_sqrt(sqrt_price, dec_asset, dec_base)
            else:
                price = 1.0 / price_from_sqrt(sqrt_price, dec_base, dec_asset)
            series.append((int(s["timestamp"]), price))
        if len(swaps) < 1000:
            break
        skip += 1000
    series.sort()
    return series


def hourly_closes(series):
    """Resample a (timestamp, price) series into hourly closes."""
    buckets = {}
    for ts, price in series:
        hour = (ts // 3600) * 3600
        buckets[hour] = price
    return sorted(buckets.items())
