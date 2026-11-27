"""Position / state tracking: entry prices, P&L, trade log."""
import json
import os

from config import STATE_DIR


class State:
    def __init__(self, state_dir=STATE_DIR):
        self.state_dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.path = os.path.join(state_dir, "state.json")
        self.data = self._load()

    def _load(self):
        try:
            with open(self.path) as f:
                return json.load(f)
        except Exception:
            return {
                "entry_price": None,  # WHSK price when the current position opened
                "position": "USDT",  # USDT (flat) or WHSK (long)
                "initial_value_usd": None,
            }

    def save(self):
        with open(self.path, "w") as f:
            json.dump(self.data, f, indent=2)

    def open_position(self, price):
        self.data["position"] = "WHSK"
        self.data["entry_price"] = price
        self.save()

    def close_position(self):
        self.data["position"] = "USDT"
        self.data["entry_price"] = None
        self.save()

    def position_pnl_pct(self, current_price):
        entry = self.data.get("entry_price")
        if not entry or self.data.get("position") != "WHSK":
            return 0.0
        return (current_price - entry) / entry * 100
