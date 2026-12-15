"""Forgetting a deleted conversation, so it stops counting as a repeat contact."""
import json

import pytest

from app.api import forget_thread
from app.db import connect, init_db
from app.security import sign

SECRET = "test-secret"


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def add(conn, n, event_id):
    conn.execute(
        "INSERT INTO tickets (ticket_id, event_id, customer_id, subject, body, customer_tier, channel, category, received_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (f"T-{n}", event_id, "C-1", "s", "b", "pro", "chat", "calendar_sync", "2026-12-14T10:00:00+00:00"))
    conn.commit()


def forget(conn, thread, signature=None):
    raw = json.dumps({"thread": thread}).encode()
    return forget_thread(raw, sign(SECRET, raw) if signature is None else signature, conn, SECRET)


def events(conn):
    return sorted(r["event_id"] for r in conn.execute("SELECT event_id FROM tickets"))


def test_a_thread_and_its_follow_ups_are_deleted_and_others_are_kept(conn):
    for n, e in enumerate(["orbitly-report-1", "orbitly-report-1~r1", "orbitly-report-1~r2", "orbitly-report-10", "orbitly-report-2"]):
        add(conn, n, e)
    status, body = forget(conn, "orbitly-report-1")
    assert status == 200 and body["deleted"] == 3
    assert events(conn) == ["orbitly-report-10", "orbitly-report-2"]      # 10 is not 1


def test_older_orbitly_follow_ups_with_dash_r_are_forgotten_too_but_not_lookalikes(conn):
    for n, e in enumerate(["orbitly-report-1", "orbitly-report-1-r1", "orbitly-report-1-resend", "orbitly-report-11-r1"]):
        add(conn, n, e)
    assert forget(conn, "orbitly-report-1")[1]["deleted"] == 2
    assert events(conn) == ["orbitly-report-1-resend", "orbitly-report-11-r1"]


def test_wildcards_in_the_name_are_literal(conn):
    add(conn, 1, "a_b")
    add(conn, 2, "aXb~r1")
    assert forget(conn, "a_b")[1]["deleted"] == 1 and events(conn) == ["aXb~r1"]


def test_a_bad_signature_deletes_nothing(conn):
    add(conn, 1, "orbitly-report-1")
    assert forget(conn, "orbitly-report-1", signature="sha256=nope")[0] == 401
    assert events(conn) == ["orbitly-report-1"]


def test_bad_bodies_are_refused(conn):
    add(conn, 1, "orbitly-report-1")
    for body in (b"nope", b"{}", json.dumps({"thread": ""}).encode(), json.dumps({"thread": "a~b"}).encode(),
                 json.dumps({"thread": "x" * 101}).encode(), json.dumps({"thread": 5}).encode()):
        status, _ = forget_thread(body, sign(SECRET, body), conn, SECRET)
        assert status in (400, 422)
    assert events(conn) == ["orbitly-report-1"]


def test_forgetting_ends_the_repeat_contact_count(conn):
    from datetime import datetime, timezone
    from app.diagnostics import run_diagnostics
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    for n, e in enumerate(["orbitly-report-1", "orbitly-report-2", "orbitly-report-3"]):
        add(conn, n, e)
    assert run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-9", now=now, event_id="orbitly-report-4").prior_contacts_7d == 3
    for e in ("orbitly-report-1", "orbitly-report-2", "orbitly-report-3"):
        forget(conn, e)
    assert run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-9", now=now, event_id="orbitly-report-4").prior_contacts_7d == 0
