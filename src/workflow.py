"""The hand-off workflow: one run per qualifying stage change.

Trigger  Proposal or Negotiation (late-stage draft), and again at Closed Won (final terms)
Gather   opportunity, account, primary contact, transcript excerpts
Extract  LLM -> structured, source-checked brief
Deliver  additive note: CRM (preferred, syncs to CS) or CS platform (fallback)
Notify   optional message to the account owner
Target   brief ready within 10 minutes of the trigger; every run records whether it was
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from src import brief as brief_mod
from src import notify as notify_mod
from src.context import gather
from src.deliver import deliver
from src.extract import extract
from src.llm import LLM

TRIGGER_STAGES = ("Proposal", "Negotiation", "Closed Won")
SLA_SECONDS = 600


@dataclass(frozen=True)
class RunResult:
    opportunity_id: str
    stage: str
    version: int
    location: str
    elapsed_s: float
    within_sla: bool
    dropped_items: int
    notified_via: str | None
    markdown: str


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def handle_stage_change(
    conn: sqlite3.Connection,
    opportunity_id: str,
    new_stage: str,
    llm: LLM,
    *,
    mode: str = "crm",
    notify: bool = False,
    clock: Callable[[], float] = time.time,
    triggered_at: float | None = None,
) -> RunResult | None:
    """Run the workflow if `new_stage` qualifies. Returns None for other stages."""
    if new_stage not in TRIGGER_STAGES:
        return None
    start = triggered_at if triggered_at is not None else clock()
    ctx = gather(conn, opportunity_id)
    if ctx.opportunity.stage != new_stage:
        raise ValueError(f"CRM shows {ctx.opportunity.stage!r}, event says {new_stage!r}")
    result = extract(ctx, llm)
    version = 1 + conn.execute("SELECT COUNT(*) FROM runs WHERE opportunity_id = ?",
                               (opportunity_id,)).fetchone()[0]
    now = _iso(clock())
    md = brief_mod.render(ctx, result, version, now)
    location = deliver(conn, mode=mode, opportunity_id=opportunity_id,
                       account_id=ctx.opportunity.account_id,
                       title=brief_mod.title(ctx, version), body=md, version=version, now=now)
    via = None
    if notify:
        via = notify_mod.send(conn, ctx.opportunity.owner,
                              notify_mod.message(ctx.opportunity.owner, ctx.opportunity.name,
                                                 version, location), now)
    end = clock()
    elapsed = end - start
    conn.execute(
        "INSERT INTO runs (opportunity_id, stage, triggered_at, finished_at, elapsed_s, "
        "within_sla, mode, brief_version, dropped_items, llm) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (opportunity_id, new_stage, _iso(start), _iso(end), elapsed, int(elapsed <= SLA_SECONDS),
         mode, version, result.dropped, llm.name))
    conn.commit()
    return RunResult(opportunity_id, new_stage, version, location, elapsed,
                     elapsed <= SLA_SECONDS, result.dropped, via, md)
