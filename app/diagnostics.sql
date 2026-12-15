-- SQL diagnostics for SupportGuard.
-- Each query starts with a line "-- name: <query_name>". app/diagnostics.py reads this
-- file and runs the queries by name. These queries only READ the database: they report
-- facts and never decide anything. The decisions are made later, by the triage rules.

-- name: repeat_contacts
-- How many EARLIER tickets did this customer send about the same category since a cutoff?
-- The ticket being triaged right now is already stored (the webhook saves it first), so it
-- is excluded here. Otherwise the "fourth contact" would count itself and the total would be 4.
SELECT COUNT(*) AS n
FROM tickets
WHERE customer_id = :customer_id
  AND category = :category
  AND received_at >= :since
  AND ticket_id != :current_ticket_id
  -- Messages of the SAME conversation are not "another contact": an event ID may carry a thread, everything
  -- before the first "~" ("orbitly-report-7~r2" belongs to the thread "orbitly-report-7").
  AND event_id != :thread
  AND event_id NOT LIKE :thread_like ESCAPE '\';

-- name: open_incidents
-- Which components of the product have an incident that is open right now?
SELECT component
FROM incidents
WHERE status = 'open'
ORDER BY opened_at;

-- name: account
-- Plan and state of the customer account (None if the customer is unknown).
SELECT plan, account_state
FROM customers
WHERE customer_id = :customer_id;
