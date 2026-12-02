# Knowledge standard

SupportGuard can only be as trustworthy as the knowledge it reads. This is the standard that the manual in `data/kb/` follows, and that `scripts/lint_kb.py` checks. It is written for a small knowledge base, but each rule is one that would also apply to a larger one.

## 1. One source of truth per fact

Every fact lives in exactly one section. If two sections need it, one links to the other by ID. The linter warns about near-identical sentences in different sections (`near-duplicate`), because duplicated text drifts apart and then two answers disagree.

## 2. Structure: IDs and groups

Each section has an ID `KB-xyz` and a title. The first digit is the group:

| Digit | Group |
|---|---|
| 1 | Account and sign-in |
| 2 | Schedules and calendars |
| 3 | Plans and billing |
| 4 | API and integrations |
| 5 | Data |
| 6 | Status and incidents |

An ID is never reused and never renumbered, because replies cite it. A section that is retired is removed with a note in the change log, so an old citation can be traced.

## 3. Governance data for every section

Stored in `data/kb/metadata.json`, one entry per section:

| Field | Meaning |
|---|---|
| `owner` | The team accountable for the section being correct (not the person who last edited it) |
| `audience` | `customer` (may be quoted to a customer) or `internal` |
| `sensitivity` | `public`, `internal` or `restricted` |
| `last_reviewed` | Date the owner last confirmed it is correct |
| `review_every_days` | How long the section may go without a review. Fast-changing areas (status, billing, API) get shorter intervals |
| `source_of_truth` | What the section describes, so a reviewer knows what to compare it with |

Rules the linter enforces as **errors**: every section has all fields, no unknown sections, allowed values only, a section for customers must be `public`, no review overdue, no duplicate titles, valid ID group. **Warnings**: title over 70 characters, a sentence over 40 words, vague phrases ("click here", "TBD", "etc."), near-duplicate sentences.

## 4. Writing a section (template)

```
## KB-xyz — Title that names the task or the thing (under 70 characters)

First sentence: the answer or the main fact.
Then: the steps or limits that matter, one idea per sentence.
Name the exact place in the product ("Settings → Members"), the exact role who can do it, and the exact numbers.
```

Guidance for contributors:

- Lead with the answer. Put limits after the solution.
- One question per section. If a section answers two questions, split it.
- Use the words customers use as well as the product's words, once, where it fits. The search can only match words that appear in the manual.
- Say who can do it (Owner, Admin, Member). Never leave the role implicit.
- Say what is *not* covered, so a reader knows when to ask a person.
- Do not put anything in a `customer` section that you would not say to a customer.

## 5. Freshness

`python scripts/lint_kb.py` compares today's date with `last_reviewed + review_every_days`. An overdue section is an error that names the owner. Running it before every release (or on a schedule) turns "the manual is out of date" from a feeling into a list.

## 6. How agents use the knowledge

- The drafter may only copy sentences from the section it cites, and the validator checks that.
- The search reads the manual; it does not read `internal` or `restricted` sections for customer replies (the current manual has only `customer` sections; the field exists so the rule can be enforced when others are added).
- Escalation briefs show the closest sections as "not a confirmed answer", never as a reply.

## 7. What this does not cover yet

- The manual is synthetic, so owners and dates are invented.
- Metadata is checked, not enforced at run time: nothing stops the search from reading a section the linter would reject.
- Ingestion from chat tools, drives or wikis, and how to keep their content current, is a design question, not code in this repository.
