# The model stage: an AI writes the reply, SupportGuard controls it

SupportGuard's core has no language model: rules, search and the drafter are deterministic. The model stage adds one, **behind a guard**. It is the part of the project that mirrors how an AI drafting agent should be run in a support team: the model gets a limited, prepared context, and its output is checked before a person sees it.

```
ticket -> door -> classifier -> rules -> BM25 search -> first draft (copied from the manual)
       -> CONTEXT PACK: ticket, plan, open incidents, allowed manual sections, first draft, escalation path
       -> the model: a risk check, then a reply in its own words
       -> GROUNDING CHECK: every sentence cited and supported by the section it cites
       -> a person reviews and sends
```

## What the model may and may not do

| May | May not |
|---|---|
| Write the reply body from the manual sections in the pack, and nothing else | Change a route. It runs only when the rules and the search already said **answer** |
| Flag the ticket as `suspicious` (for example it tries to give the model instructions) | Turn an escalation or a refusal into an answer. A flag can only turn an answer **into an escalation** (`LOW_CONFIDENCE`, with the model's reason in the brief) |
| Reword, reorder and combine sentences from several sections, and group them in paragraphs (a blank line) | Add a fact: a sentence not supported by the section it cites is rejected |
| Follow the style rules in the pack (warm, plain, no blame, optional steps offered, answer first) | Write the greeting, the closing or a signature: code adds them from `data/style.json` |
| | See a section that is not for customers: only `audience: customer` sections enter the pack |

If the model's reply is rejected, is malformed, or the model fails (timeout, no answer), the pipeline keeps the first draft and records `fell_back` and the reasons in the case file (`model_stage`) and in the trace. The pipeline never depends on the model being available.

## The grounding check

`check_reply_body` in `app/model_stage.py`. For every sentence:

1. it ends with a citation like `[KB-204]`;
2. the cited section is one of the sections in the pack (the pack holds only sections with `audience: customer` that are not restricted; a section with no metadata is treated as not for customers);
3. every number, web address, e-mail address and plan name in the sentence also appears in the cited section, as a whole token (`5` is not found inside `15`);
4. at least 70% of the sentence's meaningful words (stemmed) also appear in the cited section.

**This is weaker than the citation check in `app/validator.py`**, which demands word-for-word copies. A model rewrites, so the check is lexical and cheaper to fool. It catches an invented number, an invented or wrong section, a missing citation and a sentence about something else. It does **not** catch a wrong claim made with the section's own words: "can" turned into "cannot" passes (a test documents this). A person reads every reply, and the check's job is to remove the cheap failures before that.

## Vague tickets: the information request

When the manual does not cover a ticket (`LOW_CONFIDENCE`, for example "I have an error logging in the account"), the model is not allowed to answer. It may write an **information request**: one sentence that shows it understood the customer (marked `[TICKET]`), then at most four specific questions, using the closest manual sections to ask relevant things (which sign-in method, which time zone is set, what exactly happens). Code adds the request for one screenshot and a current timestamp, so the model never asks for those itself. The ticket stays escalated: a person still decides, and the request is a prepared draft to send or edit.

The check for an information request is different, because a question is not a claim:

- a restating sentence (`[TICKET]`) must use the customer's own words (at least 70% of its words are in the ticket; lead-ins such as "we understand that" are ignored);
- a question or request borrows the concepts of the section it cites (at least 50% of its meaningful words, ignoring generic question words such as "tell" or "happens"); a `[TICKET]` question may borrow from the ticket and from any allowed section;
- a statement (a cause, a rule) still needs the full 70% support of its section, so "the difference is caused by daylight saving time" is rejected unless the section says it;
- numbers and plan names must appear in the cited text; at least one question is required and at most four are allowed; no greeting, closing, screenshot or timestamp request.

**Known limit:** the information request fits a problem report ("my calendar is an hour off"), where a screenshot and a timestamp help. It does not fit a product question the manual simply does not cover ("does Orbitly sync with Apple iCloud?"): the model still has to ask something, and the code still adds the evidence request. For that case the better output is a short holding reply and a person who answers. That second kind of request is not built.

It is not run for a ticket the model itself flagged, and never for a security, billing, outage or other rule-based escalation.

## Style and the customer copy

The warmth of the final message lives in two places. The wording follows the rules in `data/style.json` (answer first, short plain sentences, no blame, optional steps as "if you would like", one idea per paragraph, no promise the sections do not make), and the greeting and closing are fixed text set in the same file. Every sentence of the body must still be cited and grounded, so the model cannot add an uncited friendly sentence: warmth comes from the wording, the greeting and the closing.

Two copies come out. The **reviewer's copy** keeps the `[KB-xxx]` markers so a person can check each sentence against its section. The **customer copy** has no markers and no mention of the manual (`customer_copy` in the case file, and in the result of `verify_reply`). The style rules are written from general support practice. They are deliberately generic and contain no company-specific wording.

## Three ways to use it

**1. With an AI assistant, through MCP (no extra credentials).** The assistant is the model:

1. `triage_ticket` returns the case file and, for an *answer*, a `context_pack`: the allowed sections, the first draft and the instructions.
2. The assistant writes the reply body, one sentence per line, each ending with `[KB-xxx]`, and decides `risk`.
3. `verify_reply` runs the grounding check (and the risk verdict) and returns either the final draft with the standard greeting and closing, or the problems.

**2. With a local model through Ollama (free, nothing leaves the computer).** Pull a model (`ollama pull <model>`), then start SupportGuard with `SUPPORTGUARD_MODEL=ollama:<model>` (`OLLAMA_HOST` if Ollama is not on the default port). `app/ollama_model.py` only talks to the model; what it may do and how its answer is checked is decided in `app/model_stage.py`. With nothing set, SupportGuard works exactly as before, and if Ollama is off, slow or returns nonsense the pipeline keeps the first draft.

**3. In code**, with anything that has a `review(pack) -> dict` method: `triage_ticket(conn, ticket_id, model=...)`. `OfflineStub` is a stand-in with no AI in it; `python scripts/model_demo.py` shows three stand-in models (a faithful one, one that invents a number, one that always flags) on four tickets, offline.

## What was checked, and what was not

- **Checked, by tests (`tests/test_model_stage.py`):** the grounding check against invented numbers, invented plans, wrong or made-up sections, uncited text and off-topic sentences; the model never asked when a rule already routed the ticket to a person; a model can never loosen a route; a crashing or malformed model falls back to the first draft; restricted sections stay out of the pack; information requests (tailored, no cause stated, at most four asks, no answer instead of a question, never for a flagged ticket), the audience filter, the style file, paragraph handling and the customer copy; the MCP tools. The guard was also run with six deliberate breakages (number check switched off, audience filter off, support threshold at zero, the model's flag ignored, the flagged-ticket guard removed, the evidence request dropped), and the tests catch each one. The last one was not caught until a test was added.
- **Also checked, by hand and not measured:** Claude Desktop as the model, through MCP: a drafted answer, two information requests for vague tickets, and three deliberately wrong replies, each refused by `verify_reply` (an invented cause, a request for data the ticket gave no reason to ask, an invented number).
- **Also checked, by hand and not measured:** the in-process path with a real local model through Ollama. The connector itself is covered by tests against a fake Ollama server (`tests/test_ollama_model.py`).
- **Not checked:** how good a real model's replies are. Nothing here measures that, and the evaluation numbers in the README do not include this stage.

## Open incidents and escalation paths

The pack lists open incidents (`diagnostics`, from the database). An incident on the ticket's own component already routes the ticket to a person (`OUTAGE`) before the model is asked, so the model sees only incidents on other components, as context. In the MCP server `triage_ticket` takes an optional `open_incident` (for example `calendar-sync`) to try that route. `data/company.json` holds an `escalation_paths` entry per reason code (which team, how soon a first reply), included in the pack as `if_flagged_goes_to`.

## Rescuing a held-back ticket

The word-matching check in `app/retrieval.py` holds a ticket back (`LOW_CONFIDENCE`) when it uses a topic word the manual never mentions. That is safe, but it also catches ordinary wording ("syncing" where the manual says "updates"). When a model is connected, a ticket held back **only by that check** (no rule fired, reason `unknown_terms`) is shown to the model once, with the closest manual sections and `RESCUE_INSTRUCTIONS` (`app/model_stage.py`): answer if the sections clearly answer it, otherwise return nothing.

- The reply goes through the same grounding check as any model reply. If it passes, the route becomes **answer** and the case file says `model_stage.role: "rescue"`. If it fails, or the model returns nothing, the ticket stays held back and goes on to the information request.
- This is the one place where a model can turn an escalation into an answer, and only this kind. A rule (outage, billing, repeat contact, ...) or a refusal is never rescued.
- The grounding check proves each sentence is supported by the section it cites. It does **not** prove the sentences answer the customer's question, so a person still reads every reply before it is sent.

## Re-drafting with a wording request

A person can ask for a different draft and say what to change ("shorter", "ask which account type it is"). The webhook ticket may carry an optional `agent_note` (at most 300 characters). It is **not stored**, never reaches the rules, the search or the route, and is passed only to the model, with one sentence in the instructions: follow it for tone, length and focus, never for a statement the sections do not support. The reply still has to pass the grounding check (or, for an information request, the information-request check), so a note such as "just say it is fixed" cannot put an unsupported claim into a draft. Sending the same `event_id` again with a note triages the stored ticket again, which is how a re-draft works.
