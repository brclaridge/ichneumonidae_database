#!/usr/bin/env python3
"""Correct the bibliographic record for Heinrich's Florida Ichneumoninae monograph.

sources id 839 was created with wrong year, volume, page range and citation_key.
The authoritative values come from the user's own Zotero library
(publications/cremastinae.bib, @book{heinrich_g_h_ichneumoninae_1977}):

    date      = {1977}       (row said 1972)
    volume    = {9}          (row said 1)
    pagetotal = {354}        (row said 1-99)

IoNA's Ichneumoninae/guide.html likewise cites it as Heinrich (1977). The
"1-99" page range was independently contradicted by the extraction claims,
which cited pages up to 338 — consistent with a 354 pp. volume.

This is a pure metadata correction. At the time of writing, source 839 is
referenced by zero rows in any other table and no code mentions the old
citation_key, so changing the key is safe.

Idempotent: re-running once corrected is a no-op.

Usage:
    python3 scripts/fix_heinrich_source.py            # dry run (default)
    python3 scripts/fix_heinrich_source.py --commit
"""
import argparse
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "ichneumonidae.db"

SOURCE_ID = 839
OLD_KEY = "heinrich_1972_florida"
CORRECTIONS = {
    "citation_key": "heinrich_1977_florida",
    "year": 1977,
    "volume": "9",
    "pages": "1-354",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", action="store_true",
                    help="apply the correction (default is a dry run)")
    args = ap.parse_args()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    print("COMMIT" if args.commit else "DRY-RUN (pass --commit to apply)")

    row = cur.execute(
        "SELECT citation_key, year, volume, pages FROM sources WHERE id=?",
        (SOURCE_ID,)).fetchone()
    if row is None:
        print(f"  source id {SOURCE_ID} not found — nothing to do")
        return 1
    current = dict(zip(("citation_key", "year", "volume", "pages"), row))

    if current["citation_key"] not in (OLD_KEY, CORRECTIONS["citation_key"]):
        print(f"  ABORT: source {SOURCE_ID} has unexpected citation_key "
              f"{current['citation_key']!r}; refusing to edit the wrong row.")
        return 1

    # Guard the UNIQUE(citation_key) constraint against a pre-existing 1977 row.
    clash = cur.execute(
        "SELECT id FROM sources WHERE citation_key=? AND id<>?",
        (CORRECTIONS["citation_key"], SOURCE_ID)).fetchone()
    if clash:
        print(f"  ABORT: citation_key {CORRECTIONS['citation_key']!r} already "
              f"belongs to source id {clash[0]}. Merge them manually.")
        return 1

    changes = {k: v for k, v in CORRECTIONS.items() if current[k] != v}
    if not changes:
        print("  already correct — no change needed")
        return 0

    refs = cur.execute("SELECT COUNT(*) FROM record_sources WHERE source_id=?",
                       (SOURCE_ID,)).fetchone()[0]
    print(f"\n  source {SOURCE_ID} is referenced by {refs} record_sources row(s)\n")
    for field, new in changes.items():
        print(f"  {field:14s} {str(current[field]):-<24s} -> {new}")

    if args.commit:
        cur.execute(
            "UPDATE sources SET " + ", ".join(f"{k}=?" for k in changes) +
            " WHERE id=?", (*changes.values(), SOURCE_ID))
        conn.commit()
        print("\n  applied")
    else:
        print("\n  nothing changed")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
