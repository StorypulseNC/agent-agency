"""Command line: `agency <command>`. Run `agency --help` for the list."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from . import config
from .budget import Budget
from .profile import load_profile
from .router import NoModelAvailable, Router
from .skills import list_skills
from .store import Store
from .web import WebTools

# Windows consoles can default to a legacy encoding; make output safe everywhere.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

app = typer.Typer(help="Agent Agency: AI agents that research, plan and draft your marketing.", no_args_is_help=True)
queue_app = typer.Typer(help="Review drafts waiting for your approval.", no_args_is_help=True)
app.add_typer(queue_app, name="queue")
skills_app = typer.Typer(help="Agent skills: list, history, undo.")
app.add_typer(skills_app, name="skills")
metrics_app = typer.Typer(help="Campaign results.", no_args_is_help=True)
app.add_typer(metrics_app, name="metrics")
ads_app = typer.Typer(help="Export approved ads.", no_args_is_help=True)
app.add_typer(ads_app, name="ads")
coach_app = typer.Typer(help="Performance Coach: improve agents from feedback and results.")
media_app = typer.Typer(help="Your product photos and videos (agents use them in ads, videos and pages).", no_args_is_help=True)
app.add_typer(media_app, name="media")
app.add_typer(coach_app, name="coach")
console = Console()

AI_KEYS = [
    ("DEEPSEEK_API_KEY", "DeepSeek (cheapest; good for most work)"),
    ("ANTHROPIC_API_KEY", "Anthropic / Claude (strong for strategy and copy)"),
    ("OPENAI_API_KEY", "OpenAI"),
    ("OPENROUTER_API_KEY", "OpenRouter (one key, many models)"),
]
SEARCH_KEYS = [
    ("TAVILY_API_KEY", "Tavily web search"),
    ("BRAVE_API_KEY", "Brave web search"),
]


def _store() -> Store:
    return Store(config.DATA_DIR / "agency.db")


def _write_env(updates: dict[str, str]) -> None:
    path = config.ENV_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in updates:
            lines[i] = f"{key}={updates[key]}"
            seen.add(key)
    lines += [f"{k}={v}" for k, v in updates.items() if k not in seen]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@app.command()
def setup() -> None:
    """Add your API keys (saved to .env, which never goes to GitHub)."""
    config.load_env()
    console.print("[bold]Setup[/bold]: paste keys you have; press Enter to skip. You need at least one AI key.\n")
    updates: dict[str, str] = {}
    for key, label in AI_KEYS + SEARCH_KEYS:
        have = config.env_has(key)
        hint = " (already set; Enter keeps it)" if have else ""
        value = typer.prompt(f"{label}{hint}", default="", hide_input=True, show_default=False)
        if value.strip():
            updates[key] = value.strip()
            os.environ[key] = value.strip()
    if updates:
        _write_env(updates)
        console.print(f"\nSaved {len(updates)} key(s) to .env")
    check()


@app.command()
def check() -> None:
    """Show which model each tier uses, search status and budget."""
    config.load_env()
    settings, models = config.load_settings(), config.load_models()
    router = Router(models)
    table = Table(title="Model routing")
    table.add_column("Tier")
    table.add_column("Model in use")
    table.add_column("Backups")
    for tier in ("fast", "smart"):
        chain = router.chain(tier)
        table.add_row(tier, chain[0] if chain else "[red]none[/red]", ", ".join(chain[1:]) or "-")
    console.print(table)
    if not router.has_any_model():
        console.print("[yellow]No AI key yet.[/yellow] Run `agency setup`, or test free with `agency run <product> --mock`.")
    provider = WebTools.from_settings(settings).active_provider()
    console.print(f"Web search: {provider or '[yellow]off[/yellow] (research uses model knowledge only)'}")
    b = settings.get("budget", {})
    spend = Budget(config.DATA_DIR / "spend.json", b.get("monthly_cap_usd", 150), b.get("per_run_cap_usd", 5)).month_spend()
    console.print(f"AI spend this month: ${spend:.2f} of ${float(b.get('monthly_cap_usd', 150)):.2f} cap")


@app.command("new-product")
def new_product(name: str = typer.Argument(..., help="File name, e.g. my-course")) -> None:
    """Create a product profile from the template, ready to fill in."""
    config.PRODUCTS_DIR.mkdir(exist_ok=True)
    target = config.PRODUCTS_DIR / f"{name}.yaml"
    if target.exists():
        raise typer.BadParameter(f"{target} already exists")
    shutil.copy(config.PRODUCTS_DIR / "_template.yaml", target)
    console.print(f"Created {target}. Fill it in, then run: agency run {target.relative_to(config.ROOT)}")


@app.command()
def run(
    product: Path = typer.Argument(..., help="Path to a product profile YAML"),
    mock: bool = typer.Option(False, "--mock", help="Free test run with example data; no API calls."),
    no_questions: bool = typer.Option(False, "--no-questions", help="Skip intake questions; use assumptions."),
) -> None:
    """Run the full launch team on a product: research, strategy, copy, studio, compliance."""
    from .pipeline import run_pipeline

    config.load_env()
    config.ensure_dirs()
    profile = load_profile(product)

    def ask(questions: list[str]) -> dict[str, str]:
        if no_questions:
            return {}
        console.print("\n[bold]The Strategist has a few questions[/bold] (Enter to skip any):")
        return {q: a for q in questions if (a := typer.prompt(f"  {q}", default="", show_default=False)).strip()}

    def show(agent: str, message: str) -> None:
        console.print(f"[dim]{agent}:[/dim] {message}")

    try:
        result = asyncio.run(run_pipeline(profile, mock=mock, answer_questions=ask, on_event=show))
    except NoModelAvailable as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    console.print()
    console.print(Markdown(result.report_path.read_text(encoding="utf-8").split("\n## Audience")[0]))
    console.print(f"\nFull launch kit: [bold]{result.report_path}[/bold]")
    console.print(f"Review drafts: [bold]agency queue list[/bold]   (cost: ${result.cost:.4f})")


# ---- approval queue -------------------------------------------------------------
@queue_app.command("list")
def queue_list(
    status: str = typer.Option("pending", help="pending | approved | rejected | all"),
    product: str = typer.Option(None, help="Only this product (its slug)"),
) -> None:
    """List drafts by status."""
    items = _store().list_approvals(None if status == "all" else status, product)
    if not items:
        console.print(f"No {status} items.")
        return
    table = Table(title=f"Approval queue ({status})")
    for col in ("ID", "Product", "Kind", "Title", "Status"):
        table.add_column(col)
    for i in items:
        table.add_row(str(i["id"]), i["product"], i["kind"], i["title"], i["status"])
    console.print(table)
    console.print("Next: agency queue show <ID>, then agency queue approve <ID> or reject <ID> --note \"why\"")


@queue_app.command("show")
def queue_show(item_id: int) -> None:
    """Show one draft in full."""
    item = _store().get_approval(item_id)
    if not item:
        raise typer.BadParameter(f"No item #{item_id}")
    console.print(f"[bold]#{item['id']} {item['title']}[/bold] ({item['kind']}, {item['status']})")
    console.print_json(json.dumps(item["content"], ensure_ascii=False))
    if item["note"]:
        console.print(f"Note: {item['note']}")


@queue_app.command("approve")
def queue_approve(item_id: int, note: str = typer.Option("", help="Optional feedback")) -> None:
    """Approve a draft."""
    item = _store().decide(item_id, "approved", note)
    console.print(f"[green]Approved[/green] #{item_id}: {item['title']}")


@queue_app.command("reject")
def queue_reject(item_id: int, note: str = typer.Option("", help="Why? The agents learn from this.")) -> None:
    """Reject a draft (a short note helps the agents improve)."""
    item = _store().decide(item_id, "rejected", note)
    console.print(f"[red]Rejected[/red] #{item_id}: {item['title']}")


@queue_app.command("approve-all")
def queue_approve_all(product: str = typer.Option(None, help="Only this product (its slug)")) -> None:
    """Approve every pending draft (the 'approve launch kit' button)."""
    store = _store()
    items = store.list_approvals("pending", product)
    for i in items:
        store.decide(i["id"], "approved")
    console.print(f"[green]Approved {len(items)} drafts.[/green]")


if __name__ == "__main__":
    app()


# ---- helpers for the commands below ------------------------------------------------------
def _run_async(coro):
    try:
        return asyncio.run(coro)
    except NoModelAvailable as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)


def _show(agent: str, message: str) -> None:
    console.print(f"[dim]{agent}:[/dim] {message}")


def _run_dir(run_id: str) -> Path:
    path = config.RUNS_DIR / run_id
    if not path.exists():
        raise typer.BadParameter(f"No run named {run_id} in {config.RUNS_DIR}")
    return path


def _ctx_for(product: Path, mock: bool, kind: str):
    from .pipeline import make_context, new_run_id

    config.load_env()
    profile = load_profile(product)
    run_id = new_run_id(profile, mock, kind)
    ctx, budget, store, settings, models = make_context(profile, mock, config.ROOT, None, run_id, _show)
    return profile, ctx, budget, store, settings, models


# ---- skills -------------------------------------------------------------------------------
@skills_app.callback(invoke_without_command=True)
def skills_list(typer_ctx: typer.Context) -> None:
    """List the skills the agents use (edit them in the skills/ folder)."""
    if typer_ctx.invoked_subcommand:
        return
    for s in list_skills():
        console.print(f"[bold]{s.name}[/bold]: {s.description}")


@skills_app.command("history")
def skills_history(name: str) -> None:
    """Saved earlier versions of a skill."""
    from .coach import history

    versions = history(name)
    if not versions:
        console.print(f"No earlier versions of {name}.")
    for v in versions:
        console.print(v.name)


@skills_app.command("undo")
def skills_undo(name: str) -> None:
    """Undo the last change to a skill (the current version is kept in history)."""
    from .coach import rollback

    restored = rollback(name)
    console.print(f"[green]{name} restored[/green] to the version saved as {restored.name}")


# ---- studio --------------------------------------------------------------------------------
@app.command()
def images(
    run_id: str,
    all_concepts: bool = typer.Option(False, "--all", help="Include concepts not approved yet."),
    mock: bool = typer.Option(False, "--mock", help="Placeholders only; no cost."),
) -> None:
    """Generate ad images for a run's approved image concepts."""
    from .media import generate_images
    from .schemas import ImageConcept

    config.load_env()
    store = _store()
    status = None if all_concepts else "approved"
    concepts = [ImageConcept.model_validate({k: v for k, v in i["content"].items() if k in ImageConcept.model_fields})
                for i in store.list_approvals(status) if i["run_id"] == run_id and i["kind"] == "image"]
    if not concepts:
        console.print("No image concepts to generate. Approve some first (agency queue list), or use --all.")
        return
    settings = config.load_settings()
    b = settings.get("budget", {})
    budget = Budget(config.DATA_DIR / "spend.json", b.get("monthly_cap_usd", 150), b.get("per_run_cap_usd", 5))
    from .pipeline import profile_for_run

    profile = profile_for_run(_run_dir(run_id))
    paths = _run_async(generate_images(concepts, _run_dir(run_id) / "images", config.load_models(), dict(os.environ), mock, budget, profile))
    for pth in paths:
        console.print(f"Saved {pth}")
    if any(pth.suffix == ".svg" for pth in paths):
        console.print("[yellow]Placeholders saved[/yellow] (no image key, or mock). Add an OpenAI key for real images; prompts are in the .prompt.txt files.")


@app.command()
def video(
    run_id: str,
    render_now: bool = typer.Option(True, "--render/--no-render", help="Render MP4s if Node.js is set up."),
    browser: str = typer.Option(None, help="Path to a Chrome/Chromium to use instead of downloading one."),
) -> None:
    """Turn a run's video scripts into branded MP4 videos (Remotion)."""
    from .video import can_render, render

    props = sorted((_run_dir(run_id) / "videos").glob("*.props.json"))
    if not props:
        console.print("This run has no video scripts.")
        return
    ok, why = can_render()
    if not render_now or not ok:
        console.print(f"Video scripts are ready: {len(props)} files in {props[0].parent}")
        if not ok:
            console.print(f"[yellow]To render MP4s:[/yellow] {why}")
        return
    for p in props:
        console.print(f"Rendering {p.name} ...")
        console.print(f"Saved {render(p, browser)}")


@ads_app.command("export")
def ads_export(run_id: str) -> None:
    """Export a run's approved ads, images and videos (with tracking links) to CSV."""
    from .ads import export_ads

    out = _run_dir(run_id) / "ads-export.csv"
    n = export_ads(_store(), run_id, out)
    console.print(f"Exported {n} approved ads to {out}" if n else "No approved ads in this run yet.")


# ---- results and review ---------------------------------------------------------------------
@metrics_app.command("import")
def metrics_import(file: Path, product: str = typer.Option(..., help="Product slug, e.g. example-30-day-program")) -> None:
    """Import a results CSV (columns: date, tracking_id or utm_content, impressions, clicks, ...)."""
    from .reviewer import read_metrics_csv

    rows = read_metrics_csv(file)
    n = _store().add_metrics(product, rows)
    console.print(f"Imported {n} rows for {product}.")


@metrics_app.command("template")
def metrics_template(out: Path = typer.Argument(Path("results-template.csv"))) -> None:
    """Write an empty results file with the right columns."""
    from .store import Store

    out.write_text("date,tracking_id,platform," + ",".join(Store.METRIC_FIELDS) + "\n", encoding="utf-8")
    console.print(f"Wrote {out}. One row per ad or post per day; tracking_id = utm_content from the link.")


@app.command()
def review(product: Path, mock: bool = typer.Option(False, "--mock")) -> None:
    """Campaign Reviewer: scale, improve or stop each ad and post, plus what to try next."""
    from .reviewer import render_review, review_campaigns, suggest

    profile, ctx, budget, store, settings, _m = _ctx_for(product, mock, "review")
    verdicts = review_campaigns(store, profile, settings.get("review", {}))
    sug = _run_async(suggest(ctx, verdicts))
    for i, idea in enumerate(sug.try_this_next, 1):
        store.add_approval(ctx.run_dir.name, profile.slug, "Campaign Reviewer", "suggestion", f"Try: {idea[:80]}", {"idea": idea, "rank": i})
    text = render_review(profile, verdicts, sug)
    (ctx.run_dir / "review.md").write_text(text, encoding="utf-8")
    console.print(Markdown(text))
    console.print(f"\nSaved {ctx.run_dir / 'review.md'}. Suggestions are in the approval queue.")


@app.command()
def redteam(product: Path, mock: bool = typer.Option(False, "--mock")) -> None:
    """Attack the sales chat with tricky messages and report what it got wrong."""
    from .redteam import render_red_team, run_red_team

    profile, ctx, budget, store, *_ = _ctx_for(product, mock, "redteam")
    facts = store.recall(profile.slug, "landing-page-builder")
    results = _run_async(run_red_team(ctx, facts))
    text = render_red_team(results)
    (ctx.run_dir / "red-team.md").write_text(text, encoding="utf-8")
    console.print(Markdown(text.split("\n\n")[0]))
    console.print(f"Full report: {ctx.run_dir / 'red-team.md'}")


@app.command()
def reply(product: Path, comments: Path = typer.Argument(..., help="Text file, one comment per line"),
          mock: bool = typer.Option(False, "--mock")) -> None:
    """Draft replies to social comments and DMs (they go to the approval queue)."""
    from .team import DM_RESPONDER

    profile, ctx, budget, store, *_ = _ctx_for(product, mock, "replies")
    lines = [l.strip() for l in comments.read_text(encoding="utf-8").splitlines() if l.strip()]
    batch = _run_async(DM_RESPONDER.run(ctx, "Draft replies to these comments.", {"comments": lines}))
    for r in batch.replies:
        if r.intent != "spam" and r.reply:
            store.add_approval(ctx.run_dir.name, profile.slug, "DM & Comment Responder", "reply",
                               f"{'ESCALATE ' if r.escalate else ''}Reply ({r.intent}): {r.comment[:50]}", r.model_dump())
    console.print(f"{len(batch.replies)} comments handled; replies are in the approval queue.")


@app.command()
def grow(product: Path, mock: bool = typer.Option(False, "--mock")) -> None:
    """Growth agents: offer tests, SEO plan, onboarding, support FAQ, testimonials, affiliates."""
    from .growth import run_growth

    config.load_env()
    run_id, ids = _run_async(run_growth(load_profile(product), mock=mock, on_event=_show))
    console.print(f"{len(ids)} growth drafts are in the approval queue (run {run_id}).")


# ---- Performance Coach --------------------------------------------------------------------------
@coach_app.callback(invoke_without_command=True)
def coach_run(
    typer_ctx: typer.Context,
    product: Path = typer.Option(Path("products/example-program.yaml"), help="Any product profile (for context)"),
    agent: list[str] = typer.Option(None, help="Coach only this agent, e.g. --agent Copywriter"),
    mock: bool = typer.Option(False, "--mock"),
) -> None:
    """Look for agents to improve; test improved skills; queue the winners for approval."""
    if typer_ctx.invoked_subcommand:
        return
    from .coach import run_coach

    config.load_env()
    results = _run_async(run_coach(load_profile(product), agent or None, mock=mock, on_event=_show))
    for r in results:
        rate = f" (won {r.win_rate:.0%})" if r.win_rate is not None else ""
        console.print(f"[bold]{r.agent}[/bold]: {r.status}{rate}. {r.reason}")


@coach_app.command("apply")
def coach_apply(item_id: int) -> None:
    """Approve and apply a skill update from the queue (the old version is kept)."""
    from .coach import apply_proposal

    backup = apply_proposal(_store(), item_id)
    console.print(f"[green]Skill updated.[/green] Previous version saved as {backup.name} (undo: agency skills undo NAME)")


# ---- dashboard --------------------------------------------------------------------------------
@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Use 0.0.0.0 on a cloud server"),
    port: int = typer.Option(8000),
) -> None:
    """Start the web dashboard (and scheduled jobs if enabled in settings)."""
    import uvicorn

    from .dashboard.app import create_app

    config.load_env()
    config.ensure_dirs()
    console.print(f"Dashboard: http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}  (Ctrl+C to stop)")
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


# ---- product photos and videos ------------------------------------------------------------------
@media_app.command("add")
def media_add(product: Path, files: list[Path], caption: str = typer.Option("", help="What it shows (agents read this)")) -> None:
    """Add photos or videos to a product."""
    from .product_media import add_media

    for f in files:
        item = add_media(product, f.read_bytes(), f.name, caption)
        console.print(f"Added {item.kind} {item.file}")


@media_app.command("list")
def media_list(product: Path) -> None:
    """List a product's photos and videos."""
    profile = load_profile(product)
    for m in profile.media:
        console.print(f"{m.kind:5}  {m.file}  {m.caption}")
    if not profile.media:
        console.print("No media yet. Add some: agency media add PRODUCT photo.jpg --caption \"what it shows\"")


@media_app.command("remove")
def media_remove(product: Path, file: str) -> None:
    """Remove a photo or video from a product."""
    from .product_media import remove_media

    remove_media(product, file)
    console.print(f"Removed {file}")
