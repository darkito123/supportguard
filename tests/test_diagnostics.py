"""Tests for the SQL diagnostics. Time is fixed (NOW) so the tests give the same result
on any day; they never depend on the real clock."""
from datetime import datetime, timedelta, timezone

import pytest

from app.db import connect, init_db
from app.diagnostics import QUERIES, REPEAT_WINDOW_DAYS, run_diagnostics

NOW = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def add_ticket(conn, n, customer_id, category, age):
    """Insert a ticket received `age` before NOW."""
    when = (NOW - age).isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO tickets (ticket_id, event_id, customer_id, subject, body, customer_tier,"
        " channel, category, received_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (f"T-{n}", f"evt_{n}", customer_id, "s", "b", "pro", "email", category, when),
    )


def test_all_three_queries_are_loaded_from_the_sql_file():
    assert set(QUERIES) == {"repeat_contacts", "open_incidents", "account"}


def test_repeat_contacts_counts_same_customer_same_category_inside_the_window(conn):
    add_ticket(conn, 1, "C-1", "calendar_sync", timedelta(days=2))     # counts
    add_ticket(conn, 2, "C-1", "calendar_sync", timedelta(days=3))     # counts
    add_ticket(conn, 3, "C-1", "calendar_sync", timedelta(days=6, hours=23))  # counts (just inside)
    add_ticket(conn, 4, "C-1", "calendar_sync", timedelta(days=7, hours=1))   # too old
    add_ticket(conn, 5, "C-1", "login", timedelta(days=1))              # other category
    add_ticket(conn, 6, "C-2", "calendar_sync", timedelta(days=1))      # other customer
    d = run_diagnostics(conn, "C-1", "calendar_sync", now=NOW)
    assert REPEAT_WINDOW_DAYS == 7
    assert d.prior_contacts_7d == 3


def test_the_ticket_being_triaged_does_not_count_itself(conn):
    add_ticket(conn, 1, "C-1", "calendar_sync", timedelta(days=2))
    add_ticket(conn, 2, "C-1", "calendar_sync", timedelta(days=1))
    add_ticket(conn, 3, "C-1", "calendar_sync", timedelta(minutes=1))   # the current ticket
    d = run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-3", now=NOW)
    assert d.prior_contacts_7d == 2


def test_without_customer_id_or_category_there_is_no_repeat_count(conn):
    add_ticket(conn, 1, "C-1", "calendar_sync", timedelta(days=1))
    assert run_diagnostics(conn, None, "calendar_sync", now=NOW).prior_contacts_7d == 0
    assert run_diagnostics(conn, "C-1", None, now=NOW).prior_contacts_7d == 0


def test_open_incidents_lists_only_open_components(conn):
    conn.execute("INSERT INTO incidents (component, status, opened_at) VALUES ('web-app','open','2026-11-29T09:00:00+00:00')")
    conn.execute("INSERT INTO incidents (component, status, opened_at, resolved_at)"
                 " VALUES ('calendar-sync','resolved','2026-11-20T09:00:00+00:00','2026-11-20T12:00:00+00:00')")
    assert run_diagnostics(conn, None, None, now=NOW).open_incidents == ["web-app"]


def test_no_open_incidents_gives_an_empty_list(conn):
    assert run_diagnostics(conn, None, None, now=NOW).open_incidents == []


def test_account_lookup_known_and_unknown_customer(conn):
    conn.execute("INSERT INTO customers VALUES ('C-1','Harbor Care','enterprise','active','2026-01-01T00:00:00+00:00')")
    known = run_diagnostics(conn, "C-1", None, now=NOW)
    assert (known.plan, known.account_state) == ("enterprise", "active")
    unknown = run_diagnostics(conn, "C-999", None, now=NOW)
    assert (unknown.plan, unknown.account_state) == (None, None)


def add_event(conn, n, event_id, customer_id="C-1", category="calendar_sync", age=timedelta(hours=1)):
    when = (NOW - age).isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO tickets (ticket_id, event_id, customer_id, subject, body, customer_tier,"
        " channel, category, received_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (f"T-{n}", event_id, customer_id, "s", "b", "pro", "chat", category, when),
    )


def test_messages_of_the_same_conversation_are_not_repeat_contacts(conn):
    add_event(conn, 1, "orbitly-report-7")
    add_event(conn, 2, "orbitly-report-7~r1")
    add_event(conn, 3, "orbitly-report-7~r2")
    diag = run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-3", now=NOW, event_id="orbitly-report-7~r2")
    assert diag.prior_contacts_7d == 0


def test_another_conversation_of_the_same_customer_still_counts(conn):
    add_event(conn, 1, "orbitly-report-6")
    add_event(conn, 2, "orbitly-report-6~r1")
    add_event(conn, 3, "orbitly-report-7")
    add_event(conn, 4, "orbitly-report-7~r1")
    diag = run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-4", now=NOW, event_id="orbitly-report-7~r1")
    assert diag.prior_contacts_7d == 2        # the two messages of conversation 6


def test_a_thread_name_with_sql_wildcards_is_matched_literally(conn):
    add_event(conn, 1, "a_b-1")
    add_event(conn, 2, "aXb-1~r1")             # "_" must not match any character
    diag = run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-9", now=NOW, event_id="a_b-1~r2")
    assert diag.prior_contacts_7d == 1


def test_without_an_event_id_nothing_changes(conn):
    add_event(conn, 1, "evt_x")
    assert run_diagnostics(conn, "C-1", "calendar_sync", current_ticket_id="T-9", now=NOW).prior_contacts_7d == 1
