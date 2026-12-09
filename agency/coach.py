"""Performance Coach and Skill Librarian (Phase 4).

The loop, for each agent with enough feedback:
1. Signals: the owner's approval rate and rejection notes for that agent's drafts,
   plus campaign verdicts on its ads and posts.
2. Proposal: the Performance Coach rewrites the agent's skill (one change set).
3. Safety check: every safety rule in the old skill must still be there.
4. Test: old and new skill run on up to 3 past real tasks; a judge picks the better
   output each time without knowing which is which.
5. Only if the new skill wins often enough is it sent to the approval queue.
6. On approval, the new skill is saved and the old one kept in skills/_history,
   so any change can be rolled back.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .agent import Agent, RunContext
from .pipeline import make_context
from .profile import ProductProfile
from .skills import load_skill
from .store import Store

MIN_DECISIONS = 3
PROMOTE_AT = 0.6
SAFETY_HEADINGS = re.compile(r"^#+\s*(never|rules|always)", re.IGNORECASE)
COACHABLE = {"Copywriter", "Strategist", "Creative Director", "Video Producer", "Landing Page Builder",
             "Email Marketer", "Social Media Manager", "Follow-up Agent", "Audience Researcher",
             "Competitor Analyst", "Lead Finder"}


# ---- signals ---------------------------------------------------------------------------------
def signals(store: Store, agent_name: str) -> dict:
    decided = [i for i in store.list_approvals(None) if i["agent"] == agent_name and i["status"] != "pending"]
    approved = sum(1 for i in decided if i["status"] == "approved")
    notes = [i["note"] for i in decided if i["status"] == "rejected" and i["note"]][-20:]
    verdicts = []
    for i in decided:
        tid = i["content"].get("tracking_id") if isinstance(i["content"], dict) else None
        if tid:
            verdicts += [{"tracking_id": tid, "verdict": h["verdict"], "stage": h["stage"]}
                         for h in store.verdict_history(i["product"], tid)[-1:]]
    return {
        "decisions": len(decided),
        "approval_rate": round(approved / len(decided), 2) if decided else None,
        "rejection_notes": notes,
        "campaign_verdicts": verdicts,
    }


def agents_to_coach(store: Store) -> list[str]:
    out = []
    for name in sorted(COACHABLE):
        s = signals(store, name)
        if s["decisions"] >= MIN_DECISIONS and (s["approval_rate"] < 0.8 or s["rejection_notes"]
                                                or any(v["verdict"] in ("terminate", "flop") for v in s["campaign_verdicts"])):
            out.append(name)
    return out


# ---- safety ----------------------------------------------------------------------------------
def safety_lines(instructions: str) -> list[str]:
    lines, in_safety = [], False
    for line in instructions.splitlines():
        if line.startswith("#"):
            in_safety = bool(SAFETY_HEADINGS.match(line))
            continue
        if in_safety and line.strip().startswith(("-", "*")):
            lines.append(_norm(line))
    return lines


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip().lstrip("-* ").lower())


def keeps_safety_rules(old: str, new: str) -> list[str]:
    """Returns the safety rules missing from the new instructions (empty = safe)."""
    new_norm = _norm(new.replace("\n", " "))
    return [line for line in safety_lines(old) if line not in new_norm]


# ---- testing ---------------------------------------------------------------------------------
def past_inputs(root: Path, skill_name: str, limit: int = 3) -> list[dict]:
    files = sorted((root / "runs").glob(f"*/{skill_name}.input.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [json.loads(p.read_text(encoding="utf-8")) for p in files[:limit]]


@dataclass
class CoachResult:
    agent: str
    status: str  # queued | not-better | unsafe | untested-queued | no-signal
    win_rate: float | None
    reason: str
    approval_id: int | None = None


async def coach_agent(ctx: RunContext, store: Store, agent: Agent, root: Path, seed: int | None = None) -> CoachResult:
    from .team import COACH_JUDGE, PERFORMANCE_COACH

    sig = signals(store, agent.name)
    current = agent.skill.instructions
    proposal = await PERFORMANCE_COACH.run(
        ctx, f"Improve the skill of the {agent.name}.", {"agent": agent.name, "current_instructions": current, "signals": sig}
    )
    missing = keeps_safety_rules(current, proposal.new_instructions)
    if missing:
        ctx.log("Performance Coach", f"{agent.name}: proposal dropped {len(missing)} safety rules; discarded")
        return CoachResult(agent.name, "unsafe", None, "Proposal removed safety rules: " + "; ".join(missing[:3]))

    samples = past_inputs(root, agent.skill_name)
    rng = random.Random(seed)
    wins = ties = 0
    for sample in samples:
        sctx = RunContext(profile=ProductProfile.model_validate(sample["profile"]), router=ctx.router, web=ctx.web,
                          run_dir=ctx.run_dir / "eval", activity_log=ctx.activity_log, mock=ctx.mock)
        sctx.run_dir.mkdir(parents=True, exist_ok=True)
        old_out = await agent.run(sctx, sample["task"], sample["inputs"])
        new_out = await agent.with_instructions(proposal.new_instructions).run(sctx, sample["task"], sample["inputs"])
        new_is_a = rng.random() < 0.5
        a, b = (new_out, old_out) if new_is_a else (old_out, new_out)
        judgement = await COACH_JUDGE.run(
            ctx, "Which output would the owner more likely approve?",
            {"task": sample["task"], "owner_feedback": sig["rejection_notes"], "A": a.model_dump(), "B": b.model_dump()},
        )
        w = judgement.winner.strip().upper()[:1]
        if w == "T" or w not in ("A", "B"):
            ties += 1
        elif (w == "A") == new_is_a:
            wins += 1
    win_rate = (wins + 0.5 * ties) / len(samples) if samples else None

    content = {"skill": agent.skill_name, "agent": agent.name, "reason": proposal.reason,
               "changes": proposal.changes_summary, "new_instructions": proposal.new_instructions,
               "win_rate": win_rate, "tested_on": len(samples), "signals": sig}
    if samples and win_rate is not None and win_rate < PROMOTE_AT:
        ctx.log("Performance Coach", f"{agent.name}: new skill won {win_rate:.0%}; not better, discarded")
        return CoachResult(agent.name, "not-better", win_rate, "The new version did not beat the current one.")
    title = f"Skill update: {agent.name}" + (f" (won {win_rate:.0%} of tests)" if samples else " (untested: no past tasks yet)")
    item_id = store.add_approval(ctx.run_dir.name, ctx.profile.slug, "Performance Coach", "skill-update", title, content)
    ctx.log("Performance Coach", f"{agent.name}: proposal queued (#{item_id})")
    return CoachResult(agent.name, "queued" if samples else "untested-queued", win_rate, proposal.reason, item_id)


async def run_coach(profile: ProductProfile, agent_names: list[str] | None = None, mock: bool = False,
                    root: Path | None = None, env: dict | None = None, on_event=None, seed: int | None = None) -> list[CoachResult]:
    from .team import BY_NAME

    root = root or config.ROOT
    run_id = f"coach-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}{'-mock' if mock else ''}"
    ctx, _budget, store, _s, _m = make_context(profile, mock, root, env, run_id, on_event)
    names = agent_names or agents_to_coach(store)
    if not names:
        ctx.log("Performance Coach", "no agent has enough feedback yet (needs 3+ decisions with rejections or weak results)")
        return [CoachResult("-", "no-signal", None, "Not enough feedback yet.")]
    return [await coach_agent(ctx, store, BY_NAME[n], root, seed) for n in names]


# ---- Skill Librarian: apply, history, rollback --------------------------------------------------
def _skill_file(name: str, skills_dir: Path) -> Path:
    return skills_dir / name / "SKILL.md"


def _history_dir(name: str, skills_dir: Path) -> Path:
    return skills_dir / "_history" / name


def write_skill(name: str, instructions: str, skills_dir: Path = config.SKILLS_DIR, note: str = "") -> Path:
    path = _skill_file(name, skills_dir)
    old = path.read_text(encoding="utf-8")
    hist = _history_dir(name, skills_dir)
    hist.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    backup = hist / f"{stamp}.md"
    backup.write_text(old, encoding="utf-8")
    front = old.split("---", 2)
    header = f"---{front[1]}---\n" if old.startswith("---") and len(front) == 3 else ""
    path.write_text(f"{header}\n{instructions.strip()}\n", encoding="utf-8")
    (hist / "changelog.md").open("a", encoding="utf-8").write(f"- {stamp}: {note or 'updated'} (previous saved as {backup.name})\n")
    return backup


def apply_proposal(store: Store, item_id: int, skills_dir: Path = config.SKILLS_DIR) -> Path:
    item = store.get_approval(item_id)
    if not item or item["kind"] != "skill-update":
        raise ValueError(f"#{item_id} is not a skill update")
    if item["status"] != "approved":
        store.decide(item_id, "approved", item.get("note") or "")
    c = item["content"]
    return write_skill(c["skill"], c["new_instructions"], skills_dir, note=f"Performance Coach: {c['reason'][:120]}")


def history(name: str, skills_dir: Path = config.SKILLS_DIR) -> list[Path]:
    return sorted(p for p in _history_dir(name, skills_dir).glob("*.md") if p.name != "changelog.md")


def rollback(name: str, skills_dir: Path = config.SKILLS_DIR) -> Path:
    versions = history(name, skills_dir)
    if not versions:
        raise ValueError(f"No saved versions of {name}")
    previous = versions[-1].read_text(encoding="utf-8")
    body = previous.split("---", 2)[2] if previous.startswith("---") else previous
    write_skill(name, body, skills_dir, note=f"rollback to {versions[-1].name}")
    return versions[-1]
