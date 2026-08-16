"""
MuleTrace / Fraud Shield AI — Alert store
==========================================

Both original prototypes logged flagged decisions to a plain append-only
JSONL text file. That's an honest audit-log pattern, but it can't answer
the questions a real fraud-ops team needs answered: who reviewed this,
when, what did they decide, and can I query by status? This module swaps
the flat file for SQLite — still a single file on disk (no separate
database server to run for a pilot), but with real rows, a status column,
and a reviewer trail.

This is still not what a production deployment should run at scale — see
PRODUCTION_READINESS.md. SQLite is a credible upgrade for a single-process
pilot; a multi-instance production deployment needs a real client-server
database (Postgres) so multiple API instances share one alert store.
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

DB_PATH = Path(os.environ.get(
    "MULETRACE_DB_PATH", str(Path(__file__).parent / "data" / "alerts.db")
))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at TEXT NOT NULL,
    txn_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    threat_type TEXT NOT NULL,
    protect_victim INTEGER NOT NULL,
    risk_score REAL NOT NULL,
    amount REAL,
    first_time_payee INTEGER,
    scam_call_before INTEGER,
    status TEXT NOT NULL DEFAULT 'pending',
    reviewer TEXT,
    reviewed_at TEXT
);
"""

VALID_STATUSES = {"pending", "reviewed", "escalated", "dismissed"}


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with _connect() as conn:
        conn.execute(_SCHEMA)


def append_alert(rec: dict) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO alerts (logged_at, txn_id, decision, reason, threat_type, "
            "protect_victim, risk_score, amount, first_time_payee, scam_call_before) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                rec["logged_at"], rec["txn_id"], rec["decision"], rec["reason"],
                rec["threat_type"], int(bool(rec["protect_victim"])), rec["risk_score"],
                rec.get("amount"), int(bool(rec.get("first_time_payee"))),
                int(bool(rec.get("scam_call_before"))),
            ),
        )
        return cur.lastrowid


def read_alerts(limit: int = 200, status: Optional[str] = None) -> list[dict]:
    with _connect() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM alerts WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]


def update_alert_status(alert_id: int, status: str, reviewer: Optional[str] = None) -> Optional[dict]:
    with _connect() as conn:
        existing = conn.execute("SELECT id FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        if existing is None:
            return None
        conn.execute(
            "UPDATE alerts SET status = ?, reviewer = ?, reviewed_at = ? WHERE id = ?",
            (status, reviewer, datetime.now(timezone.utc).isoformat(), alert_id),
        )
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        return dict(row)
