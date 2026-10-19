"""
Fix ZooBank-imported species whose epithet carries the genus ("lusius hunanensis").

The ZooBank import took the name string with the genus still attached for
eight acts. Five have no other row and are renamed. Three duplicate a species
already in ichdb and are merged into it (none carries records, type data or
citations of its own):

  Pimpla chuyangsinensis, P. lexuanhuei -> the Taxapad rows. Their ZooBank
    source, Pham2013_1, duplicates Pham2013c (same paper); its seven
    distribution citations are already on Pham2013c, so it is folded in and
    its pub LSID kept in Pham2013c's notes.
  Exochus acostulatus ("exochus acostulatus lee & choi") -> the correctly
    spelled row from the same paper. ZooBank holds two acts for the name; the
    kept row keeps its own LSID and the other goes in its notes.

    python3 scripts/fix_zoobank_epithets.py --dry-run
    python3 scripts/fix_zoobank_epithets.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

RENAME = {130125: "nanus", 130139: "kophosa", 130140: "petila", 130271: "hypsipylaphagous", 131247: "hunanensis"}
MERGE = {131011: 101442, 131012: 101508, 130597: 130589}   # bad row -> kept row
STUB_SOURCE, KEPT_SOURCE = 862, 11440


def add_note(cur, table, row_id, note):
    old = cur.execute(f"SELECT notes FROM {table} WHERE id = ?", (row_id,)).fetchone()[0]
    if old and note in old:
        return
    cur.execute(f"UPDATE {table} SET notes = ? WHERE id = ?", (f"{old} {note}" if old else note, row_id))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        for sid, epithet in RENAME.items():
            old = cur.execute("SELECT epithet FROM species WHERE id = ?", (sid,)).fetchone()[0]
            if old == epithet:
                continue
            print(f"  rename {sid}: {old!r} -> {epithet!r}")
            if args.apply:
                cur.execute("UPDATE species SET epithet = ? WHERE id = ?", (epithet, sid))
                _log_change(cur, "species", sid, "update", {"epithet": old}, {"epithet": epithet}, None,
                            "ZooBank import left the genus in the epithet")

        for bad, keep in MERGE.items():
            row = cur.execute("SELECT epithet, source_id, zoobank_lsid FROM species WHERE id = ?", (bad,)).fetchone()
            if not row:
                continue
            epithet, src, lsid = row
            kept_lsid = cur.execute("SELECT zoobank_lsid FROM species WHERE id = ?", (keep,)).fetchone()[0]
            print(f"  merge {bad} {epithet!r} into {keep}")
            if args.apply:
                if not kept_lsid:
                    cur.execute("UPDATE species SET zoobank_lsid = ? WHERE id = ?", (lsid, keep))
                elif kept_lsid != lsid:
                    add_note(cur, "species", keep, f"ZooBank also holds act {lsid} for this name.")
                cur.execute("DELETE FROM species WHERE id = ?", (bad,))
                _log_change(cur, "species", bad, "delete", {"epithet": epithet, "source_id": src,
                                                            "zoobank_lsid": lsid}, None, None,
                            f"duplicate of species {keep} from the ZooBank import (genus left in the epithet)")

        stub = cur.execute("SELECT citation_key, doi FROM sources WHERE id = ?", (STUB_SOURCE,)).fetchone()
        if stub:
            left = cur.execute("SELECT COUNT(*) FROM species WHERE source_id = ?", (STUB_SOURCE,)).fetchone()[0]
            if left and args.apply:
                raise SystemExit(f"source {STUB_SOURCE} still has {left} species")
            print(f"  fold source {STUB_SOURCE} ({stub[0]}) into {KEPT_SOURCE}")
            if args.apply:
                for rs_id, table, record_id, role in cur.execute(
                        "SELECT id, table_name, record_id, role FROM record_sources WHERE source_id = ?",
                        (STUB_SOURCE,)).fetchall():
                    if cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? "
                                   "AND source_id = ?", (table, record_id, KEPT_SOURCE)).fetchone():
                        cur.execute("DELETE FROM record_sources WHERE id = ?", (rs_id,))
                    else:
                        cur.execute("UPDATE record_sources SET source_id = ? WHERE id = ?", (KEPT_SOURCE, rs_id))
                add_note(cur, "sources", KEPT_SOURCE, f"ZooBank pub LSID: {stub[1]}.")
                cur.execute("DELETE FROM sources WHERE id = ?", (STUB_SOURCE,))
                _log_change(cur, "sources", STUB_SOURCE, "delete", {"citation_key": stub[0], "doi": stub[1]}, None,
                            KEPT_SOURCE, "duplicate ZooBank source")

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
