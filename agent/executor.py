"""Execution: send swaps through the vault (web3.py)."""
import json
import os
import time

from web3 import Web3

from config import CFG, RISK, STATE_DIR, STRATEGY, VAULT_ADDRESS
from market import VAULT_ABI, quote_out

VAULT_ADDRESS_CHECKSUM = Web3.to_checksum_address(VAULT_ADDRESS) if VAULT_ADDRESS else None


def load_vault(w3):
    if not VAULT_ADDRESS_CHECKSUM:
        raise RuntimeError("VAULT_ADDRESS is not set")
    return w3.eth.contract(address=VAULT_ADDRESS_CHECKSUM, abi=VAULT_ABI)


def vault_balances(w3, vault):
    out = {}
    for symbol, info in CFG["tokens"].items():
        try:
            out[symbol] = vault.functions.balanceOf(
                Web3.to_checksum_address(info["address"])
            ).call()
        except Exception:
            out[symbol] = 0
    return out


def vault_value_usd(w3, vault, price):
    """Vault value in USD: USDT balance + WHSK balance * price."""
    bals = vault_balances(w3, vault)
    usdt = bals.get("USDT", 0) / 10 ** CFG["tokens"]["USDT"]["decimals"]
    whsk = bals.get("WHSK", 0) / 10 ** CFG["tokens"]["WHSK"]["decimals"]
    return usdt + whsk * price, {"USDT": usdt, "WHSK": whsk}


def execute_swap(w3, vault, agent_key, token_in, token_out, fee, amount_in, dry_run=True):
    """Build, sign and send vault.executeSwap. Returns (tx_hash, amount_out) or (None, quoted)."""
    token_in_addr = Web3.to_checksum_address(CFG["tokens"][token_in]["address"])
    token_out_addr = Web3.to_checksum_address(CFG["tokens"][token_out]["address"])
    quoted = quote_out(w3, token_in_addr, token_out_addr, fee, amount_in)
    if quoted is None:
        return None, None
    min_out = quoted * (10_000 - RISK["max_slippage_bps"]) // 10_000
    if dry_run:
        return None, quoted
    account = w3.eth.account.from_key(agent_key)
    tx = vault.functions.executeSwap(
        token_in_addr, token_out_addr, fee, amount_in, min_out, 0
    ).build_transaction(
        {
            "from": account.address,
            "nonce": w3.eth.get_transaction_count(account.address),
            "gas": 600_000,
            "gasPrice": w3.eth.gas_price,
            "chainId": CFG["chain_id"],
        }
    )
    signed = account.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    # parse TradeExecuted event for the real amountOut
    amount_out = quoted
    try:
        logs = vault.events.TradeExecuted().process_receipt(receipt)
        if logs:
            amount_out = logs[-1]["args"]["amountOut"]
    except Exception:
        pass
    return tx_hash.hex(), amount_out


def append_trade_log(trade, state_dir=STATE_DIR):
    os.makedirs(state_dir, exist_ok=True)
    path = os.path.join(state_dir, "trades.jsonl")
    with open(path, "a") as f:
        f.write(json.dumps(trade) + "\n")


def read_trade_log(state_dir=STATE_DIR):
    path = os.path.join(state_dir, "trades.jsonl")
    trades = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    trades.append(json.loads(line))
    except FileNotFoundError:
        pass
    return trades
