"""What each agent must hand back. Agents reply in JSON matching these shapes,
so their work can be stored, reviewed, scored and passed to the next agent."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SearchPlan(BaseModel):
    queries: list[str] = Field(default_factory=list)


# ---- Strategist: intake ----------------------------------------------------
class IntakeReview(BaseModel):
    questions: list[str] = Field(
        default_factory=list, description="Questions for the owner, asked once, together."
    )
    assumptions: list[str] = Field(
        default_factory=list, description="What we assume if the owner does not answer."
    )
    ready: bool = True


# ---- Audience Researcher ----------------------------------------------------
class Insight(BaseModel):
    text: str
    evidence: str = ""
    source_url: str = ""


class Segment(BaseModel):
    name: str
    description: str


class AudienceReport(BaseModel):
    summary: str
    segments: list[Segment] = Field(default_factory=list)
    pains: list[Insight] = Field(default_factory=list)
    desires: list[Insight] = Field(default_factory=list)
    objections: list[Insight] = Field(default_factory=list)
    buyer_phrases: list[str] = Field(
        default_factory=list, description="Exact words buyers use; reused in ad copy."
    )
    where_they_gather: list[str] = Field(default_factory=list)
    confidence: str = Field("medium", description="low | medium | high")


# ---- Competitor Analyst -------------------------------------------------
class Competitor(BaseModel):
    name: str
    url: str = ""
    offer: str = ""
    price: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    ad_angles: list[str] = Field(default_factory=list)


class CompetitorReport(BaseModel):
    summary: str
    competitors: list[Competitor] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list, description="Openings nobody serves well.")
    pricing_notes: str = ""
    confidence: str = "medium"


# ---- Lead Finder ----------------------------------------------------------
class Lead(BaseModel):
    name: str
    kind: str = Field(description="partner | affiliate | creator | client | community")
    website: str = ""
    why_fit: str = ""
    contact_page: str = Field("", description="Public contact page only; no personal emails.")
    source_url: str = ""
    priority: str = Field("warm", description="hot | warm | cold")


class LeadList(BaseModel):
    summary: str
    leads: list[Lead] = Field(default_factory=list)
    notes: str = ""


# ---- Strategist: strategy ----------------------------------------------------
class Offer(BaseModel):
    price: str = ""
    bonuses: list[str] = Field(default_factory=list)
    guarantee: str = ""
    payment_options: list[str] = Field(default_factory=list)


class Angle(BaseModel):
    name: str
    hook: str
    why_it_works: str = ""


class PlanStep(BaseModel):
    when: str
    action: str


class Strategy(BaseModel):
    positioning: str
    target_segment: str
    big_promise: str
    offer: Offer = Field(default_factory=Offer)
    angles: list[Angle] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=list)
    launch_plan: list[PlanStep] = Field(default_factory=list)
    kpis: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


# ---- Copywriter --------------------------------------------------------------
class Ad(BaseModel):
    platform: str
    angle: str
    primary_text: str
    headline: str
    cta: str


class Email(BaseModel):
    subject: str
    preview: str = ""
    body: str


class SalesPage(BaseModel):
    headline: str
    subheadline: str = ""
    sections: list[str] = Field(default_factory=list)
    cta: str = ""


class CopyKit(BaseModel):
    ads: list[Ad] = Field(default_factory=list)
    video_hooks: list[str] = Field(default_factory=list)
    emails: list[Email] = Field(default_factory=list)
    sales_page: SalesPage | None = None
    claims_to_verify: list[str] = Field(
        default_factory=list,
        description="Any claim the owner must confirm is true before publishing.",
    )


# ---- Program Manager ---------------------------------------------------------
class PMReport(BaseModel):
    summary: str
    highlights: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    try_this_next: list[str] = Field(
        default_factory=list, description="Ideas for the owner to try, most promising first."
    )
