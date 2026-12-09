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
