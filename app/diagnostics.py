"""SQL diagnostics: facts about the customer and the system, read from SQLite.

This module REPORTS facts. It does not decide what to do about them. For example it says
"this customer wrote 3 times about calendar_sync in the last 7 days", and the triage rules
(a later module) decide whether that means escalate.

The SQL lives in app/diagnostics.sql so it can be read as plain SQL. Here we only load it
and run it.
"""
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

SQL_FILE = Path(__file__).with_name("diagnostics.sql")
REPEAT_WINDOW_DAYS = 7


def load_queries(path: Path = SQL_FILE) -> Dict[str, str]:
    """Split diagnostics.sql into {query_name: sql} using the '-- name: x' marker lines."""
    text = path.read_text(encoding="utf-8")
    # re.split with a capture group returns [before, name1, body1, name2, body2, ...]
    parts = re.split(r"^-- name:\s*(\w+)\s*$", text, flags=re.MULTILINE)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2])}


QUERIES = load_queries()


@dataclass(frozen=True)
class Diagnostics:
    prior_contacts_7d: int          # earlier tickets, same customer + category, last 7 days
    open_incidents: List[str]       # components with an open incident, e.g. ["web-app"]
    plan: Optional[str]             # None if the customer is unknown
    account_state: Optional[str]    # None if the customer is unknown


def run_diagnostics(
    conn: sqlite3.Connection,
    customer_id: Optional[str],
    category: Optional[str],
    current_ticket_id: str = "",
    now: Optional[datetime] = None,
    event_id: str = "",
) -> Diagnostics:
    """Collect the facts for one ticket.

    `now` can be passed in so tests are deterministic; real code leaves it as None.
    """
    now = now or datetime.now(timezone.utc)
    # Timestamps are stored as ISO text in UTC ("2026-11-29T12:00:00+00:00"). With the same
    # format and timezone everywhere, comparing the text alphabetically is the same as
    # comparing the times.
    since = (now - timedelta(days=REPEAT_WINDOW_DAYS)).isoformat(timespec="seconds")

    # Follow-ups in one conversation share a thread (see diagnostics.sql) and do not count against each other.
    thread = event_id.split("~")[0] if event_id else ""
    thread_like = thread.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "~%"

    prior = 0
    if customer_id and category:  # without both we cannot say "same customer, same issue"
        prior = conn.execute(
            QUERIES["repeat_contacts"],
            {
                "customer_id": customer_id,
                "category": category,
                "since": since,
                "current_ticket_id": current_ticket_id,
                "thread": thread,
                "thread_like": thread_like,
            },
        ).fetchone()[0]

    incidents = [row[0] for row in conn.execute(QUERIES["open_incidents"]).fetchall()]

    plan = account_state = None
    if customer_id:
        row = conn.execute(QUERIES["account"], {"customer_id": customer_id}).fetchone()
        if row:
            plan, account_state = row[0], row[1]

    return Diagnostics(prior, incidents, plan, account_state)
