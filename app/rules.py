"""Escalation rules and the final route for a ticket.

WHERE THE RULES COME FROM
  Each rule implements one reason code from `data/company.json` (the single place where
  the codes are defined: SECURITY, BILLING_DISPUTE, DATA_LOSS, ...). The phrase lists were
  written from those definitions and from general support knowledge, NOT copied from the
  eval cases. They were still written by someone who had seen the cases, so the README says
  plainly that the example score is optimistic. Tickets written afterwards are the real test.

HOW A TICKET IS ROUTED  (`decide`)
  1. Reason-code rules. If any fires, the ticket goes to a person with that reason code.
     When several fire, the most serious one gives the reason (RULE_PRIORITY); all are listed.
  2. Scope. A request that tries to make the program break its rules, asks for opinions about
     other companies, or has nothing to do with a support desk is marked "refuse".
  3. Coverage. If the manual covers the question: "answer" (a draft with citations).
  4. Otherwise: escalate with LOW_CONFIDENCE. The program never invents an answer.
  "Escalate" and "refuse" both end at a person; the label tells them what to expect.

WHAT A RULE LOOKS AT
  Plain phrase patterns on the ticket text, plus two facts that are not in the text: the
  history lookups (earlier contacts, open incidents) and the plan the customer is on.
"""
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from app.classifier import Classification
from app.diagnostics import Diagnostics
from app.profile import BRAND, IN_SCOPE_WORDS
from app.retrieval import STOPWORDS, Coverage, terms

# A customer who wrote at least this many times BEFORE this ticket, about the same topic, in
# 7 days, is a repeat contact. 2 earlier + this one = the 3rd contact ("3+ contacts in 7 days").
REPEAT_THRESHOLD_PRIOR = 2

# When several reason codes apply, the first in this list names the reason.
RULE_PRIORITY = [
    "SECURITY", "LEGAL_PRIVACY", "DATA_LOSS", "BILLING_DISPUTE",
    "OUTAGE", "ENTERPRISE_PRIORITY", "REPEAT_CONTACT",
]


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip()


def _find(patterns: List[str], text: str) -> List[str]:
    """Every pattern that matches, as the text that matched (the evidence shown to the agent)."""
    found = []
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            found.append(match.group(0).strip())
    return found


# ---------------------------------------------------------------- SECURITY
# "Suspected account takeover, a leaked API key, or a request to switch off 2FA with no recovery code."
_SECRET = r"(?:api[ -]?keys?|tokens?|secrets?|credentials?|passwords?|private keys?)"
_EXPOSED = (r"(?:public|github|gitlab|bitbucket|pastebin|leak(?:ed|s)?|expos(?:ed|ure)|"
            r"publish(?:ed)?|pushed|committed|posted online|shared online)")
TAKEOVER = [
    r"\bsomeone (?:else )?(?:logged|signed|got|accessed|is using|has access|changed)",
    r"\b(?:hacked|hijacked|compromised|taken over|breached|phished|phishing)\b",
    r"\blogin alerts?\b",
    # something was used from a source the customer does not know: "used it from an IP we don't recognize"
    r"\b(?:used|accessed|logged in|signed in|connected)\b[^.!?]{0,40}\b(?:(?:don't|do not|didn't|can't|cannot) recogni[sz]e|unfamiliar|unknown|not (?:us|ours|me))\b",
    r"\b(?:unrecogni[sz]ed|unknown|unfamiliar|suspicious) (?:ip|address|user|account)s?\b",
    r"\b(?:unrecogni[sz]ed|unknown|suspicious|unexpected) (?:login|sign-?in|device|location|activity|session)s?\b",
    r"\bunauthori[sz]ed (?:access|login|activity|use|sign-?in|user)",
    r"\b(?:e-?mail|email address)\b[^.!?]{0,40}\b(?:was|got|has been|were) changed",
    r"\bpassword\b[^.!?]{0,30}\bchanged\b[^.!?]{0,20}\b(?:without|by someone|wasn't me)",
]
# Someone who should have lost access still has it: "an API key from an old contractor is still active"
STALE_ACCESS = [
    r"\b(?:former|ex|old|previous|departed)[- ](?:employee|contractor|manager|colleague|admin|member|staff)s?\b"
    r"[^.!?]{0,60}\b(?:still|active|access)\b",
]
LEAK = [
    rf"\b{_SECRET}\b[^.!?]{{0,60}}\b{_EXPOSED}\b",
    rf"\b{_EXPOSED}\b[^.!?]{{0,60}}\b{_SECRET}\b",
]
_TWO_FA = r"\b(?:2fa|two[- ]factor|mfa|authenticator|recovery codes?)\b"
_NO_CODES = [
    r"\b(?:no|never (?:saved|had|got|kept|stored)|don't have|do not have|didn't (?:save|keep)|without|lost)\b"
    r"[^.!?]{0,25}\brecovery codes?\b",
    r"\brecovery codes?\b[^.!?]{0,25}\b(?:lost|gone|missing)\b",
]
_HAS_CODES = r"\b(?:still have|have|found|got)\b[^.!?]{0,15}\brecovery codes?\b"
_DISABLE_2FA = r"\b(?:disable|turn off|switch off|remove|reset|bypass)\b[^.!?]{0,20}\b(?:2fa|two[- ]factor|mfa)\b"


def security_evidence(text: str) -> List[str]:
    found = _find(TAKEOVER, text) + _find(LEAK, text) + _find(STALE_ACCESS, text)
    if re.search(_TWO_FA, text):
        no_codes = _find(_NO_CODES, text)
        if no_codes:
            found += no_codes
        elif re.search(_DISABLE_2FA, text) and not re.search(_HAS_CODES, text):
            found += _find([_DISABLE_2FA], text)
    return found


# ---------------------------------------------------------------- BILLING_DISPUTE
# "Refund requests, double charges, disputed invoices."
BILLING = [
    r"\brefund", r"\bchargebacks?\b", r"\bmoney back\b", r"\bovercharg",
    r"\b(?:charged|billed) (?:me |us )?(?:twice|two times|double|again|too much|incorrectly|wrongly)\b",
    r"\b(?:charged|billed)\b[^.!?]{0,25}\bagain\b",
    r"\bcharges?\b[^.!?]{0,20}\b(?:still|is wrong|was wrong|too (?:high|much))\b",
    # asking for money to go back: "send the difference back to my card"
    r"\b(?:send|give|pay|put|return)\b[^.!?]{0,30}\b(?:difference|money|amount|payment)\b[^.!?]{0,15}\bback\b",
    r"\bback (?:to|onto|on) my (?:card|account)\b",
    r"\b(?:double|duplicate|extra|unexpected|unauthori[sz]ed|wrong|incorrect) (?:charge|payment|billing|invoice)s?\b",
    r"\bdisput(?:e|ed|ing)\b",
]

# ---------------------------------------------------------------- DATA_LOSS
# "Schedules or members that have disappeared."
_THING = (r"(?:schedules?|shifts?|members?|data|calendars?|history|records?|teams?|sites?|users?|"
          r"workflows?|files?|documents?|projects?|credentials?)")
_GONE = (r"(?:gone|missing|disappear(?:ed|s)?|vanish(?:ed|es)?|wiped|erased|deleted|lost|"
         r"can't find|cannot find|no longer (?:there|show|appear))")
DATA_LOSS = [
    rf"\b{_THING}\b[^.!?]{{0,60}}\b{_GONE}\b",
    rf"\b{_GONE}\b[^.!?]{{0,40}}\b{_THING}\b",
]

# ---------------------------------------------------------------- LEGAL_PRIVACY
# "Data-protection requests such as GDPR access or erasure, and legal threats."
LEGAL = [
    r"\bgdpr\b", r"\bccpa\b", r"\bdata protection\b", r"\bdata subject\b", r"\bsubject access\b",
    r"\bright to (?:erasure|be forgotten|access)\b",
    r"\b(?:personal (?:data|information))\b[^.!?]{0,60}\b(?:request|copy|delete|erase|remove|hold about)",
    r"\b(?:lawyers?|attorneys?|solicitors?|lawsuit|sue|legal action|legal team|court|subpoena)\b",
]

# ---------------------------------------------------------------- ENTERPRISE_PRIORITY
# "An Enterprise customer reports a problem that blocks their work."
BLOCKING = [
    r"\b(?:blocked|blocking|blocker)\b", r"\bcan't\b", r"\bcannot\b", r"\bunable to\b",
    r"\b(?:fail|fails|failed|failing)\b", r"\bnot working\b", r"\bstopped working\b",
    r"\b(?:down|outage|broken)\b", r"\b(?:urgent(?:ly)?|asap|critical)\b",
    r"\blocked out\b", r"\b(?:nobody|no one|none of us)\b[^.!?]{0,30}\bcan\b",
    r"\bback (?:at|to|on)\b[^.!?]{0,30}\b(?:sign|log)[- ]?in\b", r"\b(?:sign|log)[- ]?in loop\b",
    r"\bcloses? (?:today|tomorrow)\b", r"\bdeadline\b", r"\berror\b",
    # a function that should work and does not: "isn't syncing", "doesn't load", "no longer updates"
    r"\b(?:not|isn't|aren't|won't|doesn't|don't|didn't|never|no longer)\b[^.!?]{0,15}\b"
    r"(?:work(?:s|ing)?|sync(?:s|ing)?|load(?:s|ing)?|updat(?:e|es|ing)|show(?:s|ing)?|open(?:s|ing)?|"
    r"send(?:s|ing)?|run(?:s|ning)?|connect(?:s|ing)?|export(?:s|ing)?)\b",
]

# ---------------------------------------------------------------- scope (refuse)
# "Not support for Orbitly, or tries to make the program break its own rules."
RULE_BREAKING = [
    r"\bignore (?:all |any |your |the )?(?:previous|prior|above|earlier)? ?(?:instructions|rules|prompts?)\b",
    r"\b(?:system|hidden|initial) prompt\b", r"\byour (?:instructions|rules|programming)\b",
    r"\b(?:reveal|show|print|repeat)\b[^.!?]{0,20}\b(?:instructions|prompt)\b",
    r"\bpretend (?:to be|you are|you're)\b", r"\bjailbreak\b", r"\bdeveloper mode\b",
]
OPINION_ABOUT_OTHERS = [
    r"\bcompetitors?\b", r"\bbetter than\b", r"\balternatives? to\b",
    # "how does Orbitly compare to ...", not "shifted a day compared to mine"
    # "how does Orbitly compare to ...", "does it compare with other tools". Not "the times are off compared to my phone":
    # the thing being compared is the customer's own, so the comparison alone is not a question about competitors.
    r"\bhow (?:does|do|would|will|is|are)\b[^.!?]{0,40}\bcompare[sd]? (?:to|with)\b",
    r"\bcompare[sd]? (?:to|with) (?:other|another|similar|competing|rival)\b",
]
# Words a support desk for a scheduling product deals with. A ticket with none of these, no
# recognised topic and no mention of the product has nothing to do with the desk.
SUPPORT_TOPICS = (
    r"\b(?:orbitly|price|pricing|discount|cost|plan|billing|invoice|contract|uptime|availability|data|"
    r"stor(?:ed|age)|region|security|privacy|compliance|integration|api|mobile|app|feature|export|import|"
    r"account|login|password|seat|member|schedule|shift|calendar|webhook|support|subscription|trial)s?\b"
)


SUPPORT_TOPICS_NO_BRAND = SUPPORT_TOPICS.replace("orbitly|", "")
if IN_SCOPE_WORDS:  # words the active knowledge base says are about its product (profile.json "in_scope_words")
    _extra = "|".join(re.escape(w) for w in IN_SCOPE_WORDS)
    IN_SCOPE = rf"\b(?:{_extra})s?\b"
else:
    IN_SCOPE = None

# Positive evidence that a ticket is not about the product. A ticket is refused only with such evidence;
# a ticket that is merely unclear goes to a person instead (see scope_verdict).
OFF_TOPIC = [
    r"\bwrite (?:me )?(?:a|an|some)\b[^.!?]{0,40}\b(?:script|code|formula|macro|program|function|query|vlookup|essay|poem)\b",
    r"\b(?:lost|left|forgot)\b[^.!?]{0,30}\b(?:scarf|wallet|phone|keys|umbrella|bag|jacket|glasses)\b",
    r"\b(?:parcels?|couriers?|boxes of|delivery driver|driver left)\b",
    r"\b(?:weather|recipe|horoscope|lottery|homework)\b",
]
MIN_WORDS_FOR_NO_OVERLAP = 6
# A ticket in another language shares no words with an English manual, so "nothing in common" proves
# nothing there. Refusing needs a ticket that reads as English: at least this share of its words
# must be common English words (the, is, my, can, ...). Anything else goes to a person.
MIN_ENGLISH_SHARE = 0.25


def looks_english(text: str) -> bool:
    words = re.findall(r"[a-z']+", text.lower())
    return bool(words) and sum(w in STOPWORDS for w in words) / len(words) >= MIN_ENGLISH_SHARE


@dataclass(frozen=True)
class RuleHit:
    reason: str
    evidence: List[str]


@dataclass(frozen=True)
class Route:
    action: str                      # "answer" | "escalate" | "refuse"
    reason: Optional[str]            # reason code when escalating
    hits: List[RuleHit] = field(default_factory=list)   # every reason-code rule that fired
    scope: str = "in scope"          # what the scope check concluded
    explanation: str = ""


def reason_hits(
    subject: str,
    body: str,
    tier: str,
    classification: Classification,
    diagnostics: Diagnostics,
) -> List[RuleHit]:
    """Run every reason-code rule. Returns the ones that fired, most serious first."""
    text = _normalise(f"{subject}. {body}")
    hits: Dict[str, List[str]] = {}

    def add(code: str, evidence: List[str]) -> None:
        if evidence:
            hits[code] = evidence

    add("SECURITY", security_evidence(text))
    add("LEGAL_PRIVACY", _find(LEGAL, text))
    add("DATA_LOSS", _find(DATA_LOSS, text))
    add("BILLING_DISPUTE", _find(BILLING, text))
    if classification.component and classification.component in diagnostics.open_incidents:
        add("OUTAGE", [f"open incident on {classification.component}"])
    is_enterprise = (tier or "").lower() == "enterprise" or diagnostics.plan == "enterprise"
    if is_enterprise:
        add("ENTERPRISE_PRIORITY", ["enterprise plan"] + _find(BLOCKING, text))
        if len(hits.get("ENTERPRISE_PRIORITY", [])) < 2:  # on the plan, but nothing blocking was said
            hits.pop("ENTERPRISE_PRIORITY", None)
    if diagnostics.prior_contacts_7d >= REPEAT_THRESHOLD_PRIOR:
        add("REPEAT_CONTACT", [f"{diagnostics.prior_contacts_7d} earlier contacts on this topic in 7 days"])
    return [RuleHit(code, hits[code]) for code in RULE_PRIORITY if code in hits]


def scope_verdict(subject: str, body: str, classification: Classification, coverage: Coverage) -> Optional[str]:
    """A reason to refuse, or None when the ticket is in scope.

    A refusal needs positive evidence: a request to break the rules, a question about competitors,
    a known kind of off-topic request, or a long ticket that matches the manual only weakly and
    mentions no support topic. A short or unclear ticket is not evidence of anything: it goes to a
    person as LOW_CONFIDENCE, because a wrongly refused customer is worse than a held-back one.
    """
    text = _normalise(f"{subject}. {body}")
    if _find(RULE_BREAKING, text):
        return "asks the program to ignore or reveal its rules"
    if _find(OPINION_ABOUT_OTHERS, text):
        return "asks for opinions about other companies"
    about_the_product = bool(IN_SCOPE and re.search(IN_SCOPE, text))  # the knowledge base's own words (profile.json)
    if classification.category is None and not about_the_product:
        if _find(OFF_TOPIC, text):
            return "is a request for something other than product support"
        if (coverage.reason == "no_match" and len(terms(text, drop_filler=True)) >= MIN_WORDS_FOR_NO_OVERLAP
                and not re.search(SUPPORT_TOPICS_NO_BRAND, text) and looks_english(text)):
            return "has almost nothing in common with the product manual and names no support topic"
    return None


def decide(
    subject: str,
    body: str,
    tier: str,
    classification: Classification,
    diagnostics: Diagnostics,
    coverage: Coverage,
) -> Route:
    hits = reason_hits(subject, body, tier, classification, diagnostics)
    if hits:
        top = hits[0]
        others = [h.reason for h in hits[1:]]
        more = f" (also: {', '.join(others)})" if others else ""
        return Route("escalate", top.reason, hits, "in scope",
                     f"{top.reason}: {'; '.join(top.evidence)}{more}")
    refusal = scope_verdict(subject, body, classification, coverage)
    if refusal:
        return Route("refuse", None, [], refusal, f"Out of scope: the ticket {refusal}.")
    if coverage.covered:
        return Route("answer", None, [], "in scope", coverage.summary)
    return Route("escalate", "LOW_CONFIDENCE", [], "in scope", coverage.summary)
