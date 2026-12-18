"""Render the onboarding brief as markdown, ready for a CRM note or CS platform note."""

from __future__ import annotations

from src.context import DealContext
from src.extract import SECTIONS, Brief

FINAL_STAGE = "Closed Won"


def title(ctx: DealContext, version: int) -> str:
    kind = "final terms" if ctx.opportunity.stage == FINAL_STAGE else "late-stage draft"
    return f"Onboarding brief v{version} ({kind}): {ctx.opportunity.name}"


def render(ctx: DealContext, brief: Brief, version: int, generated_at: str) -> str:
    opp = ctx.opportunity
    lines = [
        f"# {title(ctx, version)}",
        "",
        "> **Draft for review.** Generated from sales context. A person must review it before",
        "> anything customer-facing happens. It does not change contract, entitlement or",
        "> billing records.",
        "",
        f"- **Account:** {ctx.account_name}  ",
        f"- **Opportunity:** {opp.opportunity_id} · stage {opp.stage} · owner {opp.owner}  ",
        f"- **Primary contact:** {ctx.primary_contact or 'unknown'}  ",
        f"- **CSM:** {ctx.csm or 'not assigned yet'}  ",
        f"- **Generated:** {generated_at}",
        "",
    ]
    for key, heading in SECTIONS.items():
        lines += [f"## {heading}", ""]
        items = brief.sections.get(key, ())
        lines += [f"- {i.text} _({i.source})_" for i in items] or ["- _Nothing found._"]
        lines.append("")
    notes = []
    if ctx.truncated:
        notes.append("Older call material did not fit the size budget and was left out.")
    if brief.dropped:
        notes.append(f"{brief.dropped} item(s) were removed because they cited no real source.")
    if notes:
        lines += ["## Generation notes", ""] + [f"- {n}" for n in notes] + [""]
    return "\n".join(lines)
