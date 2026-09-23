#!/usr/bin/env python3
"""
Backfill identification_keys.scope_genus_id from an article's treatments.

A key whose title carries no taxon name — "Key to species", "Females",
"Corrigendum to ..." — leaves resolve_key_scope() with nothing to match, so the
key ends up with no scope at all. export_nomenclature.export_keys() then cannot
work out which subfamily the key belongs to and the key is dropped from the
IoNA export entirely.

The article's own treatments say what it is about. When every treatment in an
article points at one genus, and that genus is in the ichneumonid `genera`
table, that genus is the key's scope. Papers on other families (the scraper
picks up the occasional moth or beetle key) resolve to no genus and are left
alone, which is what we want — they should stay out of the export.

Usage:
    python3 scripts/backfill_key_scope.py --dry-run
    python3 scripts/backfill_key_scope.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db


def find_candidates(cur):
    """Return [(key_id, title, article_id, rank, scope_id, scope_name), ...].

    One genus across the article's treatments scopes the key to that genus.
    Several genera that all sit in one subfamily scope it to the subfamily —
    a revision of a tribe is the usual case, and a subfamily scope is still
    enough for the export to file the key correctly.
    """
    cur.execute("""
        SELECT k.id, k.title, k.pensoft_article_id
        FROM identification_keys k
        WHERE k.scope_genus_id IS NULL
          AND k.scope_tribe_id IS NULL
          AND k.scope_subfamily_id IS NULL
          AND k.pensoft_article_id IS NOT NULL
          -- A key marked excluded (a braconid key in an ichneumonid paper, a
          -- couplet inserted into someone else's key) must not gain a scope.
          AND COALESCE(k.key_type, '') != 'excluded'
    """)
    rows = cur.fetchall()

    out = []
    for key_id, title, article_id in rows:
        cur.execute("""
            SELECT DISTINCT genus_name FROM pensoft_treatments
            WHERE pensoft_article_id = ? AND genus_name IS NOT NULL
        """, (article_id,))
        names = [r[0] for r in cur.fetchall()]

        # Only an unambiguous single genus is safe to assign
        # subfamily_id IS NOT NULL keeps out the placeholder genus rows the
        # treatment importer creates for non-ichneumonid papers (Paectes the
        # moth, Polistes the paper wasp) — those keys should stay unexported.
        resolved = []
        for n in names:
            cur.execute(
                "SELECT id, name FROM genera WHERE name=? AND subfamily_id IS NOT NULL",
                (n,))
            g = cur.fetchone()
            if g:
                resolved.append(g)
        if len(resolved) == 1:
            out.append((key_id, title, article_id, "genus",
                        resolved[0][0], resolved[0][1]))
        elif len(resolved) > 1:
            subfams = set()
            for gid, _ in resolved:
                cur.execute(
                    "SELECT sf.id, sf.name FROM genera g "
                    "JOIN subfamilies sf ON sf.id = g.subfamily_id WHERE g.id=?",
                    (gid,))
                r = cur.fetchone()
                if r:
                    subfams.add((r[0], r[1]))
            if len(subfams) == 1:
                sf_id, sf_name = subfams.pop()
                out.append((key_id, title, article_id, "subfamily", sf_id, sf_name))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="Report only")
    g.add_argument("--apply", action="store_true", help="Write the scope back")
    args = ap.parse_args()

    conn = connect_db()
    cur = conn.cursor()

    candidates = find_candidates(cur)
    for key_id, title, article_id, rank, scope_id, scope_name in candidates:
        clean = (title or "").lstrip("﻿").strip()
        print(f"  key {key_id:>4}  ->  {rank:<9} {scope_name:<20} {clean[:48]}")

    if args.apply and candidates:
        for key_id, _, _, rank, scope_id, _ in candidates:
            col = "scope_genus_id" if rank == "genus" else "scope_subfamily_id"
            cur.execute(
                f"UPDATE identification_keys SET scope_rank=?, {col}=? WHERE id=?",
                (rank, scope_id, key_id))
        conn.commit()

    verb = "Updated" if args.apply else "Would update"
    print(f"\n{verb} {len(candidates)} keys.")
    conn.close()


if __name__ == "__main__":
    main()
