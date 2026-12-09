"""Core tests. All run offline with no API keys: real model calls are faked."""

from __future__ import annotations

import asyncio
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from agency import config
from agency.agent import Agent, AgentOutputError, RunContext, extract_json
from agency.budget import Budget, BudgetExceeded
from agency.profile import ProductProfile, load_profile
from agency.router import NoModelAvailable, Router
from agency.schemas import Strategy
from agency.skills import list_skills
from agency.store import Store
from agency.web import WebTools

MODELS = config.load_models()


# ---- routing ------------------------------------------------------------------
def test_single_key_runs_every_tier():
    r = Router(MODELS, env={"DEEPSEEK_API_KEY": "x"})
    assert r.resolve("fast").startswith("deepseek/")
    assert r.resolve("smart").startswith("deepseek/")


def test_two_keys_split_cheap_and_strong():
    r = Router(MODELS, env={"DEEPSEEK_API_KEY": "x", "ANTHROPIC_API_KEY": "y"})
    assert r.resolve("fast").startswith("deepseek/")
    assert r.resolve("smart").startswith("anthropic/")
    # backups: the other provider is in each chain
    assert any(m.startswith("anthropic/") for m in r.chain("fast"))


def test_no_keys():
    r = Router(MODELS, env={})
    assert r.resolve("fast") is None
    assert not r.has_any_model()
    with pytest.raises(NoModelAvailable):
        asyncio.run(r.complete("fast", [{"role": "user", "content": "hi"}]))


def _fake_response(text: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def test_fallback_to_next_model(monkeypatch, tmp_path):
    import litellm

    calls = []

    async def fake(model, messages, temperature):
        calls.append(model)
        if model.startswith("deepseek/"):
            raise RuntimeError("provider down")
        return _fake_response('{"ok": true}')

    monkeypatch.setattr(litellm, "acompletion", fake)
    monkeypatch.setattr(litellm, "completion_cost", lambda completion_response: 0.01)
    budget = Budget(tmp_path / "spend.json", 100, 10)
    r = Router(MODELS, budget=budget, env={"DEEPSEEK_API_KEY": "x", "ANTHROPIC_API_KEY": "y"})
    out = asyncio.run(r.complete("fast", [{"role": "user", "content": "hi"}]))
    assert out.model.startswith("anthropic/")
    assert calls[0].startswith("deepseek/")
    assert budget.month_spend() == pytest.approx(0.01)


# ---- budget ---------------------------------------------------------------------------
def test_budget_caps(tmp_path):
    b = Budget(tmp_path / "spend.json", monthly_cap=1.0, run_cap=0.5)
    b.record(0.6)
    with pytest.raises(BudgetExceeded):
        b.check()  # run cap
    b2 = Budget(tmp_path / "spend.json", monthly_cap=0.5, run_cap=10)
    with pytest.raises(BudgetExceeded):
        b2.check()  # monthly cap: ledger already has 0.6


# ---- agents -----------------------------------------------------------------------------
def test_extract_json_handles_fences_and_chatter():
    assert extract_json('Sure!\n```json\n{"a": 1}\n```\nDone') == {"a": 1}


class ScriptedRouter:
    """Returns scripted replies in order, to test the agent's repair step."""

    def __init__(self, replies):
        self.replies = list(replies)

    async def complete(self, tier, messages, mock_response=None, temperature=0.7):
        return SimpleNamespace(text=self.replies.pop(0), model="scripted", cost=0.0)


def _ctx(tmp_path, router):
    return RunContext(
        profile=ProductProfile(name="Test", description="A test product"),
        router=router,
        web=WebTools(env={}),
        run_dir=tmp_path,
        activity_log=tmp_path / "activity.log",
    )


def test_agent_repairs_broken_json(tmp_path):
    good = Strategy(positioning="p", target_segment="t", big_promise="b").model_dump_json()
    agent = Agent("Strategist", "strategist", "smart", Strategy)
    out = asyncio.run(agent.run(_ctx(tmp_path, ScriptedRouter(["not json at all", good])), "task"))
    assert out.positioning == "p"
    assert (tmp_path / "strategist.json").exists()


def test_agent_gives_up_after_one_repair(tmp_path):
    agent = Agent("Strategist", "strategist", "smart", Strategy)
    with pytest.raises(AgentOutputError):
        asyncio.run(agent.run(_ctx(tmp_path, ScriptedRouter(["nope", "{}"])), "task"))


# ---- skills and profiles ---------------------------------------------------------------------
def test_every_skill_loads_and_matches_its_folder():
    skills = list_skills()
    assert len(skills) >= 7
    for s in skills:
        assert s.name == s.path.parent.name
        assert s.description and s.instructions


def test_example_profile_and_missing_fields():
    p = load_profile(config.PRODUCTS_DIR / "example-program.yaml")
    assert p.slug == "example-30-day-program"
    assert "audience" in p.missing_fields()
    assert "price" not in p.missing_fields()


# ---- full pipeline in mock mode -----------------------------------------------------------
def test_mock_pipeline_end_to_end(tmp_path):
    from agency.pipeline import run_pipeline

    shutil.copytree(config.CONFIG_DIR, tmp_path / "config")
    profile = load_profile(config.PRODUCTS_DIR / "example-program.yaml")
    asked = []
    result = asyncio.run(
        run_pipeline(profile, mock=True, root=tmp_path, env={}, answer_questions=lambda q: asked.append(q) or {})
    )
    assert asked, "intake questions should be asked when fields are missing"
    assert result.report_path.exists()
    assert "Launch kit" in result.report_path.read_text(encoding="utf-8")
    store = Store(tmp_path / "data" / "agency.db")
    pending = store.list_approvals("pending")
    assert len(pending) == len(result.approval_ids) >= 5
    store.decide(pending[0]["id"], "rejected", "too generic")
    assert store.get_approval(pending[0]["id"])["note"] == "too generic"
    assert store.recall(profile.slug, "strategist")["target_segment"]


def test_real_run_without_keys_fails_clearly(tmp_path):
    from agency.pipeline import run_pipeline

    shutil.copytree(config.CONFIG_DIR, tmp_path / "config")
    with pytest.raises(NoModelAvailable):
        asyncio.run(run_pipeline(ProductProfile(name="X", description="Y"), root=tmp_path, env={}))


# ---- polite fetching --------------------------------------------------------------------------
@pytest.fixture
def local_site(tmp_path):
    (tmp_path / "robots.txt").write_text("User-agent: *\nDisallow: /private/\n")
    (tmp_path / "page.html").write_text("<html><body><nav>menu</nav><p>Real buyer words.</p></body></html>")
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "secret.html").write_text("<html><body>secret</body></html>")
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    handler.log_message = lambda *a, **k: None
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_fetch_respects_robots_and_strips_menus(local_site):
    web = WebTools(delay_seconds=0, env={})

    async def go():
        async with httpx.AsyncClient(trust_env=False) as client:
            page = await web.fetch(client, f"{local_site}/page.html")
            secret = await web.fetch(client, f"{local_site}/private/secret.html")
            return page, secret

    page, secret = asyncio.run(go())
    assert page == "Real buyer words."
    assert secret == ""


def test_full_pipeline_through_real_model_path(monkeypatch, tmp_path):
    """Non-mock run: every call goes through the router and LiteLLM (faked here)."""
    import litellm

    from agency import mocks
    from agency.pipeline import run_pipeline

    profile = load_profile(config.PRODUCTS_DIR / "example-program.yaml")
    by_agent = {
        "Strategist (intake)": mocks.intake,
        "Audience Researcher": mocks.audience,
        "Competitor Analyst": mocks.competitors,
        "Lead Finder": mocks.leads,
        "Strategist on": mocks.strategy,
        "Copywriter": mocks.copy,
        "Program Manager": mocks.pm_report,
    }
    models_used = []

    async def fake(model, messages, temperature):
        models_used.append(model)
        system = messages[0]["content"]
        for name, make in by_agent.items():
            if f"You are the {name}" in system:
                return _fake_response("Here you go:\n" + make(profile).model_dump_json())
        raise AssertionError("unknown agent prompt")

    monkeypatch.setattr(litellm, "acompletion", fake)
    monkeypatch.setattr(litellm, "completion_cost", lambda completion_response: 0.002)
    shutil.copytree(config.CONFIG_DIR, tmp_path / "config")
    env = {"DEEPSEEK_API_KEY": "x", "ANTHROPIC_API_KEY": "y"}
    result = asyncio.run(run_pipeline(profile, root=tmp_path, env=env))
    assert result.cost == pytest.approx(0.002 * len(models_used))
    assert any(m.startswith("deepseek/") for m in models_used)   # fast tier
    assert any(m.startswith("anthropic/") for m in models_used)  # smart tier
    log = (result.run_dir / "activity.log").read_text(encoding="utf-8")
    assert "no search key" in log
