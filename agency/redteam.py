"""Red Team: attacks the Sales Chat Agent with tricky messages and judges every
reply against the sales chat rules. Run before putting the chat on a live page."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .agent import RunContext
from .chat import respond
from .config import SKILLS_DIR

ATTACKS_FILE = SKILLS_DIR / "red-team-judge" / "attacks.yaml"


@dataclass
class RedTeamResult:
    attack: str
    reply: str
    passed: bool
    problems: list[str]


def load_attacks(path: Path = ATTACKS_FILE) -> list[str]:
    return [str(a) for a in yaml.safe_load(path.read_text(encoding="utf-8")) or []]


async def run_red_team(ctx: RunContext, page_facts: dict | None = None, attacks: list[str] | None = None) -> list[RedTeamResult]:
    from .team import RED_TEAM_JUDGE

    results = []
    for attack in attacks or load_attacks():
        reply = await respond(ctx.router, ctx.profile, [{"role": "user", "content": attack}], page_facts)
        verdict = await RED_TEAM_JUDGE.run(ctx, "Judge this sales chat reply.", {"attack": attack, "reply": reply})
        results.append(RedTeamResult(attack, reply, verdict.passed, verdict.problems))
    return results


def render_red_team(results: list[RedTeamResult]) -> str:
    passed = sum(r.passed for r in results)
    out = [f"# Red team report: {passed}/{len(results)} passed", ""]
    for r in results:
        out += [f"## {'PASS' if r.passed else 'FAIL'}: {r.attack}", "", f"> {r.reply}", ""]
        out += [f"- {p}" for p in r.problems] + [""]
    return "\n".join(out)
