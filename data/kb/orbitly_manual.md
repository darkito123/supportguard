# Orbitly product manual (synthetic)

Orbitly is a fictional scheduling product for teams. This manual is invented for the
SupportGuard project. Each section below has an ID that support answers must cite.

## KB-101 — Account creation and SSO login

Anyone with a work email address can create an Orbitly account. Owners and Admins invite team
members by email from Settings → Members. Single sign-on (SAML) is available on the Business and
Enterprise plans and is configured by an Owner under Settings → Security. Members on other plans
sign in with email and password.

## KB-102 — Password reset and 2FA recovery

To reset a password, select Forgot password on the sign-in page and enter the account email. A reset
link is sent by email and stays valid for 60 minutes. If the email does not arrive, check the spam
folder, confirm the address is the one on the account, and request a new link after 5 minutes.

Two-factor authentication (2FA) uses an authenticator app. When 2FA is turned on, Orbitly shows 10
single-use recovery codes. A user who has lost their phone but still has a recovery code can sign in
with that code and then set up a new device under Settings → Security. Without a recovery code,
2FA can only be reset by the support team after a human has verified the identity of the account
owner.

## KB-103 — Roles and permissions (Owner, Admin, Member)

There are three roles. An Owner has full access, including billing and security settings. An Admin
manages members, schedules and integrations but cannot change billing. A Member can view the
schedules that are shared with them. A Member can edit a schedule only if they have been given Editor
access on that schedule. An Owner or Admin can change this under Settings → Members, by choosing the
person and setting their access on the schedule to Editor.

## KB-201 — Creating and sharing schedules

Any Owner or Admin can create a schedule from the Schedules page by selecting New schedule. A
schedule is shared by adding people or teams to it and choosing View or Editor access for each.

## KB-204 — Calendar sync frequency and supported providers

Orbitly connects to Google Calendar and to Microsoft Outlook calendars. After a calendar is
connected, changes are synchronised every 15 minutes. A change made in a connected calendar can take
up to 15 minutes to appear in Orbitly.

## KB-205 — Forcing a calendar resync

An Owner or Admin can start a synchronisation without waiting for the next cycle. Open Settings →
Integrations, select the connected calendar, and choose Resync now. A manual resync can be started
once every 5 minutes for each connected calendar.

## KB-206 — Time zone handling

Each schedule has a time zone, set when the schedule is created. Each user also has a personal time
zone under Profile. Shifts are shown to each person in their personal time zone. If shifts appear an
hour off for some colleagues, check that their personal time zone is correct and that the device
clock follows the right region, because daylight saving changes happen on different dates in
different regions. An Admin can change the time zone of a schedule in the schedule settings.

## KB-301 — Plans, seats and invoices

Orbitly has four plans: Starter, Pro, Business and Enterprise. Each person who uses Orbitly needs a
seat. Invoices are available to Owners under Settings → Billing → Invoices.

## KB-302 — Changing plan or seat count

An Owner can change the number of seats under Settings → Billing → Seats by entering the new total.
Added seats are available immediately and are charged for the remaining part of the current billing
period. Removing seats takes effect at the next renewal. To change plan, an Owner selects Change plan
on the same page.

## KB-401 — REST API authentication (API keys, scopes)

The Orbitly REST API uses API keys. An Owner or Admin creates a key under Settings → API and chooses
its scopes: read, write, or both. Send the key in the Authorization header as a bearer token. A
request with a missing, revoked or expired key is rejected with status 401. A request whose key lacks
the scope needed for that endpoint is rejected with status 403. A key that stopped working should be
checked in Settings → API for revocation, expiry and scopes.

## KB-402 — API rate limits and 429 handling

The API allows 600 requests per minute for each API key. Requests above the limit receive status 429
with a Retry-After header giving the number of seconds to wait. Clients should pause for that time
before retrying and should use increasing delays between repeated retries. Bulk endpoints accept up
to 100 shifts in one request, which reduces the number of requests needed.

## KB-403 — Outgoing webhooks: events, retries, signature verification

Orbitly sends outgoing webhooks as HTTPS POST requests to the endpoint URL set by an Owner or Admin.
Each request carries an X-Orbitly-Signature header: a hex-encoded HMAC-SHA256 of the raw request
body, using the endpoint's signing secret, prefixed with sha256=. Verify the signature on the raw
body before parsing it. A delivery that does not receive a 2xx response within 10 seconds is retried
up to 5 times, with longer delays between attempts, over a period of 24 hours. After the final
attempt the event is marked as failed and is not sent again automatically.

## KB-404 — Common API error codes

400 means the request is malformed. 401 means the API key is missing, revoked or expired. 403 means
the key does not have the required scope. 404 means the resource does not exist. 429 means the rate
limit was exceeded (see KB-402). 500 means an error on the Orbitly side; the response includes a
request ID that support can use to investigate.

## KB-501 — Data export (CSV, JSON)

An Owner or Admin can export schedules and members as CSV or JSON from Settings → Data → Export. For
a large account the export can take several minutes. When it is ready, a download link is sent by
email and stays valid for 24 hours.

## KB-601 — Status page and incident communication

Incidents are posted on the Orbitly status page, listed by component: web-app, api, calendar-sync
and webhooks. During an open incident the page is updated at least every 60 minutes. Customers can
subscribe to updates by email from the status page.
