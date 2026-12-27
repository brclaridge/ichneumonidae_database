#!/usr/bin/env python3
"""
Remove empty duplicate genera rows created by repeated imports.

SQLite's UNIQUE(name, subgenus) doesn't enforce uniqueness when subgenus IS NULL
(each NULL is considered distinct), so every re-import created extra empty rows.

For each (name, subgenus, subfamily_id) group the canonical row is the one with
the lowest id (always the first import, which has species/synonyms attached).
All higher-id duplicates should be empty, but FKs are reassigned first just in case.
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH


def main():
    conn = connect_db()
    conn.execute("PRAGMA foreign_keys = OFF")  # we're managing FKs manually
    cur = conn.cursor()

    # Find all duplicate groups: (name, subgenus, subfamily_id) with >1 row
    cur.execute("""
        SELECT name, subgenus, subfamily_id, MIN(id) as canonical_id
        FROM genera
        GROUP BY name, subgenus, subfamily_id
        HAVING COUNT(*) > 1
    """)
    groups = cur.fetchall()
    print(f"Duplicate groups found: {len(groups)}")

    total_reassigned = 0
    total_deleted = 0

    for g_name, g_subgenus, g_subfam_id, canonical_id in groups:
        # Find all non-canonical IDs in this group
        cur.execute("""
            SELECT id FROM genera
            WHERE name = ? AND (subgenus IS ? OR subgenus = ?) AND subfamily_id IS ?
              AND id != ?
        """, (g_name, g_subgenus, g_subgenus, g_subfam_id, canonical_id))
        dupe_ids = [row[0] for row in cur.fetchall()]

        for dupe_id in dupe_ids:
            # Reassign any species pointing to this duplicate
            cur.execute("UPDATE species SET genus_id = ? WHERE genus_id = ?", (canonical_id, dupe_id))
            n = cur.rowcount
            if n:
                print(f"  Reassigned {n} species from genus id={dupe_id} -> {canonical_id} ({g_name})")
                total_reassigned += n

            # Reassign genus synonyms
            cur.execute("UPDATE genus_synonyms SET valid_genus_id = ? WHERE valid_genus_id = ?",
                        (canonical_id, dupe_id))
            n = cur.rowcount
            if n:
                print(f"  Reassigned {n} genus_synonyms from genus id={dupe_id} -> {canonical_id}")
                total_reassigned += n

            # Reassign type designations
            cur.execute("UPDATE type_designations SET genus_id = ? WHERE genus_id = ?",
                        (canonical_id, dupe_id))
            n = cur.rowcount
            if n:
                print(f"  Reassigned {n} type_designations from genus id={dupe_id} -> {canonical_id}")
                total_reassigned += n

            # Delete the empty duplicate
            cur.execute("DELETE FROM genera WHERE id = ?", (dupe_id,))
            total_deleted += 1

    conn.commit()
    print(f"\nDeleted {total_deleted} duplicate genera rows.")
    print(f"Reassigned {total_reassigned} FK references (expected 0).")

    # Verify
    cur.execute("""
        SELECT COUNT(*) FROM (
            SELECT name, subgenus, subfamily_id FROM genera
            GROUP BY name, subgenus, subfamily_id HAVING COUNT(*) > 1
        )
    """)
    remaining = cur.fetchone()[0]
    print(f"Remaining duplicate groups: {remaining}")

    print("\nVacuuming...")
    conn.execute("VACUUM")
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
