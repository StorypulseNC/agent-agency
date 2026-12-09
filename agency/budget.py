"""Spending guard: tracks AI cost per month and per run, and stops before a cap."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    def __init__(self, ledger_path: Path, monthly_cap: float, run_cap: float):
        self.ledger_path = ledger_path
        self.monthly_cap = float(monthly_cap)
        self.run_cap = float(run_cap)
        self.run_spend = 0.0
        self._lock = threading.Lock()

    @staticmethod
    def _month() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def _read(self) -> dict[str, float]:
        if not self.ledger_path.exists():
            return {}
        try:
            return json.loads(self.ledger_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def month_spend(self) -> float:
        return float(self._read().get(self._month(), 0.0))

    def check(self) -> None:
        """Raise before a call if either cap is already reached."""
        if self.month_spend() >= self.monthly_cap:
            raise BudgetExceeded(
                f"Monthly AI budget of ${self.monthly_cap:.2f} reached. "
                "Raise budget.monthly_cap_usd in config/settings.yaml to continue."
            )
        if self.run_spend >= self.run_cap:
            raise BudgetExceeded(
                f"This run reached its ${self.run_cap:.2f} cap. "
                "Raise budget.per_run_cap_usd in config/settings.yaml to continue."
            )

    def record(self, cost: float) -> None:
        if cost <= 0:
            return
        with self._lock:
            self.run_spend += cost
            ledger = self._read()
            month = self._month()
            ledger[month] = round(float(ledger.get(month, 0.0)) + cost, 6)
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
            self.ledger_path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
