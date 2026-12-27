#!/usr/bin/env python3
"""
Mark existing species as fossil based on [fossil] annotation in nomenclature files.
"""

import sqlite3
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH
NOMENCLATURE_FILE = Path(__file__).parent.parent / "data_taxapad" / "ichneumonidae_nomenclature.txt"


def extract_fossil_species_from_file(filepath):
    """Extract species with [fossil] annotation from Taxapad nomenclature file."""
    fossil_species = []
    
    with open(filepath, 'r', encoding='latin-1') as f:
        lines = f.readlines()
    
    current_genus = None
    
    for line in lines:
        if not line.strip():
            continue
        
        stripped = line.strip()
        
        if line[0] != ' ' and stripped[0].isupper() and not stripped.split()[0].isupper():
            match = re.match(r'^([A-Z][a-z]+)', stripped)
            if match:
                current_genus = match.group(1)
                continue
        
        if line.startswith('  ') and not line.startswith('    ') and stripped[0].islower():
            if '[fossil]' in stripped:
                name_match = re.match(r'^(\S+\s+\S+)', stripped)
                if name_match:
                    name = name_match.group(1)
                    sp_match = re.match(r'^([A-Za-z]+\s+[a-z]+)', name)
                    if sp_match:
                        full_name = sp_match.group(1)
                        parts = full_name.split()
                        if len(parts) >= 2:
                            fossil_species.append({'genus': parts[0], 'epithet': parts[1]})
    
    return fossil_species


def mark_fossil_species(conn):
    """Mark species in database as fossil based on Taxapad data."""
    cursor = conn.cursor()
    
    fossil_species = extract_fossil_species_from_file(NOMENCLATURE_FILE)
    print(f"Found {len(fossil_species)} fossil taxa in nomenclature file")
    
    cursor.execute("""
        SELECT s.id, g.name as genus, s.epithet 
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        WHERE s.fossil IS NULL OR s.fossil = 0
    """)
    existing_species = {(row[1], row[2]): row[0] for row in cursor.fetchall()}
    
    marked_count = 0
    not_found = []
    
    for fossil_sp in fossil_species:
        key = (fossil_sp['genus'], fossil_sp['epithet'])
        if key in existing_species:
            species_id = existing_species[key]
            cursor.execute("""
                UPDATE species SET fossil = 1, updated_at = datetime('now')
                WHERE id = ?
            """, (species_id,))
            marked_count += 1
        else:
            not_found.append(key)
    
    conn.commit()
    
    print(f"\nMarked {marked_count} species as fossil")
    if not_found:
        print(f"  {len(not_found)} species not found in database:")
        for sp in not_found[:20]:
            print(f"    - {sp[0]} {sp[1]}")
        if len(not_found) > 20:
            print(f"    ... and {len(not_found) - 20} more")
    
    cursor.execute("SELECT COUNT(*) FROM species WHERE fossil = 1")
    result = cursor.fetchone()[0]
    print(f"\nTotal fossil species in database: {result}")
    
    return marked_count


def main():
    conn = connect_db()

    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(species)")
    columns = [row[1] for row in cursor.fetchall()]
    
    if "fossil" not in columns:
        print("Error: 'fossil' column not found in species table")
        print("Run 'python migrate_add_fossil_column.py' first")
        conn.close()
        return False
    
    mark_fossil_species(conn)
    conn.close()
    return True


if __name__ == '__main__':
    main()
