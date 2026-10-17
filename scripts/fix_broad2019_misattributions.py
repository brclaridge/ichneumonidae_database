"""
Remove rows a March 2026 batch import wrongly cited to Broad & Kuslitzky 2019.

That batch (2026-03-14, sources Broad2019 and Pham2019) attached rows to the
Rodrigama paper that it does not contain, and left some distributions on species
ids that have since been deleted. Checked against both PDFs:

  Broad2019 (Zootaxa 4567: 193-200, one new Rodrigama, one transfer)
    * distributions 155208, 155209 on deleted species 79136 (Israel-Northern,
      Israel-Haifa): the paper's own records, already re-entered on
      Rodrigama freidbergi by ingest_broad2019_rodrigama.py. Deleted.
    * distribution 155230 on deleted species 79137 (Japan-Iwate): not in the
      paper. Deleted.
    * species_synonyms 28299, Thamester japonicus Wahl 1993 listed as a
      synonym of itself. Deleted.
    * species_synonyms 28300, Astiphromma longiceps (Strobl 1904) as a synonym
      of A. elongatum Nakanishi, while longiceps is held as a valid species.
      Not in the paper. Deleted.
    * genus 4123 Dolichochorus Strobl 1904 (Mesochorinae, no species). Not in
      the paper, so the citation goes; the row stays, because two treatments
      from the British checklist (10.3897/BDJ.4.e9042) link to it.

  Pham2019 (Chrysocryptus review)
    * distributions 155226, 155227 (Vietnam: Tuyen Quang, Phu Tho) on deleted
      species 76006. The paper gives exactly these for C. brevis sp. nov., so
      they are moved to the current brevis row.

    python3 scripts/fix_broad2019_misattributions.py --dry-run
    python3 scripts/fix_broad2019_misattributions.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

BROAD = 652
DELETE = {
    "distributions": [155208, 155209, 155230],
    "species_synonyms": [28299, 28300],
}
UNCITE_GENUS = 4123
REPOINT = {155226: ("Chrysocryptus", "brevis"), 155227: ("Chrysocryptus", "brevis")}
NOTE = "wrongly cited to Broad & Kuslitzky 2019 by the 2026-03-14 batch import"


def row_dict(cur, table, record_id):
    cur.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,))
    row = cur.fetchone()
    return dict(zip([d[0] for d in cur.description], row)) if row else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()

    for table, ids in DELETE.items():
        for record_id in ids:
            old = row_dict(cur, table, record_id)
            if not old:
                continue
            print(f"  delete {table} {record_id}: {old}")
            if args.apply:
                cur.execute("DELETE FROM record_sources WHERE table_name = ? AND record_id = ?", (table, record_id))
                cur.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
                _log_change(cur, table, record_id, "delete", {k: old[k] for k in old if k != "created_at"},
                            None, BROAD, NOTE)

    old = row_dict(cur, "genera", UNCITE_GENUS)
    if old and old["source_id"] == BROAD:
        print(f"  genus {UNCITE_GENUS} {old['name']}: drop Broad2019 citation")
        if args.apply:
            cur.execute("UPDATE genera SET source_id = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (UNCITE_GENUS,))
            cur.execute("DELETE FROM record_sources WHERE table_name = 'genera' AND record_id = ? AND source_id = ?",
                        (UNCITE_GENUS, BROAD))
            _log_change(cur, "genera", UNCITE_GENUS, "update", {"source_id": BROAD}, {"source_id": None},
                        BROAD, NOTE)

    for dist_id, (genus, epithet) in REPOINT.items():
        old = row_dict(cur, "distributions", dist_id)
        if not old:
            continue
        cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id WHERE g.name = ? AND s.epithet = ?",
                    (genus, epithet))
        new_id = cur.fetchone()[0]
        if old["species_id"] == new_id:
            continue
        print(f"  distribution {dist_id}: species {old['species_id']} -> {new_id} ({genus} {epithet})")
        if args.apply:
            cur.execute("UPDATE distributions SET species_id = ? WHERE id = ?", (new_id, dist_id))
            _log_change(cur, "distributions", dist_id, "update", {"species_id": old["species_id"]},
                        {"species_id": new_id}, old["source_id"], "species id deleted; records checked against Pham et al. 2019")

    if args.apply:
        conn.commit()
        print("Applied.")
    else:
        conn.rollback()
        print("Dry run; nothing written.")
    conn.close()


if __name__ == "__main__":
    main()
