"""Off-chain risk manager (mirrors the vault's on-chain caps, stricter)."""
import json
import os
import time

from config import RISK, STATE_DIR


class RiskManager:
    def __init__(self, state_dir=STATE_DIR):
        self.state_dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.state_path = os.path.join(state_dir, "risk.json")
        self.state = self._load()

    def _load(self):
        try:
            with open(self.state_path) as f:
                return json.load(f)
        except Exception:
            return {"day": "", "day_pnl_usd": 0.0, "last_trade_at": 0, "paused": False}

    def _save(self):
        with open(self.state_path, "w") as f:
            json.dump(self.state, f, indent=2)

    def _today(self):
        return time.strftime("%Y-%m-%d", time.gmtime())

    def check(self, vault_value_usd, trade_value_usd):
        """Return (ok, reason)."""
        if self.state.get("paused"):
            return False, "paused by operator"
        today = self._today()
        if self.state.get("day") != today:
            self.state["day"] = today
            self.state["day_pnl_usd"] = 0.0
            self._save()
        if time.time() - self.state.get("last_trade_at", 0) < RISK["min_trade_interval_seconds"]:
            return False, "cooldown: traded too recently"
        if self.state.get("day_pnl_usd", 0.0) <= -RISK["daily_loss_cap"] * vault_value_usd:
            return False, "daily loss cap hit"
        return True, "ok"

    def record_trade(self):
        self.state["last_trade_at"] = time.time()
        self._save()

    def record_pnl(self, pnl_usd):
        today = self._today()
        if self.state.get("day") != today:
            self.state["day"] = today
            self.state["day_pnl_usd"] = 0.0
        self.state["day_pnl_usd"] += pnl_usd
        self._save()

    def set_paused(self, paused):
        self.state["paused"] = paused
        self._save()
