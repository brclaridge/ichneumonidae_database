"""
Clear species.original_genus where it equals the species' current genus.

ichdb's convention (and the Taxapad import's) is original_genus NULL for a species
still in the genus it was described in. Setting it to the current genus makes the
distribution export print the authorship in parentheses, e.g.
"Cylloceria andesilvana (Mazón,2026) (Cylloceria)". Several per-paper ingest scripts
did that; they are fixed, and this clears the rows they wrote. Each change is logged.

    python3 scripts/fix_original_genus_same_genus.py --dry-run
    python3 scripts/fix_original_genus_same_genus.py --apply [--ids 1,2,3]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--ids", help="comma-separated species ids to limit the fix to")
    args = ap.parse_args()
    only = {int(i) for i in args.ids.split(",")} if args.ids else None

    conn = connect()
    cur = conn.cursor()
    rows = cur.execute("SELECT s.id, g.name, s.epithet, s.author, s.year FROM species s "
                       "JOIN genera g ON g.id = s.genus_id WHERE s.original_genus = g.name ORDER BY g.name, s.epithet"
                       ).fetchall()
    n = 0
    for sid, genus, ep, author, year in rows:
        if only and sid not in only:
            continue
        n += 1
        print(f"  {sid:7} {genus} {ep} {author}, {year}")
        if args.apply:
            cur.execute("UPDATE species SET original_genus = NULL WHERE id = ?", (sid,))
            _log_change(cur, "species", sid, "update", dict(original_genus=genus), dict(original_genus=None), None,
                        "original_genus equal to current genus; cleared (scripts/fix_original_genus_same_genus.py)")
    print(f"{n} of {len(rows)} rows")
    if args.apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
