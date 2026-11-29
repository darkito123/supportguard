"""Create a SQLite database with synthetic customers, ticket history and incidents.

Usage:  python scripts/seed_db.py [path]      (default: supportguard.db)

Everything is invented and generated from a fixed random seed, so two runs give
the same data. No real customer, employer or product data is used.
"""
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import connect, init_db  # noqa: E402

COMPANY_WORDS = ["Harbor", "Lumen", "Northwind", "Cobalt", "Juniper", "Atlas", "Willow", "Summit",
                 "Ember", "Tidal", "Quarry", "Maple", "Falcon", "Orchard", "Granite"]
COMPANY_SUFFIX = ["Logistics", "Care", "Retail", "Studios", "Clinics", "Foods", "Transport"]

# (category, subject, body) templates used for history rows
HISTORY = [
    ("calendar_sync", "Calendar not updating", "Events from our calendar are slow to appear."),
    ("calendar_sync", "Sync problem", "Calendar sync seems stuck since this morning."),
    ("login", "Cannot sign in", "I cannot sign in to my account."),
    ("login", "Password reset email", "The password reset email did not arrive."),
    ("permissions", "Cannot edit schedule", "A team member cannot edit a schedule."),
    ("billing", "Invoice question", "Where can I download last month's invoice?"),
    ("api", "API error", "Our integration receives an error from the API."),
    ("webhooks", "Webhook not received", "We did not receive a webhook event."),
    ("export", "Export question", "How do I export our data?"),
    ("time_zone", "Shift times look wrong", "Shift times are off for some colleagues."),
]


def seed(path: str = "supportguard.db") -> None:
    rng = random.Random(42)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    conn = connect(path)
    init_db(conn)

    customers = []
    for i in range(1, 26):
        name = f"{rng.choice(COMPANY_WORDS)} {rng.choice(COMPANY_SUFFIX)}"
        plan = rng.choices(["starter", "pro", "business", "enterprise"], weights=[8, 8, 6, 3])[0]
        state = rng.choices(["active", "trial", "suspended"], weights=[20, 4, 1])[0]
        created = (now - timedelta(days=rng.randint(30, 900))).isoformat()
        customers.append((f"C-{i:04d}", name, plan, state, created))
    conn.executemany("INSERT OR IGNORE INTO customers VALUES (?,?,?,?,?)", customers)

    for n in range(1, 61):
        cid, _, plan, _, _ = rng.choice(customers)
        cat, subject, body = rng.choice(HISTORY)
        when = (now - timedelta(days=rng.randint(8, 60), hours=rng.randint(0, 23))).isoformat()
        conn.execute(
            "INSERT OR IGNORE INTO tickets (ticket_id, event_id, customer_id, subject, body,"
            " customer_tier, channel, category, status, received_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"T-H{n:04d}", f"seed_{n:04d}", cid, subject, body, plan,
             rng.choice(["email", "chat", "phone"]), cat, "closed", when),
        )

    conn.execute("DELETE FROM incidents")
    conn.execute(
        "INSERT INTO incidents (component, status, opened_at, resolved_at) VALUES (?,?,?,?)",
        ("calendar-sync", "resolved", (now - timedelta(days=12)).isoformat(),
         (now - timedelta(days=12) + timedelta(hours=3)).isoformat()),
    )
    conn.commit()
    conn.close()
    print(f"Seeded {path}: {len(customers)} customers, 60 historic tickets, 1 resolved incident.")


if __name__ == "__main__":
    seed(sys.argv[1] if len(sys.argv) > 1 else "supportguard.db")
