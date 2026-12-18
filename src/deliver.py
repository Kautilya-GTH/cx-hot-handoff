"""Put the brief where CS and Professional Services already work.

    crm (preferred)  add a note on the CRM opportunity; the CRM-to-CS sync copies it
                     onto the account in the customer-success platform
    cs  (fallback)   write the note straight to the customer-success platform account
Both paths only ADD notes. Earlier versions are never edited or removed.
"""

from __future__ import annotations

import sqlite3

from src.store import CRMWriter, CSWriter

MODES = ("crm", "cs")


def deliver(conn: sqlite3.Connection, *, mode: str, opportunity_id: str, account_id: str,
            title: str, body: str, version: int, now: str) -> str:
    """Write the brief and return a link-like reference to where it landed."""
    if mode == "crm":
        note_id = CRMWriter(conn).add_note("opportunity", opportunity_id, title, body, version, now)
        sync_crm_note_to_cs(conn, account_id, title, body, now)
        return f"crm://opportunity/{opportunity_id}/notes/{note_id}"
    if mode == "cs":
        note_id = CSWriter(conn).add_account_note(account_id, title, body, "hot-handoff", now)
        return f"cs://account/{account_id}/notes/{note_id}"
    raise ValueError(f"mode must be one of {MODES}")


def sync_crm_note_to_cs(conn: sqlite3.Connection, account_id: str, title: str, body: str,
                        now: str) -> None:
    """Stand-in for the platform's own CRM-to-CS sync (not part of the workflow in production)."""
    CSWriter(conn).add_account_note(account_id, title, body, "crm-sync", now)
