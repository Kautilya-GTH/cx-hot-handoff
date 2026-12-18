"""Turn deal context into a structured onboarding brief with an LLM, then validate it.

Every item the model returns must cite a source it was actually given (a transcript
line like "CALL-501@00:02:10", or "CRM"). Items with unknown sources are dropped and
counted, so an invented commitment can't reach the CS team.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from src.context import DealContext
from src.llm import LLM, LLMError, parse_json

SECTIONS: dict[str, str] = {
    "implementation_scope": "Implementation scope",
    "commitments": "Confirmed commitments",
    "technical_considerations": "Technical considerations",
    "assumptions": "Assumptions",
    "risks_open_items": "Risks and open items",
}

SYSTEM = (
    "You prepare onboarding briefs for Customer Success and Professional Services from sales "
    "context. Use only the material provided. Do not invent commitments, prices or dates. "
    "Every item must cite the source tag it came from, exactly as written in the material "
    "(for example CALL-501@00:02:10), or CRM for CRM fields. Reply with one JSON object only."
)

PROMPT = """Deal: {deal} ({stage})
Account: {account}
Primary contact: {contact}
CRM notes: {crm_notes}

Transcript excerpts:
{excerpts}

Return JSON with exactly these keys, each a list of {{"text": str, "source": str}}:
{keys}
Use an empty list when the material has nothing for a key."""


@dataclass(frozen=True)
class Item:
    text: str
    source: str


@dataclass(frozen=True)
class Brief:
    sections: dict[str, tuple[Item, ...]]
    dropped: int          # items removed because their source was not in the material


def build_prompt(ctx: DealContext) -> str:
    return PROMPT.format(
        deal=ctx.opportunity.name, stage=ctx.opportunity.stage, account=ctx.account_name,
        contact=ctx.primary_contact or "unknown", crm_notes=ctx.opportunity.crm_notes or "none",
        excerpts="\n".join(e.render() for e in ctx.excerpts) or "(no calls)",
        keys=", ".join(SECTIONS))


# --- Offline stand-in ---------------------------------------------------------------
# Keyword rules, checked in order; the first match decides the section. Good enough to
# demo the pipeline and test it deterministically. A real model does the judgment.
_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("risks_open_items", re.compile(r"\b(risk|concern|blocker|open question|pending|not sure)",
                                    re.I)),
    ("commitments", re.compile(r"\b(we will|we committed|we promised|committed|promised)\b", re.I)),
    ("assumptions", re.compile(r"\b(assum\w*)\b", re.I)),
    ("technical_considerations", re.compile(
        r"\b(integration|api|sso|identity provider|audit log|migration|sensor|telematics)", re.I)),
    ("implementation_scope", re.compile(r"\b(scope|phase|roll ?out|users|technicians)\b", re.I)),
)
_LINE = re.compile(r"^\[(?P<src>[^\]]+)\] [^:]+: (?P<text>.+)$", re.M)


def mock_llm(system: str, prompt: str) -> str:
    out: dict[str, list[dict[str, str]]] = {k: [] for k in SECTIONS}
    for m in _LINE.finditer(prompt):
        for section, pattern in _RULES:
            if pattern.search(m.group("text")):
                out[section].append({"text": m.group("text"), "source": m.group("src")})
                break
    return "```json\n" + json.dumps(out, indent=2) + "\n```"


# --- Validation ------------------------------------------------------------------------
def validate(data: dict, allowed_sources: frozenset[str]) -> Brief:
    """Check shape, keep only grounded items. Raises LLMError on a malformed reply."""
    sections: dict[str, tuple[Item, ...]] = {}
    dropped = 0
    for key in SECTIONS:
        raw = data.get(key, [])
        if not isinstance(raw, list):
            raise LLMError(f"{key!r} must be a list")
        items = []
        for entry in raw:
            if not isinstance(entry, dict) or not isinstance(entry.get("text"), str):
                raise LLMError(f"items in {key!r} need a text field")
            text, source = entry["text"].strip(), str(entry.get("source", "")).strip()
            if not text:
                continue
            if source not in allowed_sources:
                dropped += 1
                continue
            items.append(Item(text, source))
        sections[key] = tuple(items)
    return Brief(sections, dropped)


def extract(ctx: DealContext, llm: LLM) -> Brief:
    reply = llm.complete(SYSTEM, build_prompt(ctx))
    return validate(parse_json(reply), ctx.sources)
