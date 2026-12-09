# Agent Agency

A team of AI agents that researches, plans and drafts the marketing for anything you
sell. You enter a product; the agents research buyers, competitors and leads, build a
strategy and write ads, emails and a sales page. Every draft waits for your approval.

**Status: Phase 1 of 4** (research and creative). Nothing is published or sent yet:
the agents draft, you approve. See [Roadmap](#roadmap).

## How it works

```
product profile ─► Intake ─► Research (3 agents in parallel) ─► Strategy ─► Copy ─► Approval queue ─► Report
                    asks you      audience · competitors · leads                     you approve       what to try next
```

| Agent | Tier | Does |
| --- | --- | --- |
| Strategist (intake) | fast | Checks your profile; asks missing questions once, together |
| Audience Researcher | fast | Buyers' pains, desires, objections and exact words |
| Competitor Analyst | fast | Competing offers, prices, angles, and gaps to own |
| Lead Finder | fast | Creators, affiliates, communities, partners (public info only) |
| Scraper | (tool) | Polite page reading for the research agents; respects robots.txt |
| Strategist | smart | Positioning, offer, angles, launch plan, KPIs |
| Copywriter | smart | Ads, video hooks, emails, sales page outline |
| Program Manager | smart | Runs the team, writes your report and "try this next" ideas |

- **Tiers, not models.** Agents ask for "fast" or "smart"; [config/models.yaml](config/models.yaml)
  decides which model that means. **One API key is enough**: every tier uses it.
- **Skills.** Each agent's know-how is a plain-language file in [skills/](skills/)
  ([Agent Skills](https://agentskills.io) format). Edit them to change how agents work.
- **Safety.** Budget caps, an activity log of every step, no personal-data collection,
  robots.txt respected, and nothing goes out without your approval.

## Setup on Windows 11 (PowerShell)

You need Git, Python 3.12 and (later phases) Node.js. If you don't have them:

```powershell
winget install Git.Git
winget install Python.Python.3.12
```

Close and reopen PowerShell, then:

```powershell
cd C:\Projects
git clone https://github.com/StorypulseNC/agent-agency.git
cd agent-agency

py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

If `Activate.ps1` is blocked, run this once, then try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

Each new PowerShell window: `cd C:\Projects\agent-agency` then `.venv\Scripts\Activate.ps1`.

## First run (free, no keys)

```powershell
agency run products\example-program.yaml --mock
```

Mock mode uses example data so you can see the whole flow at no cost.

## Real runs

1. **Add keys:** `agency setup` (saved to `.env`, which never goes to GitHub). One AI key
   is enough: DeepSeek (cheapest), Anthropic, OpenAI or OpenRouter. A search key
   (Tavily or Brave) lets the research agents read the live web; without it they use
   model knowledge and mark results low-confidence.
2. **Check:** `agency check` shows which model each tier uses, search status and spend.
3. **Describe your product:** `agency new-product my-program`, then fill in
   `products\my-program.yaml`.
4. **Run:** `agency run products\my-program.yaml`
5. **Review:** open `runs\<run>\launch-kit.md`, then:

```powershell
agency queue list                     # drafts waiting for you
agency queue show 4                   # one draft in full
agency queue approve 4
agency queue reject 5 --note "too salesy"   # notes teach the agents
agency queue approve-all              # the "approve launch kit" button
```

## Commands

| Command | What it does |
| --- | --- |
| `agency setup` | Add API keys |
| `agency check` | Model routing, search status, spend |
| `agency new-product NAME` | New product profile from the template |
| `agency run PRODUCT [--mock] [--no-questions]` | Run the team |
| `agency queue list / show / approve / reject / approve-all` | Approval queue |
| `agency skills` | List agent skills |

## Costs

Budget caps live in [config/settings.yaml](config/settings.yaml): $150/month and $5 per
run by default. Calls stop when a cap is reached. With DeepSeek for the fast tier, a
run typically costs cents; strong models for the smart tier cost more. `agency check`
shows this month's spend.

## Project layout

```
agency/          Python code (router, agents, pipeline, CLI)
skills/          Agent know-how (SKILL.md files) — edit these to change behavior
config/          models.yaml (tiers) and settings.yaml (budget, search, scraping)
products/        Product profiles (one YAML per product)
runs/            Output of each run (gitignored)
data/            Approval queue, knowledge base, spend, activity log (gitignored)
tests/           Offline tests: `pytest`
CLAUDE.md        Handoff notes for Claude Code sessions
```

## Roadmap

1. **Phase 1, research and creative** ← here
2. **Phase 2, creative studio and selling:** images, video (Remotion + open models),
   landing pages, email marketing, sales chat, web dashboard with the approval queue
3. **Phase 3, paid ads and safety:** ad platforms, analytics, Campaign Reviewer
   (scale / improve / terminate), Budget Guard, Compliance Checker, Red Team
4. **Phase 4, self-improvement:** Performance Coach and Skill Librarian improve the
   skills from real results; offer optimizer; after-sale agents

The full plan: see the project plan doc (linked in CLAUDE.md).
