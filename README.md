# CX doc handover automation

**Turns late-stage deal context into a reviewed onboarding brief, so Customer Success doesn't start from scratch.**

When a deal closes, what matters for onboarding (what was promised, the scope, the technical requirements, the risks) is buried in sales call recordings and CRM notes. Customer Success and Professional Services usually rebuild it from nothing. This workflow reads that context when a deal reaches the late stages, asks an LLM for a structured brief, checks every line against its source, and drops the brief where the CS team already works.

> **About this repo.** I designed and built this hand-off workflow. This repo is a public reference implementation of the pattern. It runs on **synthetic data only** and contains no employer code, data, customer names or internal configuration. It makes no claims about production use or results.

## How it works

```
 CRM stage change ──► Proposal / Negotiation  → brief v1 (late-stage draft)
                      Closed Won              → brief v2 (final terms)   other stages: ignored
        │
        ▼
 gather   opportunity · account · primary contact · call transcript excerpts (newest first,
          within a size budget)
        │
        ▼
 extract  LLM returns JSON: scope · commitments · technical · assumptions · risks/open items
          every item must cite a source it was given (CALL-501@00:07:45 or CRM);
          uncited or invented items are dropped and counted
        │
        ▼
 deliver  preferred: note on the CRM opportunity → synced to the CS platform account
          fallback:  note written straight to the CS platform account
          (additive only: earlier versions stay, no field is ever edited)
        │
        ▼
 notify   optional Slack message to the deal owner with a link       target: < 10 min
```

| Step | In the real setup | In this repo |
|---|---|---|
| Trigger | Workato recipe on a Salesforce opportunity stage change | `simulate` command moves the stage and runs the workflow |
| CRM inputs | Salesforce opportunity, account, primary contact | SQLite tables seeded from `fixtures/deals.json` |
| Call transcripts | Gong data, read through Snowflake | `calls` table with timestamped lines |
| Extraction | LLM with a fixed-structure prompt | pluggable LLM (offline mock by default) + strict validation |
| Delivery | Salesforce note/field synced into Gainsight, or a direct Gainsight note | `crm_notes` and `cs_notes` tables |
| Notification | Slack | local outbox, or a real Slack webhook if `SLACK_WEBHOOK_URL` is set |

## Guardrails

- **Assistive only.** The brief is marked as a draft, and a person reviews it before anything customer-facing happens.
- **No contract, entitlement or billing changes.** The CRM writer can only add notes; any attempt to write a protected field raises `ProtectedFieldError`.
- **Additive only.** Each run adds a new versioned note. Earlier briefs are never edited or deleted.
- **Grounded output.** Items that cite a source the model wasn't given are removed, and the brief says how many were removed.
- **Raw transcripts stay put.** Only short, tagged excerpts go to the model, within a size budget; the brief notes when older material was left out.
- **Timing is measured.** Every run records its time from trigger to delivery and whether it met the 10-minute target.

## Quick start

```bash
pip install -e ".[dev]"

python -m src.cli seed
python -m src.cli simulate --opportunity OPP-1002 --stage Negotiation --notify   # brief v1
python -m src.cli simulate --opportunity OPP-1002 --stage "Closed Won"           # brief v2
python -m src.cli simulate --opportunity OPP-1003 --stage Proposal --mode cs     # fallback path
python -m src.cli notes --account ACC-002
python -m src.cli runs

ruff check . && pytest -q
```

### Example output (synthetic)

```
# Onboarding brief v1 (late-stage draft): Harbor Lane - Food safety logs

## Implementation scope
- The scope is food safety logs across 25 kitchens, roughly 300 users. (CALL-601@00:12:40)

## Confirmed commitments
- We promised a dedicated implementation consultant for the first 60 days. (CALL-601@00:08:15)

## Technical considerations
- Go-live requires SSO with our identity provider and audit logs for every edit. (CALL-601@00:03:00)

## Assumptions
- We assume temperature sensors can push readings through the API every 15 minutes. (CALL-601@00:19:55)

## Risks and open items
- Risk: data residency sign-off from legal is still pending. (CALL-601@00:16:20)
```

## Using a real model

The default `mock` provider is a small keyword classifier, so the demo and tests run offline and give the same result every time. To use a real model:

```bash
export LLM_PROVIDER=anthropic   LLM_MODEL=<model id>   ANTHROPIC_API_KEY=...
# or: LLM_PROVIDER=openai  OPENAI_API_KEY=...
# or: LLM_PROVIDER=cortex  (pip install -e ".[cortex]"; SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, ...)
python -m src.cli simulate --opportunity OPP-1001 --stage Proposal
```

The same validation applies to every provider: wrong shape → error; uncited item → dropped.

## Project layout

```
fixtures/deals.json   synthetic accounts, contacts, opportunities and call transcripts
src/store.py          SQLite stand-ins for the CRM, CS platform and outbox; protected fields
src/context.py        gather CRM records and transcript excerpts within a budget
src/extract.py        prompt, offline mock model, validation and grounding check
src/brief.py          markdown brief with review banner and generation notes
src/deliver.py        CRM-note (preferred) or CS-platform-note (fallback) delivery
src/notify.py         Slack message via webhook or local outbox
src/workflow.py       trigger rules, versioning, timing
src/llm.py            pluggable providers: mock, anthropic, openai, cortex
src/cli.py            seed · simulate · notes · runs
```

## Tests

24 tests cover trigger stages, v1 → v2 versioning without overwrites, protected fields, both delivery paths, the review banner, notifications, the 10-minute timing check, stage mismatch, grounding (invented items removed and reported), malformed model replies, transcript budgeting and provider selection.

## License

MIT. See [LICENSE](LICENSE).
