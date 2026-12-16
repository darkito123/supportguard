# Changelog

## v1.0.0 (16 December 2026)

First release meant to be looked at by someone else.

- Live demo: SupportGuard runs as the support desk inside the Orbitly demo, with ten invented tickets and one throw-away account per visitor.
- Optional meaning check (`app/semantic.py`): small embedding models compare a held-back ticket with the manual and reorder the closest sections. They never release a ticket. Off by default; measured results, including where it does not help, are in the README.
- Drafts no longer start with "Here is what our manual says".
- Tests for tickets with two problems and for instructions hidden inside a ticket.
- README rewritten for a first-time reader; known limits listed with their issues.

## v0.2

- Fixes from the first held-out run (see "What I changed between versions" in the README).

## v0.1

- Webhook door, SQL diagnostics, rules, BM25 search with coverage check, extractive drafter, citation validator, case file, MCP server, model stage with grounding check.
