"""Optional Slack notification to the account owner.

Without SLACK_WEBHOOK_URL the message goes to a local outbox table, so the demo and
tests never call the network.
"""

from __future__ import annotations

import json
import os
import sqlite3
import urllib.request


def message(owner: str, deal: str, version: int, link: str) -> str:
    return (f"Hi @{owner}, onboarding brief v{version} for *{deal}* is ready for review: {link}\n"
            "Please check it before it's shared with the customer.")


def send(conn: sqlite3.Connection, recipient: str, text: str, now: str) -> str:
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if url:
        req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(),
                                     headers={"content-type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10):  # noqa: S310 (user-configured webhook)
            pass
        return "slack"
    conn.execute("INSERT INTO outbox (channel, recipient, text, created_at) VALUES (?, ?, ?, ?)",
                 ("slack", recipient, text, now))
    conn.commit()
    return "outbox"
