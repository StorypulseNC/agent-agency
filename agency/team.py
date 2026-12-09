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
