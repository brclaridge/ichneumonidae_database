#!/usr/bin/env python3
"""
Add fossil column to species table.
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH


def add_fossil_column():
    """Add fossil column to species table if it doesn't exist."""
    conn = connect_db()
    cur = conn.cursor()
    
    # Check if column already exists
    cur.execute("PRAGMA table_info(species)")
    columns = [row[1] for row in cur.fetchall()]
    
    if "fossil" in columns:
        print("Column 'fossil' already exists in species table")
        conn.close()
        return False
    
    # Add column: TINYINT(1) DEFAULT 0 (SQLite uses INTEGER)
    cur.execute("ALTER TABLE species ADD COLUMN fossil INTEGER DEFAULT 0")
    conn.commit()
    print("Added 'fossil' column to species table")
    
    conn.close()
    return True


def main():
    if add_fossil_column():
        print("Migration complete")
    else:
        print("No changes needed")


if __name__ == '__main__':
    main()
