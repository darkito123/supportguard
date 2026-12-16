# How SupportGuard works

A plain-language walkthrough. Read this first, then the code in the order of the stages below.

## The problem in one paragraph

A support agent handling a ticket spends most of the time on preparation: reading the ticket, finding the right page of the manual, checking whether the customer has written before, deciding whether this is something they may answer at all, and writing the reply. SupportGuard does that preparation before the agent opens the ticket. The agent still reads everything and decides. What changes is that the agent starts from a prepared case instead of a blank page.

## The one rule that shapes everything

**The program may only say what the manual says, and it must show where.** It has two safe ways out when it cannot do that: give the ticket to a person with a reason, or mark it as not a support request. It has no third way. There is no path in the code that produces a reply without a citation.

## The eight stages

Take this ticket: *"Is there a way to force my Outlook calendar to resync right now?"* (a Starter customer, by chat).

| # | Stage | What happens | In this example |
|---|---|---|---|
| 1 | **Receive** | The webhook "door" checks, in order: signature, JSON, schema, duplicate. Then it stores the ticket | Signature valid, stored as `T-10001` |
| 2 | **Classify** | Keywords give a topic | `calendar_sync` |
| 3 | **History** | SQL looks up earlier contacts on the same topic (7 days) and open incidents | 0 earlier contacts, no incident |
| 4 | **Rules** | One deterministic rule per reason code: security, billing, data loss, legal, outage, repeat contact, priority customer. Then the scope check (is this support at all?) | No rule fired, in scope |
| 5 | **Retrieve** | BM25 ranks the manual sections against the ticket. A *coverage check* decides whether the best section really covers the question | Covered: KB-205 |
| 6 | **Draft** | The drafter copies the one best section (up to four sentences; a longer section gives its first sentence plus the best-matching ones), word for word, each followed by its `[KB-xxx]` tag | Two sentences from KB-205 |
| 7 | **Validate** | A separate checker reads only the draft and the manual: greeting and closing present, every sentence cited, cited section exists, the sentence is really in it | Passed |
| 8 | **Hand-off** | Everything is packed into the case file for the agent | Draft, citations, history, next step |

## Why the order matters

- **Rules come before search.** A ticket that mentions an account takeover must reach a person even if the manual happens to have a nice paragraph about password resets. Search can never override a rule.
- **Rules can only escalate.** Nothing in the rules makes a ticket *more* answerable. This is why the model stage can sit on top without lowering safety: it may add an escalation (by flagging a ticket), never remove one.
- **Validation is separate from drafting.** The checker is the thing that stops an invented sentence. The drafter only copies, so the checker cannot fail on its output; its tests use hand-written bad drafts to prove that it would catch a problem. A model that rephrases cannot be held to word-for-word copies, so the model stage has its own, weaker check (see below).

## The three outcomes, and what the agent sees

- **Answer:** the draft with citations, the check result, and the customer copy with the markers removed.
- **Escalate:** the reason code and why, the history, what words triggered the rule, the closest manual sections (marked "not a confirmed answer"), a message that asks the customer for the least needed, a note for the next level of support, and a suggested ticket. No answer is invented.
- **Refuse:** the ticket marked as not support (off-topic or an attempt to override the rules) with a polite decline. A person confirms.

## The two ways to be wrong

| Error | Example | Cost |
|---|---|---|
| **Missed flag** | A security ticket treated as a routine question | High: urgency is lost |
| **False flag** | A routine question sent to a person | Low: the agent answers it manually |

The system is built to prefer the second error. When unsure, it escalates (`LOW_CONFIDENCE`). It refuses only with positive evidence that a ticket is not support: a rule-breaking request, a known kind of off-topic request, or a long ticket that barely matches the manual. An unclear ticket is never refused; it goes to a person.

## How it is measured

`evals/run_evals.py` runs tickets that have an answer key through the same code as the demo page. The key says what *should* happen. Metrics include route correct, escalation recall and precision, answerable tickets held back, citation precision and recall, and hallucination.

The honest result: on tickets written by other agents that nobody had tuned against, the first run passed 9 of 22. Fixes were general (refusal needs evidence, wider phrase lists, synonyms) and brought it to 16 of 22, but those 22 tickets are no longer untouched, so that number is an upper bound. Both runs are kept in `evals/results/`.

## What it cannot do yet

- It cannot tell a customer's own word from a missing feature. "Deputy" and "dump" are customer words for "admin" and "export", and a vocabulary check holds those tickets back. This is the gap the language-model stage is meant to close.
- It answers one section only. A ticket with two problems gets a draft for one of them.
- It handles English only.

## Where the language model fits

**Built: the model stage.** After the rules and the search have said "answer", a model may write the reply in its own words from a prepared context pack, and may flag the ticket as suspicious. The reply must pass a grounding check, a person reviews it, and a customer copy without the manual's markers is produced. For a vague ticket it may only write an information request. It cannot turn an escalation into an answer. It was tested with stand-in models and run by hand with a local Ollama model and with Claude Desktop through MCP; it is not measured. With a model connected, it can also rescue a ticket that the word check held back only because of unfamiliar words, never one that a rule sent to a person. See [model_stage.md](model_stage.md).

**Planned, only started: a model that understands the ticket.** The rescue above is the first piece. The full stage is not built. It does not get to answer freely. It would propose an outcome (answerable from the manual / related but not in the manual / needs more information / out of scope), the right section, and whether two problems were asked. The rules stay underneath as the floor. Every sentence it drafts still goes through the same citation validator. Success is measured on the same tickets, so the improvement is a number, not an impression.

## Reading order for the code

1. `app/triage.py`: the pipeline, stage by stage, with the trace the demo page shows.
2. `app/rules.py`: `decide()` and the reason-code rules.
3. `app/retrieval.py`: BM25 and the coverage check.
4. `app/draft.py` and `app/validator.py`: the drafter and the independent checker.
5. `app/handoff.py` and `app/messages.py`: the case file and the prepared messages.
6. `evals/run_evals.py`: how the claims above are checked.
