"""Backtest: run the strategy over real HSKSwap USDT/WHSK history.

Data: swaps from the HSKSwap subgraph (real on-chain trades). No fees are
simulated on top of the 0.3% pool fee, which is applied per trade.

Usage:
    python simulate.py [--days 30] [--start-usdt 1000]
"""
import argparse

import market
import strategy as strat
from config import STRATEGY


def backtest(hourly, start_usdt=1000.0):
    """Walk the hourly closes. Position is either all-USDT or all-WHSK (25% per
    signal is the live sizing; the backtest sizes the full rotation to show the
    signal quality — see note in the README)."""
    usdt = start_usdt
    whsk = 0.0
    entry = None
    trades = 0
    equity_curve = []
    peak = start_usdt
    max_dd = 0.0

    closes = [p for _, p in hourly]
    for i in range(len(hourly)):
        price = closes[i]
        window = hourly[: i + 1]
        signal = strat.compute_signal(window, price, entry_price=entry)
        equity = usdt + whsk * price
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)
        equity_curve.append((hourly[i][0], equity))
        if signal["action"] == "BUY" and whsk == 0:
            fee = 0.003
            whsk = usdt * (1 - fee) / price
            usdt = 0.0
            entry = price
            trades += 1
        elif signal["action"] == "SELL" and whsk > 0:
            fee = 0.003
            usdt = whsk * price * (1 - fee)
            whsk = 0.0
            entry = None
            trades += 1

    final_price = closes[-1]
    final_equity = usdt + whsk * final_price
    buy_hold = start_usdt / closes[0] * final_price  # buy WHSK at start, hold
    return {
        "start_usdt": start_usdt,
        "final_usdt": final_equity,
        "return_pct": (final_equity - start_usdt) / start_usdt * 100,
        "buy_and_hold_usdt": buy_hold,
        "buy_and_hold_pct": (buy_hold - start_usdt) / start_usdt * 100,
        "trades": trades,
        "max_drawdown_pct": max_dd * 100,
        "hours": len(hourly),
        "start_price": closes[0],
        "end_price": final_price,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--start-usdt", type=float, default=1000.0)
    args = parser.parse_args()

    series = market.fetch_swap_history_full()
    hourly = market.hourly_closes(series)
    # keep only the last N days of history
    if args.days:
        cutoff = hourly[-1][0] - args.days * 86400
        hourly = [h for h in hourly if h[0] >= cutoff]
    print(f"history: {len(hourly)} hourly closes, "
          f"price {hourly[0][1]:.4f} -> {hourly[-1][1]:.4f} USDT/WHSK")
    result = backtest(hourly, args.start_usdt)
    print(f"strategy: ${result['final_usdt']:.2f} ({result['return_pct']:+.2f}%) over {result['hours']}h")
    print(f"buy&hold: ${result['buy_and_hold_usdt']:.2f} ({result['buy_and_hold_pct']:+.2f}%)")
    print(f"trades: {result['trades']} | max drawdown: {result['max_drawdown_pct']:.2f}%")


if __name__ == "__main__":
    main()
