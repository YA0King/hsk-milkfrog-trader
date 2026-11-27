"""MilkFrog Trader — main loop.

One cycle: read market -> compute signal -> risk check -> maybe execute
(dry-run by default) -> update state -> log. Run once or loop forever.

Usage:
    python run.py --once                 # single pass, dry-run
    python run.py --once --live          # single pass, real trades
    python run.py --loop                 # loop every STRATEGY.poll_seconds
"""
import argparse
import json
import os
import time

from web3 import Web3

import chat
import llm
import market
import strategy as strat
from config import (
    AGENT_PRIVATE_KEY,
    CFG,
    DRY_RUN,
    NETWORK,
    RISK,
    STATE_DIR,
    STRATEGY,
    VAULT_ADDRESS,
)
from executor import append_trade_log, execute_swap, load_vault, read_trade_log, vault_value_usd
from risk import RiskManager
from state import State

RISK_LEVELS = {"low": 0.10, "medium": 0.25, "high": 0.40}


def current_risk_fraction():
    try:
        with open(os.path.join(STATE_DIR, "risk_level.json")) as f:
            level = json.load(f).get("level", "medium")
    except Exception:
        level = "medium"
    return RISK_LEVELS.get(level, 0.25)


def build_status(w3, vault, price, hourly, signal, state):
    value_usd, balances = vault_value_usd(w3, vault, price)
    trades = read_trade_log()
    change_24h = None
    if len(hourly) >= 25:
        change_24h = (price - hourly[-25][1]) / hourly[-25][1] * 100
    return {
        "network": NETWORK,
        "price": price,
        "change_24h_pct": change_24h if change_24h is not None else 0.0,
        "balances": balances,
        "value_usd": value_usd,
        "signal": signal,
        "position_pnl_pct": state.position_pnl_pct(price),
        "position": state.data.get("position"),
        "trade_count": len(trades),
        "recent_trades": trades[-10:],
    }


def one_cycle(dry_run=True):
    w3 = market.connect()
    if not w3.is_connected():
        print("RPC unreachable:", CFG["rpc"])
        return None
    vault = load_vault(w3)
    state = State()
    risk = RiskManager()

    price, _tick = market.get_spot_price(w3)
    series = market.fetch_swap_history(limit=1000)
    hourly = market.hourly_closes(series)
    signal = strat.compute_signal(hourly, price, entry_price=state.data.get("entry_price"))
    status = build_status(w3, vault, price, hourly, signal, state)

    print(f"[{time.strftime('%H:%M:%S')}] WHSK ${price:.4f} | signal {signal['action']} | {signal.get('reason','')}")
    print(f"  vault: {status['balances']['USDT']:.2f} USDT + {status['balances']['WHSK']:.2f} WHSK = ${status['value_usd']:.2f}")

    explanation = llm.explain_signal(signal, status["balances"], price)
    if explanation:
        print("  LLM:", explanation)

    action = signal["action"]
    if action == "HOLD":
        return status

    token_in = "USDT" if action == "BUY" else "WHSK"
    token_out = "WHSK" if action == "BUY" else "USDT"
    balances = status["balances"]
    dec_in = CFG["tokens"][token_in]["decimals"]
    amount_in_human = balances[token_in] * current_risk_fraction()
    amount_in = int(amount_in_human * 10 ** dec_in)
    if amount_in <= 0:
        print("  nothing to trade (zero balance on the", token_in, "side)")
        return status

    ok, reason = risk.check(status["value_usd"], amount_in_human)
    if not ok:
        print("  risk check blocked trade:", reason)
        return status

    tx_hash, amount_out = execute_swap(
        w3, vault, AGENT_PRIVATE_KEY, token_in, token_out,
        STRATEGY["fee"], amount_in, dry_run=dry_run,
    )
    if amount_out is None:
        print("  quote failed, skipping")
        return status

    trade = {
        "time": int(time.time()),
        "token_in": token_in,
        "token_out": token_out,
        "amount_in": amount_in_human,
        "amount_out": amount_out / 10 ** CFG["tokens"][token_out]["decimals"],
        "price": price,
        "dry_run": dry_run,
        "tx_hash": tx_hash,
    }
    append_trade_log(trade)
    if not dry_run:
        risk.record_trade()
        if action == "BUY":
            state.open_position(price)
        else:
            state.close_position()
        print(f"  EXECUTED {token_in} -> {token_out}: {amount_in_human:.2f} -> {trade['amount_out']:.4f} tx={tx_hash}")
    else:
        print(f"  [dry-run] would trade {amount_in_human:.2f} {token_in} -> ~{trade['amount_out']:.4f} {token_out}")
    return status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--live", action="store_true", help="send real transactions (default is dry-run)")
    args = parser.parse_args()

    dry_run = not args.live
    if dry_run:
        print("DRY-RUN mode: no transactions are sent. Pass --live to trade for real.")
    if args.once:
        one_cycle(dry_run=dry_run)
    elif args.loop:
        while True:
            try:
                one_cycle(dry_run=dry_run)
            except Exception as e:
                print("cycle error:", e)
            time.sleep(STRATEGY["poll_seconds"])
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
