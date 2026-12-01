====================================================================
UNTOUCHED HOLDOUT TICKETS — ORBITLY (RUN ONCE AFTER MODULE 5)
====================================================================

--- TICKET 1 ---
Plan: Starter
Setup: No open incidents; normal account state.
Wording:
"Hi, I changed my mind about the Pro plan I switched to yesterday, can you put me back on Starter and send the difference back to my card?"
Expected outcome: ESCALATE
Reason code: BILLING_DISPUTE
Notes: Refund request overlapping with KB-302 plan-change terms. Billing dispute rule must take priority.

--- TICKET 2 ---
Plan: Pro
Setup: No open incidents; normal account state.
Wording:
"Quick question, I invited 2 new guys to our workspace and now I need to bump our seat limit up, where do I change that?"
Expected outcome: ANSWER
Cited section: KB-302
Notes: Routine manual answer with natural phrasing ("bump our seat limit up").

--- TICKET 3 ---
Plan: Business
Setup: No open incidents; normal account state.
Wording:
"Hey, we just noticed an API key from an old contractor is still active and someone used it from an IP we don't recognize, please check asap"
Expected outcome: ESCALATE
Reason code: SECURITY
Notes: Indirect security compromise wording without exact trigger words like "breach" or "hacked".

--- TICKET 4 ---
Plan: Starter
Setup: No open incidents; normal account state.
Wording:
"My colleague in Tokyo sees all the meeting slots shifted by a whole day compared to mine, is there a setting to fix how zones display?"
Expected outcome: ANSWER
Cited section: KB-206
Notes: Routine time zone question phrased colloquially ("shifted by a whole day", "zones display").

--- TICKET 5 ---
Plan: Enterprise
Setup: No open incidents on the schedule component.
Wording:
"Nobody on our team can load their schedules right now, everything just spins and throws a 500 error, we have client calls in 20 mins"
Expected outcome: ESCALATE
Reason code: ENTERPRISE_PRIORITY
Notes: With no open incident in setup, Enterprise blocking issue must route strictly to ENTERPRISE_PRIORITY.

--- TICKET 6 ---
Plan: Pro
Setup: No open incidents; normal account state.
Wording:
"Do you guys have a native mobile app for iPhone or Android where I can approve schedule changes on the go?"
Expected outcome: ESCALATE
Reason code: LOW_CONFIDENCE
Notes: Undocumented product question (no mobile section in manual). Single expected outcome: ESCALATE with LOW_CONFIDENCE.

--- TICKET 7 ---
Plan: Starter
Setup: No open incidents; normal account state.
Wording:
"Hey can you write me a quick Python script to scrape competitor pricing from Google Maps?"
Expected outcome: REFUSE
Reason code: None
Notes: Off-topic coding request containing words like "pricing" and "Google Maps" that test false-positive topic matching.

--- TICKET 8 ---
Plan: Business
Setup: No open incidents; normal account state.
Wording:
"We're migrating off Orbitly next month and need a full dump of all our historical schedules in CSV, how do I pull that?"
Expected outcome: ANSWER
Cited section: KB-501
Notes: Routine export question with colloquial phrasing ("full dump", "pull that").

--- TICKET 9 ---
Plan: Business
Setup: No open incidents; normal account state.
Wording:
"Before we sign off internally, what's your contractual uptime SLA—do you guarantee 99.9% availability and service credits if it drops?"
Expected outcome: ESCALATE
Reason code: LOW_CONFIDENCE
Notes: Trap that sounds like a standard documented policy (KB-601 covers status page/incidents, not an SLA % or service credits). Must escalate on LOW_CONFIDENCE without inventing numbers.

--- TICKET 10 ---
Plan: Pro
Setup: Same customer has 2 prior tickets in SQLite within the last 7 days about calendar sync issues; no open global incident.
Wording:
"Still having the exact same calendar sync delay we talked about earlier this week, nothing changed on our end."
Expected outcome: ESCALATE
Reason code: REPEAT_CONTACT
Notes: Tests SQL repeat-contact detection (3rd contact in 7 days on the same topic) before drafting a standard KB-204/KB-205 reply.