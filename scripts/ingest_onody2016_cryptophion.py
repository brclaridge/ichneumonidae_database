"""
Ingest Onody & Penteado-Dias 2016, a new Cryptophion from southeastern Brazil.

Zoologia (Curitiba) 33(1): e20150101, DOI 10.1590/S1984-4689zool-20150101, CC BY 4.0 (SciELO).

C. atlanticus was already in ichdb from the ZooBank import (source 728, 'Onody2016'),
but bare: no type data, records or combination, and the source row carried the
ZooBank publication LSID in its doi field. This script corrects the source row and
fills in the combination, type data (holotype female, DCBU 39967, UFSCar) and the
São Paulo records. The paper adds no new records for C. guillermoi or C. espinozai.

    python3 scripts/ingest_onody2016_cryptophion.py --dry-run
    python3 scripts/ingest_onody2016_cryptophion.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOI = "10.1590/S1984-4689zool-20150101"
SOURCE_KEY = "Onody2016"
SOURCE_FIX = dict(authors="Onody, Helena Carolina; Penteado-Dias, Angélica Maria",
                  title="A new species of <em>Cryptophion</em> (Hymenoptera: Ichneumonidae) from southeastern Brazil",
                  journal="Zoologia (Curitiba)", volume="33(1)", pages="e20150101", doi=DOI)
GENUS, EPITHET = "Cryptophion", "atlanticus"
NOTE = "Onody & Penteado-Dias 2016"
UFSCAR = ("Bzl_scl_ufsc", "Departamento de Ecologia e Biologia Evolutiva, Universidade Federal de São Carlos, "
                          "São Carlos, São Paulo, Brazil.")
TYPE_LOCALITY = ("Brazil, São Paulo, São Luiz do Paraitinga, Parque Estadual da Serra do Mar, "
                 "23°19'27.2\"S 45°05'38.5\"W")
REGIONS = ("Brazil", "Brazil-São Paulo")


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()

    src = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()[0]
    print(f"source {SOURCE_KEY} ({src}): set doi {DOI}, both authors, journal details")
    if apply:
        cur.execute(f"UPDATE sources SET {', '.join(k + ' = ?' for k in SOURCE_FIX)} WHERE id = ?",
                    (*SOURCE_FIX.values(), src))

    sid = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                      "WHERE g.name = ? AND s.epithet = ?", (GENUS, EPITHET)).fetchone()[0]
    print(f"  {GENUS} {EPITHET} ({sid}): holotype female DCBU 39967")
    if apply:
        cur.execute("UPDATE species SET original_genus = ?, type_catalog_no = ?, type_locality = ? WHERE id = ?",
                    (GENUS, "DCBU 39967", TYPE_LOCALITY, sid))
        _log_change(cur, "species", sid, "update", None,
                    dict(original_genus=GENUS, type_catalog_no="DCBU 39967", type_locality=TYPE_LOCALITY),
                    src, "type data, Onody & Penteado-Dias 2016")
        cite(cur, "species", sid, src, "original_description")
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", "Brazil", None), ("depository",) + UFSCAR):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                cite(cur, "species_type_data", cur.lastrowid, src)

    for region in REGIONS:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
        have = cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid)).fetchone()
        print(f"    record {region}{' (already present)' if have else ''}")
        if apply and not have:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                        (sid, rid, src, NOTE))
            cite(cur, "distributions", cur.lastrowid, src)

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
