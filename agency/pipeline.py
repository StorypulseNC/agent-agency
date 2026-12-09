"""The Program Manager's pipeline: product in, launch kit out.

  1. Intake     Strategist checks the profile; missing info is asked once, together.
  2. Research   Audience, Competitor and Lead agents work in parallel.
  3. Strategy   Strategist turns research into positioning, offer, angles, plan.
  4. Creation   Copywriter drafts ads, video hooks, emails, sales page.
  5. Approval   Every draft goes into the approval queue. Nothing is published.
  6. Report     Program Manager summarizes and suggests what to try next.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import config
from .agent import RunContext
from .budget import Budget
from .profile import ProductProfile
from .report import render_report
from .router import NoModelAvailable, Router
from .schemas import (
    AudienceReport,
    CompetitorReport,
    CopyKit,
    IntakeReview,
    LeadList,
    PMReport,
    Strategy,
)
from .store import Store
from .team import AUDIENCE, COMPETITORS, COPYWRITER, INTAKE, LEADS, PROGRAM_MANAGER, STRATEGIST
from .web import WebTools

AnswerFn = Callable[[list[str]], dict[str, str]]


@dataclass
class RunResult:
    run_id: str
    run_dir: Path
    report_path: Path
    intake: IntakeReview
    audience: AudienceReport
    competitors: CompetitorReport
    leads: LeadList
    strategy: Strategy
    copy: CopyKit
    pm: PMReport
    approval_ids: list[int]
    cost: float
    mock: bool


def queue_drafts(store: Store, run_id: str, product: str, strategy: Strategy, kit: CopyKit, leads: LeadList) -> list[int]:
    ids = [store.add_approval(run_id, product, "Strategist", "strategy", "Launch strategy", strategy.model_dump())]
    for ad in kit.ads:
        ids.append(store.add_approval(run_id, product, "Copywriter", "ad", f"{ad.platform} ad: {ad.angle}", ad.model_dump()))
    if kit.video_hooks:
        ids.append(store.add_approval(run_id, product, "Copywriter", "video-hooks", "Video hooks", kit.video_hooks))
    for email in kit.emails:
        ids.append(store.add_approval(run_id, product, "Copywriter", "email", f"Email: {email.subject}", email.model_dump()))
    if kit.sales_page:
        ids.append(store.add_approval(run_id, product, "Copywriter", "sales-page", "Sales page outline", kit.sales_page.model_dump()))
    for lead in leads.leads:
        if lead.priority in ("hot", "warm"):
            ids.append(store.add_approval(run_id, product, "Lead Finder", "lead", f"Contact lead: {lead.name}", lead.model_dump()))
    return ids


async def run_pipeline(
    profile: ProductProfile,
    mock: bool = False,
    answer_questions: AnswerFn | None = None,
    on_event: Callable[[str, str], None] | None = None,
    root: Path | None = None,
    env: dict[str, str] | None = None,
) -> RunResult:
    root = root or config.ROOT
    data_dir, runs_dir = root / "data", root / "runs"
    settings = config.load_settings(root / "config" / "settings.yaml")
    models = config.load_models(root / "config" / "models.yaml")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_id = f"{profile.slug}-{stamp}{'-mock' if mock else ''}"
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    b = settings.get("budget", {})
    budget = Budget(data_dir / "spend.json", b.get("monthly_cap_usd", 150), b.get("per_run_cap_usd", 5))
    router = Router(models, budget=budget, mock=mock, env=env)
    if not mock and not router.has_any_model():
        raise NoModelAvailable("No AI key found. Run `agency setup`, or use --mock to test for free.")

    web = WebTools.from_settings(settings, env=env)
    store = Store(data_dir / "agency.db")
    ctx = RunContext(
        profile=profile,
        router=router,
        web=web,
        run_dir=run_dir,
        activity_log=data_dir / "activity.log",
        mock=mock,
        queries_per_agent=int(settings.get("search", {}).get("queries_per_agent", 4)),
        on_event=on_event,
    )
    ctx.log("Program Manager", f"run {run_id} started (mock={mock})")
    if not mock and not web.active_provider():
        ctx.log("Program Manager", "no search key: research uses model knowledge only (low confidence)")

    # 1. Intake ---------------------------------------------------------------
    intake = await INTAKE.run(
        ctx,
        "Review this product profile before research starts. List the questions the "
        "owner must answer (only what truly changes the marketing), and the assumptions "
        "we will use if they skip them.",
        {"missing_fields": profile.missing_fields()},
    )
    answers: dict[str, str] = {}
    if intake.questions and answer_questions:
        answers = answer_questions(intake.questions)
    owner = {"owner_answers": answers, "assumptions": intake.assumptions}
    (run_dir / "owner-answers.json").write_text(
        json.dumps(owner, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 2. Research, in parallel --------------------------------------------------
    competitor_urls = [c for c in profile.competitors if c.startswith("http")]
    audience, competitors, leads = await asyncio.gather(
        AUDIENCE.run(
            ctx,
            "Research the buyers for this product: who they are, their pains, desires and "
            "objections, the exact words they use, and where they gather online.",
            owner,
        ),
        COMPETITORS.run(
            ctx,
            "Research competing products: their offers, prices, strengths, weaknesses and "
            "ad angles, and the gaps nobody serves well.",
            owner,
            extra_urls=competitor_urls,
        ),
        LEADS.run(
            ctx,
            "Find businesses, creators, communities and affiliates that could promote or "
            "buy this product. Public business information only.",
            owner,
        ),
    )

    # 3. Strategy -------------------------------------------------------------------
    research = {
        **owner,
        "audience": audience.model_dump(),
        "competitors": competitors.model_dump(),
        "leads_summary": leads.summary,
    }
    strategy = await STRATEGIST.run(
        ctx, "Turn the research into a launch strategy for this product.", research
    )

    # 4. Creation ----------------------------------------------------------------------
    kit = await COPYWRITER.run(
        ctx,
        "Write the launch copy: ads for each main angle, short video hooks, a welcome "
        "email sequence and a sales page outline.",
        {
            "strategy": strategy.model_dump(),
            "buyer_phrases": audience.buyer_phrases,
            "objections": [o.model_dump() for o in audience.objections],
        },
    )

    # 5. Approval queue -------------------------------------------------------------------
    approval_ids = queue_drafts(store, run_id, profile.slug, strategy, kit, leads)
    ctx.log("Program Manager", f"{len(approval_ids)} drafts added to the approval queue")

    # 6. Program Manager report ------------------------------------------------------------
    pm = await PROGRAM_MANAGER.run(
        ctx,
        "Summarize this run for the owner: what was found, what is ready to approve, "
        "the risks, the next steps, and a short ranked list of things the owner should "
        "try next (tests the agents can run, and things only the owner can do).",
        {
            "intake": intake.model_dump(),
            "audience_summary": audience.summary,
            "competitor_summary": competitors.summary,
            "gaps": competitors.gaps,
            "leads": len(leads.leads),
            "strategy": strategy.model_dump(),
            "drafts_waiting": len(approval_ids),
            "claims_to_verify": kit.claims_to_verify,
            "research_confidence": [audience.confidence, competitors.confidence],
        },
    )

    for agent_name, output in (
        ("audience-researcher", audience),
        ("competitor-analyst", competitors),
        ("lead-finder", leads),
        ("strategist", strategy),
        ("copywriter", kit),
        ("program-manager", pm),
    ):
        store.remember(profile.slug, run_id, agent_name, output.model_dump())

    report_path = run_dir / "launch-kit.md"
    result = RunResult(
        run_id=run_id,
        run_dir=run_dir,
        report_path=report_path,
        intake=intake,
        audience=audience,
        competitors=competitors,
        leads=leads,
        strategy=strategy,
        copy=kit,
        pm=pm,
        approval_ids=approval_ids,
        cost=budget.run_spend,
        mock=mock,
    )
    report_path.write_text(render_report(profile, result), encoding="utf-8")
    ctx.log("Program Manager", f"run finished; cost ${budget.run_spend:.4f}; report {report_path.name}")
    return result
