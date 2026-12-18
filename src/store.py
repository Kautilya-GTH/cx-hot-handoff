"""SQLite stand-ins for the CRM, the customer-success platform and a message outbox.

The CRM write surface is deliberately narrow: notes can be ADDED, and nothing else
can be written. Contract, entitlement and billing fields are protected, so the
workflow cannot change them even by mistake.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

PROTECTED_FIELDS = frozenset({
    "amount", "stage", "close_date", "contract_term_months", "entitlements", "billing_frequency",
})

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY, name TEXT NOT NULL, segment TEXT, csm TEXT);
CREATE TABLE IF NOT EXISTS contacts (
    contact_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, name TEXT, title TEXT,
    is_primary INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS opportunities (
    opportunity_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, name TEXT, stage TEXT NOT NULL,
    amount REAL, owner TEXT, close_date TEXT, contract_term_months INTEGER, entitlements TEXT,
    billing_frequency TEXT, crm_notes TEXT);
CREATE TABLE IF NOT EXISTS calls (
    call_id TEXT PRIMARY KEY, opportunity_id TEXT NOT NULL, date TEXT NOT NULL,
    lines_json TEXT NOT NULL);
-- Additive-only notes on CRM records. No UPDATE or DELETE path exists in code.
CREATE TABLE IF NOT EXISTS crm_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, object_type TEXT NOT NULL, object_id TEXT NOT NULL,
    title TEXT NOT NULL, body TEXT NOT NULL, version INTEGER NOT NULL, created_at TEXT NOT NULL);
-- Customer-success platform notes (synced from the CRM, or written directly as fallback).
CREATE TABLE IF NOT EXISTS cs_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, account_id TEXT NOT NULL, title TEXT NOT NULL,
    body TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL, recipient TEXT NOT NULL,
    text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, opportunity_id TEXT NOT NULL, stage TEXT NOT NULL,
    triggered_at TEXT NOT NULL, finished_at TEXT NOT NULL, elapsed_s REAL NOT NULL,
    within_sla INTEGER NOT NULL, mode TEXT NOT NULL, brief_version INTEGER NOT NULL,
    dropped_items INTEGER NOT NULL, llm TEXT NOT NULL);
"""


class ProtectedFieldError(PermissionError):
    """Raised on any attempt to write a contract, entitlement or billing field."""


@dataclass(frozen=True)
class Opportunity:
    opportunity_id: str
    account_id: str
    name: str
    stage: str
    amount: float
    owner: str
    close_date: str
    crm_notes: str


def connect(path: Path | str) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA)
    return conn


def seed(conn: sqlite3.Connection, fixture: Path) -> None:
    """Load the synthetic fixture, replacing CRM records (notes and runs are kept)."""
    data = json.loads(Path(fixture).read_text(encoding="utf-8"))
    for table in ("accounts", "contacts", "opportunities", "calls"):
        conn.execute(f"DELETE FROM {table}")
    conn.executemany("INSERT INTO accounts VALUES (?, ?, ?, ?)",
                     [(a["account_id"], a["name"], a["segment"], a["csm"])
                      for a in data["accounts"]])
    conn.executemany("INSERT INTO contacts VALUES (?, ?, ?, ?, ?)",
                     [(c["contact_id"], c["account_id"], c["name"], c["title"],
                       int(c["primary"])) for c in data["contacts"]])
    conn.executemany(
        "INSERT INTO opportunities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(o["opportunity_id"], o["account_id"], o["name"], o["stage"], o["amount"], o["owner"],
          o["close_date"], o["contract_term_months"], o["entitlements"], o["billing_frequency"],
          o["crm_notes"]) for o in data["opportunities"]])
    conn.executemany("INSERT INTO calls VALUES (?, ?, ?, ?)",
                     [(c["call_id"], c["opportunity_id"], c["date"], json.dumps(c["lines"]))
                      for c in data["calls"]])
    conn.commit()


def apply_stage_change(conn: sqlite3.Connection, opportunity_id: str, stage: str) -> None:
    """Simulates the rep moving the deal in the CRM. This is the event source, not the workflow."""
    cur = conn.execute("UPDATE opportunities SET stage = ? WHERE opportunity_id = ?",
                       (stage, opportunity_id))
    if cur.rowcount == 0:
        raise KeyError(f"unknown opportunity {opportunity_id!r}")
    conn.commit()


def protected_snapshot(conn: sqlite3.Connection, opportunity_id: str) -> dict:
    """Current values of every protected field, for before/after checks."""
    cols = sorted(PROTECTED_FIELDS)
    row = conn.execute(f"SELECT {', '.join(cols)} FROM opportunities WHERE opportunity_id = ?",
                       (opportunity_id,)).fetchone()
    return dict(zip(cols, row, strict=True)) if row else {}


class CRMWriter:
    """The only way the workflow writes to the CRM: add a note. Nothing else."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def add_note(self, object_type: str, object_id: str, title: str, body: str,
                 version: int, created_at: str) -> int:
        cur = self._conn.execute(
            "INSERT INTO crm_notes (object_type, object_id, title, body, version, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (object_type, object_id, title, body, version, created_at))
        self._conn.commit()
        return cur.lastrowid

    def update_field(self, opportunity_id: str, field: str, value: object) -> None:
        """Present only to make the guardrail explicit: protected fields are never writable."""
        if field in PROTECTED_FIELDS:
            raise ProtectedFieldError(f"{field!r} is a contract/entitlement/billing field")
        raise PermissionError("the hand-off workflow is additive-only and writes notes, not fields")


class CSWriter:
    """Customer-success platform: account notes only."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def add_account_note(self, account_id: str, title: str, body: str, source: str,
                         created_at: str) -> int:
        cur = self._conn.execute(
            "INSERT INTO cs_notes (account_id, title, body, source, created_at) "
            "VALUES (?, ?, ?, ?, ?)", (account_id, title, body, source, created_at))
        self._conn.commit()
        return cur.lastrowid
