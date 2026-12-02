"""SupportGuard as an MCP server: the governed manual and the triage, offered to AI agents as tools.

MCP (Model Context Protocol) is a standard way for an AI application to use outside tools. This file
speaks the protocol over standard input and output: one JSON message per line in, one per line out.
It needs no library. It implements only what is needed for tools: initialize, ping, tools/list and
tools/call.

Tools:
  search_manual   rank manual sections for a question, with the coverage verdict
  get_section     one section's full text and its governance data (owner, audience, review date)
  check_freshness the knowledge linter's findings (overdue reviews, missing data, vague text)
  triage_ticket   run the full triage on one ticket and return the case file (no customer history)

Everything the tools return is computed by the same code the rest of the repository uses. Nothing is
changed by any tool: this server is read-only, and `triage_ticket` works on a throw-away in-memory
database.

Run it:  python -m app.mcp_server
"""
import json
import sys
from datetime import date
from typing import Any, Dict, List, Optional, TextIO

from app.api import receive_and_triage
from app.db import connect, init_db
from app.governance import lint, load_metadata
from app.kb import load_articles
from app.retrieval import default_index
from app.security import sign

SERVER_NAME = "supportguard"
SERVER_VERSION = "0.2.0"
DEFAULT_PROTOCOL = "2024-11-05"
_INTERNAL_SECRET = "mcp-internal"      # signs the ticket on the way into the in-process door

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_manual",
        "description": "Search the product manual. Returns the best sections with scores, and whether the manual "
                       "really covers the question (words it never mentions are listed).",
        "inputSchema": {"type": "object", "properties": {
            "question": {"type": "string", "description": "The customer's question, in their words"},
            "limit": {"type": "integer", "description": "How many sections to return (1 to 5, default 3)"}},
            "required": ["question"]},
    },
    {
        "name": "get_section",
        "description": "Get one manual section by ID (for example KB-204): full text plus owner, audience, "
                       "sensitivity and last review date.",
        "inputSchema": {"type": "object", "properties": {
            "section_id": {"type": "string", "description": "A section ID such as KB-204"}},
            "required": ["section_id"]},
    },
    {
        "name": "check_freshness",
        "description": "Run the knowledge linter on the manual: overdue reviews, missing owner or audience, "
                       "vague or over-long text, near-duplicate content.",
        "inputSchema": {"type": "object", "properties": {
            "today": {"type": "string", "description": "Optional date YYYY-MM-DD to check against (default: today)"}}},
    },
    {
        "name": "triage_ticket",
        "description": "Triage one support ticket and return the case file for the human agent: a cited draft, or a "
                       "brief with a reason code, or a suggested decline. Does not know the customer's history.",
        "inputSchema": {"type": "object", "properties": {
            "subject": {"type": "string"},
            "body": {"type": "string"},
            "plan": {"type": "string", "description": "Customer plan: starter, pro or enterprise (default pro)"}},
            "required": ["subject", "body"]},
    },
]


class ToolError(Exception):
    """A problem with the arguments or the request, reported to the caller as a tool error."""


# ---- the tools: plain functions, tested without any protocol ----

def search_manual(question: str, limit: int = 3) -> Dict[str, Any]:
    if not isinstance(question, str) or not question.strip():
        raise ToolError("question must be a non-empty string")
    limit = max(1, min(5, int(limit)))
    index = default_index()
    hits = index.search(question, k=limit)
    coverage = index.check_coverage(question, hits)
    return {
        "covered_by_manual": coverage.covered,
        "coverage_reason": coverage.reason,
        "words_the_manual_never_mentions": coverage.unknown,
        "sections": [{"id": h.id, "title": h.title, "score": round(h.score, 2), "matched_words": h.matched}
                     for h in hits],
    }


def get_section(section_id: str) -> Dict[str, Any]:
    articles = {a["id"]: a for a in load_articles()["articles"]}
    if section_id not in articles:
        raise ToolError(f"unknown section {section_id!r}; IDs look like KB-204")
    meta = load_metadata().get(section_id, {})
    if meta.get("sensitivity") == "restricted":
        raise ToolError(f"{section_id} is restricted and is not served by this tool")
    a = articles[section_id]
    return {"id": a["id"], "title": a["title"], "text": "\n\n".join(a["paragraphs"]),
            "owner": meta.get("owner"), "audience": meta.get("audience"), "sensitivity": meta.get("sensitivity"),
            "last_reviewed": meta.get("last_reviewed"), "review_every_days": meta.get("review_every_days")}


def check_freshness(today: Optional[str] = None) -> Dict[str, Any]:
    try:
        when = date.fromisoformat(today) if today else None
    except ValueError:
        raise ToolError("today must be a date like 2026-12-02")
    findings = lint(when)
    return {"errors": sum(f.level == "error" for f in findings),
            "warnings": sum(f.level == "warning" for f in findings),
            "findings": [{"level": f.level, "section": f.section, "check": f.check, "message": f.message}
                         for f in findings]}


def triage_ticket(subject: str, body: str, plan: str = "pro") -> Dict[str, Any]:
    event = {"event_id": "mcp-1", "ticket": {"subject": subject, "body": body, "customer_tier": plan,
                                              "channel": "chat"}}
    raw = json.dumps(event).encode("utf-8")
    conn = connect(":memory:")
    try:
        init_db(conn)
        status, result = receive_and_triage(raw, sign(_INTERNAL_SECRET, raw), conn, _INTERNAL_SECRET)
    finally:
        conn.close()
    if status not in (200, 201) or "case_file" not in result:
        raise ToolError(result.get("message", "the ticket was rejected") if isinstance(result, dict) else "rejected")
    return {"action": result["action"], "reason": result["reason"], "headline": result["headline"],
            "case_file": result["case_file"]}


_DISPATCH = {"search_manual": search_manual, "get_section": get_section,
             "check_freshness": check_freshness, "triage_ticket": triage_ticket}


# ---- the protocol ----

def _ok(msg_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _err(msg_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _tool_result(payload: Any, is_error: bool = False) -> Dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle_message(msg: Any) -> Optional[Dict[str, Any]]:
    """One incoming message -> the reply, or None when no reply is due (notifications)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid request")
    method, msg_id, params = msg["method"], msg.get("id"), msg.get("params") or {}
    is_notification = "id" not in msg

    if method == "initialize":
        version = params.get("protocolVersion") if isinstance(params, dict) else None
        return _ok(msg_id, {"protocolVersion": version or DEFAULT_PROTOCOL,
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}})
    if method == "ping":
        return _ok(msg_id, {})
    if method == "tools/list":
        return _ok(msg_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        args = (params.get("arguments") if isinstance(params, dict) else None) or {}
        if name not in _DISPATCH:
            return _err(msg_id, -32602, f"Unknown tool: {name}")
        try:
            return _ok(msg_id, _tool_result(_DISPATCH[name](**args)))
        except ToolError as e:
            return _ok(msg_id, _tool_result(f"Error: {e}", is_error=True))
        except TypeError as e:           # missing or unexpected arguments
            return _ok(msg_id, _tool_result(f"Error: bad arguments ({e})", is_error=True))
    if is_notification:                   # e.g. notifications/initialized: no reply
        return None
    return _err(msg_id, -32601, f"Method not found: {method}")


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply: Optional[Dict[str, Any]] = _err(None, -32700, "Parse error")
        else:
            reply = handle_message(msg)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=True) + "\n")
            stdout.flush()


if __name__ == "__main__":
    # Windows consoles default to a legacy encoding; the protocol is UTF-8.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    serve()
