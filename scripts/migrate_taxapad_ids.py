"""
Give each name row its Taxapad taxon_id, and allow one row per junior homonym.

Two changes, one migration:

1. `taxapad_taxon_id` on species, species_synonyms and subspecies. The
   Taxapad importers used to reconnect our rows to `data_taxapad/taxapad.sqlite`
   by matching names on every run, which is how Taxapad's two valid
   "Pimpla rufipes" ended up on one row. With the id stored once, an importer
   can join on it instead. Filled from `taxapad_link_literature.build_taxon_map`
   (rank-strict, with the homonym guard); a row is given an id only when exactly
   one Taxapad taxon maps to it, so ambiguous rows stay NULL.

2. species' UNIQUE(genus_id, epithet) becomes a partial unique index on valid
   names only. Under the Code two valid species cannot share a binomen, so that
   rule stays; a junior homonym awaiting a replacement name can now have its own
   row with status = 'homonym' and keep its own records. The export already
   reads valid species only.

SQLite cannot drop a table constraint, so species is rebuilt (same columns,
same ids) inside one transaction, with foreign keys checked afterwards.

    python3 scripts/migrate_taxapad_ids.py --dry-run
    python3 scripts/migrate_taxapad_ids.py --apply
"""

import argparse
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from db import DB_PATH
from taxapad_link_literature import build_taxon_map
from taxapad_link_sources import TP_DB

VALID_INDEX = ("CREATE UNIQUE INDEX IF NOT EXISTS idx_species_valid_binomen "
               "ON species(genus_id, epithet) WHERE status = 'valid'")


def has_column(cur, table, col):
    return any(r[1] == col for r in cur.execute(f"PRAGMA table_info({table})"))


def rebuild_species(cur):
    sql = cur.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'species'").fetchone()[0]
    if "UNIQUE(genus_id, epithet)" not in sql:
        print("  species: UNIQUE(genus_id, epithet) already gone")
        return False
    new_sql = re.sub(r",\s*UNIQUE\(genus_id, epithet\)\s*\)\s*$", "\n)", sql.strip())
    assert new_sql != sql.strip(), "could not strip the constraint"
    new_sql = new_sql.replace("CREATE TABLE species (", "CREATE TABLE species_new (", 1)
    cols = [r[1] for r in cur.execute("PRAGMA table_info(species)")]
    print(f"  species: rebuild without UNIQUE(genus_id, epithet), {len(cols)} columns kept")
    cur.execute(new_sql)
    cur.execute(f"INSERT INTO species_new ({', '.join(cols)}) SELECT {', '.join(cols)} FROM species")
    n_old = cur.execute("SELECT COUNT(*) FROM species").fetchone()[0]
    n_new = cur.execute("SELECT COUNT(*) FROM species_new").fetchone()[0]
    assert n_old == n_new, (n_old, n_new)
    cur.execute("DROP TABLE species")
    cur.execute("ALTER TABLE species_new RENAME TO species")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_species_genus ON species(genus_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_species_epithet ON species(epithet)")
    cur.execute(VALID_INDEX)
    return True


def fill_ids(cur):
    tp = sqlite3.connect(f"file:{TP_DB}?mode=ro", uri=True)
    report = {}
    taxa = build_taxon_map(cur, tp, report)       # taxon_id -> (table, row id)
    by_row = defaultdict(list)
    for tid, (table, rid) in taxa.items():
        if table in ("species", "species_synonyms", "subspecies"):
            by_row[(table, rid)].append(tid)
    counts = defaultdict(lambda: [0, 0])
    for (table, rid), tids in by_row.items():
        if len(tids) == 1:
            cur.execute(f"UPDATE {table} SET taxapad_taxon_id = ? WHERE id = ? AND taxapad_taxon_id IS NULL",
                        (tids[0], rid))
            counts[table][0] += 1
        else:
            counts[table][1] += 1
    for table, (one, many) in counts.items():
        total = cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"  {table}: {one} of {total} rows given a Taxapad id; {many} left NULL (several taxa map to them)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(str(DB_PATH), timeout=60, isolation_level=None)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = OFF")      # must be set outside the transaction
    cur.execute("BEGIN")
    try:
        # Judge the rebuild by violations it adds, not ones already present.
        before = set(cur.execute("PRAGMA foreign_key_check").fetchall())
        rebuild_species(cur)
        for table in ("species", "species_synonyms", "subspecies"):
            if not has_column(cur, table, "taxapad_taxon_id"):
                print(f"  {table}: add taxapad_taxon_id")
                cur.execute(f"ALTER TABLE {table} ADD COLUMN taxapad_taxon_id INTEGER")
            cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_taxapad ON {table}(taxapad_taxon_id)")
        fill_ids(cur)
        bad = set(cur.execute("PRAGMA foreign_key_check").fetchall()) - before
        print(f"  foreign keys: {len(before)} violations before, {len(bad)} new")
        if bad:
            raise SystemExit(f"foreign key check failed: {sorted(bad)[:5]}")
        if args.apply:
            cur.execute("COMMIT")
            print("Applied.")
        else:
            cur.execute("ROLLBACK")
            print("Dry run; nothing written.")
    except BaseException:
        cur.execute("ROLLBACK")
        raise
    finally:
        cur.execute("PRAGMA foreign_keys = ON")
        conn.close()


if __name__ == "__main__":
    main()
