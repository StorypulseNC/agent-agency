"""The Program Manager's launch pipeline: product in, launch kit out.

  1. Intake       Strategist checks the profile; missing info is asked once, together.
  2. Research     Audience, Competitor and Lead agents work in parallel.
  3. Strategy     Strategist turns research into positioning, offer, angles, plan.
  4. Copy         Copywriter drafts ads, video hooks, emails, sales page outline.
  5. Studio       In parallel: image concepts, video scripts, landing page, email
                  sequences, social calendar, lead scoring and outreach drafts.
  6. Compliance   Rule scan + Compliance Checker on every draft.
  7. Approval     Every draft goes into the approval queue with its tracking link.
                  Nothing is published or sent.
  8. Report       Program Manager summarizes and suggests what to try next.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import config
from .agent import RunContext
from .budget import Budget
from .compliance import scan_all
from .landing import render_landing
from .profile import ProductProfile
from .report import render_report
from .router import NoModelAvailable, Router
from .schemas import (
    AudienceReport,
    CompetitorReport,
    ComplianceIssue,
    ComplianceReview,
    CopyKit,
    CreativeBrief,
    EmailPlan,
    IntakeReview,
    LandingPage,
    LeadList,
    LeadScores,
    OutreachPlan,
    PMReport,
    SocialCalendar,
    Strategy,
    VideoPlan,
)
from .store import Store
from .team import (
    AUDIENCE,
    COMPETITORS,
    COMPLIANCE_CHECKER,
    COPYWRITER,
    CREATIVE_DIRECTOR,
    EMAIL_MARKETER,
    FOLLOW_UP,
    INTAKE,
    LANDING_PAGE_BUILDER,
    LEAD_QUALIFIER,
    LEADS,
    PROGRAM_MANAGER,
    SOCIAL_MEDIA_MANAGER,
    STRATEGIST,
    VIDEO_PRODUCER,
)
from .tracking import MEDIUM, tracking_id, utm
from .video import video_props, write_props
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
    creative: CreativeBrief
    videos: VideoPlan
    landing: LandingPage
    emails: EmailPlan
    social: SocialCalendar
    lead_scores: LeadScores
    outreach: OutreachPlan
    compliance: ComplianceReview
    pm: PMReport
    approval_ids: list[int]
    cost: float
    mock: bool


# ---- drafts -> approval queue ----------------------------------------------------
@dataclass
class Draft:
    agent: str
    kind: str
    title: str
    content: Any
    text: str  # what the compliance scan reads
    channel: str = ""


def collect_drafts(r: dict[str, Any]) -> list[Draft]:
    s: Strategy = r["strategy"]
    k: CopyKit = r["copy"]
    d: list[Draft] = [Draft("Strategist", "strategy", "Launch strategy", s.model_dump(), s.big_promise + " " + s.positioning)]
    for ad in k.ads:
        d.append(Draft("Copywriter", "ad", f"{ad.platform} ad: {ad.angle}", ad.model_dump(), f"{ad.headline} {ad.primary_text}", ad.platform))
    if k.video_hooks:
        d.append(Draft("Copywriter", "video-hooks", "Video hooks", k.video_hooks, " ".join(k.video_hooks)))
    if k.sales_page:
        d.append(Draft("Copywriter", "sales-page", "Sales page outline", k.sales_page.model_dump(), json.dumps(k.sales_page.model_dump())))
    for i, img in enumerate(r["creative"].images, 1):
        d.append(Draft("Creative Director", "image", f"Image {i}: {img.angle}", img.model_dump(), img.overlay_text + " " + img.prompt, "Meta"))
    for i, v in enumerate(r["videos"].videos, 1):
        text = v.hook + " " + " ".join(sc.on_screen_text + " " + sc.voiceover for sc in v.scenes)
        d.append(Draft("Video Producer", "video", f"Video {i}: {v.angle}", v.model_dump(), text, v.platform))
    lp: LandingPage = r["landing"]
    d.append(Draft("Landing Page Builder", "landing-page", "Landing page", lp.model_dump(), json.dumps(lp.model_dump())))
    for e in r["emails"].emails:
        d.append(Draft("Email Marketer", "email", f"Email ({e.sequence}, day {e.send_day}): {e.subject}", e.model_dump(), f"{e.subject} {e.body}", "email"))
    for p in r["social"].posts:
        d.append(Draft("Social Media Manager", "social", f"Day {p.day} {p.platform} {p.format}", p.model_dump(), p.caption, p.platform))
    for m in r["outreach"].messages:
        d.append(Draft("Follow-up Agent", "outreach", f"Outreach to {m.lead}", m.model_dump(), f"{m.subject} {m.body}", m.channel))
    return d


def queue_drafts(store: Store, run_id: str, profile: ProductProfile, drafts: list[Draft], issues: list[ComplianceIssue]) -> list[int]:
    by_item: dict[str, list[dict]] = {}
    for issue in issues:
        by_item.setdefault(issue.item, []).append(issue.model_dump())
    ids, counters = [], {}
    for draft in drafts:
        content = draft.content
        if draft.kind in MEDIUM and isinstance(content, dict):
            counters[draft.kind] = counters.get(draft.kind, 0) + 1
            tid = tracking_id(draft.kind, counters[draft.kind], run_id)
            content = {
                **content,
                "tracking_id": tid,
                "tracking_link": utm(profile.sales_page, draft.channel or draft.kind, MEDIUM[draft.kind], run_id, tid),
            }
        if by_item.get(draft.title):
            content = {"draft": content, "compliance": by_item[draft.title]} if not isinstance(content, dict) else {**content, "compliance": by_item[draft.title]}
        ids.append(store.add_approval(run_id, profile.slug, draft.agent, draft.kind, draft.title, content))
    return ids


# ---- the pipeline ---------------------------------------------------------------------
def make_context(profile: ProductProfile, mock: bool, root: Path, env: dict | None, run_id: str, on_event=None):
    settings = config.load_settings(root / "config" / "settings.yaml")
    models = config.load_models(root / "config" / "models.yaml")
    data_dir = root / "data"
    run_dir = root / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    b = settings.get("budget", {})
    budget = Budget(data_dir / "spend.json", b.get("monthly_cap_usd", 150), b.get("per_run_cap_usd", 5))
    router = Router(models, budget=budget, mock=mock, env=env)
    if not mock and not router.has_any_model():
        raise NoModelAvailable("No AI key found. Run `agency setup`, or use --mock to test for free.")
    ctx = RunContext(
        profile=profile,
        router=router,
        web=WebTools.from_settings(settings, env=env),
        run_dir=run_dir,
        activity_log=data_dir / "activity.log",
        mock=mock,
        queries_per_agent=int(settings.get("search", {}).get("queries_per_agent", 4)),
        on_event=on_event,
    )
    return ctx, budget, Store(data_dir / "agency.db"), settings, models


def profile_for_run(run_dir: Path) -> ProductProfile | None:
    """The product profile a run was made for (saved with the run's first agent)."""
    for name in ("strategist-intake.input.json", "program-manager.input.json"):
        f = run_dir / name
        if f.exists():
            return ProductProfile.model_validate(json.loads(f.read_text(encoding="utf-8"))["profile"])
    for f in run_dir.glob("*.input.json"):
        return ProductProfile.model_validate(json.loads(f.read_text(encoding="utf-8"))["profile"])
    return None


def new_run_id(profile: ProductProfile, mock: bool, kind: str = "") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{profile.slug}-{kind + '-' if kind else ''}{stamp}{'-mock' if mock else ''}"


async def run_pipeline(
    profile: ProductProfile,
    mock: bool = False,
    answer_questions: AnswerFn | None = None,
    on_event: Callable[[str, str], None] | None = None,
    root: Path | None = None,
    env: dict[str, str] | None = None,
) -> RunResult:
    root = root or config.ROOT
    run_id = new_run_id(profile, mock)
    ctx, budget, store, _settings, _models = make_context(profile, mock, root, env, run_id, on_event)
    run_dir = ctx.run_dir
    ctx.log("Program Manager", f"run {run_id} started (mock={mock})")
    if not mock and not ctx.web.active_provider():
        ctx.log("Program Manager", "no search key: research uses model knowledge only (low confidence)")

    # 1. Intake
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
    (run_dir / "owner-answers.json").write_text(json.dumps(owner, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. Research
    competitor_urls = [c for c in profile.competitors if c.startswith("http")]
    audience, competitors, leads = await asyncio.gather(
        AUDIENCE.run(ctx, "Research the buyers for this product: who they are, their pains, desires and "
                     "objections, the exact words they use, and where they gather online.", owner),
        COMPETITORS.run(ctx, "Research competing products: their offers, prices, strengths, weaknesses and "
                        "ad angles, and the gaps nobody serves well.", owner, extra_urls=competitor_urls),
        LEADS.run(ctx, "Find businesses, creators, communities and affiliates that could promote or "
                  "buy this product. Public business information only.", owner),
    )

    # 3. Strategy
    research = {**owner, "audience": audience.model_dump(), "competitors": competitors.model_dump(), "leads_summary": leads.summary}
    strategy = await STRATEGIST.run(ctx, "Turn the research into a launch strategy for this product.", research)

    # 4. Copy
    voice = {"buyer_phrases": audience.buyer_phrases, "objections": [o.model_dump() for o in audience.objections]}
    kit = await COPYWRITER.run(
        ctx,
        "Write the launch copy: ads for each main angle, short video hooks, a welcome "
        "email sequence and a sales page outline.",
        {"strategy": strategy.model_dump(), **voice},
    )

    # 5. Studio, in parallel
    base = {"strategy": strategy.model_dump(), **voice}
    creative, videos, landing, emails, social, lead_scores = await asyncio.gather(
        CREATIVE_DIRECTOR.run(ctx, "Create ad image concepts for the strategy's angles.", {**base, "ads": [a.model_dump() for a in kit.ads]}),
        VIDEO_PRODUCER.run(ctx, "Write short video ad scripts for the strongest angles.", {**base, "video_hooks": kit.video_hooks}),
        LANDING_PAGE_BUILDER.run(ctx, "Write the full landing page content.", {**base, "sales_page_outline": kit.sales_page.model_dump() if kit.sales_page else {}}),
        EMAIL_MARKETER.run(ctx, "Plan the welcome, nurture, launch and abandoned-checkout sequences.", {**base, "copywriter_emails": [e.model_dump() for e in kit.emails]}),
        SOCIAL_MEDIA_MANAGER.run(ctx, "Plan a 14-day organic social calendar.", base),
        LEAD_QUALIFIER.run(ctx, "Score these leads and set the next action for each.", {"leads": [l.model_dump() for l in leads.leads], "target": strategy.target_segment}),
    )
    hot = [l for l in lead_scores.leads if l.priority in ("hot", "warm")]
    outreach = await FOLLOW_UP.run(
        ctx, "Draft outreach messages for these leads.",
        {"leads": [l.model_dump() for l in hot], "lead_details": [l.model_dump() for l in leads.leads], "strategy": strategy.model_dump()},
    ) if hot else OutreachPlan()

    # 6. Compliance
    results: dict[str, Any] = dict(strategy=strategy, copy=kit, creative=creative, videos=videos, landing=landing,
                                   emails=emails, social=social, outreach=outreach)
    drafts = collect_drafts(results)
    rule_hits = scan_all({d.title: d.text for d in drafts})
    review = await COMPLIANCE_CHECKER.run(
        ctx, "Review every draft below for compliance problems.",
        {"drafts": {d.title: d.content for d in drafts}, "rule_scan_hits": [h.__dict__ for h in rule_hits], "proof_available": profile.proof},
    )
    issues = [ComplianceIssue(item=h.item, issue=f"{h.issue}: \"{h.quote}\"", severity=h.severity, fix=h.fix) for h in rule_hits] + review.issues
    compliance = ComplianceReview(issues=issues, passed=review.passed and not any(i.severity == "block" for i in issues))
    (run_dir / "compliance.json").write_text(compliance.model_dump_json(indent=2), encoding="utf-8")
    ctx.log("Compliance Checker", f"{len(issues)} issues ({sum(i.severity == 'block' for i in issues)} must-fix)")

    # Landing page HTML and video props (free: no AI calls)
    (run_dir / "landing.html").write_text(render_landing(profile, landing, media_base=f"../../media/{profile.slug}/"), encoding="utf-8")
    write_props(run_dir, video_props(profile, videos))

    # 7. Approval queue
    approval_ids = queue_drafts(store, run_id, profile, drafts, issues)
    ctx.log("Program Manager", f"{len(approval_ids)} drafts added to the approval queue")

    # 8. Report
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
            "compliance_must_fix": [i.model_dump() for i in issues if i.severity == "block"],
            "claims_to_verify": kit.claims_to_verify,
            "research_confidence": [audience.confidence, competitors.confidence],
        },
    )
    for name, output in (("audience-researcher", audience), ("competitor-analyst", competitors), ("lead-finder", leads),
                         ("strategist", strategy), ("copywriter", kit), ("landing-page-builder", landing),
                         ("program-manager", pm)):
        store.remember(profile.slug, run_id, name, output.model_dump())

    result = RunResult(
        run_id=run_id, run_dir=run_dir, report_path=run_dir / "launch-kit.md", intake=intake, audience=audience,
        competitors=competitors, leads=leads, strategy=strategy, copy=kit, creative=creative, videos=videos,
        landing=landing, emails=emails, social=social, lead_scores=lead_scores, outreach=outreach,
        compliance=compliance, pm=pm, approval_ids=approval_ids, cost=budget.run_spend, mock=mock,
    )
    result.report_path.write_text(render_report(profile, result), encoding="utf-8")
    ctx.log("Program Manager", f"run finished; cost ${budget.run_spend:.4f}; report {result.report_path.name}")
    return result
