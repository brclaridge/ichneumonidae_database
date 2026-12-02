"""
Set species.fossil = 1 on every valid species that is a fossil but not flagged.

A species counts as a fossil when either
  * Taxapad's ichneumonidae_nomenclature.txt marks it [fossil], or
  * its type data has a `horizon` row (fossil, amber, Baltic amber,
    Cretaceous amber ...), which also catches species described after
    Taxapad, e.g. Paxylommites groehni (2015) and Albertocryptus dossenus.

The flag keeps a species out of every website export, and a genus whose valid
species are all fossils is then left out of the nomenclature export too.
Re-run after any import that may have written species without the flag
(Phygadeuontinae's Taxapad fossils were all missing it). Each change is logged.

    python3 scripts/mark_fossil_species.py --dry-run
    python3 scripts/mark_fossil_species.py --apply
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

TAXAPAD = Path(__file__).resolve().parent.parent / "data_taxapad" / "ichneumonidae_nomenclature.txt"
NOTE = "fossil species not flagged; set (scripts/mark_fossil_species.py)"


def taxapad_fossils():
    """(genus, epithet) for every species line Taxapad marks [fossil]."""
    out, genus = set(), None
    for line in TAXAPAD.read_text(encoding="latin-1").splitlines():
        if not line.strip():
            continue
        if line[0] != " ":
            m = re.match(r"^([A-Z][a-z]+)\s", line)
            if m:
                genus = m.group(1)
            continue
        if line.startswith("  ") and not line.startswith("   ") and "[fossil]" in line:
            out.add((genus, line.split()[0]))
    return out


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    rows = cur.execute("""
        SELECT s.id, sf.name, g.name, s.epithet, s.author, s.year,
               EXISTS (SELECT 1 FROM species_type_data t
                       WHERE t.species_id = s.id AND t.category = 'horizon')
        FROM species s
        JOIN genera g ON g.id = s.genus_id
        LEFT JOIN subfamilies sf ON sf.id = g.subfamily_id
        WHERE s.status = 'valid' AND IFNULL(s.fossil, 0) = 0
        ORDER BY sf.name, g.name, s.epithet
    """).fetchall()
    marked = taxapad_fossils()

    n = 0
    for sid, sub, genus, ep, author, year, has_horizon in rows:
        why = [w for w, hit in (("Taxapad", (genus, ep) in marked), ("horizon", has_horizon)) if hit]
        if not why:
            continue
        n += 1
        print(f"  {sid:7} {sub} {genus} {ep} {author}, {year}  [{', '.join(why)}]")
        if args.apply:
            cur.execute("UPDATE species SET fossil = 1 WHERE id = ?", (sid,))
            _log_change(cur, "species", sid, "update", dict(fossil=0), dict(fossil=1), None, NOTE)
    print(f"{n} species")
    if args.apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
