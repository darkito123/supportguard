# Glossary: the terms in plain English

Each entry: the plain meaning first, then where it appears in SupportGuard.

| Term | Plain meaning | In SupportGuard |
|---|---|---|
| **Webhook** | A way for one system to send another system a message automatically when something happens ("a ticket just arrived") | `POST /webhooks/tickets` and `/webhooks/tickets/triage` (`app/webhook.py`, `app/api.py`) |
| **Signature (HMAC)** | A code that proves the message came from someone who knows the shared secret, and was not changed on the way | Checked first, on the raw bytes, before anything is read (`app/security.py`) |
| **Idempotency** | Sending the same thing twice has the same effect as sending it once | The same `event_id` is stored once; a retry gets the same case file |
| **Schema** | The agreed shape of the data (which fields, which types) | The ticket model in `app/models.py`; a missing field returns `422` |
| **Ticket** | One customer request in the support system | The input to the whole pipeline |
| **Triage** | Sorting incoming requests by what should happen to them | The eight stages in `app/triage.py` |
| **Escalation** | Passing a ticket to a person or team with more authority or skill | Route `escalate`, with a reason code |
| **Reason code** | A short label that says *why* a ticket needs a person | `SECURITY`, `BILLING_DISPUTE`, `OUTAGE`, `LOW_CONFIDENCE`... (`data/company.json`) |
| **Knowledge base (KB)** | The collection of articles that support relies on | The manual in `data/kb/orbitly_manual.md` |
| **Taxonomy** | The way knowledge is grouped and named so people can find it | The ID scheme `KB-1xx`, `KB-2xx`... (`docs/knowledge_standard.md`) |
| **Information architecture** | Deciding how content is organised, labelled and linked | The knowledge standard, the section template and the contributor guide |
| **Metadata** | Facts *about* a piece of content (who owns it, who may read it, when it was reviewed) | `data/kb/metadata.json` |
| **Governance** | The rules and checks that keep knowledge correct, current and appropriately shared | `scripts/lint_kb.py`, review dates, audience and sensitivity |
| **Freshness** | How recently content was confirmed to be correct | `last_reviewed` and `review_every_days`; overdue sections are errors |
| **Retrieval / search** | Finding the pieces of knowledge that match a question | BM25 over the manual (`app/retrieval.py`) |
| **BM25** | A classic ranking method: a section scores higher when it contains the question's rarer words more often | The search engine, written in plain Python |
| **Coverage check** | Asking "does the best match really cover this question?" instead of just "what matched best?" | Holds back tickets that use words the manual never mentions |
| **Grounding** | Answering only from a given source and showing the source | Every drafted sentence is copied from the manual and tagged `[KB-xxx]` |
| **Citation** | The pointer from a statement back to its source | The `[KB-xxx]` tag after each sentence |
| **Validator** | An independent check that a draft really follows the rules | `app/validator.py`: every sentence cited, cited section exists, sentence found in it |
| **Hallucination** | A model stating something plausible that its source does not support | Measured as 0 on the example tickets; the validator blocks it by design |
| **Human in the loop** | A person reviews and decides before anything reaches the customer | Every ticket ends with an agent; nothing is sent automatically |
| **Case file** | Everything the agent needs about one ticket, in one place | `app/handoff.py` |
| **Evaluation harness** | A program that runs tickets with known right answers and counts how often the system agrees | `evals/run_evals.py` |
| **Held-out set** | Test tickets nobody tuned the system against | `evals/heldout/`; the first run on them is kept in `evals/results/` |
| **Recall / precision** | Recall: of the cases that needed escalation, how many were caught. Precision: of those escalated, how many truly needed it | Reported for escalations by the harness |
| **LLM** | A large language model, the kind of AI that reads and writes text | Planned for a later stage; today no model is used |
| **RAG** | "Retrieval-augmented generation": a model answers with retrieved knowledge in front of it | The planned model stage would work this way, with the citation validator still in place |
| **MCP (Model Context Protocol)** | A standard way for an AI model to use tools and read data sources | Planned: tools for account state or status; or SupportGuard itself offered as a tool |
| **Connector / adapter** | A small piece that translates one system's data into the shape another expects | Not built; the ticket and knowledge-source mapping is described in the README roadmap |
| **Context layer / company brain** | One governed place where people and AI agents get reliable company knowledge | What the knowledge standard, metadata and linter are small-scale examples of |
| **Champion** | A person in a team who looks after that team's knowledge | The reviewer role in `docs/contributor_guide.md` |
