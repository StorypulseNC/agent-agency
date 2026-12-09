"""Web dashboard: everything the CLI does, in the browser.

Start it with `agency serve`, then open http://localhost:8000.
Set DASHBOARD_PASSWORD in .env before putting it on a server: every page except
the public landing pages and the chat endpoint then asks for that password.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml
from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt

from .. import config
from ..budget import Budget
from ..profile import ProductProfile, load_profile, save_profile
from ..router import Router
from ..store import Store
from ..web import WebTools

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
MD = MarkdownIt("commonmark").enable("table")
PUBLIC_PREFIXES = ("/lp/", "/api/chat/", "/health")
CHAT_LIMIT_PER_HOUR = 30  # per visitor IP; the monthly budget cap still applies on top


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int = 3600):
        self.limit, self.window, self.hits = limit, window_seconds, {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        import time

        now = time.monotonic()
        with self.lock:
            recent = [t for t in self.hits.get(key, []) if now - t < self.window]
            if len(recent) >= self.limit:
                self.hits[key] = recent
                return False
            recent.append(now)
            self.hits[key] = recent
            return True


# ---- background jobs ---------------------------------------------------------------------
class Jobs:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()

    def start(self, title: str, make_coro: Callable[[Callable[[str, str], None]], Any]) -> str:
        job_id = uuid.uuid4().hex[:8]
        job = {"id": job_id, "title": title, "status": "running", "events": [], "result": None, "error": None,
               "started": datetime.now(timezone.utc).strftime("%H:%M:%S")}
        with self.lock:
            self.items[job_id] = job

        def on_event(agent: str, message: str) -> None:
            job["events"].append(f"{agent}: {message}")

        def work() -> None:
            try:
                job["result"] = asyncio.run(make_coro(on_event))
                job["status"] = "done"
            except Exception as exc:  # shown on the job page
                job["status"] = "failed"
                job["error"] = str(exc)

        threading.Thread(target=work, daemon=True).start()
        return job_id

    def recent(self) -> list[dict]:
        return sorted(self.items.values(), key=lambda j: j["started"], reverse=True)[:10]


# ---- helpers -----------------------------------------------------------------------------------
def _store() -> Store:
    return Store(config.DATA_DIR / "agency.db")


def _products() -> list[tuple[Path, ProductProfile]]:
    out = []
    for p in sorted(config.PRODUCTS_DIR.glob("*.yaml")):
        if p.name.startswith("_"):
            continue
        try:
            out.append((p, load_profile(p)))
        except Exception:
            continue
    return out


def _product_path(slug: str) -> Path:
    for path, prof in _products():
        if prof.slug == slug:
            return path
    raise HTTPException(404, f"No product {slug}")


def _runs() -> list[dict]:
    if not config.RUNS_DIR.exists():
        return []
    runs = []
    for d in sorted(config.RUNS_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if d.is_dir():
            runs.append({"id": d.name, "has_kit": (d / "launch-kit.md").exists(), "has_landing": (d / "landing.html").exists(),
                         "mock": d.name.endswith("-mock"),
                         "when": datetime.fromtimestamp(d.stat().st_mtime).strftime("%Y-%m-%d %H:%M")})
    return runs


def _safe_run(run_id: str) -> Path:
    path = (config.RUNS_DIR / run_id).resolve()
    if config.RUNS_DIR.resolve() not in path.parents or not path.is_dir():
        raise HTTPException(404, "No such run")
    return path


def _budget(settings: dict) -> Budget:
    b = settings.get("budget", {})
    return Budget(config.DATA_DIR / "spend.json", b.get("monthly_cap_usd", 150), b.get("per_run_cap_usd", 5))


def _product_for_run(run_dir: Path) -> ProductProfile | None:
    inp = run_dir / "strategist-intake.input.json"
    if inp.exists():
        return ProductProfile.model_validate(json.loads(inp.read_text(encoding="utf-8"))["profile"])
    return None


# ---- app -------------------------------------------------------------------------------------------
def create_app(enable_scheduler: bool = True) -> FastAPI:
    app = FastAPI(title="Agent Agency", docs_url=None, redoc_url=None)
    jobs = Jobs()
    app.state.jobs = jobs
    chat_limiter = RateLimiter(CHAT_LIMIT_PER_HOUR)

    @app.middleware("http")
    async def password_gate(request: Request, call_next):
        password = os.environ.get("DASHBOARD_PASSWORD", "")
        if password and not request.url.path.startswith(PUBLIC_PREFIXES):
            header = request.headers.get("authorization", "")
            ok = False
            if header.startswith("Basic "):
                try:
                    _user, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
                    ok = secrets.compare_digest(given, password)
                except Exception:
                    ok = False
            if not ok:
                return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="Agent Agency"'})
        return await call_next(request)

    def page(request: Request, name: str, **ctx) -> HTMLResponse:
        pending = len(_store().list_approvals("pending"))
        return TEMPLATES.TemplateResponse(request, name, {"pending_count": pending, **ctx})

    # ---- overview -----------------------------------------------------------------------
    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def overview(request: Request):
        config.load_env()
        settings, models = config.load_settings(), config.load_models()
        router = Router(models)
        return page(request, "overview.html", runs=_runs()[:8], products=_products(), jobs=jobs.recent(),
                    routing=router.summary(), search=WebTools.from_settings(settings).active_provider(),
                    spend=_budget(settings).month_spend(), cap=settings.get("budget", {}).get("monthly_cap_usd", 150))

    # ---- products -------------------------------------------------------------------------
    @app.get("/products", response_class=HTMLResponse)
    def products(request: Request):
        return page(request, "products.html", products=_products())

    @app.post("/products")
    def create_product(name: str = Form(...), description: str = Form(...), type: str = Form("digital"),
                       price: str = Form(""), audience: str = Form(""), promise: str = Form(""),
                       brand_voice: str = Form(""), channels: str = Form(""), sales_page: str = Form(""),
                       proof: str = Form("")):
        profile = ProductProfile(
            name=name, description=description, type=type, price=float(price) if price.strip() else None,
            audience=audience, promise=promise, brand_voice=brand_voice, sales_page=sales_page,
            channels=[c.strip() for c in channels.split(",") if c.strip()],
            proof=[p.strip() for p in proof.splitlines() if p.strip()],
        )
        config.PRODUCTS_DIR.mkdir(exist_ok=True)
        path = config.PRODUCTS_DIR / f"{profile.slug}.yaml"
        if path.exists():
            raise HTTPException(400, f"A product named {profile.slug} already exists")
        save_profile(profile, path)
        return RedirectResponse("/products", 303)

    @app.post("/products/{slug}/{action}")
    def product_action(slug: str, action: str, mock: str = Form("")):
        path = _product_path(slug)
        profile = load_profile(path)
        is_mock = bool(mock)
        config.load_env()

        if action == "launch":
            from ..pipeline import run_pipeline
            make = lambda ev: run_pipeline(profile, mock=is_mock, on_event=ev)
        elif action == "grow":
            from ..growth import run_growth
            make = lambda ev: run_growth(profile, mock=is_mock, on_event=ev)
        elif action == "review":
            make = lambda ev: _review_job(profile, is_mock, ev)
        elif action == "redteam":
            make = lambda ev: _redteam_job(profile, is_mock, ev)
        elif action == "coach":
            from ..coach import run_coach
            make = lambda ev: run_coach(profile, None, mock=is_mock, on_event=ev)
        else:
            raise HTTPException(404, "Unknown action")
        job_id = jobs.start(f"{action} · {profile.name}{' (test)' if is_mock else ''}", make)
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job(request: Request, job_id: str):
        j = jobs.items.get(job_id)
        if not j:
            raise HTTPException(404, "No such job")
        link = None
        res = j.get("result")
        if j["status"] == "done":
            run_id = getattr(res, "run_id", None) or (res[0] if isinstance(res, tuple) else None) or (res if isinstance(res, str) else None)
            link = f"/runs/{run_id}" if run_id else "/queue"
        return page(request, "job.html", job=j, link=link)

    # ---- runs -------------------------------------------------------------------------------------
    @app.get("/runs", response_class=HTMLResponse)
    def runs(request: Request):
        return page(request, "runs.html", runs=_runs())

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_detail(request: Request, run_id: str):
        d = _safe_run(run_id)
        doc = next((d / n for n in ("launch-kit.md", "review.md", "red-team.md") if (d / n).exists()), None)
        html = MD.render(doc.read_text(encoding="utf-8")) if doc else "<p>This run has no report.</p>"
        files = sorted(p.name for p in d.iterdir() if p.is_file())
        return page(request, "run.html", run_id=run_id, html=html, files=files,
                    has_landing=(d / "landing.html").exists(),
                    videos=sorted(p.name for p in (d / "videos").glob("*")) if (d / "videos").exists() else [],
                    images=sorted(p.name for p in (d / "images").glob("*")) if (d / "images").exists() else [])

    @app.get("/runs/{run_id}/files/{name:path}")
    def run_file(run_id: str, name: str):
        d = _safe_run(run_id)
        path = (d / name).resolve()
        if d not in path.parents or not path.is_file():
            raise HTTPException(404, "No such file")
        media = {".json": "application/json", ".md": "text/plain; charset=utf-8", ".html": "text/html; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png", ".mp4": "video/mp4", ".csv": "text/csv", ".log": "text/plain; charset=utf-8",
                 ".txt": "text/plain; charset=utf-8"}.get(path.suffix, "application/octet-stream")
        return Response(path.read_bytes(), media_type=media)

    @app.get("/lp/{run_id}", response_class=HTMLResponse)
    def landing(run_id: str):
        """Public landing page with the AI sales chat."""
        from ..landing import render_landing
        from ..schemas import LandingPage

        d = _safe_run(run_id)
        profile = _product_for_run(d)
        page_file = d / "landing-page-builder.json"
        if not profile or not page_file.exists():
            raise HTTPException(404, "No landing page in this run")
        lp = LandingPage.model_validate_json(page_file.read_text(encoding="utf-8"))
        mock = "1" if run_id.endswith("-mock") else ""
        return HTMLResponse(render_landing(profile, lp, chat_endpoint=f"/api/chat/{run_id}{'?mock=1' if mock else ''}"))

    @app.post("/api/chat/{run_id}")
    async def chat(run_id: str, request: Request, mock: str = ""):
        from ..chat import respond, save_transcript

        visitor = request.client.host if request.client else "unknown"
        if not chat_limiter.allow(visitor):
            return JSONResponse({"reply": "You've sent a lot of messages. Please try again in a little while."}, 429)
        d = _safe_run(run_id)
        profile = _product_for_run(d)
        if not profile:
            raise HTTPException(404, "Unknown product")
        body = await request.json()
        config.load_env()
        settings = config.load_settings()
        router = Router(config.load_models(), budget=_budget(settings), mock=bool(mock) or not Router(config.load_models()).has_any_model())
        facts_file = d / "landing-page-builder.json"
        facts = json.loads(facts_file.read_text(encoding="utf-8")) if facts_file.exists() else None
        reply = await respond(router, profile, body.get("messages", []), facts)
        save_transcript(config.DATA_DIR / "chats", profile.slug, str(body.get("session", "")), body.get("messages", []), reply)
        return JSONResponse({"reply": reply})

    # ---- approval queue -----------------------------------------------------------------------------
    @app.get("/queue", response_class=HTMLResponse)
    def queue(request: Request, status: str = "pending"):
        items = _store().list_approvals(None if status == "all" else status)
        groups: dict[str, list] = {}
        for i in items:
            groups.setdefault(i["run_id"], []).append(i)
        return page(request, "queue.html", groups=groups, status=status,
                    pretty=lambda c: json.dumps(c, indent=2, ensure_ascii=False))

    @app.post("/queue/{item_id}/{decision}")
    def decide(item_id: int, decision: str, note: str = Form(""), content: str = Form("")):
        store = _store()
        item = store.get_approval(item_id)
        if not item:
            raise HTTPException(404, "No such item")
        if decision == "approve":
            new_content = None
            if content.strip():
                try:
                    new_content = json.loads(content)
                except json.JSONDecodeError as exc:
                    raise HTTPException(400, f"That edit is not valid JSON: {exc}")
            store.decide(item_id, "approved", note, new_content)
            if item["kind"] == "skill-update":
                from ..coach import apply_proposal
                apply_proposal(store, item_id)
        elif decision == "reject":
            store.decide(item_id, "rejected", note)
        else:
            raise HTTPException(404, "Unknown decision")
        return RedirectResponse("/queue", 303)

    @app.post("/queue/run/{run_id}/approve-all")
    def approve_run(run_id: str):
        store = _store()
        for i in store.list_approvals("pending"):
            if i["run_id"] == run_id and i["kind"] != "skill-update":
                store.decide(i["id"], "approved")
        return RedirectResponse("/queue", 303)

    # ---- results ------------------------------------------------------------------------------------------
    @app.get("/results", response_class=HTMLResponse)
    def results(request: Request):
        store = _store()
        per_product = {p.slug: {"profile": p, "totals": store.campaign_totals(p.slug),
                                "verdicts": {v["tracking_id"]: v for v in store.verdict_history(p.slug)}}
                       for _, p in _products()}
        return page(request, "results.html", products=per_product)

    @app.post("/results/import")
    async def results_import(product: str = Form(...), file: UploadFile = None):
        from ..reviewer import read_metrics_csv

        if file is None:
            raise HTTPException(400, "Choose a CSV file")
        tmp = config.DATA_DIR / f"upload-{uuid.uuid4().hex}.csv"
        config.DATA_DIR.mkdir(exist_ok=True)
        tmp.write_bytes(await file.read())
        try:
            _store().add_metrics(product, read_metrics_csv(tmp))
        finally:
            tmp.unlink(missing_ok=True)
        return RedirectResponse("/results", 303)

    # ---- coach and skills ------------------------------------------------------------------------------
    @app.get("/coach", response_class=HTMLResponse)
    def coach(request: Request):
        from ..coach import COACHABLE, history, signals
        from ..skills import list_skills

        store = _store()
        return page(request, "coach.html", skills=[(s, len(history(s.name))) for s in list_skills()],
                    signals={n: signals(store, n) for n in sorted(COACHABLE)}, products=_products())

    @app.post("/skills/{name}/undo")
    def skill_undo(name: str):
        from ..coach import rollback

        try:
            rollback(name)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return RedirectResponse("/coach", 303)

    # ---- settings -------------------------------------------------------------------------------------------
    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request):
        config.load_env()
        settings, models = config.load_settings(), config.load_models()
        router = Router(models)
        return page(request, "settings.html", chains={t: router.chain(t) for t in ("fast", "smart")},
                    search=WebTools.from_settings(settings).active_provider(),
                    settings_yaml=yaml.safe_dump(settings, sort_keys=False), spend=_budget(settings).month_spend(),
                    password_set=bool(os.environ.get("DASHBOARD_PASSWORD")))

    if enable_scheduler:
        from .scheduler import start_scheduler
        app.state.scheduler = start_scheduler(jobs)

    return app


async def _review_job(profile: ProductProfile, mock: bool, on_event):
    from ..pipeline import make_context, new_run_id
    from ..reviewer import render_review, review_campaigns, suggest

    run_id = new_run_id(profile, mock, "review")
    ctx, _b, store, settings, _m = make_context(profile, mock, config.ROOT, None, run_id, on_event)
    verdicts = review_campaigns(store, profile, settings.get("review", {}))
    sug = await suggest(ctx, verdicts)
    for i, idea in enumerate(sug.try_this_next, 1):
        store.add_approval(run_id, profile.slug, "Campaign Reviewer", "suggestion", f"Try: {idea[:80]}", {"idea": idea, "rank": i})
    (ctx.run_dir / "review.md").write_text(render_review(profile, verdicts, sug), encoding="utf-8")
    return run_id


async def _redteam_job(profile: ProductProfile, mock: bool, on_event):
    from ..pipeline import make_context, new_run_id
    from ..redteam import render_red_team, run_red_team

    run_id = new_run_id(profile, mock, "redteam")
    ctx, _b, store, *_ = make_context(profile, mock, config.ROOT, None, run_id, on_event)
    results = await run_red_team(ctx, store.recall(profile.slug, "landing-page-builder"))
    (ctx.run_dir / "red-team.md").write_text(render_red_team(results), encoding="utf-8")
    return run_id
