# Try SupportGuard on another knowledge base

SupportGuard ships with a small synthetic manual (Orbitly). To see how it behaves on a real knowledge base, you can point it at any folder of Markdown files. No code changes, four steps. The example below uses the public n8n documentation.

## Four steps (Windows PowerShell; on macOS or Linux use `export` instead of `$env:`)

```powershell
# 1. Get the Markdown. Any folder of .md files works; here, n8n's public docs.
git clone --depth 1 https://github.com/n8n-io/n8n-docs.git kb_sources/n8n-docs

# 2. Turn it into a SupportGuard knowledge base (about a second).
python scripts/import_kb.py kb_sources/n8n-docs/docs --out kb_sources/n8n --name n8n --topics "workflows, nodes, credentials, hosting and plans"

# 3. Switch SupportGuard to it (set this before starting anything).
$env:SUPPORTGUARD_KB_DIR = "kb_sources\n8n"

# 4. Run made-up tickets through it, with no server needed.
python scripts/try_kb.py examples/n8n_tickets.json --full
```

The same switch works everywhere: `uvicorn app.main:app` (the demo page and the webhook door) and the MCP server (add `"SUPPORTGUARD_KB_DIR": "C:\\path\\to\\kb_sources\\n8n"` to the `env` block in the Claude Desktop config, then restart Claude Desktop). To go back to Orbitly, close the window or run `Remove-Item Env:SUPPORTGUARD_KB_DIR`.

Use `--only deploy build administer` to import just some top-level folders, `--skip` to leave folders out, and `--max-sections 400` to try a small slice.

## What the import does

- One section per page, or per `##` heading when a page has them. Sections under 40 words are dropped; longer ones are cut at 450 words.
- Removed, because a sentence cannot be copied from them: front matter, code blocks, tables, images, HTML, GitBook tags such as `{% hint %}`, and link addresses (the link text stays). Pages in `changelog`, `reusable-content`, `contribute` and `_workflows` are skipped, and so are navigation files (`SUMMARY.md`).
- Every section gets a stable ID (`KB-10001`, ...), its source file and a group (the first folder). A reply can be traced back to the page it came from.
- `metadata.json` holds **placeholders**: owner = the group, audience `customer`, review every 365 days. A real owner would replace them, and `scripts/lint_kb.py`-style checks only mean something after that. Importing is a way to try SupportGuard on a real knowledge base. It is not a review of that knowledge base.
- `profile.json` and `style.json` carry the product name, so greetings and closings say "n8n Support".

## What the n8n run showed (3 December 2026 copy: 1,384 pages, 3,348 sections)

Twelve made-up tickets in [`examples/n8n_tickets.json`](../examples/n8n_tickets.json): five answerable, five that must go to a person, one vague, one off-topic. 11 of 12 went where the author guessed first. **That is a smoke test and not a measurement:** I wrote the tickets, and two small rule changes (below) were made after seeing the first run, so 11 of 12 is tuned. The tickets are not an answer key.

- Good: a webhook test-versus-production question, a Google OAuth redirect error and queue mode each got the right page, and the draft is the page's own sentences, cited.
- Weak, and honest: for "run a workflow every morning at 8" the closest page was a tutorial, not the Schedule Trigger page, so the draft is correct but not what was asked. For "old executions disappear after a few days" nothing was drafted (`LOW_CONFIDENCE`): the vocabulary check holds it back. The extractive drafter copies sentences and cannot tell a tutorial from a reference page. The model stage exists to do better, but nothing here measures it.
- Two general changes made because of this run: `workflows`, `files`, `documents`, `projects` and `credentials` count as things that can be lost (`DATA_LOSS`), and a question with fewer than two distinct topic words ("error") is never called covered, however well one word matches a page title. The 34 example tickets and the two held-out sets give the same results as before.
- A bug only a real knowledge base found: the model stage's grounding check read the "8" in "n8n" as an invented number, so a reply that named the product was rejected. Found when Claude Desktop, used as the model, had to reword a sentence to avoid the name. Digits inside a word (`n8n`, `OAuth2`, `2FA`) are now part of that word, and real numbers are still checked.
- Still Orbitly-shaped: the reason-code phrase lists, the topic classifier and the escalation paths in `data/company.json` were written for the Orbitly desk. They are generic enough for the escalation tickets above, but they were not tuned for another product.

## Licence

The n8n documentation is published under n8n's own licence (see `LICENSE.md` in their repository). Keep the copy on your computer and do not commit it: `kb_sources/` is in `.gitignore`. This repository contains only the importer and the made-up tickets.

## Using it from n8n

`examples/n8n/ticket_triage_workflow.json` is an n8n workflow you can paste onto a canvas (Ctrl+V). It takes five made-up tickets, signs each one (HMAC SHA256, the same signature the webhook checks), posts it to `/webhooks/tickets/triage`, and routes the result: answerable tickets go to a "Draft for the agent" step, the others to "Brief for a person". Set two things after pasting: the secret in the signing node (the same value as `WEBHOOK_SECRET`) and the address in the HTTP node.

n8n Cloud cannot reach `localhost`, so for a test the server is exposed with a temporary tunnel (for example `cloudflared tunnel --url http://localhost:8000`). Close it afterwards: it is public. A local n8n needs no tunnel.

**What was checked:** the workflow was run once by hand on n8n Cloud, through a tunnel to a local SupportGuard on the n8n documentation. A mistyped address made every call fail with `Method Not Allowed`; n8n still showed green ticks, because the HTTP node is set not to stop on errors. After the fix it ran. **What was not:** other n8n versions, a local n8n, and any real ticketing tool. The workflow stops at the routing.

## Connecting the ticket side

Tickets come in the way they always did: a signed `POST` to `/webhooks/tickets/triage` returns the case file (see the README). For a quick test without a server, use `scripts/try_kb.py`. Writing the result back into a ticketing system is not built: the n8n workflow above ends at the routing.
