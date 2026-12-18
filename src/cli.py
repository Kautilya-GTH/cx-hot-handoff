"""Command line.

    python -m src.cli seed     --db out/handoff.sqlite
    python -m src.cli simulate --db out/handoff.sqlite --opportunity OPP-1002 \\
                               --stage "Closed Won" [--mode crm|cs] [--notify] [--llm mock]
    python -m src.cli notes    --db out/handoff.sqlite --account ACC-002
    python -m src.cli runs     --db out/handoff.sqlite
"""

from __future__ import annotations

import argparse
from pathlib import Path

from src import store
from src.deliver import MODES
from src.extract import mock_llm
from src.llm import PROVIDERS, get_llm
from src.workflow import handle_stage_change

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "deals.json"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="handoff", description="Deal-to-onboarding brief")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="load the synthetic CRM fixture")
    s.add_argument("--db", type=Path, default=Path("out/handoff.sqlite"))
    s.add_argument("--fixture", type=Path, default=FIXTURE)
    m = sub.add_parser("simulate", help="move a deal to a stage and run the workflow")
    m.add_argument("--db", type=Path, default=Path("out/handoff.sqlite"))
    m.add_argument("--opportunity", required=True)
    m.add_argument("--stage", required=True)
    m.add_argument("--mode", choices=MODES, default="crm")
    m.add_argument("--notify", action="store_true")
    m.add_argument("--llm", choices=PROVIDERS, default=None)
    n = sub.add_parser("notes", help="show CS platform notes for an account")
    n.add_argument("--db", type=Path, default=Path("out/handoff.sqlite"))
    n.add_argument("--account", required=True)
    r = sub.add_parser("runs", help="list workflow runs")
    r.add_argument("--db", type=Path, default=Path("out/handoff.sqlite"))
    args = p.parse_args(argv)

    conn = store.connect(args.db)
    try:
        if args.cmd == "seed":
            store.seed(conn, args.fixture)
            print(f"seeded {args.db}")
        elif args.cmd == "simulate":
            store.apply_stage_change(conn, args.opportunity, args.stage)
            result = handle_stage_change(conn, args.opportunity, args.stage,
                                         get_llm(args.llm, mock_llm), mode=args.mode,
                                         notify=args.notify)
            if result is None:
                print(f"stage {args.stage!r} does not trigger a brief")
            else:
                print(result.markdown)
                print(f"-> delivered to {result.location} in {result.elapsed_s:.2f}s "
                      f"(within 10-minute target: {result.within_sla})")
        elif args.cmd == "notes":
            for title, source, created in conn.execute(
                    "SELECT title, source, created_at FROM cs_notes WHERE account_id = ? "
                    "ORDER BY id", (args.account,)):
                print(f"{created}  [{source}]  {title}")
        elif args.cmd == "runs":
            for row in conn.execute("SELECT opportunity_id, stage, brief_version, mode, "
                                    "round(elapsed_s, 2), within_sla, dropped_items, llm "
                                    "FROM runs ORDER BY id"):
                print(" | ".join(str(v) for v in row))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
