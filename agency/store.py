"""Storage: the approval queue and the shared knowledge base (SQLite, one file).

Approval queue: every draft that could go out (an ad, an email, a sales page, a lead
to contact) waits here until you approve, reject or edit it. Your decisions and
notes are kept: the Performance Coach (Phase 4) learns from them.

Knowledge base: every agent's output, per product and run, so later runs and other
agents can reuse research instead of paying for it twice.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    product TEXT NOT NULL,
    agent TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product TEXT NOT NULL,
    date TEXT NOT NULL,
    tracking_id TEXT NOT NULL,
    platform TEXT DEFAULT '',
    impressions INTEGER DEFAULT 0,
    clicks INTEGER DEFAULT 0,
    add_to_cart INTEGER DEFAULT 0,
    purchases INTEGER DEFAULT 0,
    revenue REAL DEFAULT 0,
    spend REAL DEFAULT 0,
    refunds INTEGER DEFAULT 0,
    signups INTEGER DEFAULT 0,
    engagements INTEGER DEFAULT 0,
    UNIQUE(product, date, tracking_id)
);
CREATE TABLE IF NOT EXISTS verdicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product TEXT NOT NULL,
    tracking_id TEXT NOT NULL,
    verdict TEXT NOT NULL,
    stage TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    action TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product TEXT NOT NULL,
    run_id TEXT NOT NULL,
    agent TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

STATUSES = ("pending", "approved", "rejected")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- approval queue ----------------------------------------------------
    def add_approval(
        self, run_id: str, product: str, agent: str, kind: str, title: str, content: Any
    ) -> int:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO approvals (run_id, product, agent, kind, title, content, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, product, agent, kind, title, json.dumps(content, ensure_ascii=False), _now()),
            )
            return int(cur.lastrowid)

    def list_approvals(self, status: str | None = "pending", product: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM approvals WHERE 1=1", []
        if status:
            sql += " AND status = ?"
            args.append(status)
        if product:
            sql += " AND product = ?"
            args.append(product)
        with self._conn() as c:
            rows = c.execute(sql + " ORDER BY id", args).fetchall()
        return [self._row(r) for r in rows]

    def get_approval(self, item_id: int) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM approvals WHERE id = ?", (item_id,)).fetchone()
        return self._row(row) if row else None

    def decide(self, item_id: int, status: str, note: str = "", content: Any = None) -> dict:
        if status not in STATUSES[1:]:
            raise ValueError(f"status must be approved or rejected, not {status!r}")
        item = self.get_approval(item_id)
        if item is None:
            raise KeyError(f"No approval item #{item_id}")
        with self._conn() as c:
            if content is not None:
                c.execute(
                    "UPDATE approvals SET content = ? WHERE id = ?",
                    (json.dumps(content, ensure_ascii=False), item_id),
                )
            c.execute(
                "UPDATE approvals SET status = ?, note = ?, decided_at = ? WHERE id = ?",
                (status, note, _now(), item_id),
            )
        return self.get_approval(item_id)  # type: ignore[return-value]

    def reopen(self, item_id: int) -> dict:
        """Undo a decision: the item goes back to waiting (edits made while approving stay)."""
        if self.get_approval(item_id) is None:
            raise KeyError(f"No approval item #{item_id}")
        with self._conn() as c:
            c.execute("UPDATE approvals SET status = 'pending', note = '', decided_at = NULL WHERE id = ?", (item_id,))
        return self.get_approval(item_id)  # type: ignore[return-value]

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["content"] = json.loads(d["content"])
        return d

    # ---- knowledge base ------------------------------------------------------
    def remember(self, product: str, run_id: str, agent: str, content: Any) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO knowledge (product, run_id, agent, content, created_at) VALUES (?, ?, ?, ?, ?)",
                (product, run_id, agent, json.dumps(content, ensure_ascii=False), _now()),
            )

    def recall(self, product: str, agent: str) -> Any | None:
        """Latest stored output of an agent for a product (None if never run)."""
        with self._conn() as c:
            row = c.execute(
                "SELECT content FROM knowledge WHERE product = ? AND agent = ? ORDER BY id DESC LIMIT 1",
                (product, agent),
            ).fetchone()
        return json.loads(row["content"]) if row else None

    # ---- metrics and verdicts (Campaign Reviewer) -----------------------------------
    METRIC_FIELDS = ("impressions", "clicks", "add_to_cart", "purchases", "revenue", "spend", "refunds", "signups", "engagements")

    def add_metrics(self, product: str, rows: list[dict]) -> int:
        """Insert or replace one row per (date, tracking_id). Re-importing a file is safe."""
        with self._conn() as c:
            for r in rows:
                values = [r.get(f, 0) or 0 for f in self.METRIC_FIELDS]
                c.execute(
                    "INSERT OR REPLACE INTO metrics (product, date, tracking_id, platform, "
                    + ", ".join(self.METRIC_FIELDS) + ") VALUES (?, ?, ?, ?" + ", ?" * len(self.METRIC_FIELDS) + ")",
                    [product, r["date"], r["tracking_id"], r.get("platform", "")] + values,
                )
        return len(rows)

    def campaign_totals(self, product: str) -> list[dict]:
        sums = ", ".join(f"SUM({f}) AS {f}" for f in self.METRIC_FIELDS)
        with self._conn() as c:
            rows = c.execute(
                f"SELECT tracking_id, MAX(platform) AS platform, COUNT(DISTINCT date) AS days, {sums} "
                "FROM metrics WHERE product = ? GROUP BY tracking_id ORDER BY tracking_id",
                (product,),
            ).fetchall()
        return [dict(r) for r in rows]

    def products_with_metrics(self) -> list[str]:
        with self._conn() as c:
            return [r[0] for r in c.execute("SELECT DISTINCT product FROM metrics").fetchall()]

    def add_verdict(self, product: str, tracking_id: str, verdict: str, stage: str, reason: str, action: str) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO verdicts (product, tracking_id, verdict, stage, reason, action, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (product, tracking_id, verdict, stage, reason, action, _now()),
            )

    def verdict_history(self, product: str, tracking_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM verdicts WHERE product = ?", [product]
        if tracking_id:
            sql += " AND tracking_id = ?"
            args.append(tracking_id)
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql + " ORDER BY id", args).fetchall()]

    def find_by_tracking(self, product: str, tracking_id: str) -> dict | None:
        for item in self.list_approvals(None, product):
            content = item["content"]
            if isinstance(content, dict) and content.get("tracking_id") == tracking_id:
                return item
        return None
