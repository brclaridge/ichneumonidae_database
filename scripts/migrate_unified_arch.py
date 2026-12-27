#!/usr/bin/env python3
"""
Migration: Unified Data Architecture (Phase 1)

Adds:
- genera.status column ('valid', 'stub')
- record_sources junction table (multi-source tracking)
- pensoft_articles.has_treatments, has_figures columns
- pensoft_figures table
- pensoft_treatments table

Then backfills record_sources from existing source_id FKs.
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH


def has_column(cur, table, column):
    cur.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cur.fetchall())


def has_table(cur, table):
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    return cur.fetchone() is not None


def migrate(db_path=None):
    db = db_path or DB_PATH
    conn = connect_db(db_path=db)
    cur = conn.cursor()

    print("Unified Architecture Migration")
    print("=" * 50)

    # 1. genera.status
    if not has_column(cur, "genera", "status"):
        print("Adding genera.status column...")
        cur.execute("ALTER TABLE genera ADD COLUMN status TEXT DEFAULT 'valid'")
    else:
        print("genera.status already exists, skipping.")

    # 2. record_sources table
    if not has_table(cur, "record_sources"):
        print("Creating record_sources table...")
        cur.execute("""
            CREATE TABLE record_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_name TEXT NOT NULL,
                record_id INTEGER NOT NULL,
                source_id INTEGER NOT NULL REFERENCES sources(id),
                role TEXT DEFAULT 'primary',
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(table_name, record_id, source_id)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_record_sources_table_record ON record_sources(table_name, record_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_record_sources_source ON record_sources(source_id)")
    else:
        print("record_sources table already exists, skipping.")

    # 3. pensoft_articles expansion columns
    if not has_column(cur, "pensoft_articles", "has_treatments"):
        print("Adding pensoft_articles.has_treatments column...")
        cur.execute("ALTER TABLE pensoft_articles ADD COLUMN has_treatments INTEGER DEFAULT 0")
    else:
        print("pensoft_articles.has_treatments already exists, skipping.")

    if not has_column(cur, "pensoft_articles", "has_figures"):
        print("Adding pensoft_articles.has_figures column...")
        cur.execute("ALTER TABLE pensoft_articles ADD COLUMN has_figures INTEGER DEFAULT 0")
    else:
        print("pensoft_articles.has_figures already exists, skipping.")

    # 4. pensoft_figures table
    if not has_table(cur, "pensoft_figures"):
        print("Creating pensoft_figures table...")
        cur.execute("""
            CREATE TABLE pensoft_figures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pensoft_article_id INTEGER NOT NULL REFERENCES pensoft_articles(id),
                figure_label TEXT,
                caption TEXT,
                image_url TEXT,
                linked_species_id INTEGER REFERENCES species(id),
                linked_genus_id INTEGER REFERENCES genera(id),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pensoft_figures_article ON pensoft_figures(pensoft_article_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pensoft_figures_species ON pensoft_figures(linked_species_id)")
    else:
        print("pensoft_figures table already exists, skipping.")

    # 5. pensoft_treatments table
    if not has_table(cur, "pensoft_treatments"):
        print("Creating pensoft_treatments table...")
        cur.execute("""
            CREATE TABLE pensoft_treatments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pensoft_article_id INTEGER NOT NULL REFERENCES pensoft_articles(id),
                treatment_type TEXT,
                genus_name TEXT,
                species_epithet TEXT,
                author TEXT,
                year INTEGER,
                linked_species_id INTEGER REFERENCES species(id),
                linked_genus_id INTEGER REFERENCES genera(id),
                diagnosis TEXT,
                type_locality TEXT,
                material_examined TEXT,
                biology_text TEXT,
                distribution_text TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(pensoft_article_id, genus_name, species_epithet)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pensoft_treatments_article ON pensoft_treatments(pensoft_article_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pensoft_treatments_species ON pensoft_treatments(linked_species_id)")
    else:
        print("pensoft_treatments table already exists, skipping.")

    conn.commit()

    # 6. Backfill record_sources from existing source_id FKs
    print("\nBackfilling record_sources from existing source_id columns...")
    backfill_tables = [
        ("distributions", "id", "source_id"),
        ("host_records", "id", "source_id"),
        ("species", "id", "source_id"),
        ("genera", "id", "source_id"),
        ("subspecies", "id", "source_id"),
        ("genus_synonyms", "id", "source_id"),
        ("species_synonyms", "id", "source_id"),
        ("subspecies_synonyms", "id", "source_id"),
        ("type_designations", "id", "source_id"),
    ]

    total_backfilled = 0
    for table_name, id_col, src_col in backfill_tables:
        if not has_table(cur, table_name):
            continue
        if not has_column(cur, table_name, src_col):
            continue

        cur.execute(f"""
            INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role)
            SELECT ?, {id_col}, {src_col}, 'primary'
            FROM {table_name}
            WHERE {src_col} IS NOT NULL
        """, (table_name,))
        count = cur.rowcount
        if count > 0:
            print(f"  {table_name}: {count} records")
            total_backfilled += count

    conn.commit()
    print(f"  Total backfilled: {total_backfilled}")

    conn.close()
    print("\nMigration complete.")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        migrate(sys.argv[1])
    else:
        migrate()
