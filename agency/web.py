"""Web research tools: search (Tavily or Brave) and polite page fetching.

Rules this module enforces:
- Official search APIs, not scraping search engines.
- robots.txt is respected; pages a site disallows are skipped.
- A delay between requests to the same site, and an honest user agent.
- Only page text is kept; no logins, no paywalls, no personal data collection.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("agency.web")


@dataclass
class Source:
    title: str
    url: str
    snippet: str = ""
    text: str = ""


@dataclass
class WebTools:
    provider: str = "auto"
    results_per_query: int = 5
    max_pages: int = 6
    respect_robots: bool = True
    delay_seconds: float = 2.0
    max_chars: int = 6000
    user_agent: str = "agent-agency-research-bot/0.1"
    env: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    _robots: dict[str, RobotFileParser | None] = field(default_factory=dict)
    _last_hit: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: dict, env: dict[str, str] | None = None) -> "WebTools":
        s, sc = settings.get("search", {}), settings.get("scraping", {})
        return cls(
            provider=s.get("provider", "auto"),
            results_per_query=int(s.get("results_per_query", 5)),
            max_pages=int(s.get("max_pages_per_agent", 6)),
            respect_robots=bool(sc.get("respect_robots_txt", True)),
            delay_seconds=float(sc.get("delay_seconds", 2)),
            max_chars=int(sc.get("max_chars_per_page", 6000)),
            user_agent=sc.get("user_agent", "agent-agency-research-bot/0.1"),
            env=env if env is not None else dict(os.environ),
        )

    # ---- search --------------------------------------------------------------
    def active_provider(self) -> str | None:
        if self.provider in ("tavily", "brave"):
            return self.provider if self._key(self.provider) else None
        if self.provider == "none":
            return None
        for name in ("tavily", "brave"):
            if self._key(name):
                return name
        return None

    def _key(self, provider: str) -> str:
        var = {"tavily": "TAVILY_API_KEY", "brave": "BRAVE_API_KEY"}[provider]
        return self.env.get(var, "").strip()

    async def search(self, client: httpx.AsyncClient, query: str) -> list[Source]:
        provider = self.active_provider()
        if provider == "tavily":
            r = await client.post(
                "https://api.tavily.com/search",
                headers={"Authorization": f"Bearer {self._key('tavily')}"},
                json={"query": query, "max_results": self.results_per_query},
            )
            r.raise_for_status()
            return [
                Source(title=i.get("title", ""), url=i.get("url", ""), snippet=i.get("content", ""))
                for i in r.json().get("results", [])
            ]
        if provider == "brave":
            r = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token": self._key("brave"), "Accept": "application/json"},
                params={"q": query, "count": self.results_per_query},
            )
            r.raise_for_status()
            return [
                Source(title=i.get("title", ""), url=i.get("url", ""), snippet=i.get("description", ""))
                for i in r.json().get("web", {}).get("results", [])
            ]
        return []

    # ---- fetching --------------------------------------------------------------
    async def _allowed(self, client: httpx.AsyncClient, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlparse(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            parser: RobotFileParser | None = RobotFileParser()
            try:
                r = await client.get(f"{base}/robots.txt", timeout=10)
                if r.status_code >= 400:
                    parser = None  # no robots.txt: allowed
                else:
                    parser.parse(r.text.splitlines())
            except httpx.HTTPError:
                parser = None
            self._robots[base] = parser
        parser = self._robots[base]
        return True if parser is None else parser.can_fetch(self.user_agent, url)

    async def _polite_wait(self, host: str) -> None:
        loop = asyncio.get_running_loop()
        last = self._last_hit.get(host)
        if last is not None:
            wait = self.delay_seconds - (loop.time() - last)
            if wait > 0:
                await asyncio.sleep(wait)
        self._last_hit[host] = loop.time()

    async def fetch(self, client: httpx.AsyncClient, url: str) -> str:
        if not url.startswith(("http://", "https://")):
            return ""
        if not await self._allowed(client, url):
            log.info("robots.txt disallows %s; skipped", url)
            return ""
        await self._polite_wait(urlparse(url).netloc)
        try:
            r = await client.get(url, timeout=20, follow_redirects=True)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            log.info("Could not fetch %s: %s", url, exc)
            return ""
        if "html" not in r.headers.get("content-type", ""):
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "form", "noscript"]):
            tag.decompose()
        text = " ".join(soup.get_text(" ").split())
        return text[: self.max_chars]

    async def gather(self, queries: list[str], extra_urls: list[str] | None = None) -> list[Source]:
        """Search each query, then read the top pages. Returns sources with text."""
        headers = {"User-Agent": self.user_agent}
        sources: list[Source] = []
        seen: set[str] = set()
        async with httpx.AsyncClient(headers=headers) as client:
            for url in extra_urls or []:
                if url.startswith("http") and url not in seen:
                    seen.add(url)
                    sources.append(Source(title=url, url=url))
            if self.active_provider():
                for q in queries:
                    try:
                        for s in await self.search(client, q):
                            if s.url and s.url not in seen:
                                seen.add(s.url)
                                sources.append(s)
                    except httpx.HTTPError as exc:
                        log.warning("Search failed for %r: %s", q, exc)
            for s in sources[: self.max_pages]:
                s.text = await self.fetch(client, s.url)
        return sources
