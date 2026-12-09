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
| `agency/pipeline.py` | Launch flow: intake → research (parallel) → strategy → copy → studio (parallel) → compliance → queue → report. Also `make_context`, `new_run_id` |
| `agency/agent.py` | Base agent: skill + tier + schema; web search planning; JSON repair; saves inputs for the coach |
| `agency/team.py` | Registry of all 26 agents (`ALL_AGENTS`, `BY_NAME`, `BY_SKILL`) |
| `agency/schemas.py` | Output shape of every agent |
| `agency/mocks.py` | Test-mode data: hand-written for Phase 1, generic generator for the rest |
| `agency/router.py` | Tier routing, fallbacks, cost tracking via LiteLLM |
| `agency/web.py` | Tavily/Brave search + polite fetching (research tool, not the dashboard) |
| `agency/store.py` | SQLite: approvals, knowledge, metrics, verdicts |
| `agency/compliance.py` | Rule-based claim scanner (runs before the Compliance Checker agent) |
| `agency/tracking.py` | UTM links and per-run tracking ids (`ad1-3f9c2`) |
| `agency/landing.py` + `templates/landing.html` | Landing page HTML from `brand/DESIGN.md`, with chat widget |
| `agency/chat.py` | Sales chat: forced AI disclosure, history sanitizing, transcripts |
| `agency/media.py` | Image generation (creative tier `image`) or branded SVG placeholders |
| `agency/video.py` + `studio/` | Remotion props and rendering (`AGENCY_BROWSER` env for a local Chrome) |
| `agency/reviewer.py` | Campaign Reviewer rules, results CSV import, review report |
| `agency/redteam.py` | Attacks in `skills/red-team-judge/attacks.yaml`, judged by an agent |
| `agency/growth.py` | Growth workflow (6 agents) |
| `agency/coach.py` | Performance Coach (signals → proposal → safety check → blind A/B test → queue) and Skill Librarian (apply, history, undo) |
| `agency/ads.py` | CSV export of approved ads |
| `agency/product_media.py` | Owner photos/videos in `media/<slug>/`, listed with captions in the profile; used by images (`product_media`), video scenes (`media`) and the landing page (`hero_media`, `gallery`) |
| `agency/dashboard/` | FastAPI dashboard, background jobs, scheduler, password gate, chat rate limit |
| `agency/dashboard/templates/graph.html` + `/api/graph` | Home page: graph cloud (force-graph, MIT) where the camera glides to each section; scrolling button wheel; new-product wizard as a chain of nodes (`POST /api/products`); Motion (MIT) for UI animation. Libraries vendored in `dashboard/static/vendor/` (works offline). Old tile overview at `/summary`. Add new sections as nodes in `build_graph()` |
| `templates/_topbar.html` + `static/shell.css` + `static/shell.js` | Shared by the map and every page: one top bar; quick search (Ctrl+K or /, data from `/api/palette`); toasts (`Agency.toast`); first-time tour on the map (`?tour=1` replays it; done flag in localStorage) |
| Map live jobs | Map actions POST with `Accept: application/json` → `{job}`; the map polls `/api/jobs/{id}` (`job_state`: agents and their state) and draws the job and its agents as nodes. `build_graph(jobs)` also returns `summary` (the home card: waiting, spend, next step) and running jobs as nodes |
| Approvals undo | `/queue/{id}/undo` (`Store.reopen`) puts a decided draft back to waiting; after a decision the inbox shows "Approved · Undo". Approve/Reject bar is pinned to the bottom |
| `agency/report.py` | Markdown launch kit |

## Conventions

- Python 3.11+ (owner runs 3.12 on Windows). Use `pathlib` and `encoding="utf-8"` on
  every file read/write (Windows defaults differ).
- Tests run offline: `pytest`. Fake LiteLLM with monkeypatch; never call real APIs in
  tests. CI runs on Windows and Ubuntu (`.github/workflows/tests.yml`).
- Keys only in `.env` (gitignored). Never print or log keys.
- Commit on a branch and open a PR unless the owner says otherwise.
- Every new agent: skill folder + schema + entry in `team.py` (mock comes free via `generic`).
- Dashboard design follows `design-system/agent-agency/MASTER.md` (made with the UI UX Pro Max skill: App Shell pattern, Flat Design, trust blue `#2563EB` + orange CTA `#EA580C`, Plus Jakarta Sans). Use its tokens (`--color-*` in `base.html`); don't invent new colors or fonts. Default theme is `cloud` ("Graphite", black and grey, no blue tints): a dark diamond-mosaic background (`dashboard/static/background.svg`, original art drawn by `scripts/make_background.py`; don't swap in stock images, the repo is public), semi-transparent frosted panels and glowing section dots as the graph home page, so every page matches the map. Other themes (`light`, `midnight`, `oled`, `aurora`) override the same tokens via `data-theme`; never hard-code colors in templates or themes break. Default theme: `dashboard.theme` in settings.yaml; the Settings page switches it per browser. Pages share one frosted top bar (no sidebar); each section's dot uses its map color (approvals `#F59E0B`, products `#3B82F6`, launches `#A78BFA`, results `#22C55E`, coach `#EC4899`, settings `#A3A3A3`). `/?focus=<node id>` opens the map on a node; `/?focus=product-new` starts the new-product questions.
- Products have a fixed `key` (slug) so renaming keeps media and history; look products up by slug, never by name. Never call a real API in tests.

## Status

**Done:** all four phases in a first version. Launch pipeline with 19 agents in one run;
redesigned dashboard (app shell from the design system; Approvals is an inbox: list +
detail with realistic previews, field editing and keyboard shortcuts J/K/A/R/E; product pages with photo/video manager; job progress; results; coach; settings); Campaign Reviewer; Red Team; growth agents;
Performance Coach with safety check, blind tests and undo; Remotion video template
(renders verified); Dockerfile; 44 offline tests; CI on Windows and Ubuntu.

**Not yet connected (needs the owner's accounts):** posting to ad platforms (Meta,
TikTok, Google), sending email (ConvertKit/Mailchimp...), Stripe sales import, hosted
AI video footage (Wan/LTX via a provider), a real cloud deployment. Each should plug
in behind the approval queue: approved item → connector → tracking id kept.

**Open questions for the owner:** which AI key first; the product (an AI book-writing
program for writers, details pending); payment platform and email tool; first ad
platform; cloud host.

**Good next steps:**
1. First real run with the owner's key; tune skills from the results.
2. Connectors above, one at a time, each with dry-run + approval.
4. Vector search (Chroma) for the knowledge base when research volume grows.
5. Client workspaces (per-client data, brand file and products) for agency use.

Reference repos to borrow patterns from (check licenses; Firecrawl is AGPL): crewAI,
LangGraph, LiteLLM, Remotion, Crawl4AI, Langfuse, promptfoo, Open Design. Full list in
the planning doc.
