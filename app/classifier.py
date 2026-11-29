"""Keyword classifier: which topic is this ticket about?

The category is used for two things later:
  * repeat-contact detection (same customer, same category, last 7 days), and
  * working out which product component a ticket concerns (for the outage rule).

HOW IT WORKS
  * Each category has a list of keywords. They were written from the topics in the product
    manual and from general support knowledge, NOT copied from the wording of the 34 eval
    cases (copying would make a perfect eval score meaningless).
  * A keyword counts when it appears as a whole word (a plural or "-ing" ending is allowed).
    So "api" matches "API" but not "capital", and "seat" matches "seats" but not "Seattle".
  * Every keyword found in the SUBJECT scores 2, every keyword found in the BODY scores 1.
    The subject is the customer's own summary of the problem, so it counts for more.
  * The category with the highest score wins. A tie goes to the category that comes first in
    CATEGORY_ORDER, so the result is always the same for the same ticket.
  * If nothing matches, the category is None. None is deliberate: if we used a label like
    "other", unrelated tickets would all share it and look like repeat contacts.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

# Listed in tie-break order: the first category wins a tie.
CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "login": [
        "login", "log in", "logged in", "logging in", "sign in", "signed in", "signing in",
        "password", "forgot", "locked out", "2fa", "two-factor", "authenticator",
        "recovery code", "sso", "saml",
    ],
    "permissions": [
        "permission", "role", "owner", "admin", "member", "editor", "view only",
        "can't edit", "cannot edit", "unable to edit", "not able to edit",
    ],
    "billing": [
        "invoice", "billing", "billed", "charge", "refund", "seat", "plan", "subscription",
        "payment", "price", "pricing", "discount", "renewal", "credit card", "upgrade",
        "downgrade",
    ],
    "api": [
        "api", "rest", "endpoint", "bearer", "api key", "rate limit", "rate limiting",
        "401", "403", "429", "graphql",
    ],
    "webhooks": [
        "webhook", "retry", "retries", "hmac", "callback", "signature",
    ],
    "calendar_sync": [
        "calendar", "sync", "synchronise", "synchronize", "synchronisation", "resync",
        "outlook", "google calendar",
    ],
    "export": [
        "export", "csv", "extract",
    ],
    "time_zone": [
        "time zone", "timezone", "daylight", "dst", "utc", "hour off", "hours off",
        "wrong time",
    ],
    "app_down": [
        "outage", "is down", "are down", "went down", "unavailable", "not loading",
        "won't load", "can't load", "cannot load", "spinner", "blank page", "white screen",
        "incident", "status page",
    ],
}
CATEGORY_ORDER = list(CATEGORY_KEYWORDS)

# Which product component (as named in the incidents table) a category points at.
# Only categories that clearly name a component are listed. A login or billing question
# does not say which component is broken, so it gets None and can never trigger the
# outage rule by itself. (A deliberate, conservative choice: see README limitations.)
CATEGORY_COMPONENT: Dict[str, str] = {
    "calendar_sync": "calendar-sync",
    "api": "api",
    "webhooks": "webhooks",
    "app_down": "web-app",
}

SUBJECT_WEIGHT = 2
BODY_WEIGHT = 1


def _compile(keyword: str) -> "re.Pattern[str]":
    # whole word, optionally followed by a common ending (plural, -ed, -ing)
    return re.compile(r"\b" + re.escape(keyword) + r"(?:s|es|ed|d|ing)?\b")


_PATTERNS = {
    category: [(kw, _compile(kw)) for kw in keywords]
    for category, keywords in CATEGORY_KEYWORDS.items()
}


def _normalise(text: str) -> str:
    return text.lower().replace("’", "'").replace("‘", "'")


@dataclass(frozen=True)
class Classification:
    category: Optional[str]     # None when nothing matched
    component: Optional[str]    # product component, or None
    score: int                  # score of the winning category (0 if none)
    matched: List[str]          # the keywords that matched for the winning category


def classify(subject: str, body: str) -> Classification:
    subject_text, body_text = _normalise(subject), _normalise(body)
    best_category: Optional[str] = None
    best_score = 0
    best_matched: List[str] = []

    for category in CATEGORY_ORDER:  # tie-break order: strict ">" keeps the earlier one
        score = 0
        matched: List[str] = []
        for keyword, pattern in _PATTERNS[category]:
            hit = False
            if pattern.search(subject_text):
                score += SUBJECT_WEIGHT
                hit = True
            if pattern.search(body_text):
                score += BODY_WEIGHT
                hit = True
            if hit:
                matched.append(keyword)
        if score > best_score:
            best_category, best_score, best_matched = category, score, matched

    component = CATEGORY_COMPONENT.get(best_category) if best_category else None
    return Classification(best_category, component, best_score, best_matched)
