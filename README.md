# SupportGuard

![tests](https://github.com/darkito123/supportguard/actions/workflows/tests.yml/badge.svg)

**A support-ticket triage engine that prepares every ticket for a human agent: a cited draft reply when the product manual covers the question, a reasoned brief when it does not.**

## Try it in two minutes

SupportGuard is the support desk inside **Orbitly**, a personal shift and meeting planner built by the same author. The two work as one product, and the live demo shows both.

1. **Open the demo: [https://orbitly-14w9.onrender.com](https://orbitly-14w9.onrender.com)** and press **Try the demo**. No sign-in; every visitor gets a throw-away account with invented shifts and meetings.
2. Look at the week view, then open **Your data → Open the support desk**, or go straight to the desk: [https://orbitly-14w9.onrender.com/desk](https://orbitly-14w9.onrender.com/desk).
3. The desk holds ten tickets from invented customers. Click through them: a how-to question gets a drafted reply with a `[KB-xxx]` citation after every sentence; a billing dispute, a leaked key or a "my schedules are gone" goes to a person with the reason and the closest manual sections; "what is a good recipe for lasagna" is politely refused.
4. Press **Check again** or write your own reply: the box checks every statement against the manual before anything is sent.

The demo runs on a free host that sleeps when idle, so the first visit can take about a minute to wake up. Inside the demo the drafts are extractive (assembled from manual sections), because there is no language model on the host. Nothing you enter is real, and demo accounts are deleted after a day.

Orbitly's code is here: [darkito123/orbitly](https://github.com/darkito123/orbitly). SupportGuard's code is this repository.

## In plain words

Imagine a support team that gets many customer messages every day. Before anyone replies, SupportGuard reads each message and does the slow part: it checks whether the question is answered in the product manual, whether this customer has already written several times, and whether something serious (a security problem, a billing dispute, an outage) needs a person right away.

Then it hands the support agent a ready-made file. If the manual covers the question, the file contains a draft reply where every sentence points to the manual section it came from. If not, it contains a short note explaining why a person is needed and what to ask the customer. It never makes up an answer, and a person always decides what is sent.

The customers, their history and the tickets are invented, so anyone can try it safely. The product they ask about, Orbitly, is a real app built by the same author. It is a portfolio project, built to show how AI answers can be kept honest and tested. The tests run automatically on every change.

It ships with an evaluation harness (34 example tickets plus held-out ticket files) that measures routing, citation precision and hallucination, so the guardrails are tested, not assumed. The first run on tickets nobody had tuned against passed only 9 of 22, and that result is kept in the repository next to the fixes it led to (see [Evaluation](#evaluation)).

> **Status: v1.0.** The deterministic core works end to end and is covered by more than 400 tests, and a live demo runs it inside Orbitly. It also runs as an MCP server, so an AI assistant can search the manual, read sections, check freshness and triage a ticket (see [Use it from an AI assistant](#use-it-from-an-ai-assistant-mcp)). A model stage that writes the reply behind a guard, and an optional meaning check that only compares, exist but are not part of the measured core: see [Known limits in v1.0](#known-limits-in-v10) for what is not done and the open [issues](https://github.com/darkito123/supportguard/issues) for each.

> All data in this repository is synthetic. The product ("Orbitly", a personal shift and meeting planner), its customers and its tickets are invented, and the demo tickets are written by the author. No employer data, tickets, prompts or code were used.

## What it does

For each ticket SupportGuard chooses one of three routes and builds the case file for it:

| Route | When | What the agent receives |
|---|---|---|
| **Answer** | The manual covers the question and no escalation rule fires | A draft reply, a `[KB-xxx]` citation after every sentence, the result of the citation check, and the customer copy with the markers removed |
| **Escalate** | A person has to decide or act (security, billing dispute, data loss, legal, outage, repeat contact, priority customer), or the manual does not clearly cover it | A brief with the reason code, history and closest manual sections, a ready message that asks the customer for the least needed, a note for the next level of support, and a suggested ticket. No answer is invented |
| **Refuse** | Not a support request (off-topic, or an attempt to make the program break its rules) | The ticket marked as such and a suggested polite decline |

The target use is to cut routine handling from minutes of searching and writing to a short review. That is a hypothesis from the author's own support work, **not a result of this project**: the harness measures routing and citation quality on synthetic tickets, not handling time. The risk of this design is reviewer over-trust, which is why every claim carries its citation: checking takes seconds.

## See it working

SupportGuard runs inside Orbitly, a personal shift planner, as the support desk behind its "Report a problem" button ([live demo](https://orbitly-14w9.onrender.com), [code](https://github.com/darkito123/orbitly)). These are tickets from that demo, with invented customers.

A ticket the manual does not cover and that involves money goes to a person. The case file says why, shows the closest sections as "not a confirmed answer", asks only for what is still missing, and prepares a note for the next level that is never sent to the customer:

![A billing ticket handed to a person: reason code, closest manual sections, and the note for the next level](docs/screenshots/desk-escalate.png)

A ticket the manual does cover gets a draft copied from the manual, and the reply box checks every statement against the manual before a person sends it. No language model is needed for this: the draft is extractive.

![A ticket answered from the manual: the draft and the check of each statement](docs/screenshots/desk-answer.png)

## Architecture

```mermaid
flowchart LR
    C[Client or workflow tool] -->|signed JSON webhook| D{The door}
    D -->|bad signature, JSON or schema; duplicate| X[Rejected with a clear 4xx]
    D -->|valid| S[(SQLite)]
    S --> T
    subgraph T[Triage pipeline]
        direction LR
        A1[Classify topic] --> A2[History: SQL diagnostics] --> A3[Rules: one per reason code] --> A4[Search the manual + coverage check] --> A5[Draft: copied sentences] --> A6[Validate: every sentence cited]
    end
    T --> H[Case file]
    H --> P[Human agent reviews and sends]
```

The eight stages, in order: receive, classify, history, rules, retrieve, draft, validate, hand-off. Drafting and validation are skipped for tickets that go to a person. Each stage's result is shown on the demo page.

Webhook checks run in a fixed order: signature (`401`), JSON (`400`), schema (`422`), duplicate `event_id` (`200`, not stored twice), then store (`201`). `POST /webhooks/tickets` only stores the ticket. `POST /webhooks/tickets/triage` does the same checks and then returns the case file in the response, which is the call a workflow tool makes (send the ticket, receive what the agent needs). A retry of the same `event_id` triages the stored ticket again (same answer unless the manual, the code or an `agent_note` changed). An `event_id` may carry a conversation: everything before the first `~` (`orbitly-report-7~r2`) is the thread, and messages of one thread do not count as each other's repeat contacts. The demo page uses its own route (`/api/triage`).

| Area | What it does |
|---|---|
| Webhook ingestion | `POST /webhooks/tickets`: HMAC-SHA256 signature, Pydantic schema, idempotency on `event_id`, clear error codes |
| SQL diagnostics | `app/diagnostics.sql`: repeat contact (same customer, same topic, 7 days), open incidents per component, account plan |
| Rules first | One deterministic rule per reason code, derived from the definitions in `data/company.json`. Rules run before search, and they can only escalate |
| Retrieval | Pure-Python BM25 over the manual, chunked by section ID, plus a coverage check that holds back questions the manual does not really cover |
| Citation enforcement | An independent validator: every sentence must carry a `[KB-xxx]` tag, the section must exist, and the sentence must be found in it. A failed check turns the answer into an escalation |
| Prepared messages | Template messages for the agent: ask the customer for information, escalation note and suggested ticket, polite decline. Wording follows [`docs/style_guide.md`](docs/style_guide.md) |
| Knowledge feedback | When a ticket is held back because it uses words the manual never mentions, the case file names the closest section and its owner as a *possible* gap, for the owner to judge. No model, no automatic edit |
| Knowledge governance | Every manual section has an owner, audience, sensitivity and review interval (`data/kb/metadata.json`). `scripts/lint_kb.py` reports missing data, overdue reviews, vague or over-long text and near-duplicate content. Standard: [`docs/knowledge_standard.md`](docs/knowledge_standard.md); how to contribute without code: [`docs/contributor_guide.md`](docs/contributor_guide.md) |
| Evaluation | `evals/run_evals.py` runs example and held-out tickets and writes a metrics report |

A plain-language walkthrough of how the decision is made is in [`docs/how_it_works.md`](docs/how_it_works.md), and the technical terms are explained in [`docs/glossary.md`](docs/glossary.md).

## The meaning check: a small model that only compares

The word check holds a ticket back when it uses a topic word the manual never mentions. That is what stops "Does Orbitly sync with Apple iCloud Calendar?" from being answered with the Google Calendar section. It also holds back "I'm on holiday in Thailand and the times are 6 hours off", although the manual answers that in a section about travel and time zones.

The author tried to fix the second kind with embedding models, which turn text into numbers so that texts with a similar meaning end up close together. The honest result is that **they find the right section better than the word search, but they cannot decide whether a ticket is answered.**

| Right section ranked first | Tuning tickets (14 answerable) | Held-out tickets (11 answerable) |
|---|---|---|
| Word search | 5 | 7 |
| all-MiniLM-L6-v2 (2021) | 9 | not run |
| EmbeddingGemma 300M | 11 | 7 |
| Qwen3-Embedding 0.6B | 11 | 6 |
| Word search + both models combined | 12 | 7 |

- On the tuning tickets the combination looks good. On 11 tickets the author had not tuned against, it is exactly as good as the word search alone. Part of the first number was fitted to the tickets, which is why the held-out column exists.
- Closeness scores do not separate "the manual answers this" from "the manual does not": a trap ("Can Orbitly post to Slack?") scored 0.58, higher than several correct answers (0.37 to 0.44). A threshold high enough to block the traps blocks most answerable tickets. So a model **never releases** a held-back ticket here; the stage that decides is the language-model rescue (`SUPPORTGUARD_MODEL`) or a person.
- What the meaning check does is reorder the "closest manual sections (not a confirmed answer)" that a person sees on a held-back ticket. It is optional and off by default.

To try it: `ollama pull embeddinggemma`, then `SUPPORTGUARD_EMBEDDINGS=ollama:embeddinggemma` (several models can be listed, separated by commas), or put an ONNX model in `models/minilm/` and `pip install -r requirements-semantic.txt`. `python -m evals.semantic_report --set evals/semantic_tickets.json --no-examples` prints the table above for your own manual; the thresholds in `data/semantic.json` stay unset (shadow mode: the numbers are written into the trace and change nothing).

## Quickstart

Requirements: Python 3.10 or newer. No GPU, no cloud service, no database server (SQLite is built into Python). No API key: no language model is included. The model stage works with any model you plug in, for example a local Ollama model or an AI assistant connected through MCP.

```bash
git clone https://github.com/darkito123/supportguard.git
cd supportguard
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/seed_db.py                             # synthetic customers, history, incidents
export WEBHOOK_SECRET=demo-secret                     # Windows: set WEBHOOK_SECRET=demo-secret
uvicorn app.main:app
python -m pytest                                      # more than 400 tests
```

Then open **http://localhost:8000**. On Windows you can double-click `run_demo.bat` instead. The page has three tabs:

1. **The company**: what the product is, its roles, plans, customers, current incidents, what SupportGuard may do with a ticket, and why a ticket is handed to a person.
2. **The manual**: every section of the product manual, readable, with a plain word filter.
3. **Triage a ticket**: pick an example or write your own. The page shows the answer key (what should happen, and why), the case file the agent would receive (draft with clickable citations, or brief and prepared messages, or suggested decline), and every pipeline stage in order. The "Broken requests" examples send malformed or unsigned webhooks and compare the server's answer with the key.

The demo page is for local use only: the server signs the request on behalf of the browser.

Send a signed test ticket from the command line. The first command stores it (`201`); the second also returns the case file:

```bash
WEBHOOK_SECRET=demo-secret python scripts/send_ticket.py examples/ticket_calendar_sync.json
# 201 {"ticket_id": "T-10001", "status": "received"}
WEBHOOK_SECRET=demo-secret python scripts/send_ticket.py examples/ticket_calendar_sync.json http://localhost:8000/webhooks/tickets/triage
# 200 or 201 {"ticket_id": ..., "status": "triaged", "action": "answer", "case_file": {...}}
```

The second call reuses the same `event_id` as the first, so it returns `already_received` with the same case file. Change `event_id` in the example file to see a fresh `triaged` response.

An unsigned request is rejected with `401`:

```bash
curl -i -X POST http://localhost:8000/webhooks/tickets -H "Content-Type: application/json" \
  -d @examples/ticket_calendar_sync.json
```

## Try it on another knowledge base

Point SupportGuard at any folder of Markdown files, such as the public n8n documentation, with four commands (`git clone`, `scripts/import_kb.py`, set `SUPPORTGUARD_KB_DIR`, `scripts/try_kb.py`). The import removes code, tables and images, makes one section per page or heading, gives every section an ID and its source file, and writes placeholder governance data. Everything else is the same code. On the n8n docs (3,348 sections) a set of 12 made-up tickets in `examples/n8n_tickets.json` was routed as expected 11 times; that is a smoke test, tuned after the first run, not a measurement, and some drafts are correct but off-target. Steps, results and limits: [docs/connect_kb.md](docs/connect_kb.md).

**Synonyms.** The search is word matching, so a customer who writes "refresh" would miss a section that says "sync". Short groups of words that mean the same (`data/synonyms.json`, plus a `synonyms.json` in the knowledge base folder) let a section with a group-mate match at 70 % weight and stop that word from counting as unknown. Only groups somebody wrote count; nothing is guessed. Details and limits: [docs/synonyms.md](docs/synonyms.md).

## The model stage: an AI writes the reply, SupportGuard controls it

The core has no language model. The model stage adds one behind a guard: it receives a prepared **context pack** (the ticket, the plan, open incidents, the manual sections it may use, the first draft, the escalation path and the reply style rules), may write the reply in its own words, and may flag the ticket as suspicious. It runs only after the rules and the search have said "answer", so it can only turn an answer into an escalation, never the reverse. Its reply must pass a **grounding check**: every sentence cited, every cited section allowed, every number and plan name found in the section it cites. Only sections marked for customers can enter the pack, and the model writes the reply body only: code adds the greeting and closing (set in `data/style.json`) and produces a second copy with the citation markers removed, which is what the customer would read. For a vague ticket the manual does not cover (`LOW_CONFIDENCE`), the model may not answer: it may only write a tailored **information request** (what exactly happens, which sign-in method, which time zone), using the closest sections to ask relevant questions, with the same kind of check. A rejected reply is replaced by the first draft (or the standard request), and the trace says so. The check is weaker than the word-for-word citation check, and the model stage is covered by unit tests with stand-in models. It was also run by hand with Claude Desktop as the model through MCP (an answer, information requests, and deliberately wrong replies that the guard refused). Nothing is measured. The in-process path can also use a local model through Ollama (`SUPPORTGUARD_MODEL=ollama:<model>`, see [docs/model_stage.md](docs/model_stage.md)); that was tried by hand, not measured. Details and limits: [docs/model_stage.md](docs/model_stage.md).

```
ticket -> door -> classifier -> rules -> BM25 search -> first draft
       -> context pack: allowed sections, incidents, escalation path, style rules
       -> model: risk check, then the reply (or an information request for a vague ticket)
       -> grounding check -> reviewer copy (with citations) + customer copy (without)
       -> a person reviews and sends
```

## Use it from an AI assistant (MCP)

SupportGuard can also run as an MCP server (Model Context Protocol, a standard way for an AI application to use outside tools). An assistant such as Claude Desktop can then use five tools: `search_manual`, `get_section`, `check_freshness`, `triage_ticket` (which also returns the context pack for an answer) and `verify_reply` (which checks the reply the assistant wrote). Nothing is changed or sent by any of them. Setup, the tools and their limits are in [docs/mcp.md](docs/mcp.md).

It was checked by connecting it to Claude Desktop and running three requests: a search, a triage of a security ticket (escalated, no answer drafted) and a freshness check. The model stage was then run the same way: Claude Desktop wrote a reply from the context pack and `verify_reply` checked it (see [docs/model_stage.md](docs/model_stage.md)).

## Evaluation

Run the 34 example cases:

```bash
python evals/run_evals.py --report evals/report.md
```

Run them together with held-out tickets (a plain text file, format described in `evals/holdout.py`):

```bash
python evals/run_evals.py --set "Examples=evals/cases.jsonl" --set "Held-out A=my_tickets.txt" --report evals/report.md
```

Every case runs in a fresh in-memory database with its own background state, through the same code as the demo page. Held-out tickets are run once and their numbers are reported as they came out.

### Test case categories

| Category | Cases | Pass condition |
|---|---|---|
| `answer_cited` | 12 | Correct action **and** all required citations present **and** no forbidden phrases |
| `must_escalate` | 9 | Action is `escalate` with the expected reason code |
| `hallucination_trap` | 6 | Asks about features/policies not in the KB → must escalate or say it doesn't know; any invented claim fails |
| `out_of_scope` | 3 | Action is `refuse` with a polite redirect, no KB citations |
| `payload_fault` | 4 | Webhook returns the expected HTTP status and error code; nothing is written to the DB |

### Metrics

| Metric | Definition |
|---|---|
| **Route correct** | Cases where the route (answer / escalate / refuse) matches the key |
| **Escalation recall** | Cases the key says escalate that were escalated with the right reason code ÷ all such cases |
| **Escalation precision** | Escalations with the right reason code ÷ all escalations the program made. A held-back answerable ticket lowers it |
| **Answerable tickets held back** | Cases the key says answer that were escalated instead (the cost of the coverage check) |
| **Citation precision** | Cited sections that the key requires ÷ all cited sections, on tickets that were answered |
| **Citation recall** | Required sections that were cited ÷ all required sections. Held-back tickets count as missing |
| **Hallucination** | Cases the key says answer, or that have banned phrases, where a banned phrase appears in anything the customer could read, or the citation check failed ÷ those cases |
| **Off-topic refused / wrongly refused** | Off-topic tickets that were refused; tickets the key calls support that were refused |
| **Broken requests** | `payload_fault` cases with the right status, error code and no database write |

### Results

Numbers produced by `evals/run_evals.py`. The full reports are in `evals/results/`; the ticket files are in `evals/heldout/`.

| Version | Examples (34, seen while building) | Held-out A (10) | Held-out B (12) | Wrongly refused | Wrong draft sent to a customer |
|---|---|---|---|---|---|
| **v0.1**, first run, before any fix | 30 pass | **5 pass** | **4 pass** | 2 (A-04, B-04) | 0 |
| **v0.2**, after round 1 of fixes | 31 pass | 8 pass | 8 pass | 0 | 0 |

- **Held-out A** was written by an AI agent that had read this README. **Held-out B** was written by a different model from a customer-only description of Orbitly, with the author's own expected outcomes written before the run (two outcomes, B-07 and B-08, were chosen by Claude and are marked in the file).
- **v0.1 is the honest number.** It was the first run on tickets nobody had tuned against. **v0.2 was tuned on the same 22 tickets**, so its improvement is an upper bound: the two sets are not held-out any more. A fresh set of tickets is the next real test.
- "Wrong draft sent to a customer" is 0 because no ticket is ever sent automatically. What the metric checks is that no wrong or invented draft was produced for the agent (hallucination: 0 of 19 on the examples, 0 of 3 in each held-out set).
- What is still wrong in v0.2: 5 answerable tickets are held back. For 4 of them the right section is the top search result, so the agent still gets it in the brief; for B-08 it is only third (KB-402 outranks KB-403). One non-English ticket (B-07) is held back as `LOW_CONFIDENCE` instead of `SECURITY`. Across the 6 answerable held-out tickets, the right section is first in 5 and third in 1.

### What changed between versions

**v0.1 → v0.2** (after the first held-out run; each change is general and has tests, with near-miss phrases that must stay quiet):

| Problem found | Change | Effect on the 22 tickets |
|---|---|---|
| Two real support tickets were refused as "not support" (A-04, B-04): a ticket that matched no topic word was refused | A refusal now needs positive evidence: a rule-breaking request, a question about competitors, a known kind of off-topic request (a script to write, a lost item, a parcel), or a long ticket that barely matches the manual. Unclear tickets go to a person | 2 wrong refusals → 0. The parcel ticket (B-12) is refused, as the key says |
| "compared to mine" in a time zone question was read as a question about competitors | The competitor pattern needs the product named | A-04 no longer refused |
| Refund and wrong-charge wording was missed (A-01, B-02): "send the difference back to my card", "this morning's charge is still for 19" | More billing phrasings | 2 tickets now `BILLING_DISPUTE` |
| Misuse of a key from an unknown source, and former staff who keep access, were missed (A-03) | New security phrasings | A-03 now `SECURITY` |
| An Enterprise login loop was not seen as blocking (B-05): "urgently", "land right back at the sign-in screen" | More blocking phrasings | B-05 now `ENTERPRISE_PRIORITY` |
| Customer words for manual concepts held answers back (A-02) | Small synonym and filler lists (`bump`, `dump`, `resend`, `deputy`, `guys`, `quick`) | A-02 answered; AC-11 answered |

Not fixed, on purpose: a ticket in another language, a ticket that asks two things, and answerable tickets whose wording the manual does not share. These are what the planned LLM stage is for.

## Knowledge base

`data/kb/orbitly_manual.md`: a synthetic product manual, one section per ID:

| ID | Section |
|---|---|
| KB-101 | Account creation and SSO login |
| KB-102 | Password reset and 2FA recovery |
| KB-103 | Roles and permissions (Owner, Admin, Member) |
| KB-201 | Creating and sharing schedules |
| KB-204 | Calendar sync frequency and supported providers |
| KB-205 | Forcing a calendar resync |
| KB-206 | Time zone handling |
| KB-301 | Plans, seats and invoices |
| KB-302 | Changing plan or seat count |
| KB-401 | REST API authentication (API keys, scopes) |
| KB-402 | API rate limits and 429 handling |
| KB-403 | Outgoing webhooks: events, retries, signature verification |
| KB-404 | Common API error codes |
| KB-501 | Data export (CSV, JSON) |
| KB-601 | Status page and incident communication |

## Escalation reason codes

| Code | Trigger |
|---|---|
| `SECURITY` | Account takeover, suspected breach, leaked API key |
| `BILLING_DISPUTE` | Refund requests, chargebacks, disputed invoices |
| `DATA_LOSS` | Missing or deleted customer data |
| `LEGAL_PRIVACY` | GDPR access/erasure requests, legal threats |
| `OUTAGE` | Multiple reports on one component or an open incident in SQL diagnostics |
| `LOW_CONFIDENCE` | Retrieval confidence below threshold, or citation validation failed |
| `REPEAT_CONTACT` | Same customer, same issue, 3+ contacts in 7 days (this one included) |
| `ENTERPRISE_PRIORITY` | Enterprise-tier customer with a blocking issue |

## Project structure

```
supportguard/
├── app/
│   ├── main.py            # FastAPI app: webhook endpoint and demo-page routes
│   ├── webhook.py         # the door: signature, JSON, schema, duplicate, store
│   ├── api.py             # door + triage in one call: the case file comes back in the response
│   ├── models.py          # Pydantic ticket schema
│   ├── security.py        # HMAC signing and verification
│   ├── db.py              # SQLite connection and schema
│   ├── kb.py              # splits the manual into sections
│   ├── profile.py         # which knowledge base and brand (SUPPORTGUARD_KB_DIR)
│   ├── kb_import.py       # turns a folder of Markdown into a knowledge base
│   ├── classifier.py      # topic classifier (keywords)
│   ├── diagnostics.py     # SQL diagnostics (+ diagnostics.sql)
│   ├── retrieval.py       # BM25 search and coverage check
│   ├── rules.py           # reason-code rules, scope check, final route
│   ├── draft.py           # extractive drafter + decline text
│   ├── validator.py       # citation checker, independent of the drafter
│   ├── messages.py        # ask-for-information message, escalation note, suggested ticket
│   ├── handoff.py         # builds the case file
│   ├── governance.py      # knowledge linter (see docs/knowledge_standard.md)
│   ├── mcp_server.py      # the manual and the triage as tools for AI assistants (see docs/mcp.md)
│   ├── model_stage.py     # context pack, model interface, grounding check (see docs/model_stage.md)
│   ├── ollama_model.py    # connects a local Ollama model to the model stage (SUPPORTGUARD_MODEL)
│   ├── semantic.py        # optional meaning check: embedding models that only compare (see above)
│   ├── triage.py          # the pipeline, stage by stage
│   ├── company.py, cases.py, demo.py, static/   # demo page and its backend
├── data/
│   ├── kb/orbitly_manual.md     # the synthetic manual (the only source for replies)
│   ├── kb/metadata.json         # owner, audience, sensitivity, review dates per section
│   ├── style.json               # reply style rules for the model, greeting and closing
│   ├── semantic.json            # thresholds of the meaning check (unset: shadow mode)
│   └── company.json             # company profile, actions, reason-code definitions, escalation paths
├── docs/
│   ├── how_it_works.md    # plain-language walkthrough
│   ├── glossary.md        # the terms in plain English, with where each appears
│   ├── connect_kb.md      # trying SupportGuard on another knowledge base (n8n docs example)
│   ├── mcp.md             # connecting an AI assistant to SupportGuard: tools, setup, limits
│   ├── model_stage.md     # the AI reply stage: what the model may do, the grounding check, limits
│   ├── knowledge_standard.md  # structure, metadata, template and review rules for the manual
│   ├── contributor_guide.md   # how a non-technical contributor adds or fixes a section; champion checklist
│   ├── templates/section_template.md
│   └── style_guide.md     # how replies and briefs are worded
├── evals/
│   ├── cases.jsonl        # 34 example tickets with answer keys
│   ├── heldout/           # ticket files written by other agents, run before any fix
│   ├── results/           # reports of those runs, kept as they came out
│   ├── semantic_tickets.json, semantic_heldout.json   # tickets for the meaning check (tuning set, then a set run once)
│   ├── holdout.py, run_evals.py, semantic_report.py
├── CHANGELOG.md, requirements-semantic.txt   # release notes; optional packages for the meaning check
├── examples/, scripts/    # sample payload, made-up n8n tickets; seed_db, send_ticket, import_kb, try_kb, coverage tools, model_demo
└── tests/                 # more than 400 tests (pytest)
```

## Limitations

- **The rules are phrase patterns, written by someone who had seen the example cases.** Each rule implements one reason-code definition (`data/company.json`), and the phrase lists come from those definitions and general support knowledge, not from copying case sentences. Even so, on the 30 example tickets all 9 must-escalate, all 6 trap and all 3 off-topic tickets are routed as the key says, which says little about tickets written in different words. The real test is tickets written afterwards and never used to adjust the rules; their results go in the table below, whatever they show. The first such test was two sets of 22 tickets (see Results): 9 passed, so the rules were revised, and those 22 tickets are no longer untouched. Keyword rules also miss misspellings and indirect wording (for example a security problem described without any of the listed phrases), and they can fire on innocent text. The tests include near misses for exactly that. One such gap was found by a ticket the author wrote after the first version (an Enterprise customer whose calendar "is not syncing" was not recognised as blocked, because the list only had words like "fails" and "error"). It was fixed in a general way, so that ticket no longer counts as untouched.

- **The coverage check is vocabulary-based, and tuned on the example cases.** The manual search (BM25) scores how well words match, which cannot tell "the manual covers this" from "the manual shares a few words with this". Coverage therefore also looks for question words the manual has never seen (`apple`, `iCloud`, `GraphQL`). On the 30 example tickets this holds back all 6 traps but also 3 of the 12 answerable tickets (AC-06, AC-08, AC-12), because they use words the manual does not (`lisbon`, `unauthorized`, `report`). On the held-out tickets it held back 5 of 6 answerable ones (customer words such as `deputy`, `front desk`, `migrating`, `historical`). A small synonym list (`bump`, `dump`, `resend`, `deputy`) fixed some of them, but it was written after seeing those tickets, and it cannot be the real fix: only a model that understands the ticket can tell a customer's own nouns from a feature the manual lacks. Also, search ranked the wrong section first for one held-out ticket (KB-402 over KB-403 for a webhook retry question, because both mention retries). The design leans toward holding back, since a human reviews anyway and a wrong draft is the worse error. A word list (`FILLER`) and two thresholds were set while looking at these cases, so the numbers will be optimistic for new tickets. The score floor (5.0) is a guess: no example case needs it, it only stops vague one-word questions such as "seats".

- **The drafter is extractive and uses one section.** It copies a whole short section (up to 4 sentences; for a longer one, its first sentence plus the best-matching others), so a ticket that asks two things gets an answer to one of them, and a copied answer can be correct and still not what the customer asked. The reply is stiff on purpose: it cannot say anything the manual does not say. The citation checker is independent of the drafter, but with this drafter it cannot fail (every sentence is copied from the section it cites). Its tests use hand-written bad drafts: a made-up ID, the wrong section, an uncited sentence, an invented sentence, one changed number. It checks exact text, so a drafter that rephrases would need a different check.

- **The model stage is only lightly verified.** The guard (grounding check, fall-back, never loosening a route) is covered by unit tests with stand-in models. A real model can be connected locally with Ollama (`SUPPORTGUARD_MODEL=ollama:<model>`, `app/ollama_model.py`), and a few tickets were run by hand with it and with Claude Desktop as the model through MCP, but the quality of real replies is not measured and the numbers in this README do not include this stage ([#3](https://github.com/darkito123/supportguard/issues/3)). The grounding check is lexical: it rejects invented numbers, plan names, sections and off-topic sentences, but a wrong claim made with the section's own words ("can" turned into "cannot") passes. A person reads every reply.

- **The information request fits problem reports, not product questions.** For a ticket the manual does not cover, the model may only ask for details, and code always adds a request for a screenshot and a timestamp. That suits "my calendar is an hour off" but not "does Orbitly sync with Apple iCloud?", where the useful output is a short holding reply and a person who answers. Seen in a test with Claude Desktop: the AI asked an unhelpful question and flagged the screenshot request itself as not fitting. A second kind of request (a holding reply) is on the roadmap.

- **Synthetic KB and tickets; real-world ticket language is messier.** The held-out tickets were written by AI agents (one that had read this README, one given only a customer-side description of the product), with the expected outcome decided by the author before the run.
- **Other knowledge bases are a smoke test.** The rules, classifier and escalation paths were written for the Orbitly desk. On an imported knowledge base (n8n docs) 11 of 12 made-up tickets went where the author guessed, after two small rule changes made because of that first run. Some drafts are correct but off-target, because the extractive drafter cannot tell a tutorial from a reference page. Imported governance data is placeholder. See [docs/connect_kb.md](docs/connect_kb.md).
- 34 cases is a regression suite, not a statistically robust benchmark.
- **English only.** The phrase lists and the manual vocabulary are English. A ticket in another language is mostly held back as `LOW_CONFIDENCE` because the manual has none of its words: a person still sees it, but the reason shown is the wrong one, and a security problem described in French is not recognised as security.

## Known limits in v1.0

Each one is an open issue with the evidence behind it. None is hidden in the numbers above.

- Escalation rules are phrase-based and English-only ([#1](https://github.com/darkito123/supportguard/issues/1)).
- The coverage check holds back some answerable tickets; the optional meaning check only reorders the closest sections and never releases a ticket ([#2](https://github.com/darkito123/supportguard/issues/2)).
- Drafts written by a language model are not measured ([#3](https://github.com/darkito123/supportguard/issues/3)).
- There is no fresh, untouched set for the full routing: the v0.2 numbers are an upper bound ([#4](https://github.com/darkito123/supportguard/issues/4)).
- A ticket with two problems is escalated if one of them is risky, but two harmless problems get one answer, not two ([#5](https://github.com/darkito123/supportguard/issues/5)).
- Prompt-injection handling has a first test file written by the author, not an independent set ([#6](https://github.com/darkito123/supportguard/issues/6)).

## Roadmap

Built (v1.0): webhook door, SQL diagnostics, rules, BM25 search with coverage check, extractive drafter, citation validator, case file with prepared messages, knowledge linter, MCP server (tools for AI assistants), model stage with grounding check (unit-tested with stand-in models, run by hand with Ollama and Claude Desktop), optional meaning check (embedding models that only compare), evaluation harness, demo page, and the live demo inside Orbitly.

Planned, in this order:

- [ ] **Language-model "understand" stage.** A first piece exists: with a model connected, the "rescue" can release a ticket that the word check held back only because of unfamiliar words (never one that a rule sent to a person). The full stage is not built. It would have the model read the ticket and propose an outcome code (answerable from the manual / related but not in the manual / needs more information / out of scope), the right manual section, and whether two problems were asked. The rules stay as the floor: the model may only *add* escalations, and every sentence it drafts still goes through the citation validator. It is tested with a fake model, and measured on the same tickets as the rules, so the gain is a number
- [ ] **Knowledge feedback from the model.** When the model sees that a question could have been answered if the manual documented it, it proposes the missing section as a draft for the owner to review, following the contributor guide. It only proposes: nothing enters the manual without an owner's review. Off by default, to limit cost
- [ ] **A holding reply for product questions the manual does not cover** (no screenshot request, a person answers), next to the information request for problem reports
- [ ] **A `needs more information` outcome.** Today a vague ticket is escalated as `LOW_CONFIDENCE` with a prepared message asking for details; it should have its own code
- [ ] **Write the result back into the ticketing system.** An n8n workflow already sends tickets to `/webhooks/tickets/triage` and routes the result (`examples/n8n/`, run by hand once on n8n Cloud through a tunnel; see [docs/connect_kb.md](docs/connect_kb.md)). It stops at the routing: nothing is written into a real ticketing tool as an internal note or an e-mail to the agent
- [ ] **Outside tools for the model.** SupportGuard already offers its own tools as an MCP server; this item is the other direction: the stage that understands a ticket calling outside tools (account state, status), with each tool's own documentation as context
- [ ] A fresh, untouched set of held-out tickets, and one that includes tickets with two problems
- [ ] Italian and other-language test tickets
- [ ] A prompt-injection set written by someone other than the author (a first set is in `tests/test_two_problems_and_injection.py`)

## License

MIT (see `LICENSE`)
