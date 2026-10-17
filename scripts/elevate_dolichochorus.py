"""
Treat Dolichochorus Strobl, 1904 as a genus, not a subgenus of Astiphromma.

Taxapad 2016 holds Dolichochorus as a subgenus of Astiphromma with one species,
longiceps (Strobl). The Checklist of British and Irish Ichneumonidae (Broad
2016, BDJ 4: e9042) lists Dolichochorus longiceps under a genus Dolichochorus,
and a genus row for it (id 4123) already exists with the checklist's two
treatments linked to it, but no species. This moves longiceps into that genus,
cited to the checklist, and drops the empty Astiphromma (Dolichochorus) row.

    python3 scripts/elevate_dolichochorus.py --dry-run
    python3 scripts/elevate_dolichochorus.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change, move_species

GENUS = "Dolichochorus"
OLD_GENUS = "Astiphromma"
EPITHET = "longiceps"
CHECKLIST_DOI = "10.3897/bdj.4.e9042"
COMBINATION_NOTE = "current combination"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    checklist = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (CHECKLIST_DOI,)).fetchone()[0]
    genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
    sub = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus = ?", (OLD_GENUS, GENUS)).fetchone()
    species_id = cur.execute("""SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id
                                WHERE s.epithet = ? AND g.id IN (?, ?)""",
                             (EPITHET, genus_id, sub[0] if sub else -1)).fetchone()[0]

    if cur.execute("SELECT genus_id FROM species WHERE id = ?", (species_id,)).fetchone()[0] != genus_id:
        print(f"  move {OLD_GENUS} ({GENUS}) {EPITHET} (id={species_id}) -> {GENUS} (id={genus_id})")
        if args.apply:
            # move_species commits on its own.
            move_species(conn, species_id, genus_id, checklist,
                         notes="Dolichochorus treated as a genus in the British and Irish checklist (Broad 2016)")

    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ? "
                       "AND COALESCE(subgenus_name, '') = ''", (species_id, GENUS)).fetchone():
        print(f"  add combination {GENUS} {EPITHET}")
        if args.apply:
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (species_id, GENUS, COMBINATION_NOTE))
            cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                        "VALUES ('species_combinations', ?, ?, 'primary')", (cur.lastrowid, checklist))

    cur.execute("SELECT id FROM pensoft_treatments WHERE linked_genus_id = ? AND species_epithet = ? "
                "AND linked_species_id IS NULL", (genus_id, EPITHET))
    for (treat_id,) in cur.fetchall():
        print(f"  link pensoft treatment {treat_id} to species {species_id}")
        if args.apply:
            cur.execute("UPDATE pensoft_treatments SET linked_species_id = ? WHERE id = ?", (species_id, treat_id))

    others = sub and cur.execute("SELECT 1 FROM species WHERE genus_id = ? AND id != ?",
                                 (sub[0], species_id)).fetchone()
    if sub and not others:
        print(f"  delete empty subgenus row {sub[0]} {OLD_GENUS} ({GENUS})")
        if args.apply:
            old = cur.execute("SELECT name, subgenus, author, year, subfamily_id FROM genera WHERE id = ?",
                              (sub[0],)).fetchone()
            cur.execute("DELETE FROM record_sources WHERE table_name = 'genera' AND record_id = ?", (sub[0],))
            cur.execute("DELETE FROM genera WHERE id = ?", (sub[0],))
            _log_change(cur, "genera", sub[0], "delete",
                        dict(zip(("name", "subgenus", "author", "year", "subfamily_id"), old)), None, checklist,
                        "subgenus raised to genus Dolichochorus")
            _record_taxonomic_change(cur, checklist, "merge_taxa", "genus", f"{OLD_GENUS} ({GENUS}) -> {GENUS}", {
                "removed_subgenus_row_id": sub[0],
                "genus_id": genus_id,
                "species_moved": [species_id],
            }, "Dolichochorus as a genus, following Broad 2016")

    if args.apply:
        conn.commit()
        print("Applied.")
    else:
        conn.rollback()
        print("Dry run; nothing written.")
    conn.close()


if __name__ == "__main__":
    main()
