"""
Give the depositories entered as bare acronyms a Taxapad-style code, like the other ~23,000 type-data rows.

Recent paper imports stored the paper's acronym (EMUS, NMNS, ...) as the
depository value. None of these institutions has a Taxapad code, so each gets
one coined on the Taxapad pattern (country_city_acronym). Taiwan is "Cna" as in
Taxapad (Cna_tcg_nchu). CCT-UFMG is kept apart from Bzl_blh_icb, and ZJUH from
Cna_hzu_zau (Zhejiang Agricultural University), since the papers name different
collections.

    python3 scripts/fix_acronym_depositories.py --dry-run
    python3 scripts/fix_acronym_depositories.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

CODES = {
    "ICIPE": "Kny_nrb_icipe",
    "EMUS": "Usa_lgn_emus",
    "NMNS": "Cna_tcg_nmns",
    "CCT-UFMG": "Bzl_blh_ufmg",
    "ZJUH": "Cna_hzu_zjuh",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        for acronym, code in CODES.items():
            rows = cur.execute("SELECT t.id, rs.source_id FROM species_type_data t "
                               "LEFT JOIN record_sources rs ON rs.table_name = 'species_type_data' "
                               "AND rs.record_id = t.id WHERE t.category = 'depository' AND t.value = ?",
                               (acronym,)).fetchall()
            if rows:
                print(f"  {acronym} -> {code}: {len(rows)} rows")
            if args.apply:
                for row_id, src in rows:
                    cur.execute("UPDATE species_type_data SET value = ? WHERE id = ?", (code, row_id))
                    _log_change(cur, "species_type_data", row_id, "update", {"value": acronym}, {"value": code},
                                src, "Taxapad-style depository code")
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
