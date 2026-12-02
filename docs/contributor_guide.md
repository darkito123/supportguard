# Contributor guide: how to add or fix a manual section

For anyone who knows a part of the product and wants the manual to say it correctly. You do not need to write code. The wider rules are in [`knowledge_standard.md`](knowledge_standard.md); this page is the short version you use while writing.

## Before you write: three questions

1. **Is it already there?** Search the manual for the main words. If a section covers it, fix that section instead of adding a new one. Two sections that say the same thing will drift apart.
2. **Whose is it?** Every section has an owner team. If you are not on that team, ask them to review before it goes in.
3. **Who may read it?** A section for customers must contain only what you would say to a customer. Anything internal belongs in an internal section, never mixed in.

## Write it: the template

Copy `docs/templates/section_template.md` and fill it in. The shape is:

```
## KB-xyz — A title that names the task (under 70 characters)

The answer or main fact, in the first sentence.
The steps or limits that matter, one idea per sentence.
Where in the product it happens ("Settings → Members"), who can do it (Owner, Admin, Member), and the exact numbers.
What is not covered, so a reader knows when to ask a person.
```

Do:

- Lead with the answer, then the limits.
- One question per section. If you are answering two questions, make two sections.
- Name the role and the exact place in the product every time.
- Use the words customers use, once, where it fits ("export", "dump", "download").
- Keep sentences short. The checker warns above 40 words.

Do not:

- Write "click here", "see above", "TBD", "etc.". Say exactly where or what.
- Copy a paragraph from another section. Link to it by ID instead.
- Put names, customer details or internal notes in a section for customers.

## Fill in the governance entry

Each section also gets one entry in `data/kb/metadata.json`:

| Field | What to put |
|---|---|
| `owner` | The team accountable for the section being correct |
| `audience` | `customer` or `internal` |
| `sensitivity` | `public`, `internal` or `restricted` (a `customer` section must be `public`) |
| `last_reviewed` | Today's date, if you are confirming it is correct |
| `review_every_days` | 30 for status and incidents, 90 for accounts and billing, 120 for schedules and API, 180 for data |
| `source_of_truth` | What to compare the section with when reviewing it |

## Check it yourself

```bash
python scripts/lint_kb.py
```

It prints errors (must fix) and warnings (read them, fix them unless you have a reason). "0 error(s)" means the section follows the standard. It cannot tell whether the content is *true*: that is what the owner's review is for.

## Hand it over

1. Send the section and its metadata entry to your champion (the person in your team who looks after the manual).
2. The owner reads it against the source of truth and replies with fixes or "approved".
3. On approval, the champion sets `last_reviewed` to the approval date and adds the section.

## Checklist for champions

- [ ] The title names the task, not the department
- [ ] The first sentence answers the question
- [ ] Roles, places and numbers are exact
- [ ] Nothing that should not be said to a customer
- [ ] No second copy of a fact that already exists elsewhere
- [ ] The metadata entry is complete and `scripts/lint_kb.py` shows 0 errors
- [ ] A reply drafted from this section would not need a caveat the section forgot

## Keeping it fresh

Run `python scripts/lint_kb.py` on a regular day (for example the first Monday of the month). Each overdue section is listed with its owner. The owner either confirms it is still correct and updates `last_reviewed`, or fixes it. A section nobody will review should be removed, not left to go stale.
