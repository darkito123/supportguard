# Synonyms: a customer says "refresh", the manual says "sync"

The search is word matching (BM25). Without help, a customer who writes "refresh" finds nothing in a manual that says "sync", and the unknown-words check holds the ticket back because the manual "never mentions" *refresh*. Two small changes fix that without guessing.

## What a group does

A **synonym group** is a list of single words that mean the same thing for this product, for example `["sync", "refresh", "resync"]`. For a question word that is in a group:

1. **Search.** A section that uses a group-mate matches too, at **70 %** of the exact word's weight (`SYNONYM_WEIGHT` in `app/retrieval.py`). A section that uses the exact word still ranks above one that only has a synonym.
2. **Unknown words.** The word counts as known when *any* group-mate appears in the manual, so it no longer holds the ticket back.

A group does not make a topic covered by itself: `"does my calendar refresh with iCloud"` is still held back, because *iCloud* is in no group and not in the manual.

## Where the groups live

- `data/synonyms.json`: a short built-in list of plain words (login/logon, delete/remove/erase, ...).
- `<SUPPORTGUARD_KB_DIR>/synonyms.json`: the knowledge base's own groups, added to the built-in ones. Orbitly's is `orbitly/support/kb/synonyms.json`.

Format: `{"groups": [["sync", "refresh"], ["shift", "rota"]]}`. Only single words count; anything else is skipped, so a typo cannot stop SupportGuard from starting. The file is read once at start.

Groups do not chain: if `a` and `b` are a group and `b` and `c` are another, `a` does not reach `c`. A word in two groups reaches both groups' members.

## Rules for writing a group

- Add a group when a real ticket was held back **only** because of a different word for the same thing. Not before.
- Keep it tight. Words that merely appear together ("calendar" and "sync") are not synonyms; a loose group makes wrong sections match.
- Never put a word in a group that names a different feature or product (iCloud with Outlook). The unknown-words check exists to catch exactly those.

## What was checked, and what was not

- **Checked, by tests (`tests/test_synonyms.py`):** an unknown word becomes known through a group, the right section is found, a synonym scores below the exact word, a different topic stays held back, groups do not chain, the file is read defensively.
- **Checked, by hand, on Orbitly's 22 made-up tickets:** 19 of 22 before and after adding the Orbitly groups. They did not fix more tickets: the three still held back or misrouted contain a place name, "handover" and "compared", which no synonym covers. The groups were written for the ticket that showed the gap ("calendar not syncing"), so the result is not a measurement.
- **Not checked:** whether the groups make wrong sections match on real tickets. A weight of 70 % is a guess; with more real tickets it should be tuned like the other knobs in `retrieval.py`.
- A model (see `model_stage.md`) can rescue wording that no group covers, but only where no rule fired.
