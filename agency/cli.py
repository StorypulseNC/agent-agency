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
    """Run the Phase 1 team on a product: research, strategy and drafts for approval."""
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


@app.command()
def skills() -> None:
    """List the skills the agents use (edit them in the skills/ folder)."""
    for s in list_skills():
        console.print(f"[bold]{s.name}[/bold]: {s.description}")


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
