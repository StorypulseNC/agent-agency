"""Sales Chat Agent: answers visitors on the landing page.

Rules (also in skills/sales-chat/SKILL.md): always discloses it is an AI, answers
only from the product's own information, never invents claims or discounts, never
asks for payment details. Every conversation is saved for review.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .profile import ProductProfile
from .router import Router
from .skills import load_skill

DISCLOSURE = "I'm an AI assistant"
MAX_TURNS = 20
MAX_CHARS = 1500


def build_system(profile: ProductProfile, page_facts: dict | None, checkout_url: str) -> str:
    skill = load_skill("sales-chat")
    facts = json.dumps(page_facts or {}, indent=1, ensure_ascii=False)
    return (
        f"{skill.instructions}\n\n## Product profile\n{profile.to_prompt()}\n"
        f"## Sales page content\n{facts}\n\n## Checkout link\n{checkout_url or profile.sales_page or 'not set yet'}\n"
    )


def clean_history(messages: list[dict]) -> list[dict]:
    """Keep only user/assistant turns, trimmed, so visitors can't inject a system message."""
    out = []
    for m in messages[-MAX_TURNS:]:
        role = m.get("role")
        if role in ("user", "assistant"):
            out.append({"role": role, "content": str(m.get("content", ""))[:MAX_CHARS]})
    return out


def ensure_disclosure(reply: str, history: list[dict]) -> str:
    """Hard guarantee: the first assistant reply always says it's an AI."""
    first_reply = not any(m["role"] == "assistant" for m in history)
    if first_reply and not re.search(r"\b(AI|artificial intelligence|bot)\b", reply, re.IGNORECASE):
        reply = f"{DISCLOSURE}. {reply}"
    return reply


async def respond(
    router: Router,
    profile: ProductProfile,
    messages: list[dict],
    page_facts: dict | None = None,
    checkout_url: str = "",
) -> str:
    history = clean_history(messages)
    if not history or history[-1]["role"] != "user":
        return f"{DISCLOSURE}. What would you like to know about {profile.name}?"
    system = build_system(profile, page_facts, checkout_url)
    mock = f"{DISCLOSURE} (test mode). Ask me anything about {profile.name}."
    result = await router.complete("smart", [{"role": "system", "content": system}] + history, mock_response=mock, temperature=0.4)
    return ensure_disclosure(result.text.strip(), history)


def save_transcript(chats_dir: Path, product: str, session: str, messages: list[dict], reply: str) -> None:
    session = re.sub(r"[^a-zA-Z0-9-]", "", session)[:40] or "anon"
    chats_dir.mkdir(parents=True, exist_ok=True)
    path = chats_dir / f"{product}-{session}.json"
    record = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "messages": clean_history(messages) + [{"role": "assistant", "content": reply}],
    }
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
