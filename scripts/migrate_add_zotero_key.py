#!/usr/bin/env python3
"""Migration: add zotero_key column to sources. Idempotent."""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH


def migrate(db_path=DB_PATH):
    if not db_path.exists():
        print(f"Database not found: {db_path}")
        sys.exit(1)

    conn = connect_db(db_path=db_path)
    cur = conn.cursor()

    cur.execute("PRAGMA table_info(sources)")
    columns = [row[1] for row in cur.fetchall()]
    if "zotero_key" in columns:
        print("sources.zotero_key already present, skipping.")
    else:
        print("Adding zotero_key column to sources...")
        cur.execute("ALTER TABLE sources ADD COLUMN zotero_key TEXT")

    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    migrate()
