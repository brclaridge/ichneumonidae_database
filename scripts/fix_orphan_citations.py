"""
Delete record_sources rows whose record no longer exists, and stop new ones from forming.

migrate_unified_arch.py (2026-03-14) gave every row of nine tables a
record_sources citation. Rows deleted since (about 21,800, mostly a re-import
of Phygadeuontinae species and genera between April and August, and synonym
rows dropped the day of the migration) left their citations behind. Because
ids are reused (INTEGER PRIMARY KEY, max + 1), orphans above a table's maximum
id attach themselves to the next row inserted: the Pimpla rufipes Brullé
synonym (species_synonyms 109170, added 2026-10-11) picked up a Taxapad
'primary' citation that way.

This:
  * deletes every orphaned citation (a summary per table goes in change_log);
  * deletes the inherited citation on species_synonyms 109170;
  * adds an AFTER DELETE trigger on each cited table that removes the deleted
    row's citations, whatever does the deleting.

Delete triggers do not fire on INSERT OR REPLACE (recursive_triggers is off),
so import_types.py behaves as before.

    python3 scripts/fix_orphan_citations.py --dry-run
    python3 scripts/fix_orphan_citations.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

INHERITED = ("species_synonyms", 109170, 1, "2026-03-14 21:35:30")   # table, record, source, created_at
TRIGGER = """CREATE TRIGGER IF NOT EXISTS record_sources_cleanup_{t} AFTER DELETE ON {t}
             BEGIN DELETE FROM record_sources WHERE table_name = '{t}' AND record_id = OLD.id; END"""


def cited_tables(cur):
    names = [t for (t,) in cur.execute("SELECT DISTINCT table_name FROM record_sources ORDER BY 1")]
    return [t for t in names if cur.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                                            (t,)).fetchone()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        tables = cited_tables(cur)
        missing = [t for (t,) in cur.execute("SELECT DISTINCT table_name FROM record_sources") if t not in tables]
        if missing:
            raise SystemExit(f"record_sources names tables that do not exist: {missing}; check before deleting")
        total = 0
        for t in tables:
            ids = [r for (r,) in cur.execute(f"""SELECT DISTINCT rs.record_id FROM record_sources rs
                                                 WHERE rs.table_name = ? AND NOT EXISTS
                                                     (SELECT 1 FROM {t} x WHERE x.id = rs.record_id)
                                                 ORDER BY 1""", (t,))]
            n = cur.execute(f"""SELECT count(*) FROM record_sources rs WHERE rs.table_name = ? AND NOT EXISTS
                                    (SELECT 1 FROM {t} x WHERE x.id = rs.record_id)""", (t,)).fetchone()[0]
            if n:
                print(f"  {t}: {n} orphaned citations on {len(ids)} ids ({ids[0]}-{ids[-1]})")
                total += n
            if args.apply and n:
                cur.execute(f"""DELETE FROM record_sources WHERE table_name = ? AND NOT EXISTS
                                    (SELECT 1 FROM {t} x WHERE x.id = record_sources.record_id)""", (t,))
                _log_change(cur, "record_sources", 0, "delete", {"table_name": t, "citations": n, "record_ids": ids},
                            None, None, "orphaned citations: their records were deleted without them")
        print(f"  {total} orphaned citations in all")

        table, record_id, src, created = INHERITED
        row = cur.execute("SELECT id FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                          "AND created_at = ?", INHERITED).fetchone()
        if row:
            print(f"  {table} {record_id}: drop the Taxapad citation it inherited from a deleted row")
            if args.apply:
                cur.execute("DELETE FROM record_sources WHERE id = ?", (row[0],))
                _log_change(cur, "record_sources", row[0], "delete",
                            {"table_name": table, "record_id": record_id, "source_id": src}, None, None,
                            "inherited from a deleted row with the same id")

        for t in tables:
            name = f"record_sources_cleanup_{t}"
            if not cur.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?", (name,)).fetchone():
                print(f"  add trigger {name}")
                if args.apply:
                    cur.execute(TRIGGER.format(t=t))
        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
