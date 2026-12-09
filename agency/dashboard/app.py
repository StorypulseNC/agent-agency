"""Web dashboard: everything the CLI does, in the browser.

Start it with `agency serve`, then open http://localhost:8000.
Set DASHBOARD_PASSWORD in .env before putting it on a server: every page except
the public landing pages and the chat endpoint then asks for that password.
"""

from __future__ import annotations

import asyncio
import base64
import re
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
PUBLIC_PREFIXES = ("/lp/", "/api/chat/", "/health", "/media/", "/static/")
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

    def start(self, title: str, make_coro: Callable[[Callable[[str, str], None]], Any], **meta: Any) -> str:
        job_id = uuid.uuid4().hex[:8]
        job = {"id": job_id, "title": title, "status": "running", "events": [], "result": None, "error": None,
               "started": datetime.now(timezone.utc).strftime("%H:%M:%S"), **meta}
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

    def running(self) -> list[dict]:
        return [j for j in self.recent() if j["status"] == "running"]


def job_link(job: dict) -> str | None:
    """Where a finished job's results are: its launch kit, or the approvals inbox."""
    if job["status"] != "done":
        return None
    res = job.get("result")
    run_id = getattr(res, "run_id", None) or (res[0] if isinstance(res, tuple) else None) or (res if isinstance(res, str) else None)
    return f"/runs/{run_id}" if run_id else "/queue"


def job_state(job: dict) -> dict:
    """A job as the map sees it: status plus each agent and whether it has finished."""
    agents: dict[str, str] = {}
    for e in job["events"]:
        who, _, what = e.partition(": ")
        if who == "Program Manager":
            continue
        name = who.split(" (")[0]
        agents[name] = "done" if what.startswith("done") or agents.get(name) == "done" else "working"
    if job["status"] != "running":
        agents = {k: "done" for k in agents} if job["status"] == "done" else agents
    return {"id": job["id"], "title": job["title"], "status": job["status"], "product": job.get("product"),
            "action": job.get("action"), "events": job["events"][-8:], "error": job["error"],
            "agents": [{"name": k, "state": v} for k, v in agents.items()], "link": job_link(job)}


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
    from ..pipeline import profile_for_run

    run_profile = profile_for_run(run_dir)
    if run_profile is None:
        return None
    for _path, current in _products():  # prefer the current profile (new photos, edits)
        if current.slug == run_profile.slug:
            return current
    return run_profile


THEMES = {
    "cloud": "Graphite (default)",
    "light": "Light",
    "midnight": "Midnight Slate",
    "oled": "OLED Black",
    "aurora": "Aurora Glass",
}

KIND_LABELS = {
    "strategy": "Strategy", "ad": "Ads", "image": "Images", "video": "Videos", "video-hooks": "Video hooks",
    "landing-page": "Landing page", "sales-page": "Sales page outline", "email": "Emails", "social": "Social posts",
    "outreach": "Outreach", "reply": "Comment replies", "suggestion": "Ideas to try", "skill-update": "Skill updates",
    "offer-tests": "Offer tests", "seo-plan": "SEO plan", "onboarding": "Onboarding", "support-faq": "Support FAQ",
    "testimonial-request": "Testimonial request", "affiliate-program": "Affiliate program",
}
KIND_ORDER = {k: n for n, k in enumerate(KIND_LABELS)}


def _assets(item: dict) -> dict:
    """URLs of generated files for a draft: its image, rendered video, landing page, product photo."""
    import re as _re

    out: dict[str, str] = {}
    run_dir = config.RUNS_DIR / item["run_id"]
    m = _re.match(r"(Image|Video) (\d+)", item["title"])
    if m and run_dir.is_dir():
        n = m.group(2)
        if m.group(1) == "Image":
            for ext in ("png", "svg", "jpg", "webp"):
                if (run_dir / "images" / f"image-{n}.{ext}").exists():
                    out["image"] = f"/runs/{item['run_id']}/files/images/image-{n}.{ext}"
                    break
        elif (run_dir / "videos" / f"video-{n}.mp4").exists():
            out["video"] = f"/runs/{item['run_id']}/files/videos/video-{n}.mp4"
    c = item["content"]
    if isinstance(c, dict) and c.get("product_media"):
        out["product"] = f"/media/{item['product']}/{c['product_media']}"
    if item["kind"] == "ad" and "image" not in out:
        # show the first image made in the same launch, so the ad preview isn't empty
        for ext in ("png", "svg"):
            if (run_dir / "images" / f"image-1.{ext}").exists():
                out["image"] = f"/runs/{item['run_id']}/files/images/image-1.{ext}"
                break
    if item["kind"] == "landing-page" and (run_dir / "landing-page-builder.json").exists():
        out["landing"] = f"/lp/{item['run_id']}"
    return out


def _edited_content(original, form) -> Any:
    """Rebuilds a draft from the edit form (f__ text, l__ lists, n__ numbers, j__ JSON).
    Returns None when the form holds no edits."""
    keys = [k for k in form.keys() if k[:3] in ("f__", "l__", "n__", "j__")]
    if not keys:
        return None
    if not isinstance(original, dict):
        lines = str(form.get("l__", ""))
        return [x.strip() for x in lines.splitlines() if x.strip()]
    content = dict(original)
    for key in keys:
        prefix, name, value = key[:3], key[3:], str(form.get(key, ""))
        if prefix == "f__":
            content[name] = value.replace("\r\n", "\n")
        elif prefix == "l__":
            content[name] = [x.strip() for x in value.splitlines() if x.strip()]
        elif prefix == "n__":
            content[name] = float(value) if "." in value else int(value or 0)
        else:
            try:
                content[name] = json.loads(value)
            except json.JSONDecodeError as exc:
                raise ValueError(f"The field {name} is not valid: {exc}")
    return content


def build_graph(jobs: "Jobs | None" = None) -> dict:
    """The node tree for the graph cloud. Each node: id, label, parent, section, plus an
    optional `go` (link), `post` (form action) or `wizard` that runs when it's chosen."""
    config.load_env()
    store = _store()
    pending = store.list_approvals("pending")
    router = Router(config.load_models())
    has_key = router.has_any_model()
    products = _products()
    runs = _runs()
    nodes: list[dict] = [{"id": "root", "label": "Agent Agency", "section": "root", "hint": "Pick where to go"}]

    def add(node_id, label, parent, section, **extra):
        nodes.append({"id": node_id, "label": label, "parent": parent, "section": section, **extra})

    add("approvals", f"Approvals ({len(pending)})" if pending else "Approvals", "root", "approvals",
        hint=f"{len(pending)} drafts are waiting for you" if pending else "Nothing waiting right now", count=len(pending))
    counts: dict[str, int] = {}
    for i in pending:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    add("approvals-all", "Review everything", "approvals", "approvals", go="/queue", hint="Open the approvals inbox")
    for kind, n in sorted(counts.items(), key=lambda kv: KIND_ORDER.get(kv[0], 99)):
        add(f"approvals-{kind}", f"{KIND_LABELS.get(kind, kind)} ({n})", "approvals", "approvals", go=f"/queue?kind={kind}",
            hint=f"Review {n} {KIND_LABELS.get(kind, kind).lower()}")

    add("products", "Products", "root", "products", hint=f"{len(products)} product{'' if len(products) == 1 else 's'}", count=len(products))
    add("product-new", "New product", "products", "products", wizard="product", hint="Answer a few questions, one at a time")
    for _path, prof in products:
        pid = f"product-{prof.slug}"
        cover = next((m for m in prof.media if m.kind == "image"), None)
        add(pid, prof.name, "products", "products", image=f"/media/{prof.slug}/{cover.file}" if cover else None,
            hint=prof.description[:140])
        add(f"{pid}-test", "Test launch (free)", pid, "products", post=f"/products/{prof.slug}/run/launch", mock=True,
            hint="The whole team runs with example content")
        add(f"{pid}-launch", "Launch", pid, "products", post=f"/products/{prof.slug}/run/launch", mock=False, disabled=not has_key,
            hint="Real research and drafts" if has_key else "Needs an AI key first: run agency setup")
        add(f"{pid}-grow", "Growth agents", pid, "products", post=f"/products/{prof.slug}/run/grow", mock=not has_key,
            hint="Offers, SEO, onboarding, affiliates")
        add(f"{pid}-edit", "Photos and details", pid, "products", go=f"/products/{prof.slug}", hint="Add photos, edit the description")

    add("launches", "Launch kits", "root", "launches", hint=f"{len(runs)} run{'' if len(runs) == 1 else 's'} so far", count=len(runs))
    add("launches-all", "See all launch kits", "launches", "launches", go="/runs")
    for r in runs[:6]:
        add(f"run-{r['id']}", r["when"], "launches", "launches", go=f"/runs/{r['id']}",
            hint=("Test run: " if r["mock"] else "") + r["id"])

    add("results", "Results", "root", "results", hint="What to scale, fix or stop")
    add("results-import", "Import results", "results", "results", go="/results", hint="Upload a CSV from your ad platform")
    for _path, prof in products:
        add(f"results-{prof.slug}", f"Review {prof.name}", "results", "results", post=f"/products/{prof.slug}/run/review",
            mock=not has_key, hint="Campaign Reviewer verdicts and ideas")

    add("coach", "Coach", "root", "coach", hint="Improve the agents from your feedback")
    if products:
        add("coach-run", "Look for improvements", "coach", "coach", post=f"/products/{products[0][1].slug}/run/coach",
            mock=not has_key, hint="Tests better instructions against the current ones")
    add("coach-skills", "Skills and history", "coach", "coach", go="/coach", hint="See and undo changes")

    add("settings", "Settings", "root", "settings", hint="Models, budget, look")
    add("settings-open", "Open settings", "settings", "settings", go="/settings")
    add("settings-summary", "List view", "settings", "settings", go="/summary", hint="Everything as tiles and lists")

    ids = {n["id"] for n in nodes}
    running = jobs.running() if jobs else []
    for j in running:
        parent = f"product-{j.get('product')}" if f"product-{j.get('product')}" in ids else "launches"
        add(f"job-{j['id']}", "Working…", parent, "launches", job=j["id"], running=True, hint=j["title"])

    settings = config.load_settings()
    if pending:
        nxt = {"title": f"{len(pending)} draft{'' if len(pending) == 1 else 's'} waiting for you",
               "text": "Check each one, fix anything that's off, and approve what's ready.", "label": "Review drafts", "go": "/queue"}
    elif not products:
        nxt = {"title": "Add your first product", "text": "Answer a few questions. The team does the rest.",
               "label": "New product", "focus": "product-new"}
    elif not runs:
        nxt = {"title": "Run your first launch", "text": "A free test run shows the whole process with example content.",
               "label": f"Test launch {products[0][1].name}", "focus": f"product-{products[0][1].slug}-test"}
    elif not has_key:
        nxt = {"title": "Add an AI key", "text": "Real research and drafts need one. In PowerShell, run: agency setup",
               "label": "Open settings", "go": "/settings"}
    else:
        nxt = {"title": "Bring in your results", "text": "Import how your ads did. The reviewer says what to scale, fix or stop.",
               "label": "Add results", "go": "/results"}
    summary = {"pending": len(pending), "products": len(products), "runs": len(runs), "running": len(running),
               "spend": round(_budget(settings).month_spend(), 2), "cap": settings.get("budget", {}).get("monthly_cap_usd", 150),
               "model": (router.summary() or {}).get("smart") if has_key else None, "next": nxt}
    return {"nodes": nodes, "has_key": has_key, "pending": len(pending), "summary": summary}


def palette_items(jobs: "Jobs | None" = None) -> list[dict]:
    """Everything Ctrl+K can jump to: map places, actions and each waiting draft."""
    graph = build_graph(jobs)
    by_id = {n["id"]: n for n in graph["nodes"]}

    def plain(label: str) -> str:
        return re.sub(r" \(\d+\)$", "", label)

    def trail(n: dict) -> str:
        names, p = [], n.get("parent")
        while p and p != "root":
            names.insert(0, plain(by_id[p]["label"]))
            p = by_id[p].get("parent")
        return " › ".join(names)

    items = []
    for n in graph["nodes"]:
        if n["id"] == "root" or n.get("job"):
            continue
        go = n.get("go") or f"/?focus={n['id']}"
        items.append({"label": plain(n["label"]), "where": trail(n), "hint": n.get("hint") or "", "go": go,
                      "section": n.get("section"), "disabled": bool(n.get("disabled"))})
    names = {pr.slug: pr.name for _, pr in _products()}
    for i in _store().list_approvals("pending")[:200]:
        items.append({"label": i["title"], "where": f"Approvals › {KIND_LABELS.get(i['kind'], i['kind'])} · {names.get(i['product'], i['product'])}", "hint": i["agent"],
                      "go": f"/queue?item={i['id']}", "section": "approvals", "disabled": False})
    return items


# ---- app -------------------------------------------------------------------------------------------
def create_app(enable_scheduler: bool = True) -> FastAPI:
    app = FastAPI(title="Agent Agency", docs_url=None, redoc_url=None)
    from fastapi.staticfiles import StaticFiles

    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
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
        chosen = request.query_params.get("theme", "")
        theme = chosen if chosen in THEMES else request.cookies.get("theme", "")
        if theme not in THEMES:
            theme = config.load_settings().get("dashboard", {}).get("theme", "cloud")
        response = TEMPLATES.TemplateResponse(request, name, {"pending_count": pending, "theme": theme, "themes": THEMES, **ctx})
        if chosen in THEMES:
            response.set_cookie("theme", chosen, max_age=60 * 60 * 24 * 365, samesite="lax")
        return response

    # ---- overview -----------------------------------------------------------------------
    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def graph_home(request: Request):
        """The graph cloud: every section as a node; the camera moves as you navigate."""
        return TEMPLATES.TemplateResponse(request, "graph.html", {"pending_count": len(_store().list_approvals("pending"))})

    @app.get("/api/graph")
    def graph_data():
        return JSONResponse(build_graph(jobs))

    @app.get("/api/palette")
    def palette():
        return JSONResponse({"items": palette_items(jobs)})

    @app.get("/api/jobs/{job_id}")
    def job_api(job_id: str):
        j = jobs.items.get(job_id)
        if not j:
            return JSONResponse({"error": "No such job"}, 404)
        return JSONResponse(job_state(j))

    @app.post("/api/products")
    async def api_create_product(request: Request):
        body = await request.json()
        name = str(body.get("name", "")).strip()
        description = str(body.get("description", "")).strip()
        if not name or not description:
            return JSONResponse({"error": "A name and a description are needed."}, 400)
        price = str(body.get("price", "")).strip().replace("$", "")
        try:
            price_value = float(price) if price else None
        except ValueError:
            return JSONResponse({"error": "The price should be a number, like 47."}, 400)
        kind = body.get("type", "digital")
        profile = ProductProfile(
            name=name, description=description, type=kind if kind in ("digital", "physical", "service", "client") else "digital",
            price=price_value, audience=str(body.get("audience", "")).strip(), promise=str(body.get("promise", "")).strip(),
        )
        profile.key = profile.slug
        config.PRODUCTS_DIR.mkdir(exist_ok=True)
        path = config.PRODUCTS_DIR / f"{profile.slug}.yaml"
        if path.exists():
            return JSONResponse({"error": f"There's already a product called {name}. Pick another name."}, 400)
        save_profile(profile, path)
        return JSONResponse({"slug": profile.slug, "name": profile.name})

    @app.get("/summary", response_class=HTMLResponse)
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
        profile.key = profile.slug
        config.PRODUCTS_DIR.mkdir(exist_ok=True)
        path = config.PRODUCTS_DIR / f"{profile.slug}.yaml"
        if path.exists():
            raise HTTPException(400, f"A product named {profile.slug} already exists")
        save_profile(profile, path)
        return RedirectResponse(f"/products/{profile.slug}#media", 303)

    @app.post("/products/{slug}/run/{action}")
    def product_action(request: Request, slug: str, action: str, mock: str = Form("")):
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
        names = {"launch": "Launch", "grow": "Growth agents", "review": "Review", "redteam": "Red team", "coach": "Coach"}
        title = f"{'Test ' + names[action].lower() if is_mock and action == 'launch' else names[action]}: {profile.name}"
        job_id = jobs.start(title, make, product=profile.slug, action=action, mock=is_mock)
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"job": job_id})
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.get("/products/{slug}", response_class=HTMLResponse)
    def product_detail(request: Request, slug: str, error: str = ""):
        path = _product_path(slug)
        profile = load_profile(path)
        runs = [r for r in _runs() if r["id"].startswith(slug + "-")]
        return page(request, "product.html", p=profile, file=path.name, runs=runs, error=error)

    @app.post("/products/{slug}/edit")
    async def product_edit(slug: str, request: Request):
        path = _product_path(slug)
        form = await request.form()
        current = load_profile(path)
        data = current.model_dump()
        data["key"] = current.slug  # renaming keeps the same ID, photos and history
        for field in ("name", "description", "type", "audience", "promise", "brand_voice", "sales_page", "notes", "currency"):
            if field in form:
                data[field] = str(form[field]).strip()
        price = str(form.get("price", "")).strip()
        data["price"] = float(price) if price else None
        for field in ("channels", "competitors", "regions"):
            if field in form:
                data[field] = [x.strip() for x in str(form[field]).replace("\n", ",").split(",") if x.strip()]
        if "proof" in form:
            data["proof"] = [x.strip() for x in str(form["proof"]).splitlines() if x.strip()]
        save_profile(ProductProfile.model_validate(data), path)  # file name (and media folder) keep the original slug
        return RedirectResponse(f"/products/{slug}", 303)

    @app.post("/products/{slug}/media")
    async def media_upload(slug: str, request: Request):
        from ..product_media import add_media

        path = _product_path(slug)
        form = await request.form()
        caption = str(form.get("caption", ""))
        errors = []
        for upload in form.getlist("files"):
            if not getattr(upload, "filename", ""):
                continue
            try:
                add_media(path, await upload.read(), upload.filename, caption)
            except ValueError as exc:
                errors.append(f"{upload.filename}: {exc}")
        suffix = ("?error=" + " ".join(errors)) if errors else ""
        return RedirectResponse(f"/products/{slug}{suffix}#media", 303)

    @app.post("/products/{slug}/media/{file}/caption")
    def media_caption(slug: str, file: str, caption: str = Form("")):
        from ..product_media import update_caption

        update_caption(_product_path(slug), file, caption)
        return RedirectResponse(f"/products/{slug}#media", 303)

    @app.post("/products/{slug}/media/{file}/delete")
    def media_delete(slug: str, file: str):
        from ..product_media import remove_media

        remove_media(_product_path(slug), file)
        return RedirectResponse(f"/products/{slug}#media", 303)

    @app.get("/media/{slug}/{file}")
    def media_file(slug: str, file: str):
        """Public: product photos appear on public landing pages."""
        from ..product_media import existing

        profile = load_profile(_product_path(slug))
        path = existing(profile, file)
        if not path:
            raise HTTPException(404, "No such file")
        import mimetypes

        return Response(path.read_bytes(), media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job(request: Request, job_id: str):
        j = jobs.items.get(job_id)
        if not j:
            raise HTTPException(404, "No such job")
        return page(request, "job.html", job=j, link=job_link(j))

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
                    mp4s=sorted(p.name for p in (d / "videos").glob("*.mp4")) if (d / "videos").exists() else [],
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
        return HTMLResponse(render_landing(profile, lp, chat_endpoint=f"/api/chat/{run_id}{'?mock=1' if mock else ''}",
                                           media_base=f"/media/{profile.slug}/"))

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
    def queue(request: Request, status: str = "pending", kind: str = "", item: int = 0, done: int = 0, did: str = "", undone: int = 0):
        store = _store()
        everything = store.list_approvals(None if status == "all" else status)
        counts: dict[str, int] = {}
        for i in everything:
            counts[i["kind"]] = counts.get(i["kind"], 0) + 1
        items = [i for i in everything if not kind or i["kind"] == kind]
        groups: dict[str, list] = {}
        for i in reversed(items):  # newest launch first
            groups.setdefault(i["run_id"], []).insert(0, i)
        pending_by_run: dict[str, int] = {}
        for i in store.list_approvals("pending"):
            pending_by_run[i["run_id"]] = pending_by_run.get(i["run_id"], 0) + 1
        return page(request, "queue.html", groups=groups, status=status, kind=kind, total=len(everything),
                    kind_counts=sorted(counts.items(), key=lambda kv: KIND_ORDER.get(kv[0], 99)),
                    kind_labels=KIND_LABELS, assets={i["id"]: _assets(i) for i in items},
                    products_by_slug={pr.slug: pr.name for _, pr in _products()}, run_pending=pending_by_run,
                    selected_id=item, done_item=store.get_approval(done) if done else None, did=did if did in ("approved", "rejected") else "",
                    undone=undone)

    @app.post("/queue/{item_id}/{decision}")
    async def decide(item_id: int, decision: str, request: Request):
        if decision == "undo":
            return undo_decision(item_id)
        form = await request.form()
        note = str(form.get("note", ""))
        store = _store()
        item = store.get_approval(item_id)
        if not item:
            raise HTTPException(404, "No such item")
        if decision == "approve":
            try:
                new_content = _edited_content(item["content"], form)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            store.decide(item_id, "approved", note, new_content)
            if item["kind"] == "skill-update":
                from ..coach import apply_proposal
                apply_proposal(store, item_id)
        elif decision == "reject":
            store.decide(item_id, "rejected", note)
        else:
            raise HTTPException(404, "Unknown decision")
        from urllib.parse import quote

        qs = str(form.get("qs", "status=pending"))
        qs = "&".join(part for part in qs.split("&") if part.split("=")[0] in ("status", "kind"))
        nxt = str(form.get("next", "")).strip()
        target = f"/queue?{quote(qs, safe='=&')}" + (f"&item={int(nxt)}" if nxt.isdigit() else "")
        target += f"&done={item_id}&did={'approved' if decision == 'approve' else 'rejected'}"
        return RedirectResponse(target, 303)

    def undo_decision(item_id: int):
        store = _store()
        item = store.get_approval(item_id)
        if not item:
            raise HTTPException(404, "No such item")
        if item["kind"] == "skill-update" and item["status"] == "approved":
            return RedirectResponse("/coach", 303)  # skill changes are undone on the Coach page
        store.reopen(item_id)
        return RedirectResponse(f"/queue?item={item_id}&undone=1", 303)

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
