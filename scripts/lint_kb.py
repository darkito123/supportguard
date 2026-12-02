"""Check the manual against the knowledge standard (docs/knowledge_standard.md).

Usage:  python scripts/lint_kb.py [--today YYYY-MM-DD]
Exit code 1 if there is any error, so it can run in CI or before a commit.
"""
import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.governance import lint, summary  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", help="pretend today is this date (YYYY-MM-DD)")
    args = ap.parse_args()
    findings = lint(date.fromisoformat(args.today) if args.today else None)
    for f in findings:
        print(f"{f.level.upper():8} {f.section:7} {f.check:17} {f.message}")
    print(summary(findings))
    return 1 if any(f.level == "error" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
