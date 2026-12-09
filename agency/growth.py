"""Growth workflow (Phase 4): offer tests, SEO content, onboarding, support FAQ,
testimonial requests and an affiliate program. Every output goes to the approval
queue. Run with `agency grow PRODUCT`."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from . import config
from .pipeline import make_context, new_run_id
from .profile import ProductProfile


async def run_growth(profile: ProductProfile, mock: bool = False, root: Path | None = None, env: dict | None = None, on_event=None) -> tuple[str, list[int]]:
    from .team import AFFILIATE_RECRUITER, OFFER_OPTIMIZER, ONBOARDING_COACH, SEO_WRITER, SUPPORT_AGENT, TESTIMONIAL_COLLECTOR

    root = root or config.ROOT
    run_id = new_run_id(profile, mock, "grow")
    ctx, budget, store, _s, _m = make_context(profile, mock, root, env, run_id, on_event)
    known = {name: store.recall(profile.slug, name) for name in ("strategist", "audience-researcher", "landing-page-builder")}
    ctx.log("Program Manager", f"growth run {run_id} started")
    offer, seo, onboarding, support, testimonial, affiliate = await asyncio.gather(
        OFFER_OPTIMIZER.run(ctx, "Design offer tests and upsells for this product.", known),
        SEO_WRITER.run(ctx, "Plan search articles that bring buyers for free.", known),
        ONBOARDING_COACH.run(ctx, "Write the onboarding sequence for new buyers.", known),
        SUPPORT_AGENT.run(ctx, "Write the support FAQ and escalation rules.", known),
        TESTIMONIAL_COLLECTOR.run(ctx, "Write the testimonial request.", known),
        AFFILIATE_RECRUITER.run(ctx, "Design the affiliate program and recruit message.", known),
    )
    items = [
        ("Offer Optimizer", "offer-tests", "Offer tests and upsells", offer),
        ("SEO/Content Writer", "seo-plan", "SEO article plan", seo),
        ("Onboarding Coach", "onboarding", "Onboarding sequence", onboarding),
        ("Support Agent", "support-faq", "Support FAQ", support),
        ("Testimonial Collector", "testimonial-request", "Testimonial request email", testimonial),
        ("Affiliate Recruiter", "affiliate-program", "Affiliate program", affiliate),
    ]
    ids = [store.add_approval(run_id, profile.slug, agent, kind, title, out.model_dump()) for agent, kind, title, out in items]
    store.remember(profile.slug, run_id, "support-agent", support.model_dump())
    (ctx.run_dir / "growth.json").write_text(
        json.dumps({title: out.model_dump() for _, _, title, out in items}, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.log("Program Manager", f"growth run finished; {len(ids)} drafts queued; cost ${budget.run_spend:.4f}")
    return run_id, ids
