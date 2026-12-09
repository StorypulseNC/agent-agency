# CLAUDE.md: handoff for Claude Code sessions

Read this first. It is the source of truth for how this project is built and what's next.

## The owner and how to work with them

- The owner has a little coding experience, uses Windows 11 and PowerShell, and wants
  Claude to do as much of the work as possible. Explain in plain English; no jargon.
- Planning doc (full vision, all agents, decisions): https://claude.ai/artifact/DkbpxYTvTaCfEM4ddvreoY
- Budget: $50 to $200/month for AI and hosting; ad spend is separate.
- Autonomy: approve-everything. Agents draft; the owner approves. Batch approvals so it
  stays close to "one click". The one exception planned: the Campaign Reviewer may
  auto-pause a losing ad (Phase 3), since waiting costs money.

## Vision in one line

Enter a product and description; a team of agents does research, strategy, ads, video,
landing page, selling and follow-up; the owner approves one launch kit; a Performance
Coach improves the agents from real results.

## Architecture (keep these principles)

- **Tiers, not models.** Agents request `fast` or `smart` (later `creative`).
  `config/models.yaml` maps tiers to models; the first model whose key is in `.env`
  wins, the rest are fallbacks. Must keep working with ONE API key.
- **Skills hold the know-how.** `skills/<name>/SKILL.md` (Agent Skills open standard,
  front matter `name` = folder name, `description`). Put behavior in skills, not Python,
  because Phase 4 improves skills automatically.
- **Product-agnostic.** Everything reads `ProductProfile` (`agency/profile.py`). New
  product = new YAML in `products/`, never new code. Plan for client workspaces later.
- **Structured output.** Every agent returns JSON validated by a pydantic model in
  `agency/schemas.py`; one automatic repair attempt on bad JSON.
- **Approval queue + knowledge base** in SQLite (`agency/store.py`, `data/agency.db`).
  Owner decisions and notes are kept as training signal for the Performance Coach.
- **Safety rules (non-negotiable):** budget caps (`agency/budget.py`), activity log of
  every step, robots.txt respected (`agency/web.py`), official APIs before scraping,
  public business info only (no personal emails/phones), no invented testimonials,
  numbers or urgency, no income/health claims without proof, AI disclosure in any
  sales chat, CAN-SPAM/GDPR when outreach is built, nothing published without approval.
- **Mock mode** (`--mock`, `agency/mocks.py`): the whole pipeline runs free with
  example data. Keep mocks in sync when schemas change.

## Code map

| File | Role |
| --- | --- |
| `agency/cli.py` | Typer CLI (`agency ...`) |
| `agency/pipeline.py` | Program Manager flow: intake → research (parallel) → strategy → copy → queue → report |
| `agency/agent.py` | Base agent: skill + tier + schema; web search planning; JSON repair |
| `agency/team.py` | Registry of Phase 1 agents |
| `agency/router.py` | Tier routing, fallbacks, cost tracking via LiteLLM |
| `agency/web.py` | Tavily/Brave search + polite fetching |
| `agency/store.py` | Approval queue + knowledge base |
| `agency/report.py` | Markdown launch kit |

## Conventions

- Python 3.11+ (owner runs 3.12 on Windows). Use `pathlib` and `encoding="utf-8"` on
  every file read/write (Windows defaults differ).
- Tests run offline: `pytest`. Fake LiteLLM with monkeypatch; never call real APIs in
  tests. CI runs on Windows and Ubuntu (`.github/workflows/tests.yml`).
- Keys only in `.env` (gitignored). Never print or log keys.
- Commit on a branch and open a PR unless the owner says otherwise.

## Status

**Done (Phase 1):** router with single-key mode and fallbacks; budget caps; skills for
intake, audience, competitors, leads, strategy, copy, program manager; parallel
research with web search + polite scraping; approval queue CLI; knowledge base;
activity log; launch-kit report; mock mode; tests.

**Open questions for the owner:** which AI key first; what the digital program is
(audience, price); payment platform and email tool; first ad platform; cloud host.

**Next (Phase 2), suggested order:**
1. Web dashboard (FastAPI) showing runs, the approval queue with approve/edit/reject,
   and "approve launch kit". Then scheduled runs (APScheduler) on a cheap cloud host.
2. Campaign Reviewer groundwork: tracking links (UTM) on every draft.
3. Email Marketer + Sales Chat Agent (must disclose it is an AI).
4. Creative studio: Creative Director (images), Video Producer (Remotion templates +
   hosted open video models), Landing Page Builder (DESIGN.md brand file).
5. Swap the simple knowledge table for vector search (Chroma) when research volume grows.

Reference repos to borrow patterns from (check licenses; Firecrawl is AGPL): crewAI,
LangGraph, LiteLLM, Remotion, Crawl4AI, Langfuse, promptfoo, Open Design. Full list in
the planning doc.
