#!/usr/bin/env python3
"""
Migration: Create source_subfamilies table and populate from Zotero tags + data links.

1. Creates source_subfamilies junction table
2. Imports Zotero tags → subfamily associations (origin='tag')
3. Auto-populates from data links: species, distributions, keys, pensoft (origin='auto')
"""

import sqlite3
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH

ZOTERO_DB_PATHS = [
    Path("/home/brandon/Zotero_2022-09-25/zotero.sqlite"),
    Path("/home/brandon/snap/zotero-snap/common/Zotero/zotero.sqlite"),
    Path.home() / "Zotero" / "zotero.sqlite",
]


def get_zotero_db():
    for path in ZOTERO_DB_PATHS:
        if path.exists():
            conn = sqlite3.connect(f"file:{path}?immutable=1", uri=True)
            conn.row_factory = sqlite3.Row
            return conn
    return None


def create_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS source_subfamilies (
            source_id INTEGER REFERENCES sources(id),
            subfamily_id INTEGER REFERENCES subfamilies(id),
            origin TEXT DEFAULT 'manual',
            PRIMARY KEY (source_id, subfamily_id)
        )
    """)
    conn.commit()
    print("Created source_subfamilies table.")


def import_zotero_tags(conn):
    """Match sources to Zotero items by DOI or citation_key, then read tags."""
    zot = get_zotero_db()
    if not zot:
        print("Zotero database not found, skipping tag import.")
        return 0

    cur = conn.cursor()
    zot_cur = zot.cursor()

    # Build subfamily lookup: lowercase name -> id
    cur.execute("SELECT id, name FROM subfamilies")
    subfam_lookup = {row[1].lower(): row[0] for row in cur.fetchall()}
    # Also map IONA_ prefix tags: "iona_ichneumoninae" -> "ichneumoninae"
    # and bare names like "Ichneumoninae" -> "ichneumoninae"

    # Get all sources with DOI or citation_key
    cur.execute("SELECT id, citation_key, doi FROM sources")
    sources = cur.fetchall()

    inserted = 0
    matched_sources = 0

    for src_id, cite_key, doi in sources:
        zotero_item_id = None

        # Try matching by DOI first
        if doi and not doi.startswith("urn:"):
            clean_doi = doi
            if clean_doi.startswith("https://doi.org/"):
                clean_doi = clean_doi[16:]
            elif clean_doi.startswith("http://doi.org/"):
                clean_doi = clean_doi[15:]
            zot_cur.execute("""
                SELECT id.itemID FROM itemData id
                JOIN itemDataValues idv ON id.valueID = idv.valueID
                JOIN fields f ON id.fieldID = f.fieldID
                WHERE f.fieldName = 'DOI' AND idv.value = ?
            """, (clean_doi,))
            row = zot_cur.fetchone()
            if row:
                zotero_item_id = row[0]

        # Try matching by citation key (Zotero's extra or citationKey field)
        if not zotero_item_id and cite_key:
            # Try matching against Zotero's item key
            zot_cur.execute("SELECT itemID FROM items WHERE key = ?", (cite_key,))
            row = zot_cur.fetchone()
            if row:
                zotero_item_id = row[0]

        if not zotero_item_id:
            continue

        # Get tags for this Zotero item
        zot_cur.execute("""
            SELECT t.name FROM tags t
            JOIN itemTags it ON t.tagID = it.tagID
            WHERE it.itemID = ?
        """, (zotero_item_id,))
        tags = [r[0] for r in zot_cur.fetchall()]

        # Also fetch abstract for subfamily name scanning
        zot_cur.execute("""
            SELECT idv.value FROM itemData id
            JOIN itemDataValues idv ON id.valueID = idv.valueID
            JOIN fields f ON id.fieldID = f.fieldID
            WHERE id.itemID = ? AND f.fieldName = 'abstractNote'
        """, (zotero_item_id,))
        abstract_row = zot_cur.fetchone()
        abstract = abstract_row[0] if abstract_row else ""

        # Scan abstract for subfamily names
        if abstract:
            abstract_lower = abstract.lower()
            for sfam_name, sfam_id in subfam_lookup.items():
                if sfam_name in abstract_lower:
                    try:
                        cur.execute("""
                            INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
                            VALUES (?, ?, 'auto')
                        """, (src_id, sfam_id))
                        if cur.rowcount > 0:
                            inserted += 1
                    except sqlite3.IntegrityError:
                        pass

        if not tags:
            continue

        matched_sources += 1
        for tag in tags:
            tag_lower = tag.lower().strip()

            # Handle IONA_ prefix: "IONA_ichneumoninae" -> "ichneumoninae"
            if tag_lower.startswith("iona_"):
                tag_lower = tag_lower[5:]

            # Match against subfamily names
            if tag_lower in subfam_lookup:
                subfam_id = subfam_lookup[tag_lower]
                try:
                    cur.execute("""
                        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
                        VALUES (?, ?, 'tag')
                    """, (src_id, subfam_id))
                    if cur.rowcount > 0:
                        inserted += 1
                except sqlite3.IntegrityError:
                    pass

    conn.commit()
    zot.close()
    print(f"Zotero tag import: matched {matched_sources} sources, inserted {inserted} tag associations.")
    return inserted


def auto_populate_from_data(conn):
    """Populate source_subfamilies from data links (species, distributions, keys, pensoft)."""
    cur = conn.cursor()
    inserted = 0

    # 1. species.source_id → genus → subfamily
    cur.execute("""
        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
        SELECT DISTINCT s.source_id, g.subfamily_id, 'auto'
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        WHERE s.source_id IS NOT NULL AND g.subfamily_id IS NOT NULL
    """)
    n = cur.rowcount
    inserted += n
    print(f"  species → subfamily: {n} associations")

    # 2. distributions.source_id → species → genus → subfamily
    cur.execute("""
        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
        SELECT DISTINCT d.source_id, g.subfamily_id, 'auto'
        FROM distributions d
        JOIN species s ON d.species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        WHERE d.source_id IS NOT NULL AND g.subfamily_id IS NOT NULL
    """)
    n = cur.rowcount
    inserted += n
    print(f"  distributions → subfamily: {n} associations")

    # 3. identification_keys.source_id → scope_subfamily_id directly, or via genus/tribe
    cur.execute("""
        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
        SELECT DISTINCT k.source_id,
            COALESCE(
                k.scope_subfamily_id,
                g.subfamily_id,
                t_sf.id
            ), 'auto'
        FROM identification_keys k
        LEFT JOIN genera g ON k.scope_genus_id = g.id
        LEFT JOIN tribes t ON k.scope_tribe_id = t.id
        LEFT JOIN subfamilies t_sf ON t.subfamily_id = t_sf.id
        WHERE k.source_id IS NOT NULL
          AND COALESCE(k.scope_subfamily_id, g.subfamily_id, t_sf.id) IS NOT NULL
    """)
    n = cur.rowcount
    inserted += n
    print(f"  keys → subfamily: {n} associations")

    # 4. pensoft_articles.source_id → linked species → genus → subfamily
    cur.execute("""
        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
        SELECT DISTINCT pa.source_id, g.subfamily_id, 'auto'
        FROM pensoft_articles pa
        JOIN pensoft_treatments pt ON pt.pensoft_article_id = pa.id
        JOIN species s ON pt.linked_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        WHERE pa.source_id IS NOT NULL AND g.subfamily_id IS NOT NULL
    """)
    n = cur.rowcount
    inserted += n
    print(f"  pensoft treatments → subfamily: {n} associations")

    # 5. pensoft figures → species → genus → subfamily
    cur.execute("""
        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
        SELECT DISTINCT pa.source_id, g.subfamily_id, 'auto'
        FROM pensoft_articles pa
        JOIN pensoft_figures pf ON pf.pensoft_article_id = pa.id
        JOIN species s ON pf.linked_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        WHERE pa.source_id IS NOT NULL AND g.subfamily_id IS NOT NULL
    """)
    n = cur.rowcount
    inserted += n
    print(f"  pensoft figures → subfamily: {n} associations")

    # 6. host_records.source_id → parasitoid species → genus → subfamily
    cur.execute("""
        INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin)
        SELECT DISTINCT hr.source_id, g.subfamily_id, 'auto'
        FROM host_records hr
        JOIN species s ON hr.parasitoid_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        WHERE hr.source_id IS NOT NULL AND g.subfamily_id IS NOT NULL
    """)
    n = cur.rowcount
    inserted += n
    print(f"  host records → subfamily: {n} associations")

    conn.commit()
    print(f"Auto-populate total: {inserted} associations")
    return inserted


def auto_populate_from_titles(conn):
    """Scan source titles for subfamily name mentions."""
    cur = conn.cursor()

    # Build subfamily lookup
    cur.execute("SELECT id, name FROM subfamilies")
    subfam_lookup = {row[1].lower(): row[0] for row in cur.fetchall()}

    # Get all sources with titles
    cur.execute("SELECT id, title FROM sources WHERE title IS NOT NULL AND title != ''")
    sources = cur.fetchall()

    inserted = 0
    for src_id, title in sources:
        # Strip HTML tags (some Pensoft titles have <em> etc.)
        clean_title = re.sub(r'<[^>]+>', '', title).lower()
        for sfam_name, sfam_id in subfam_lookup.items():
            if sfam_name in clean_title:
                cur.execute(
                    "INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                    (src_id, sfam_id),
                )
                if cur.rowcount > 0:
                    inserted += 1

    conn.commit()
    print(f"Title scanning: {inserted} new associations from {len(sources)} titles")
    return inserted


def main():
    conn = connect_db()

    # Step 1: Create table
    create_table(conn)

    # Step 2: Import Zotero tags
    print("\nImporting Zotero tags...")
    import_zotero_tags(conn)

    # Step 3: Auto-populate from data links
    print("\nAuto-populating from data links...")
    auto_populate_from_data(conn)

    # Step 4: Scan titles for subfamily names
    print("\nScanning titles for subfamily names...")
    auto_populate_from_titles(conn)

    # Summary
    cur = conn.cursor()
    cur.execute("SELECT origin, COUNT(*) FROM source_subfamilies GROUP BY origin")
    print("\nFinal counts:")
    for origin, count in cur.fetchall():
        print(f"  {origin}: {count}")
    cur.execute("SELECT COUNT(DISTINCT source_id) FROM source_subfamilies")
    print(f"  Total sources with subfamily links: {cur.fetchone()[0]}")

    conn.close()
    print("\nDone.")


if __name__ == "__main__":
    main()
