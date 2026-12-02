"""The MCP server: protocol behaviour and each tool. No MCP library, no network."""
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app import mcp_server as m

ROOT = Path(__file__).resolve().parent.parent


def call(name, **args):
    reply = m.handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                              "params": {"name": name, "arguments": args}})
    return reply["result"]


def payload(result):
    return json.loads(result["content"][0]["text"])


def test_initialize_echoes_the_clients_protocol_version_and_names_the_server():
    r = m.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert r["id"] == 1 and r["result"]["protocolVersion"] == "2025-06-18"
    assert r["result"]["serverInfo"]["name"] == "supportguard" and "tools" in r["result"]["capabilities"]


def test_initialize_without_a_version_uses_the_default():
    r = m.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r["result"]["protocolVersion"] == m.DEFAULT_PROTOCOL


def test_notifications_get_no_reply_and_ping_works():
    assert m.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert m.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"] == {}


def test_unknown_method_and_invalid_request_are_errors():
    assert m.handle_message({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"] == -32601
    assert m.handle_message({"id": 4})["error"]["code"] == -32600
    assert m.handle_message("text")["error"]["code"] == -32600


def test_tools_list_matches_the_dispatch_and_every_tool_has_a_schema():
    tools = m.handle_message({"jsonrpc": "2.0", "id": 5, "method": "tools/list"})["result"]["tools"]
    assert {t["name"] for t in tools} == set(m._DISPATCH)
    for t in tools:
        assert t["description"] and t["inputSchema"]["type"] == "object"
        for req in t["inputSchema"].get("required", []):
            assert req in t["inputSchema"]["properties"]


def test_search_manual_finds_the_right_section_and_the_coverage_verdict():
    out = payload(call("search_manual", question="How often does calendar sync?"))
    assert out["sections"][0]["id"] == "KB-204" and out["covered_by_manual"] is True
    gap = payload(call("search_manual", question="Does Orbitly sync with Apple iCloud Calendar?"))
    assert gap["covered_by_manual"] is False and "icloud" in gap["words_the_manual_never_mentions"]


def test_search_limit_is_clamped():
    assert len(payload(call("search_manual", question="calendar sync schedule", limit=99))["sections"]) <= 5
    assert len(payload(call("search_manual", question="calendar sync schedule", limit=0))["sections"]) == 1


def test_search_rejects_an_empty_question():
    r = call("search_manual", question="  ")
    assert r["isError"] is True and "non-empty" in r["content"][0]["text"]


def test_get_section_returns_text_and_governance():
    out = payload(call("get_section", section_id="KB-204"))
    assert out["title"].startswith("Calendar sync") and "15 minutes" in out["text"]
    assert out["owner"] == "Scheduling" and out["audience"] == "customer" and out["last_reviewed"]


def test_get_section_unknown_and_restricted(monkeypatch):
    assert call("get_section", section_id="KB-999")["isError"] is True
    real = m.load_metadata()
    restricted = dict(real, **{"KB-204": dict(real["KB-204"], sensitivity="restricted")})
    monkeypatch.setattr(m, "load_metadata", lambda: restricted)
    r = call("get_section", section_id="KB-204")
    assert r["isError"] is True and "restricted" in r["content"][0]["text"]


def test_check_freshness_clean_today_and_overdue_later():
    assert payload(call("check_freshness", today="2026-12-02"))["errors"] == 0
    later = payload(call("check_freshness", today="2027-06-01"))
    assert later["errors"] > 0 and later["findings"][0]["check"] == "overdue-review"
    assert call("check_freshness", today="yesterday")["isError"] is True


def test_triage_ticket_answers_escalates_and_refuses():
    ans = payload(call("triage_ticket", subject="Calendar not updating",
                       body="My Google Calendar events take ages to show up in Orbitly. How often does it sync?"))
    assert ans["action"] == "answer" and "[KB-204]" in ans["case_file"]["draft"]
    esc = payload(call("triage_ticket", subject="Account hacked",
                       body="Someone I do not know logged into our account and changed the owner email."))
    assert esc["action"] == "escalate" and esc["reason"] == "SECURITY"
    ref = payload(call("triage_ticket", subject="Poem", body="Write me a poem about my cat."))
    assert ref["action"] == "refuse"


def test_triage_ticket_is_stateless_between_calls():
    args = dict(subject="Calendar not updating", body="My Google Calendar events take ages. How often does it sync?")
    assert payload(call("triage_ticket", **args)) == payload(call("triage_ticket", **args))


def test_unknown_tool_and_bad_arguments():
    r = m.handle_message({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "nope"}})
    assert r["error"]["code"] == -32602
    assert call("get_section")["isError"] is True                       # missing argument
    assert call("get_section", section_id="KB-204", extra=1)["isError"] is True   # unexpected argument


def test_serve_reads_lines_and_writes_one_reply_per_request():
    lines = [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}), "", "not json",
             json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
             json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})]
    out = io.StringIO()
    m.serve(io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r.get("id") for r in replies] == [1, None, 2]
    assert replies[1]["error"]["code"] == -32700


def test_real_process_over_stdio_with_non_ascii_text():
    """Start the server as a separate process, the way a client would, and talk to it."""
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "triage_ticket", "arguments": {"subject": "¿Dónde está mi horario?",
                                                              "body": "No puedo ver el horario de la semana, ayuda por favor"}}}]
    proc = subprocess.run([sys.executable, "-m", "app.mcp_server"], cwd=ROOT, input="\n".join(map(json.dumps, msgs)) + "\n",
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    replies = [json.loads(x) for x in proc.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2] and proc.returncode == 0
    assert payload(replies[1]["result"])["action"] == "escalate"
