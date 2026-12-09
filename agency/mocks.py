"""Example output used in mock mode (--mock): lets you test the whole pipeline
with no API keys and no cost. Every mock is clearly labeled [MOCK]."""

from __future__ import annotations

from .profile import ProductProfile
from .schemas import (
    Ad,
    Angle,
    AudienceReport,
    Competitor,
    CompetitorReport,
    CopyKit,
    Email,
    Insight,
    IntakeReview,
    Lead,
    LeadList,
    Offer,
    PlanStep,
    PMReport,
    SalesPage,
    Segment,
    Strategy,
)


def _price(p: ProductProfile) -> str:
    return f"{p.price:g} {p.currency}" if p.price is not None else "price not set"


def intake(p: ProductProfile) -> IntakeReview:
    questions = [f"[MOCK] What is the {field.replace('_', ' ')}?" for field in p.missing_fields()]
    return IntakeReview(
        questions=questions,
        assumptions=["[MOCK] Assume English-speaking buyers in the regions listed."],
        ready=True,
    )


def audience(p: ProductProfile) -> AudienceReport:
    return AudienceReport(
        summary=f"[MOCK] Buyers of {p.name} want a clear, guided path and fear wasting money.",
        segments=[
            Segment(name="[MOCK] Busy beginners", description="Want results without research."),
            Segment(name="[MOCK] Stuck intermediates", description="Tried alone, plateaued."),
        ],
        pains=[Insight(text="[MOCK] Too much conflicting advice online", evidence="mock data")],
        desires=[Insight(text="[MOCK] A simple daily plan they can follow", evidence="mock data")],
        objections=[Insight(text="[MOCK] 'Will this work for someone like me?'", evidence="mock data")],
        buyer_phrases=["[MOCK] I just want someone to tell me what to do"],
        where_they_gather=["[MOCK] Reddit communities", "[MOCK] YouTube comments"],
        confidence="low",
    )


def competitors(p: ProductProfile) -> CompetitorReport:
    return CompetitorReport(
        summary="[MOCK] Competitors sell long courses; few offer short guided programs.",
        competitors=[
            Competitor(
                name="[MOCK] Big Course Co",
                offer="12-week video course",
                price="$297",
                strengths=["Brand recognition"],
                weaknesses=["Overwhelming length", "Little support"],
                ad_angles=["Transformation stories"],
            )
        ],
        gaps=["[MOCK] Nobody offers a short program with daily check-ins"],
        pricing_notes="[MOCK] Most offers sit between $47 and $297.",
        confidence="low",
    )


def leads(p: ProductProfile) -> LeadList:
    return LeadList(
        summary="[MOCK] Example partners and communities to approach.",
        leads=[
            Lead(
                name="[MOCK] Example Creator Newsletter",
                kind="creator",
                why_fit="Audience matches the target segment",
                priority="hot",
            ),
            Lead(name="[MOCK] Example Online Community", kind="community", priority="warm"),
        ],
        notes="[MOCK] Contact through public contact pages only.",
    )


def strategy(p: ProductProfile) -> Strategy:
    return Strategy(
        positioning=f"[MOCK] {p.name}: the shortest guided path to a first real result.",
        target_segment="[MOCK] Busy beginners",
        big_promise="[MOCK] A clear plan, one step a day.",
        offer=Offer(
            price=_price(p),
            bonuses=["[MOCK] Quick-start checklist"],
            guarantee="[MOCK] 14-day money-back guarantee",
            payment_options=["[MOCK] One payment"],
        ),
        angles=[
            Angle(name="[MOCK] Stop guessing", hook="Tired of conflicting advice?", why_it_works="Names the top pain"),
            Angle(name="[MOCK] One step a day", hook="10 minutes a day. That's it.", why_it_works="Removes effort fear"),
        ],
        channels=["[MOCK] Instagram Reels", "[MOCK] Email"],
        launch_plan=[
            PlanStep(when="Week 1", action="[MOCK] Publish 3 organic posts per angle; collect emails"),
            PlanStep(when="Week 2", action="[MOCK] Test 2 paid ads at $10/day"),
        ],
        kpis=["[MOCK] Cost per sale under target", "[MOCK] Email signup rate"],
        risks=["[MOCK] Results claims must be backed by real proof"],
    )


def copy(p: ProductProfile) -> CopyKit:
    return CopyKit(
        ads=[
            Ad(
                platform="Meta",
                angle="[MOCK] Stop guessing",
                primary_text="[MOCK] Tired of conflicting advice? Follow one clear step a day.",
                headline=f"[MOCK] Start {p.name} today",
                cta="Learn more",
            ),
            Ad(
                platform="TikTok",
                angle="[MOCK] One step a day",
                primary_text="[MOCK] 10 minutes a day. Here's the plan.",
                headline="[MOCK] The simple daily plan",
                cta="Shop now",
            ),
        ],
        video_hooks=["[MOCK] I wasted months before I found this one-step method."],
        emails=[
            Email(
                subject="[MOCK] Your first step is inside",
                preview="It takes 10 minutes",
                body="[MOCK] Welcome! Here's the one thing to do today...",
            )
        ],
        sales_page=SalesPage(
            headline=f"[MOCK] {p.name}",
            subheadline="[MOCK] One clear step a day",
            sections=["[MOCK] The problem", "[MOCK] The plan", "[MOCK] What you get", "[MOCK] Guarantee"],
            cta="[MOCK] Start now",
        ),
        claims_to_verify=["[MOCK] '10 minutes a day': confirm this matches the program"],
    )


def pm_report(p: ProductProfile) -> PMReport:
    return PMReport(
        summary=f"[MOCK] Launch kit for {p.name} is drafted and waiting for your approval.",
        highlights=["[MOCK] Clear gap: short guided programs are underserved"],
        risks=["[MOCK] This was a mock run: no real research happened"],
        next_steps=["[MOCK] Add an AI key and run again for real research"],
        try_this_next=["[MOCK] Record a 30-second personal video explaining who it's for"],
    )


# ---- generic mocks for every other agent -----------------------------------
import types
import typing

from pydantic import BaseModel as _BaseModel


FIELD_EXAMPLES = {
    "priority": "hot", "severity": "warn", "winner": "tie", "intent": "question",
    "sequence": "welcome", "channel": "email", "format": "reel", "aspect": "1:1",
    "platform": "Instagram", "kind": "creator", "confidence": "low",
    "product_media": "", "media": "", "hero_media": "",
}


def _mock_value(annotation, name: str, owner: str):
    if name in FIELD_EXAMPLES and annotation is str:
        return FIELD_EXAMPLES[name]
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin in (typing.Union, types.UnionType):
        real = [a for a in args if a is not type(None)]
        return _mock_value(real[0], name, owner) if real else None
    if origin is list:
        if name == "gallery":
            return []
        return [_mock_value(args[0] if args else str, name, owner) for _ in range(2)]
    if isinstance(annotation, type) and issubclass(annotation, _BaseModel):
        return mock_model(annotation, owner).model_dump()
    if annotation is bool:
        return True
    if annotation is int:
        return 50 if name == "score" else 1
    if annotation is float:
        return 3.0
    return f"[MOCK] {owner} {name.replace('_', ' ')}"


def mock_model(cls: type[_BaseModel], owner: str = ""):
    """Builds a valid, clearly labeled example of any output schema."""
    data = {
        name: _mock_value(field.annotation, name, owner or cls.__name__)
        for name, field in cls.model_fields.items()
    }
    return cls.model_validate(data)


def with_media(model: _BaseModel, profile) -> _BaseModel:
    """In test runs, point media fields at the owner's real photos so previews show them."""
    files = [m.file for m in getattr(profile, "media", [])]
    if not files:
        return model
    data = model.model_dump()
    counter = iter(range(10_000))

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("product_media", "media", "hero_media") and isinstance(value, str):
                    node[key] = files[next(counter) % len(files)]
                elif key == "gallery" and isinstance(value, list):
                    node[key] = files[:6]
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return type(model).model_validate(data)


def generic(cls: type[_BaseModel]):
    return lambda profile: with_media(mock_model(cls), profile)
