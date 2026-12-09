"""The Phase 1 team. Each agent = a skill folder + a tier + an output shape.

To add an agent later: write skills/<name>/SKILL.md, add an output schema in
schemas.py, and register it here.
"""

from __future__ import annotations

from . import mocks
from .agent import Agent
from .schemas import (
    AudienceReport,
    CompetitorReport,
    CopyKit,
    IntakeReview,
    LeadList,
    PMReport,
    Strategy,
)

INTAKE = Agent("Strategist (intake)", "strategist-intake", "fast", IntakeReview, mock=mocks.intake)
AUDIENCE = Agent("Audience Researcher", "audience-researcher", "fast", AudienceReport, uses_web=True, mock=mocks.audience)
COMPETITORS = Agent("Competitor Analyst", "competitor-analyst", "fast", CompetitorReport, uses_web=True, mock=mocks.competitors)
LEADS = Agent("Lead Finder", "lead-finder", "fast", LeadList, uses_web=True, mock=mocks.leads)
STRATEGIST = Agent("Strategist", "strategist", "smart", Strategy, mock=mocks.strategy)
COPYWRITER = Agent("Copywriter", "copywriter", "smart", CopyKit, mock=mocks.copy)
PROGRAM_MANAGER = Agent("Program Manager", "program-manager", "smart", PMReport, mock=mocks.pm_report)

PHASE_1 = [INTAKE, AUDIENCE, COMPETITORS, LEADS, STRATEGIST, COPYWRITER, PROGRAM_MANAGER]

# ---- Phase 2: creative studio and selling ---------------------------------------
from . import schemas as s
from .mocks import generic

CREATIVE_DIRECTOR = Agent("Creative Director", "creative-director", "smart", s.CreativeBrief, mock=generic(s.CreativeBrief))
VIDEO_PRODUCER = Agent("Video Producer", "video-producer", "smart", s.VideoPlan, mock=generic(s.VideoPlan))
LANDING_PAGE_BUILDER = Agent("Landing Page Builder", "landing-page-builder", "smart", s.LandingPage, mock=generic(s.LandingPage))
EMAIL_MARKETER = Agent("Email Marketer", "email-marketer", "smart", s.EmailPlan, mock=generic(s.EmailPlan))
SOCIAL_MEDIA_MANAGER = Agent("Social Media Manager", "social-media-manager", "fast", s.SocialCalendar, mock=generic(s.SocialCalendar))
LEAD_QUALIFIER = Agent("Lead Qualifier", "lead-qualifier", "fast", s.LeadScores, mock=generic(s.LeadScores))
FOLLOW_UP = Agent("Follow-up Agent", "follow-up", "smart", s.OutreachPlan, mock=generic(s.OutreachPlan))

# ---- Phase 3: safety and review -----------------------------------------------------
COMPLIANCE_CHECKER = Agent("Compliance Checker", "compliance-checker", "smart", s.ComplianceReview, mock=generic(s.ComplianceReview))
CAMPAIGN_REVIEWER = Agent("Campaign Reviewer", "campaign-reviewer", "smart", s.Suggestions, mock=generic(s.Suggestions))
DM_RESPONDER = Agent("DM & Comment Responder", "dm-responder", "fast", s.ReplyBatch, mock=generic(s.ReplyBatch))
RED_TEAM_JUDGE = Agent("Red Team", "red-team-judge", "smart", s.RedTeamVerdict, mock=generic(s.RedTeamVerdict))

# ---- Phase 4: improvement and growth ---------------------------------------------------
PERFORMANCE_COACH = Agent("Performance Coach", "performance-coach", "smart", s.SkillProposal, mock=generic(s.SkillProposal))
COACH_JUDGE = Agent("Coach Judge", "coach-judge", "smart", s.Judgement, mock=generic(s.Judgement))
OFFER_OPTIMIZER = Agent("Offer Optimizer", "offer-optimizer", "smart", s.OfferPlan, mock=generic(s.OfferPlan))
SEO_WRITER = Agent("SEO/Content Writer", "seo-writer", "fast", s.ContentPlan, mock=generic(s.ContentPlan))
ONBOARDING_COACH = Agent("Onboarding Coach", "onboarding-coach", "fast", s.OnboardingPlan, mock=generic(s.OnboardingPlan))
SUPPORT_AGENT = Agent("Support Agent", "support-agent", "fast", s.SupportKB, mock=generic(s.SupportKB))
TESTIMONIAL_COLLECTOR = Agent("Testimonial Collector", "testimonial-collector", "fast", s.TestimonialRequest, mock=generic(s.TestimonialRequest))
AFFILIATE_RECRUITER = Agent("Affiliate Recruiter", "affiliate-recruiter", "fast", s.AffiliateProgram, mock=generic(s.AffiliateProgram))

ALL_AGENTS = PHASE_1 + [
    CREATIVE_DIRECTOR, VIDEO_PRODUCER, LANDING_PAGE_BUILDER, EMAIL_MARKETER, SOCIAL_MEDIA_MANAGER,
    LEAD_QUALIFIER, FOLLOW_UP, COMPLIANCE_CHECKER, CAMPAIGN_REVIEWER, DM_RESPONDER, RED_TEAM_JUDGE,
    PERFORMANCE_COACH, COACH_JUDGE, OFFER_OPTIMIZER, SEO_WRITER, ONBOARDING_COACH, SUPPORT_AGENT,
    TESTIMONIAL_COLLECTOR, AFFILIATE_RECRUITER,
]
BY_NAME = {a.name: a for a in ALL_AGENTS}
BY_SKILL = {a.skill_name: a for a in ALL_AGENTS}
