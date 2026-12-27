#!/usr/bin/env python3
"""
Migration: Add tables for Pensoft identification keys.

Creates: pensoft_articles, identification_keys, key_couplets
Safe to re-run (uses CREATE TABLE IF NOT EXISTS).

Usage:
    python3 scripts/migrate_add_keys.py
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH

MIGRATION_SQL = """
-- ============================================
-- PENSOFT ARTICLE TRACKING
-- ============================================
CREATE TABLE IF NOT EXISTS pensoft_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pensoft_id INTEGER NOT NULL,
    journal TEXT NOT NULL,          -- 'zookeys', 'jhr', 'dez', 'zse'
    doi TEXT,
    title TEXT,
    authors TEXT,
    year INTEGER,
    volume TEXT,
    pages TEXT,
    has_ichneumonidae INTEGER DEFAULT 0,
    has_keys INTEGER DEFAULT 0,
    xml_cached INTEGER DEFAULT 0,
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(journal, pensoft_id)
);

-- ============================================
-- IDENTIFICATION KEYS
-- ============================================
CREATE TABLE IF NOT EXISTS identification_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER REFERENCES sources(id),
    pensoft_article_id INTEGER REFERENCES pensoft_articles(id),
    title TEXT,
    key_type TEXT,                  -- 'species', 'genera', 'subfamilies'
    scope_rank TEXT,                -- 'subfamily', 'tribe', 'genus'
    scope_subfamily_id INTEGER REFERENCES subfamilies(id),
    scope_tribe_id INTEGER REFERENCES tribes(id),
    scope_genus_id INTEGER REFERENCES genera(id),
    scope_region TEXT,
    num_couplets INTEGER DEFAULT 0,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_id, title)
);

-- ============================================
-- KEY COUPLETS (one row per lead)
-- ============================================
CREATE TABLE IF NOT EXISTS key_couplets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id INTEGER NOT NULL REFERENCES identification_keys(id),
    couplet_number INTEGER NOT NULL,
    lead_label TEXT,                -- '1', '–', 'a', 'b', etc.
    character_text TEXT,
    result_type TEXT,               -- 'couplet' or 'taxon'
    result_couplet INTEGER,         -- next couplet number if result_type='couplet'
    result_taxon_name TEXT,         -- verbatim taxon name if result_type='taxon'
    result_species_id INTEGER REFERENCES species(id),
    result_genus_id INTEGER REFERENCES genera(id),
    figure_refs TEXT,               -- JSON array of figure references
    sort_order INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================
-- INDEXES
-- ============================================
CREATE INDEX IF NOT EXISTS idx_pensoft_articles_journal ON pensoft_articles(journal);
CREATE INDEX IF NOT EXISTS idx_pensoft_articles_ichneumonidae ON pensoft_articles(has_ichneumonidae);
CREATE INDEX IF NOT EXISTS idx_identification_keys_source ON identification_keys(source_id);
CREATE INDEX IF NOT EXISTS idx_identification_keys_genus ON identification_keys(scope_genus_id);
CREATE INDEX IF NOT EXISTS idx_identification_keys_subfamily ON identification_keys(scope_subfamily_id);
CREATE INDEX IF NOT EXISTS idx_key_couplets_key ON key_couplets(key_id);
CREATE INDEX IF NOT EXISTS idx_key_couplets_species ON key_couplets(result_species_id);
CREATE INDEX IF NOT EXISTS idx_key_couplets_genus ON key_couplets(result_genus_id);
"""


def main():
    print(f"Database: {DB_PATH}")
    if not DB_PATH.exists():
        print("ERROR: Database not found.")
        return

    conn = connect_db()
    cur = conn.cursor()

    # Check if tables already exist
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='pensoft_articles'")
    existed = cur.fetchone() is not None

    cur.executescript(MIGRATION_SQL)
    conn.commit()

    # Verify
    for table in ("pensoft_articles", "identification_keys", "key_couplets"):
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        count = cur.fetchone()[0]
        print(f"  {table}: {count} rows")

    conn.close()

    if existed:
        print("\nTables already existed — no changes needed.")
    else:
        print("\nMigration complete — 3 tables created.")


if __name__ == "__main__":
    main()
