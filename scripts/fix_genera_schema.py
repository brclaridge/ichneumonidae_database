#!/usr/bin/env python3
"""
Replace the broken UNIQUE(name, subgenus) constraint on the genera table with
proper partial unique indexes that correctly handle NULL subgenus values.

Also adds subfamily_id to the uniqueness scope (same genus name can legitimately
appear in different subfamilies).
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH

VIEW_V_FULL_SPECIES = """
CREATE VIEW v_full_species AS
        SELECT
            s.id,
            g.name as genus,
            g.subgenus,
            s.epithet,
            s.author,
            s.year,
            s.original_genus,
            s.status,
            t.name as tribe,
            sf.name as subfamily
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        LEFT JOIN tribes t ON g.tribe_id = t.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id"""

VIEW_V_SPECIES_WITH_SYNONYMS = """
CREATE VIEW v_species_with_synonyms AS
        SELECT
            s.id,
            g.name || ' ' || s.epithet as valid_name,
            s.author,
            GROUP_CONCAT(ss.synonym_epithet || ' ' || COALESCE(ss.author, ''), '; ') as synonyms
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        LEFT JOIN species_synonyms ss ON s.id = ss.valid_species_id
        GROUP BY s.id"""


def main():
    conn = connect_db()
    conn.execute("PRAGMA foreign_keys = OFF")
    cur = conn.cursor()

    print("Dropping views...")
    cur.execute("DROP VIEW IF EXISTS v_full_species")
    cur.execute("DROP VIEW IF EXISTS v_species_with_synonyms")

    print("Creating genera_new table (no UNIQUE constraint)...")
    cur.execute("""
        CREATE TABLE genera_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tribe_id INTEGER REFERENCES tribes(id),
            subfamily_id INTEGER REFERENCES subfamilies(id),
            name TEXT NOT NULL,
            subgenus TEXT,
            author TEXT,
            year INTEGER,
            type_species_id INTEGER,
            source_id INTEGER REFERENCES sources(id),
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    print("Copying data...")
    cur.execute("INSERT INTO genera_new SELECT * FROM genera")
    n = cur.rowcount
    print(f"  Copied {n} rows.")

    print("Dropping old genera table...")
    cur.execute("DROP TABLE genera")

    print("Renaming genera_new -> genera...")
    cur.execute("ALTER TABLE genera_new RENAME TO genera")

    print("Recreating standard indexes...")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_genera_name ON genera(name)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_genera_tribe ON genera(tribe_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_genera_subfamily ON genera(subfamily_id)")

    print("Creating partial unique indexes...")
    cur.execute("""
        CREATE UNIQUE INDEX idx_genera_unique_with_sub
        ON genera(name, subgenus, subfamily_id)
        WHERE subgenus IS NOT NULL
    """)
    cur.execute("""
        CREATE UNIQUE INDEX idx_genera_unique_no_sub
        ON genera(name, subfamily_id)
        WHERE subgenus IS NULL
    """)

    print("Recreating views...")
    cur.execute(VIEW_V_FULL_SPECIES)
    cur.execute(VIEW_V_SPECIES_WITH_SYNONYMS)

    conn.commit()
    conn.close()

    print("\nVerifying indexes...")
    conn2 = connect_db()
    cur2 = conn2.cursor()
    cur2.execute("PRAGMA index_list(genera)")
    for row in cur2.fetchall():
        print(f"  {row}")
    cur2.execute("SELECT COUNT(*) FROM genera")
    print(f"Total genera rows: {cur2.fetchone()[0]}")
    conn2.close()

    print("\nDone.")


if __name__ == "__main__":
    main()
