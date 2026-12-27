#!/usr/bin/env python3
"""
One-time migration: merge duplicate pensoft sources into their base ZooBank-imported sources.

For each source with a citation_key like "Author2020_pensoft12345", if a matching
base source "Author2020" exists, this script:
1. Reassigns all foreign keys from the pensoft source to the base source
2. Updates the base source's DOI if it has a ZooBank LSID instead of a real DOI
3. Deletes the orphaned pensoft source
"""

import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db import connect as connect_db, DB_PATH

# All tables that have a source_id foreign key
FK_TABLES = [
    "species", "subspecies", "distributions", "host_records",
    "type_designations", "change_log", "taxonomic_changes",
    "genera", "genus_synonyms", "species_synonyms", "subspecies_synonyms",
    "pensoft_articles", "identification_keys", "record_sources",
    "subfamilies", "tribes",
]


def main():
    dry_run = "--dry-run" in sys.argv

    conn = connect_db()
    cur = conn.cursor()

    # Find all pensoft sources that have a matching base source
    pensoft_rows = cur.execute(
        "SELECT id, citation_key, doi FROM sources WHERE citation_key LIKE '%\\_pensoft%' ESCAPE '\\'"
    ).fetchall()

    merged = 0
    for p_id, p_key, p_doi in pensoft_rows:
        base_key = re.sub(r"_pensoft\d+$", "", p_key)
        if base_key == p_key:
            continue  # no _pensoft suffix found

        base = cur.execute(
            "SELECT id, doi FROM sources WHERE citation_key=?", (base_key,)
        ).fetchone()
        if not base:
            print(f"  SKIP {p_key} (id {p_id}): no base source '{base_key}' found")
            continue

        base_id, base_doi = base
        tag = "[DRY] " if dry_run else ""
        print(f"  {tag}MERGE {p_key} (id {p_id}) -> {base_key} (id {base_id})")

        # Update DOI on base source if it has a ZooBank LSID
        if p_doi and (not base_doi or base_doi.startswith("urn:lsid:")):
            print(f"    {tag}Update DOI: {base_doi} -> {p_doi}")
            if not dry_run:
                cur.execute("UPDATE sources SET doi=? WHERE id=?", (p_doi, base_id))

        # Reassign all foreign keys
        for table in FK_TABLES:
            if not dry_run:
                cur.execute(
                    f"UPDATE {table} SET source_id=? WHERE source_id=?",
                    (base_id, p_id),
                )
                moved = cur.rowcount
            else:
                moved = cur.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE source_id=?", (p_id,)
                ).fetchone()[0]
            if moved:
                print(f"    {tag}{table}: {moved} rows reassigned")

        # Delete orphaned pensoft source
        if not dry_run:
            cur.execute("DELETE FROM sources WHERE id=?", (p_id,))
        print(f"    {tag}Deleted source {p_id}")

        merged += 1

    if not dry_run:
        conn.commit()
    conn.close()

    print(f"\n{'[DRY RUN] ' if dry_run else ''}Merged {merged} duplicate source(s).")


if __name__ == "__main__":
    main()
