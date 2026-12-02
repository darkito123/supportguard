# Using SupportGuard from an AI assistant (MCP)

MCP (Model Context Protocol) is a standard way for an AI application, such as Claude Desktop, to use outside tools. SupportGuard includes a small MCP server, `app/mcp_server.py`, so an assistant can use the governed product manual and the triage engine as tools instead of guessing.

The server is **read-only**: no tool changes the manual, the database or any ticket, and none sends anything. It needs no library and no network: it speaks the protocol over standard input and output, one JSON message per line.

## The tools

| Tool | What it does | Inputs |
|---|---|---|
| `search_manual` | Ranks manual sections for a question and says whether the manual really covers it (words it never mentions are listed). Returns titles and scores, not full text | `question`, optional `limit` (1 to 5, default 3) |
| `get_section` | One section's full text plus its governance data: owner, audience, sensitivity, last review date. Sections marked `restricted` are refused | `section_id`, for example `KB-204` |
| `check_freshness` | Runs the knowledge linter: overdue reviews, missing owner or audience, vague or over-long text, near-duplicate content | optional `today` (YYYY-MM-DD) |
| `triage_ticket` | Runs the full triage on one ticket and returns the case file: a cited draft, or a brief with a reason code, or a suggested decline. For an *answer* it also returns a `context_pack`: the manual sections the assistant may use, the first draft and the instructions. For a vague ticket the manual does not cover (`LOW_CONFIDENCE`) the pack asks for an information request instead of an answer | `subject`, `body`, optional `plan` (starter, pro or enterprise), optional `open_incident` (a component such as `calendar-sync`) |
| `verify_reply` | Checks the reply the assistant wrote from the pack: one sentence per line, each ending with `[KB-xxx]` (for an information request, `[TICKET]` is also allowed). Returns the draft for the reviewer (with markers) and the customer copy (no markers, with greeting and closing), or the problems. A `suspicious` risk verdict turns the ticket into an escalation. See [model_stage.md](model_stage.md) | `subject`, `body`, `reply_body`, optional `risk`, `risk_reason`, `plan`, `open_incident` |

`triage_ticket` runs on a throw-away in-memory database, so it **does not know the customer's history**. It will not notice a repeat contact. An open incident can be simulated with the `open_incident` argument.

## Connect it to Claude Desktop

1. In Claude Desktop open **Settings, Desktop app, Extensions**, and under **Local MCP servers** click **Edit config**.
2. In the file that opens, add a top-level `mcpServers` entry (a sibling of the other top-level keys, not nested inside them). Use the full paths on your machine:

```json
{
  "mcpServers": {
    "supportguard": {
      "command": "C:\\path\\to\\supportguard\\.venv\\Scripts\\python.exe",
      "args": ["-m", "app.mcp_server"],
      "env": { "PYTHONPATH": "C:\\path\\to\\supportguard" }
    }
  }
}
```

On macOS or Linux the command is `/path/to/supportguard/.venv/bin/python`.

3. Quit Claude Desktop completely (from the system tray, not just the window) and open it again. The server should show as **Running** under Local MCP servers.
4. In a new chat, try:
   - "Use SupportGuard to search the manual for calendar sync."
   - "Use SupportGuard to triage this ticket: my account may have been hacked, someone logged in from another country."
   - "Use SupportGuard to check which manual sections are overdue for review as of 2027-06-01."

You can also run the server by hand to see it start: `python -m app.mcp_server` (it waits for input; stop it with Ctrl+C).

## What was checked

The server was connected to Claude Desktop and the three requests above were run:

- the search returned KB-204 and KB-205 for calendar sync;
- the security ticket was escalated with reason code `SECURITY`, no answer was drafted, and the closest sections were listed as "not a confirmed answer";
- the freshness check, run as of 2027-06-01, reported all 15 sections as overdue, which is correct for a manual last reviewed in mid-November 2026.

The tests in `tests/test_mcp_server.py` cover the tool functions, the protocol messages and a real subprocess over standard input and output, including non-ASCII text.

## Limits

- Read-only by design. There is no tool to edit the manual or send anything to a customer.
- `verify_reply` uses a lexical grounding check, weaker than the word-for-word citation check; it catches invented numbers, plan names and sections but not every wrong claim. A person reads every reply.
- `search_manual` and `triage_ticket` use the same keyword search as the rest of the project. The tools do not add any language-model understanding of their own: the assistant that calls them does the reading.
- English only. A ticket in another language is passed to a person as `LOW_CONFIDENCE`, as in the rest of SupportGuard.
- Tested with Claude Desktop only. The protocol implementation is small and follows the public specification, but other MCP clients were not tried.
- The assistant decides how to word the answer. SupportGuard returns exact data (section IDs, reason codes, dates), and the wording and language of the reply come from the assistant. A person still reviews anything that goes to a customer.
