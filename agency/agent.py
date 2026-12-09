"""The base agent: a skill (instructions) + a tier (how smart) + an output shape.

How one agent run works:
1. If the agent researches, it first plans web searches (fast tier), and the web
   tools collect pages, respecting robots.txt.
2. It sends its skill, the product profile, its inputs and the sources to a model.
3. It must reply in JSON matching its output schema. If the JSON is broken, it is
   asked once to fix it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Type, TypeVar

from pydantic import BaseModel, ValidationError

from .profile import ProductProfile
from .router import Router
from .schemas import SearchPlan
from .skills import Skill, load_skill
from .web import Source, WebTools

T = TypeVar("T", bound=BaseModel)


class AgentOutputError(RuntimeError):
    pass


@dataclass
class RunContext:
    profile: ProductProfile
    router: Router
    web: WebTools
    run_dir: Path
    activity_log: Path
    mock: bool = False
    queries_per_agent: int = 4
    on_event: Callable[[str, str], None] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)

    def log(self, agent: str, message: str) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        line = f"{stamp} | {self.profile.slug} | {agent} | {message}"
        self.events.append({"time": stamp, "agent": agent, "message": message})
        for path in (self.run_dir / "activity.log", self.activity_log):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        if self.on_event:
            self.on_event(agent, message)


def extract_json(text: str) -> Any:
    """Pull the JSON object out of a model reply (handles ``` fences and chatter)."""
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in the reply.")
    return json.loads(cleaned[start : end + 1])


def format_sources(sources: list[Source], max_chars: int = 2500) -> str:
    if not sources:
        return (
            "No live web sources were available for this run. Work from general "
            "knowledge, leave source_url empty, never invent URLs, and set confidence "
            "to low."
        )
    blocks = []
    for i, s in enumerate(sources, 1):
        body = (s.text or s.snippet)[:max_chars]
        blocks.append(f"[{i}] {s.title}\nURL: {s.url}\n{body}")
    return "\n\n".join(blocks)


class Agent:
    def __init__(
        self,
        name: str,
        skill: str,
        tier: str,
        output: Type[T],
        uses_web: bool = False,
        mock: Callable[[ProductProfile], BaseModel] | None = None,
    ):
        self.name = name
        self.skill_name = skill
        self.tier = tier
        self.output = output
        self.uses_web = uses_web
        self.mock = mock
        self.instructions_override: str | None = None

    @property
    def skill(self) -> Skill:
        skill = load_skill(self.skill_name)
        if self.instructions_override is not None:
            skill = Skill(skill.name, skill.description, self.instructions_override, skill.path)
        return skill

    def with_instructions(self, instructions: str) -> "Agent":
        """A copy of this agent using different instructions (used to test skill changes)."""
        clone = Agent(self.name, self.skill_name, self.tier, self.output, self.uses_web, self.mock)
        clone.instructions_override = instructions
        return clone

    def _system(self) -> str:
        schema = json.dumps(self.output.model_json_schema(), indent=1)
        return (
            f"You are the {self.name} on a team of AI agents running a marketing "
            f"agency.\n\n{self.skill.instructions}\n\n"
            "## Output format\nReply with ONE JSON object and nothing else. It must "
            f"match this JSON schema:\n{schema}"
        )

    async def _plan_searches(self, ctx: RunContext, task: str) -> list[str]:
        if not ctx.web.active_provider() and not ctx.mock:
            return []
        messages = [
            {
                "role": "system",
                "content": (
                    "You plan web research. Write specific search queries that will "
                    "find real evidence for the task. Reply with JSON: "
                    '{"queries": ["..."]}'
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Task: {task}\n\nProduct:\n{ctx.profile.to_prompt()}\n"
                    f"Write at most {ctx.queries_per_agent} queries."
                ),
            },
        ]
        mock = SearchPlan(queries=[f"{ctx.profile.name} {self.name.lower()} research"])
        result = await ctx.router.complete("fast", messages, mock_response=mock.model_dump_json())
        try:
            plan = SearchPlan.model_validate(extract_json(result.text))
        except (ValueError, ValidationError):
            return []
        return plan.queries[: ctx.queries_per_agent]

    async def run(
        self,
        ctx: RunContext,
        task: str,
        inputs: dict[str, Any] | None = None,
        extra_urls: list[str] | None = None,
    ) -> T:
        ctx.log(self.name, "started")
        sources: list[Source] = []
        if self.uses_web:
            queries = await self._plan_searches(ctx, task)
            if queries:
                ctx.log(self.name, f"searching: {'; '.join(queries)}")
            if not ctx.mock:
                sources = await ctx.web.gather(queries, extra_urls=extra_urls)
            ctx.log(self.name, f"read {sum(1 for s in sources if s.text)} pages")

        user = (
            f"## Task\n{task}\n\n## Product profile\n{ctx.profile.to_prompt()}\n"
            f"## Inputs from other agents\n{json.dumps(inputs or {}, indent=1, ensure_ascii=False)}\n"
        )
        if self.uses_web:
            user += f"\n## Sources\n{format_sources(sources)}\n"

        messages = [{"role": "system", "content": self._system()}, {"role": "user", "content": user}]
        mock_text = self.mock(ctx.profile).model_dump_json() if self.mock else None

        result = await ctx.router.complete(self.tier, messages, mock_response=mock_text)
        for attempt in (1, 2):
            try:
                parsed = self.output.model_validate(extract_json(result.text))
                break
            except (ValueError, ValidationError) as exc:
                if attempt == 2:
                    raise AgentOutputError(f"{self.name} returned unusable output: {exc}")
                messages += [
                    {"role": "assistant", "content": result.text},
                    {
                        "role": "user",
                        "content": f"That reply was not valid. Error: {exc}. "
                        "Reply again with only the corrected JSON object.",
                    },
                ]
                result = await ctx.router.complete(self.tier, messages, mock_response=mock_text)

        out_file = ctx.run_dir / f"{self.skill_name}.json"
        out_file.write_text(parsed.model_dump_json(indent=2), encoding="utf-8")
        # Inputs are kept so the Performance Coach can re-test improved skills on real tasks.
        (ctx.run_dir / f"{self.skill_name}.input.json").write_text(
            json.dumps({"task": task, "inputs": inputs or {}, "profile": ctx.profile.model_dump()}, indent=1, ensure_ascii=False),
            encoding="utf-8",
        )
        ctx.log(self.name, f"done (model: {result.model}, cost: ${result.cost:.4f})")
        return parsed
