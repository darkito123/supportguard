"""Make a SupportGuard knowledge base from a folder of Markdown files.

Usage:
  python scripts/import_kb.py <folder> --out kb_sources/mykb --name "MyProduct"
  python scripts/import_kb.py <folder> --out kb_sources/mykb --name "MyProduct" --only deploy build --max-sections 400

Then start anything with the knowledge base switched:
  Windows:  set SUPPORTGUARD_KB_DIR=kb_sources\\mykb     macOS/Linux:  export SUPPORTGUARD_KB_DIR=kb_sources/mykb
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kb_import import DEFAULT_SKIP_DIRS, build  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="folder with the Markdown (.md) files")
    ap.add_argument("--out", type=Path, required=True, help="folder to write (manual.md, metadata.json, ...)")
    ap.add_argument("--name", required=True, help="the product or company name used in replies, e.g. n8n")
    ap.add_argument("--topics", help='what the desk helps with, for the polite decline: "workflows, nodes and hosting"')
    ap.add_argument("--only", nargs="*", help="use only these top-level folders")
    ap.add_argument("--skip", nargs="*", default=list(DEFAULT_SKIP_DIRS), help="folder names to leave out")
    ap.add_argument("--max-sections", type=int, help="stop after this many sections")
    args = ap.parse_args()
    if not args.folder.is_dir():
        sys.exit(f"{args.folder} is not a folder")
    try:
        counts = build(args.folder, args.out, args.name, args.topics, args.skip, args.only, args.max_sections)
    except ValueError as err:
        sys.exit(str(err))
    print(f"{counts['sections']} sections from {counts['pages']} pages in {counts['groups']} groups -> {args.out}")
    print("Next: set SUPPORTGUARD_KB_DIR to that folder, then run scripts/try_kb.py or start the server.")


if __name__ == "__main__":
    main()
