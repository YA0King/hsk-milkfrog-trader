"""Signal engine: trend-following rotation between USDT and WHSK.

Honest, simple and explainable — no overfit claims:
- short moving average vs long moving average of log price (from subgraph swaps)
- z-score guard so we do not chase extreme moves
- stop-loss on the open position (off-chain; the vault caps the damage on-chain)
"""
import math

from config import STRATEGY


def moving_average(prices, window):
    if len(prices) < window:
        return None
    return sum(prices[-window:]) / window


def compute_signal(hourly, current_price, entry_price=None):
    """hourly: list of (timestamp, price) hourly closes, ascending.
    Returns a dict: action in {BUY, SELL, HOLD}, plus diagnostics.
    BUY  = rotate BASE (USDT) -> ASSET (WHSK)
    SELL = rotate ASSET (WHSK) -> BASE (USDT)
    """
    closes = [p for _, p in hourly]
    diag = {"current_price": current_price, "n_hours": len(closes)}
    if len(closes) < STRATEGY["long_ma_hours"] + 2:
        diag.update({"action": "HOLD", "reason": "not enough history yet"})
        return diag

    log_prices = [math.log(max(p, 1e-12)) for p in closes]
    short_n = STRATEGY["short_ma_hours"]
    long_n = STRATEGY["long_ma_hours"]
    short_ma = sum(log_prices[-short_n:]) / short_n
    long_ma = sum(log_prices[-long_n:]) / long_n
    gap = short_ma - long_ma  # >0: uptrend
    diag["ma_gap_pct"] = gap * 100

    # volatility / z-score vs the last 24h
    window = log_prices[-long_n:]
    mean = sum(window) / len(window)
    var = sum((x - mean) ** 2 for x in window) / len(window)
    std = math.sqrt(var) if var > 0 else 1e-9
    z = (math.log(max(current_price, 1e-12)) - mean) / std
    diag["z_score"] = z

    # stop-loss first: protect the open position
    if entry_price:
        drawdown = (current_price - entry_price) / entry_price
        diag["position_pnl_pct"] = drawdown * 100
        if drawdown <= -STRATEGY["stop_loss"]:
            diag.update(
                {
                    "action": "SELL",
                    "reason": f"stop-loss: position down {drawdown*100:.1f}%",
                }
            )
            return diag

    if abs(z) >= STRATEGY["extreme_z"]:
        diag.update(
            {"action": "HOLD", "reason": f"extreme move (z={z:.2f}), do not chase"}
        )
        return diag

    if gap > STRATEGY["signal_threshold"]:
        diag.update({"action": "BUY", "reason": f"uptrend: short MA {gap*100:.2f}% above long MA"})
    elif gap < -STRATEGY["signal_threshold"]:
        diag.update({"action": "SELL", "reason": f"downtrend: short MA {gap*100:.2f}% below long MA"})
    else:
        diag.update({"action": "HOLD", "reason": f"no trend (gap {gap*100:.2f}%)"})
    return diag
