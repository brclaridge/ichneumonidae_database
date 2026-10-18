"""
Finish Claridge et al. 2024's synonymy of Cratichneumon russatus (Cresson) under C. astutus (Holmgren).

The synonym row for russatus under astutus was already in, but russatus was
still a valid species. This:
  * moves its synonym citrinifacialis Viereck under astutus;
  * folds its distribution records into astutus, moving those astutus lacks
    and re-citing the overlapping ones on astutus's records;
  * moves its literature citations onto the russatus synonym row;
  * drops its combinations and lectotype data (ichdb keeps type data only for
    valid species) and the species row itself.

    python3 scripts/fix_russatus_synonymy.py --dry-run
    python3 scripts/fix_russatus_synonymy.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change

GENUS = "Cratichneumon"
SOURCE_KEY = "Claridge2024a"
NOTE = "russatus synonymized under astutus by Claridge et al. 2024"


def recite(cur, table, from_id, to_table, to_id):
    """Move the record_sources rows of one record onto another, skipping sources it already has."""
    for rs_id, src in cur.execute("SELECT id, source_id FROM record_sources WHERE table_name = ? AND record_id = ?",
                                  (table, from_id)).fetchall():
        if cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (to_table, to_id, src)).fetchone():
            cur.execute("DELETE FROM record_sources WHERE id = ?", (rs_id,))
        else:
            cur.execute("UPDATE record_sources SET table_name = ?, record_id = ? WHERE id = ?", (to_table, to_id, rs_id))


def drop_citations(cur, table, record_id):
    cur.execute("DELETE FROM record_sources WHERE table_name = ? AND record_id = ?", (table, record_id))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        src = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()[0]
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        astutus = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = 'astutus'",
                              (genus_id,)).fetchone()[0]
        row = cur.execute("SELECT id, author, year, original_genus FROM species WHERE genus_id = ? "
                          "AND epithet = 'russatus'", (genus_id,)).fetchone()
        if not row:
            print("russatus is already only a synonym; nothing to do.")
            return
        russatus = row[0]
        synonym = cur.execute("SELECT id FROM species_synonyms WHERE valid_species_id = ? AND synonym_epithet = "
                              "'russatus'", (astutus,)).fetchone()[0]

        for syn_id, epithet in cur.execute("SELECT id, synonym_epithet FROM species_synonyms WHERE valid_species_id = ?",
                                           (russatus,)).fetchall():
            print(f"  synonym {epithet} ({syn_id}) -> under astutus")
            if args.apply:
                cur.execute("UPDATE species_synonyms SET valid_species_id = ? WHERE id = ?", (astutus, syn_id))
                _log_change(cur, "species_synonyms", syn_id, "update", {"valid_species_id": russatus},
                            {"valid_species_id": astutus}, src, NOTE)

        for dist_id, region_id, name in cur.execute(
                "SELECT d.id, d.region_id, r.name FROM distributions d JOIN regions r ON r.id = d.region_id "
                "WHERE d.species_id = ?", (russatus,)).fetchall():
            kept = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                               (astutus, region_id)).fetchone()
            print(f"  {name}: {'re-cite on astutus record' if kept else 'move to astutus'}")
            if not args.apply:
                continue
            if kept:
                recite(cur, "distributions", dist_id, "distributions", kept[0])
                cur.execute("DELETE FROM distributions WHERE id = ?", (dist_id,))
                _log_change(cur, "distributions", dist_id, "delete", {"species_id": russatus, "region": name}, None,
                            src, f"{NOTE}; merged into distribution {kept[0]}")
            else:
                cur.execute("UPDATE distributions SET species_id = ? WHERE id = ?", (astutus, dist_id))
                _log_change(cur, "distributions", dist_id, "update", {"species_id": russatus},
                            {"species_id": astutus}, src, NOTE)

        combos = cur.execute("SELECT id, genus_name FROM species_combinations WHERE species_id = ?",
                             (russatus,)).fetchall()
        types = cur.execute("SELECT id, category, value FROM species_type_data WHERE species_id = ?",
                            (russatus,)).fetchall()
        print(f"  drop {len(combos)} combinations and {len(types)} type-data rows")
        print(f"  move species citations to the russatus synonym row ({synonym}); delete species {russatus}")
        if args.apply:
            for table, rows in (("species_combinations", combos), ("species_type_data", types)):
                for record in rows:
                    drop_citations(cur, table, record[0])
                    cur.execute(f"DELETE FROM {table} WHERE id = ?", (record[0],))
                    _log_change(cur, table, record[0], "delete", {"species_id": russatus, "row": list(record[1:])},
                                None, src, NOTE)
            recite(cur, "species", russatus, "species_synonyms", synonym)
            cur.execute("DELETE FROM species WHERE id = ?", (russatus,))
            _log_change(cur, "species", russatus, "delete",
                        {"genus_id": genus_id, "epithet": "russatus", "author": row[1], "year": row[2]}, None, src,
                        NOTE)
            _record_taxonomic_change(cur, src, "merge_taxa", "species", "Cratichneumon russatus",
                                     {"junior": "Cratichneumon russatus (Cresson, 1877)",
                                      "senior": "Cratichneumon astutus (Holmgren, 1868)",
                                      "species_id": russatus, "valid_species_id": astutus}, "syn. nov.")
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
