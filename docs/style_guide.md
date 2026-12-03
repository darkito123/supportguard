# Orbitly reply style guide

How SupportGuard writes for the support agent and for the customer. These are the rules the case-file
text follows today. `data/style.json` holds a shorter, generic version of them, which the model stage gives to a model. They are written
for this project, with Orbitly examples.

## 1. Facts and wording are separate

Facts come only from the manual section that is cited. Wording (tone, order, politeness) is the
only part that may vary. The current drafter copies sentences, so it varies nothing. A later
language model may rephrase, and its reply then goes through the grounding check in the model stage, which confirms that no number, plan or section was added (a weaker check than the citation checker, see `docs/model_stage.md`).

## 2. Every message answers three questions

*What did we find? What does it mean for you? What happens next?*

Lead with the solution when there is one. Explain a limit only after the solution or the alternative.

## 3. Nobody is at fault

Say what is needed, not what was missing.

| Instead of | Write |
|---|---|
| "You did not tell us which calendar." | "To check this, please tell us which calendar is connected." |
| "This is not supported." (and stop) | "Orbitly syncs Google Calendar and Outlook calendars. For other calendars, a person will look at your options." |
| "Sorry to ask again." | "To continue, we need the following:" |

A decline says what this desk can help with, not only what it cannot.

## 4. Ask for the least that the next step needs

- Never ask for what the ticket already says (name, plan, the description).
- One screenshot that shows the problem, and when it happened with date, time and time zone.
- For a problem that comes and goes: at least two exact times.
- Say what the screenshot or video must show ("the schedule page showing the wrong time"), not "the error".

## 5. Say who does what

The agent decides or sends. The customer acts in their own account. An Owner or Admin acts for the
team. Never ask someone to do what only another role can do.

## 6. Optional steps stay optional

"If you would prefer ..." Never present a choice as a requirement, and never guess what the customer wants.

## 7. Say only what is safe to say

About an open incident, say that it is a known issue and point to the status page. No internal notes,
no counts of affected customers.

## 8. Citations

The agent sees `[KB-205]` after each sentence to check it fast. The copy for the customer has the markers removed.
