"""Send a signed test ticket to a running SupportGuard server.

Usage:  WEBHOOK_SECRET=change-me python scripts/send_ticket.py examples/ticket_calendar_sync.json [url]
"""
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.security import sign  # noqa: E402


def main() -> None:
    path = sys.argv[1]
    url = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8000/webhooks/tickets"
    secret = os.environ["WEBHOOK_SECRET"]
    raw = Path(path).read_bytes()
    req = urllib.request.Request(
        url, data=raw, method="POST",
        headers={"Content-Type": "application/json", "X-Signature": sign(secret, raw)},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            print(resp.status, resp.read().decode())
    except urllib.error.HTTPError as err:
        print(err.code, err.read().decode())


if __name__ == "__main__":
    main()
