"""SQLite schema and connection helper (standard library only)."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id   TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    plan          TEXT NOT NULL CHECK (plan IN ('starter','pro','business','enterprise')),
    account_state TEXT NOT NULL CHECK (account_state IN ('active','trial','suspended')),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tickets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id     TEXT UNIQUE,
    event_id      TEXT NOT NULL UNIQUE,      -- idempotency key: one row per delivered event
    customer_id   TEXT,
    subject       TEXT NOT NULL,
    body          TEXT NOT NULL,
    customer_tier TEXT NOT NULL,
    channel       TEXT NOT NULL,
    category      TEXT,                      -- filled in by triage (step 2)
    status        TEXT NOT NULL DEFAULT 'received',
    received_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tickets_customer_time ON tickets (customer_id, received_at);

CREATE TABLE IF NOT EXISTS incidents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    component   TEXT NOT NULL,               -- e.g. web-app, api, calendar-sync, webhooks
    status      TEXT NOT NULL CHECK (status IN ('open','resolved')),
    opened_at   TEXT NOT NULL,
    resolved_at TEXT
);
"""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
