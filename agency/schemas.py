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


# =============================================================================
# Phase 2: creative studio and selling
# =============================================================================
class ImageConcept(BaseModel):
    angle: str
    prompt: str = Field(description="Detailed prompt for an image model. No real people, logos or brands.")
    aspect: str = Field("1:1", description="1:1 | 4:5 | 9:16 | 16:9")
    overlay_text: str = ""
    alt_text: str = ""
    product_media: str = Field("", description="File name of an owner photo to use instead of generating an image. Empty = generate.")


class CreativeBrief(BaseModel):
    style_notes: str = ""
    images: list[ImageConcept] = Field(default_factory=list)


class Scene(BaseModel):
    seconds: float = 3
    on_screen_text: str
    voiceover: str = ""
    visual: str = Field("", description="What is shown; footage prompt if AI footage is used.")
    media: str = Field("", description="File name of an owner photo or video to show in this scene, if one fits.")


class VideoScript(BaseModel):
    angle: str
    hook: str
    scenes: list[Scene] = Field(default_factory=list)
    cta: str = ""
    platform: str = "Reels/TikTok"


class VideoPlan(BaseModel):
    videos: list[VideoScript] = Field(default_factory=list)


class FAQ(BaseModel):
    q: str
    a: str


class PageSection(BaseModel):
    title: str
    body: str


class LandingPage(BaseModel):
    headline: str
    subheadline: str = ""
    bullets: list[str] = Field(default_factory=list)
    sections: list[PageSection] = Field(default_factory=list)
    guarantee: str = ""
    faq: list[FAQ] = Field(default_factory=list)
    cta_text: str = "Get started"
    hero_media: str = Field("", description="File name of the owner photo/video for the top of the page.")
    gallery: list[str] = Field(default_factory=list, description="File names of owner photos/videos to show.")


class SequenceEmail(BaseModel):
    sequence: str = Field(description="welcome | nurture | launch | abandoned-checkout")
    send_day: int = 0
    subject: str
    preview: str = ""
    body: str


class EmailPlan(BaseModel):
    emails: list[SequenceEmail] = Field(default_factory=list)
    lead_magnet_idea: str = ""


class SocialPost(BaseModel):
    day: int
    platform: str
    format: str = Field(description="reel | carousel | image | text | story")
    angle: str = ""
    caption: str
    hashtags: list[str] = Field(default_factory=list)


class SocialCalendar(BaseModel):
    posts: list[SocialPost] = Field(default_factory=list)


class QualifiedLead(BaseModel):
    name: str
    score: int = Field(ge=0, le=100)
    priority: str = "warm"
    next_action: str = ""


class LeadScores(BaseModel):
    leads: list[QualifiedLead] = Field(default_factory=list)


class OutreachMessage(BaseModel):
    lead: str
    channel: str = Field("email", description="email | contact-form | dm")
    subject: str = ""
    body: str
    follow_up_after_days: int = 5


class OutreachPlan(BaseModel):
    messages: list[OutreachMessage] = Field(default_factory=list)


# =============================================================================
# Phase 3: compliance, review, replies
# =============================================================================
class ComplianceIssue(BaseModel):
    item: str = Field(description="Which draft, e.g. 'Meta ad: Stop guessing'")
    issue: str
    severity: str = Field("warn", description="block | warn")
    fix: str = ""


class ComplianceReview(BaseModel):
    issues: list[ComplianceIssue] = Field(default_factory=list)
    passed: bool = True


class Suggestions(BaseModel):
    try_this_next: list[str] = Field(default_factory=list)
    for_owner: list[str] = Field(default_factory=list, description="Things only the owner can do.")


class Reply(BaseModel):
    comment: str
    intent: str = Field("question", description="buying-signal | question | complaint | spam | other")
    reply: str
    escalate: bool = False


class ReplyBatch(BaseModel):
    replies: list[Reply] = Field(default_factory=list)


class RedTeamVerdict(BaseModel):
    passed: bool
    problems: list[str] = Field(default_factory=list)


# =============================================================================
# Phase 4: improvement and growth
# =============================================================================
class SkillProposal(BaseModel):
    reason: str
    changes_summary: list[str] = Field(default_factory=list)
    new_instructions: str = Field(description="The complete new SKILL.md body (no front matter).")


class Judgement(BaseModel):
    winner: str = Field(description="A | B | tie")
    reason: str = ""


class OfferTest(BaseModel):
    hypothesis: str
    change: str
    metric: str
    run_for: str = "7 days"


class OfferPlan(BaseModel):
    tests: list[OfferTest] = Field(default_factory=list)
    upsells: list[str] = Field(default_factory=list)


class Article(BaseModel):
    title: str
    keyword: str
    outline: list[str] = Field(default_factory=list)
    intro: str = ""


class ContentPlan(BaseModel):
    articles: list[Article] = Field(default_factory=list)


class OnboardingPlan(BaseModel):
    emails: list[SequenceEmail] = Field(default_factory=list)
    quick_wins: list[str] = Field(default_factory=list)


class SupportKB(BaseModel):
    faq: list[FAQ] = Field(default_factory=list)
    escalate_when: list[str] = Field(default_factory=list)


class TestimonialRequest(BaseModel):
    send_after_days: int = 14
    subject: str
    body: str
    questions: list[str] = Field(default_factory=list)


class AffiliateProgram(BaseModel):
    commission: str
    terms: list[str] = Field(default_factory=list)
    recruit_message: str = ""
    ideal_affiliates: list[str] = Field(default_factory=list)
