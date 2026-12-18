"""Gather the deal context: CRM records plus the most useful transcript excerpts."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from src.store import Opportunity

DEFAULT_CHAR_BUDGET = 6000   # transcript text sent to the model, newest calls first


@dataclass(frozen=True)
class Excerpt:
    source: str   # "CALL-501@00:02:10": cited by every brief item
    speaker: str
    text: str

    def render(self) -> str:
        return f"[{self.source}] {self.speaker}: {self.text}"


@dataclass(frozen=True)
class DealContext:
    opportunity: Opportunity
    account_name: str
    csm: str | None
    primary_contact: str | None
    excerpts: tuple[Excerpt, ...]
    truncated: bool

    @property
    def sources(self) -> frozenset[str]:
        return frozenset(e.source for e in self.excerpts) | {"CRM"}


def load_opportunity(conn: sqlite3.Connection, opportunity_id: str) -> Opportunity:
    row = conn.execute(
        "SELECT opportunity_id, account_id, name, stage, amount, owner, close_date, crm_notes "
        "FROM opportunities WHERE opportunity_id = ?", (opportunity_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown opportunity {opportunity_id!r}")
    return Opportunity(*row)


def gather(conn: sqlite3.Connection, opportunity_id: str,
           char_budget: int = DEFAULT_CHAR_BUDGET) -> DealContext:
    """Opportunity, account, primary contact and transcript excerpts within a size budget."""
    opp = load_opportunity(conn, opportunity_id)
    account = conn.execute("SELECT name, csm FROM accounts WHERE account_id = ?",
                           (opp.account_id,)).fetchone() or ("(unknown account)", None)
    contact = conn.execute(
        "SELECT name || ' (' || title || ')' FROM contacts WHERE account_id = ? AND is_primary = 1",
        (opp.account_id,)).fetchone()
    picked: list[tuple[str, int, Excerpt]] = []
    used, truncated = 0, False
    calls = conn.execute("SELECT call_id, date, lines_json FROM calls WHERE opportunity_id = ? "
                         "ORDER BY date DESC, call_id DESC", (opportunity_id,)).fetchall()
    for call_id, date, lines_json in calls:          # newest call first gets the budget
        for i, line in enumerate(json.loads(lines_json)):
            ex = Excerpt(f"{call_id}@{line['t']}", line["speaker"], line["text"])
            cost = len(ex.render()) + 1
            if used + cost > char_budget:
                truncated = True
                break
            picked.append((date, i, ex))
            used += cost
        if truncated:
            break
    # Present what fits oldest-first, the way the conversations happened.
    picked.sort(key=lambda p: (p[0], p[2].source.split("@")[0], p[1]))
    return DealContext(opp, account[0], account[1], contact[0] if contact else None,
                       tuple(ex for _, _, ex in picked), truncated)
