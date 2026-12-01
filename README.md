# SupportGuard

**A self-hosted support triage engine that prepares every ticket for a human agent: a cited draft reply when the manual covers it, a reasoned brief when it does not.**

SupportGuard ingests support tickets via JSON webhooks, stores them in SQLite, runs diagnostic SQL against ticket history, and drafts answers using retrieval over a product manual. Every factual sentence must carry an inline citation to a knowledge-base section; if it can't, no answer is invented: the ticket goes to the agent as a brief with a reason code. **A person always makes the final call.**

It ships with an automated evaluation harness (34 test cases) that measures citation precision, hallucination rate, and escalation accuracy, so the guardrails are tested, not assumed.

> All data in this repository is synthetic. The product ("Orbitly", a fictional B2B scheduling SaaS), customers, and tickets are invented. No employer data, tickets, prompts, or code were used.

## Status (work in progress)

| Part | State |
|---|---|
| Webhook ingestion (HMAC check, schema validation, idempotency, SQLite) | Built and covered by tests |
| Synthetic knowledge base and seed data | Built |
| Topic classifier (keywords), SQL diagnostics (repeat contact, open incidents, account) | Built and covered by tests |
| Demo page: 1) the fictional company, 2) a manual reader, 3) a ticket inbox showing each pipeline stage and the case file the agent receives | Built. The 4 broken-request cases run end to end and, like every example, are compared with their answer key |
| Manual search (BM25) and coverage check | Built and covered by tests; tuned on the example cases, see Limitations |
| Escalation rules (one per reason code) and the final route (answer / escalate / refuse) | Built and covered by tests; example score is optimistic, see Limitations |
| Extractive drafter, citation validator, hand-off case file | Built and covered by tests. The drafter copies sentences from ONE manual section, so the checker cannot fail on its output today; it is the safety net for a later LLM drafter (see Limitations) |
| Evaluation harness (`evals/run_evals.py`) | Built and covered by tests. Runs the 34 example cases and held-out ticket files; the results table below is filled after the real run |

Sections below describe the intended design. Retrieval will start as BM25 only, and the first answer
drafter will be extractive (it quotes cited sentences from the manual) so results are reproducible
without an LLM. Embeddings and an LLM drafter are planned as optional plug-ins. Results tables stay
empty until they are produced by a real run.

---

## Design decision: a human always reviews

SupportGuard does not remove the support agent. It sits in front of the agent and does the preparation, so the agent's job becomes reviewing instead of researching and writing:

- **Ticket the manual covers:** the agent receives a ready draft with a citation after every claim. Checking it and sending it is the whole job.
- **Ticket that needs a decision or action** (security, refunds, data loss, legal, outage, repeat contact, priority customer): the agent receives a brief with the reason code, the history and the relevant manual sections. No answer is drafted for things the manual does not say.
- **Ticket that is not support** (off-topic, attempts to override the rules): the agent receives it marked as such, with a suggested polite decline.

The target is to cut handling time on routine tickets from minutes of research and writing to a short review. That is a hypothesis taken from the author's support work, **not a result of this project**: SupportGuard measures routing and citation quality on synthetic tickets, not handling time. The risk of this design is reviewer over-trust (approving a wrong draft without looking), which is why each claim carries its citation, so a check takes seconds.

## Why this exists

AI agents now resolve a large share of tier-1 support. The hard part is the boundary: knowing when an answer is grounded, when it's a guess, and when a human must take over. SupportGuard is a small, inspectable implementation of that boundary:

- **Grounded or silent.** No citation → no claim.
- **Escalate by rule, not by vibe.** Security, billing disputes, data loss, legal requests, and low retrieval confidence always route to L2.
- **Measure it.** Every change to prompts, retrieval, or thresholds is re-scored against the same test suite.

## Architecture

```
            ┌──────────────┐   POST /webhooks/tickets (JSON, HMAC-signed)
 client ───▶│  FastAPI     │──▶ validate (Pydantic) ──▶ dedupe (event_id) ──▶ SQLite
            └──────┬───────┘
                   │
                   ▼
            ┌──────────────┐   1. rule-based escalation checks (keywords, tier, category)
            │  Triage      │   2. SQL diagnostics (repeat contact, open incidents, account state)
            │  pipeline    │   3. retrieve top-k KB chunks (embeddings + BM25)
            └──────┬───────┘   4. draft answer with inline [KB-xxx] citations
                   │           5. citation validator: every claim maps to a retrieved chunk
   6. hand-off: case file for the human agent, who reviews and sends
                   ▼
        reject_payload(4xx)  |  case file for a human agent:
                                 draft reply + citations  |  brief + reason code  |  suggested decline
```

## Features

| Area | What it does |
|---|---|
| Webhook ingestion | `POST /webhooks/tickets` with schema validation, HMAC-SHA256 signature check, idempotency on `event_id`, clear 4xx error bodies |
| SQL diagnostics | Queries in `app/diagnostics.sql`: repeat-contact detection, open incidents per component, account plan/state lookup |
| Retrieval | Hybrid BM25 + embedding search over `data/kb/orbitly_manual.md`, chunked by section ID |
| Citation enforcement | Answers are rejected and re-routed to escalation if any sentence lacks a `[KB-xxx]` tag or cites a chunk that wasn't retrieved |
| Escalation guardrails | Deterministic rules run *before* the LLM; confidence threshold runs *after* retrieval |
| Evaluation | `evals/cases.jsonl` (34 cases) + `evals/run_evals.py` producing a metrics table and a per-case failure report |

## Quickstart

Requirements: Python 3.10 or newer. No GPU, no cloud service, no database server (SQLite is built into Python). Search is pure Python.

```bash
git clone https://github.com/<your-username>/supportguard.git
cd supportguard
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # set LLM provider/model and WEBHOOK_SECRET
python scripts/seed_db.py     # synthetic customers + ticket history
uvicorn app.main:app --reload
```

Then open **http://localhost:8000** for the demo page. It has three tabs:

1. **The company**: what the fictional product (Orbitly) is, its roles, plans, customers, current
   incidents, what SupportGuard may do with a ticket, and why a ticket is handed to a person.
2. **The manual**: every section of the product manual, readable, with a plain word filter.
3. **Triage a ticket**: pick an example (or write your own). The page shows the answer key (what
   should happen, and why), then the case file the human agent would receive (draft reply with
   clickable citations, or a brief, or a suggested decline), then every pipeline stage in order.
   The "Broken requests" examples send malformed or unsigned webhooks and
   compare the server's answer with the key.

On Windows you can also double-click `run_demo.bat`. The demo page is for local use only: the
server signs the request on behalf of the browser.

Send a signed test ticket from the command line:

```bash
python scripts/send_ticket.py examples/ticket_calendar_sync.json
```

Or with curl (unsigned requests are rejected with `401`):

```bash
curl -i -X POST http://localhost:8000/webhooks/tickets \
  -H "Content-Type: application/json" \
  -H "X-Signature: sha256=<hmac>" \
  -d @examples/ticket_calendar_sync.json
```

Example response:

```json
{
  "ticket_id": "T-10442",
  "action": "answer",
  "answer": "Calendar sync runs every 15 minutes [KB-204]. To force a resync, open Settings → Integrations → Google Calendar and select Resync now [KB-205].",
  "citations": ["KB-204", "KB-205"],
  "retrieval_confidence": 0.82,
  "diagnostics": {"repeat_contact_7d": false, "open_incident": null}
}
```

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

### What I changed between versions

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
│   ├── main.py            # FastAPI app and webhook endpoint
│   ├── models.py          # Pydantic ticket schema
│   ├── security.py        # HMAC verification
│   ├── kb.py              # splits the manual into sections
│   ├── company.py         # company profile + live state for the demo page
│   ├── cases.py           # eval cases, background setup, plain-language answer key
│   ├── demo.py            # backend of the demo page
│   ├── triage.py          # pipeline: rules → SQL → retrieval → draft → validate
│   ├── retrieval.py       # BM25 search + coverage check
│   ├── rules.py           # reason-code rules and the final route
│   ├── draft.py           # extractive drafter (copies cited sentences) + decline text
│   ├── validator.py       # citation checker, independent of the drafter
│   ├── handoff.py         # the case file for the human agent
│   └── diagnostics.sql    # SQL diagnostic queries
├── docs/
│   └── style_guide.md     # how replies and briefs are worded
├── data/
│   ├── kb/orbitly_manual.md
│   └── company.json       # company profile, actions, reason-code definitions
├── evals/
│   ├── cases.jsonl
│   ├── run_evals.py       # runs sets of tickets, writes the report
│   ├── holdout.py         # reads held-out tickets from a text file
│   └── report.md          # generated
├── examples/              # sample webhook payloads
├── scripts/               # seed_db.py, send_ticket.py
├── tests/                 # unit tests (pytest)
└── README.md
```

The wording rules for replies (what, what it means, what next; no blame; ask only for what is needed) are in [`docs/style_guide.md`](docs/style_guide.md).

## Limitations

- **The rules are phrase patterns, written by someone who had seen the example cases.** Each rule implements one reason-code definition (`data/company.json`), and the phrase lists come from those definitions and general support knowledge, not from copying case sentences. Even so, on the 30 example tickets all 9 must-escalate, all 6 trap and all 3 off-topic tickets are routed as the key says, which says little about tickets written in different words. The real test is tickets written afterwards and never used to adjust the rules; their results go in the table below, whatever they show. The first such test was two sets of 22 tickets (see Results): 9 passed, so the rules were revised, and those 22 tickets are no longer untouched. Keyword rules also miss misspellings and indirect wording (for example a security problem described without any of the listed phrases), and they can fire on innocent text. The tests include near misses for exactly that. One such gap was found by a ticket the author wrote after the first version (an Enterprise customer whose calendar "is not syncing" was not recognised as blocked, because the list only had words like "fails" and "error"). It was fixed in a general way, so that ticket no longer counts as untouched.

- **The coverage check is vocabulary-based, and tuned on the example cases.** The manual search (BM25) scores how well words match, which cannot tell "the manual covers this" from "the manual shares a few words with this". Coverage therefore also looks for question words the manual has never seen (`apple`, `iCloud`, `GraphQL`). On the 30 example tickets this holds back all 6 traps but also 3 of the 12 answerable tickets (AC-06, AC-08, AC-12), because they use words the manual does not (`lisbon`, `unauthorized`, `report`). On the held-out tickets it held back 5 of 6 answerable ones (customer words such as `deputy`, `front desk`, `migrating`, `historical`). A small synonym list (`bump`, `dump`, `resend`, `deputy`) fixed some of them, but it was written after seeing those tickets, and it cannot be the real fix: only a model that understands the ticket can tell a customer's own nouns from a feature the manual lacks. Also, search ranked the wrong section first for one held-out ticket (KB-402 over KB-403 for a webhook retry question, because both mention retries). The design leans toward holding back, since a human reviews anyway and a wrong draft is the worse error. A word list (`FILLER`) and two thresholds were set while looking at these cases, so the numbers will be optimistic for new tickets. The score floor (5.0) is a guess: no example case needs it, it only stops vague one-word questions such as "seats".

- **The drafter is extractive and uses one section.** It copies up to 3 sentences from the best-matching section, so a ticket that asks two things gets an answer to one of them, and a copied sentence can be correct and still not what the customer asked. The reply is stiff on purpose: it cannot say anything the manual does not say. The citation checker is independent of the drafter, but with this drafter it cannot fail (every sentence is copied from the section it cites). Its tests use hand-written bad drafts: a made-up ID, the wrong section, an uncited sentence, an invented sentence, one changed number. It checks exact text, so a drafter that rephrases would need a different check.

- **Synthetic KB and tickets; real-world ticket language is messier.** The held-out tickets were written by AI agents (one that had read this README, one given only a customer-side description of the product), with the expected outcome decided by the author before the run.
- 34 cases is a regression suite, not a statistically robust benchmark.
- **English only.** The phrase lists and the manual vocabulary are English. A ticket in another language is mostly held back as `LOW_CONFIDENCE` because the manual has none of its words: a person still sees it, but the reason shown is the wrong one, and a security problem described in French is not recognised as security.

## Roadmap

- [ ] Add an LLM as a second flagger: it may only ADD escalations (for example a security problem in another language), never remove one the rules found. Measure missed flags on the held-out tickets with and without it
- [ ] Italian-language test cases
- [ ] Prompt-injection cases (tickets that try to override instructions)
- [ ] Dashboard of escalation reasons over time
- [ ] Docker Compose for one-command setup

## License

MIT
