"""
Rewrite comma-only author lists from the 2026-03-14 batch in the semicolon form.

That batch stored authors as bare surnames, "Pham, Broad, van Achterberg",
which export_nomenclature._format_citation reads as one author ("Pham 2019").
Each row is matched to the Zotero library by DOI, else by exact title, and
only rewritten when Zotero's surnames are the stored ones in the same order.
The Zotero item key is stored too.

    python3 scripts/fix_batch_author_lists.py --dry-run
    python3 scripts/fix_batch_author_lists.py --apply
"""

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

ZOTERO_DB = Path("/home/brandon/Zotero_2022-09-25/zotero.sqlite")
BATCH_DAY = "2026-03-14%"


def zotero_item(z, doi, title):
    """(item key, [(last, first), ...]) for a regular Zotero item with this DOI, else this exact title."""
    for field, value in (("DOI", doi), ("title", title)):
        if not value:
            continue
        rows = z.execute("""
            SELECT i.itemID, i.key FROM items i
            JOIN itemData d ON d.itemID = i.itemID
            JOIN fields f ON f.fieldID = d.fieldID
            JOIN itemDataValues v ON v.valueID = d.valueID
            WHERE f.fieldName = ? AND lower(v.value) = lower(?)
              AND i.itemID NOT IN (SELECT itemID FROM itemAttachments)
              AND i.itemID NOT IN (SELECT itemID FROM deletedItems)
        """, (field, value)).fetchall()
        if len(rows) == 1:
            item_id, key = rows[0]
            creators = z.execute("""
                SELECT c.lastName, c.firstName FROM itemCreators ic JOIN creators c USING (creatorID)
                WHERE ic.itemID = ? ORDER BY ic.orderIndex
            """, (item_id,)).fetchall()
            return key, creators
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    z = sqlite3.connect(f"file:{ZOTERO_DB}?immutable=1", uri=True)
    conn = connect()
    cur = conn.cursor()
    cur.execute("""SELECT id, citation_key, authors, doi, title, zotero_key FROM sources
                   WHERE authors LIKE '%,%' AND authors NOT LIKE '%;%' AND created_at LIKE ?""", (BATCH_DAY,))
    for src, ckey, authors, doi, title, zkey in cur.fetchall():
        key, creators = zotero_item(z, doi, title)
        stored = [a.strip() for a in authors.split(",")]
        if not creators or [c[0] for c in creators] != stored:
            print(f"  skip {ckey}: Zotero gives {creators!r} for {authors!r}")
            continue
        new = "; ".join(f"{last}, {first}" if first else last for last, first in creators)
        print(f"  {ckey}: {authors!r} -> {new!r}  (zotero {key})")
        if args.apply:
            cur.execute("UPDATE sources SET authors = ?, zotero_key = COALESCE(zotero_key, ?) WHERE id = ?",
                        (new, key, src))
            _log_change(cur, "sources", src, "update", {"authors": authors, "zotero_key": zkey},
                        {"authors": new, "zotero_key": zkey or key}, src, "author names from Zotero")

    if args.apply:
        conn.commit()
        print("Applied.")
    else:
        conn.rollback()
        print("Dry run; nothing written.")
    conn.close()


if __name__ == "__main__":
    main()
