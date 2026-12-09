# Agent Agency

A team of 26 AI agents that researches, plans, creates and sells for anything you
build. You add a product; the agents research buyers, competitors and leads, build a
strategy, and create ads, images, videos, a landing page with an AI sales chat,
emails, a social calendar and lead outreach. Everything waits for your approval.
After launch, the Campaign Reviewer judges results, and the Performance Coach
improves the agents from your feedback.

**Works with no API key** in free test mode. Add one key when you're ready.

## Quick start (Windows 11, PowerShell)

```powershell
cd $HOME
git clone https://github.com/StorypulseNC/agent-agency.git
cd agent-agency
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
agency serve
```

Open **http://localhost:8000**. The home screen is a moving map of your agency: pick
**Products** on the left (or click the node), then **New product** to add one step by
step, then **Test launch (free)**. Review everything under **Approvals**.

- If `Activate.ps1` is blocked: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again.
- Every new PowerShell window: `cd $HOME\agent-agency` then `.venv\Scripts\Activate.ps1`.
- To update later: `git pull` then `pip install -e ".[dev]"`.

## Going live

1. **Add an AI key:** `agency setup`. One key is enough. DeepSeek is cheapest;
   Anthropic or OpenAI give stronger strategy and copy. Optional: a Tavily or Brave
   key so research reads the live web, and an OpenAI key for real ad images.
2. **Add your product** in the dashboard (Products → Add a product), including real
   proof only.
3. **Run launch** (the button without "test"). Approve the launch kit.
4. **Publish** what you approved: the landing page, ads (Runs → `agency ads export`),
   emails and posts. Every item has its own tracking link.
5. **Import results** weekly (Results page, CSV from your ad platform or a sheet) and
   click **Run Campaign Reviewer**.
6. **Run the coach** now and then (Coach page). Approve skill updates you like; undo any.

## Product photos and videos

Open a product in the dashboard and upload photos or short videos, each with a
caption saying what it shows. The agents use them: ad images are built from your real
photos with the headline on a brand band, video scenes show your photos and clips,
and the landing page puts your best photo at the top with a gallery below. From
PowerShell: `agency media add products\my-program.yaml cover.jpg --caption "the workbook"`.
Files are stored in `media/` (kept out of git by default because they can be large).

## The team

| Phase | Agents |
| --- | --- |
| Research | Strategist (intake), Audience Researcher, Competitor Analyst, Lead Finder, Scraper (tool) |
| Strategy and copy | Strategist, Copywriter, Program Manager |
| Studio | Creative Director (images), Video Producer (Remotion videos), Landing Page Builder, Email Marketer, Social Media Manager |
| Selling | Sales Chat Agent (on the landing page; always says it's an AI), Lead Qualifier, Follow-up Agent, DM & Comment Responder |
| Safety | Compliance Checker (rules + agent), Budget Guard (spend caps), Red Team (attacks the sales chat) |
| Results | Campaign Reviewer (scale / improve / stop + "try this next"), analytics |
| Improvement | Performance Coach, Skill Librarian (history and undo) |
| Growth | Offer Optimizer, SEO/Content Writer, Onboarding Coach, Support Agent, Testimonial Collector, Affiliate Recruiter |

## How it's built

- **Tiers, not models.** Agents ask for "fast" or "smart"; [config/models.yaml](config/models.yaml)
  picks the model. **One key runs everything**; more keys = cheaper bulk work.
- **Skills.** Each agent's know-how is a plain-English file in [skills/](skills/)
  ([Agent Skills](https://agentskills.io) format). The coach improves these; you can edit them.
- **Brand file.** [brand/DESIGN.md](brand/DESIGN.md) sets colors and fonts for the landing
  page, images and videos.
- **Safety.** Monthly and per-run AI caps, an ad-spend cap, an activity log, robots.txt
  respected, no personal data collected, compliance checks on every draft, AI disclosure
  in chat, a chat rate limit, and nothing published without approval. The only automatic
  action: pausing a clearly losing ad (turn off with `auto_pause_losers: false`).

## Commands

| Command | What it does |
| --- | --- |
| `agency serve` | Web dashboard at http://localhost:8000 |
| `agency setup` / `agency check` | Add keys / see routing, search, spend |
| `agency new-product NAME` | New product file from the template |
| `agency run PRODUCT [--mock]` | Full launch: research → strategy → copy → studio → compliance → approvals |
| `agency queue list / show / approve / reject / approve-all` | Approvals |
| `agency images RUN` | Generate images for approved concepts |
| `agency video RUN` | Render branded MP4 video ads (needs Node.js; see below) |
| `agency ads export RUN` | Approved ads with tracking links as CSV |
| `agency metrics template` / `import FILE --product SLUG` | Results in |
| `agency review PRODUCT` | Campaign Reviewer |
| `agency reply PRODUCT COMMENTS.txt` | Draft replies to comments and DMs |
| `agency redteam PRODUCT` | Attack-test the sales chat |
| `agency grow PRODUCT` | Growth agents |
| `agency coach [--agent NAME]` / `coach apply ID` | Performance Coach |
| `agency skills` / `skills history NAME` / `skills undo NAME` | Skill Librarian |
| `agency media add / list / remove PRODUCT ...` | Product photos and videos |

Add `--mock` to any command that uses AI for a free test.

## Video ads

Videos are built with [Remotion](https://www.remotion.dev/) in [studio/](studio/). One-time setup:

```powershell
winget install OpenJS.NodeJS.LTS
cd studio
npm install
cd ..
```

Then `agency video RUN_ID`. Preview and tweak the template with `npm run studio` inside
`studio`. Remotion is free for individuals and small companies; check its license if
your company grows.

## Hosting (always on)

The included [Dockerfile](Dockerfile) runs the dashboard on any host that runs
containers (Railway, Render, Fly.io or a small VPS, typically $5 to $20 a month). Set
your keys and **`DASHBOARD_PASSWORD`** in the host's environment settings, and keep
`data/` and `runs/` on a persistent volume. To turn on weekly automatic reviews and
coaching, set `schedule.enabled: true` in [config/settings.yaml](config/settings.yaml).

## Not connected yet (needs your accounts)

These are built to export and hand off today, and can be connected later:
posting ads directly to Meta/TikTok/Google, sending email through your email tool,
pulling sales from Stripe automatically, and AI footage from hosted open video models.
The tracking links, CSV export and results import already work with all of them.

## Project layout

```
agency/            Python code (agents, pipeline, router, dashboard, reviewer, coach)
skills/            Agent know-how (SKILL.md files) + skill history
brand/DESIGN.md    Colors, fonts and brand notes
config/            models.yaml (tiers) and settings.yaml (budgets, review rules, schedule)
products/          One YAML per product
studio/            Remotion video template
runs/, data/       Output, approvals, results, spend, chats (not in git)
tests/             Offline tests: pytest
CLAUDE.md          Handoff notes for Claude Code sessions
```
