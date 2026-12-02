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
| Reword, reorder and combine sentences from several sections | Add a fact: a sentence not supported by the section it cites is rejected |
| | Write the greeting and the closing: code adds the fixed text |

If the model's reply is rejected, is malformed, or the model fails (timeout, no answer), the pipeline keeps the first draft and records `fell_back` and the reasons in the case file (`model_stage`) and in the trace. The pipeline never depends on the model being available.

## The grounding check

`check_reply_body` in `app/model_stage.py`. For every sentence:

1. it ends with a citation like `[KB-204]`;
2. the cited section is one of the sections in the pack (restricted sections never enter the pack);
3. every number, web address, e-mail address and plan name in the sentence also appears in the cited section, as a whole token (`5` is not found inside `15`);
4. at least 70% of the sentence's meaningful words (stemmed) also appear in the cited section.

**This is weaker than the citation check in `app/validator.py`**, which demands word-for-word copies. A model rewrites, so the check is lexical and cheaper to fool. It catches an invented number, an invented or wrong section, a missing citation and a sentence about something else. It does **not** catch a wrong claim made with the section's own words: "can" turned into "cannot" passes (a test documents this). A person reads every reply, and the check's job is to remove the cheap failures before that.

## Two ways to use it

**1. With an AI assistant, through MCP (no extra credentials).** The assistant is the model:

1. `triage_ticket` returns the case file and, for an *answer*, a `context_pack`: the allowed sections, the first draft and the instructions.
2. The assistant writes the reply body, one sentence per line, each ending with `[KB-xxx]`, and decides `risk`.
3. `verify_reply` runs the grounding check (and the risk verdict) and returns either the final draft with the standard greeting and closing, or the problems.

**2. In code**, with anything that has a `review(pack) -> dict` method: `triage_ticket(conn, ticket_id, model=...)`. `OfflineStub` is a stand-in with no AI in it; `python scripts/model_demo.py` shows three stand-in models (a faithful one, one that invents a number, one that always flags) on four tickets, offline.

## What was checked, and what was not

- **Checked, by tests (`tests/test_model_stage.py`):** the grounding check against invented numbers, invented plans, wrong or made-up sections, uncited text and off-topic sentences; the model never asked when a rule already routed the ticket to a person; a model can never loosen a route; a crashing or malformed model falls back to the first draft; restricted sections stay out of the pack; the MCP tools. The tests were also run against four deliberately broken versions of the guard, and each was caught.
- **Not checked:** no real language model was connected to the code path in `model=...`. Nothing here measures how good a real model's replies are, and the evaluation numbers in the README do not include this stage.

## Open incidents and escalation paths

The pack lists open incidents (`diagnostics`, from the database). An incident on the ticket's own component already routes the ticket to a person (`OUTAGE`) before the model is asked, so the model sees only incidents on other components, as context. In the MCP server `triage_ticket` takes an optional `open_incident` (for example `calendar-sync`) to try that route. `data/company.json` now holds an `escalation_paths` entry per reason code (which team, how soon a first reply), included in the pack as `if_flagged_goes_to`.
