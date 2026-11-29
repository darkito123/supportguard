"""What the demo page shows about the fictional company.

Two sources:
  * `data/company.json`  - the written profile, the three actions, the escalation reason codes.
                           This file is the single place where reason codes are defined.
  * the database         - customers, tickets and incidents (invented, made by scripts/seed_db.py).
"""
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

from app.kb import load_articles

ROOT = Path(__file__).resolve().parent.parent
COMPANY_FILE = ROOT / "data" / "company.json"


def load_company(path: Path = COMPANY_FILE) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def reason_by_code(company: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    return {r["code"]: r for r in company["reasons"]}


def live_state(conn: sqlite3.Connection, company: Dict[str, Any]) -> Dict[str, Any]:
    """Customers and incidents from the database, plus the status of each product part."""
    customers = [
        dict(row) for row in conn.execute(
            "SELECT c.customer_id, c.name, c.plan, c.account_state AS state,"
            "       (SELECT COUNT(*) FROM tickets t WHERE t.customer_id = c.customer_id) AS tickets"
            " FROM customers c ORDER BY c.customer_id"
        )
    ]
    open_incidents = {
        row["component"]: row["opened_at"]
        for row in conn.execute("SELECT component, opened_at FROM incidents WHERE status = 'open'")
    }
    incidents = [
        dict(row) for row in conn.execute(
            "SELECT component, status, opened_at, resolved_at FROM incidents"
            " ORDER BY opened_at DESC LIMIT 5"
        )
    ]
    components = [
        {**c, "status": "incident" if c["id"] in open_incidents else "operational",
         "since": open_incidents.get(c["id"])}
        for c in company["components"]
    ]
    return {"customers": customers, "incidents": incidents, "components": components}


def overview(conn: sqlite3.Connection, example_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Everything the 'company' and 'manual' tabs need, in one response."""
    company = load_company()
    manual = load_articles()

    # Which example tickets are answered from which section (for the "cited by" links).
    cited_by: Dict[str, List[str]] = {}
    for case in example_cases:
        for kb_id in case["expected"].get("required_citations", []):
            cited_by.setdefault(kb_id, []).append(case["id"])
    for article in manual["articles"]:
        article["cited_by"] = cited_by.get(article["id"], [])

    live = live_state(conn, company)
    company = {**company, "components": live["components"]}
    return {
        "company": company,
        "customers": live["customers"],
        "incidents": live["incidents"],
        "manual": manual,
    }
