"""Model router: agents ask for a tier ("fast" or "smart"); the router picks a model.

- Uses the first model in the tier whose API key is set.
- If a call fails, tries the next available model in that tier, then the other tier.
- With one key, every tier resolves to that provider, so the system runs on one key.
- In mock mode, no API is called: agents get example output so you can test for free.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

from .budget import Budget
from .config import env_has

log = logging.getLogger("agency.router")

TIERS = ("fast", "smart")


class NoModelAvailable(RuntimeError):
    pass


@dataclass
class Completion:
    text: str
    model: str
    cost: float


class Router:
    def __init__(
        self,
        models_config: dict[str, Any],
        budget: Budget | None = None,
        mock: bool = False,
        env: dict[str, str] | None = None,
    ):
        self.tiers: dict[str, list[dict[str, str]]] = models_config.get("tiers", {})
        self.budget = budget
        self.mock = mock
        self.env = env if env is not None else dict(os.environ)

    # ---- choosing models -------------------------------------------------
    def candidates(self, tier: str) -> list[str]:
        """Models in this tier whose key is set, in preference order."""
        return [
            entry["model"]
            for entry in self.tiers.get(tier, [])
            if env_has(entry.get("key", ""), self.env)
        ]

    def chain(self, tier: str) -> list[str]:
        """Models to try for a tier: its own first, then the other tiers as backup."""
        order = [tier] + [t for t in TIERS if t != tier]
        seen: list[str] = []
        for t in order:
            for model in self.candidates(t):
                if model not in seen:
                    seen.append(model)
        return seen

    def resolve(self, tier: str) -> str | None:
        chain = self.chain(tier)
        return chain[0] if chain else None

    def summary(self) -> dict[str, str | None]:
        return {tier: self.resolve(tier) for tier in TIERS}

    def has_any_model(self) -> bool:
        return any(self.candidates(t) for t in TIERS)

    # ---- calling models --------------------------------------------------
    async def complete(
        self,
        tier: str,
        messages: list[dict[str, str]],
        mock_response: str | None = None,
        temperature: float = 0.7,
    ) -> Completion:
        if self.mock:
            return Completion(text=mock_response or "{}", model="mock", cost=0.0)

        chain = self.chain(tier)
        if not chain:
            raise NoModelAvailable(
                "No AI key found. Run `agency setup` to add one, or use --mock to test."
            )

        import litellm  # imported lazily: it is slow to load

        litellm.suppress_debug_info = True
        errors: list[str] = []
        for model in chain:
            if self.budget:
                self.budget.check()
            try:
                response = await litellm.acompletion(
                    model=model, messages=messages, temperature=temperature
                )
            except Exception as exc:  # provider down, bad name, rate limit...
                log.warning("Model %s failed: %s", model, exc)
                errors.append(f"{model}: {exc}")
                continue
            text = response.choices[0].message.content or ""
            try:
                cost = float(litellm.completion_cost(completion_response=response))
            except Exception:
                cost = 0.0
            if self.budget:
                self.budget.record(cost)
            return Completion(text=text, model=model, cost=cost)

        raise NoModelAvailable("Every model failed:\n" + "\n".join(errors))
