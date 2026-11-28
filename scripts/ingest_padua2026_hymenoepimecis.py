"""
Ingest Pádua, Alvarado, Zenteno & Araujo 2026, new Hymenoepimecis from Peru.

Zoologia (Curitiba) 43: e25130, DOI 10.1590/S1984-4689.v43.e25130, CC BY 4.0.
A SciELO paper, so nothing came in through the Pensoft scraper: this script
adds the sources row itself. Its key and figures go to the site directly
(data/keys/Hymenoepimecis_species_Peru_Padua_2026.csv, data/figures/pimplinae_figures.json).

Adds three species, each from one female holotype in MUSM, with ZooBank LSID,
combination, type data and Peru records:
    H. abiseo Alvarado & Pádua, 2026      San Martín
    H. colan Pádua & Alvarado, 2026       Amazonas
    H. laquipampa Pádua & Alvarado, 2026  Lambayeque (holotype + 1 paratype)
and the new Peruvian department records the paper gives for two known species:
    H. ecuatoriana  Peru (first record), Madre de Dios, Loreto, Amazonas, Pasco, Cusco, Ucayali
    H. neotropica   Loreto, Madre de Dios

    python3 scripts/ingest_padua2026_hymenoepimecis.py --dry-run
    python3 scripts/ingest_padua2026_hymenoepimecis.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOI = "10.1590/S1984-4689.v43.e25130"
SOURCE = dict(citation_key="Padua2026_zool",
              authors="Pádua, Diego G.; Alvarado, Mabel; Zenteno, Nilver; Araujo, Rodrigo O.",
              year=2026,
              title="New species and identification key for Hymenoepimecis (Hymenoptera: Ichneumonidae) from Peru",
              journal="Zoologia (Curitiba)", volume="43", pages="e25130", doi=DOI,
              notes="SciELO, CC BY 4.0. Ingested by scripts/ingest_padua2026_hymenoepimecis.py")
GENUS = "Hymenoepimecis"
YEAR = 2026
NOTE = "Pádua et al. 2026"
MUSM = ("Pru_lma_usm", "The Natural History Museum, University of San Marcos, Lima, Peru.")

NEW = [
    dict(epithet="abiseo", author="Alvarado & Pádua",
         lsid="urn:lsid:zoobank.org:act:34FAFC3F-B40B-46D8-8CEB-7D5394600D6F",
         type_locality="Peru, San Martín, Mariscal Cáceres, Huicungo, Rio Abiseo, 7°26'52.32\"S 76°55.343'W, 355 m",
         regions=("Peru", "Peru-San Martín")),
    dict(epithet="colan", author="Pádua & Alvarado",
         lsid="urn:lsid:zoobank.org:act:64D59554-36C4-4279-8F7B-0FC6F61AC36A",
         type_locality="Peru, Amazonas, Bagua, Aramango, Numparket, 5°28'56.2\"S 78°21'10.6\"W, 1483 m",
         regions=("Peru", "Peru-Amazonas")),
    dict(epithet="laquipampa", author="Pádua & Alvarado",
         lsid="urn:lsid:zoobank.org:act:D0A7FC06-5180-4CF5-8D60-869135FB6F01",
         type_locality="Peru, Lambayeque, RVS Laquipampa, 06°20'49\"S 79°30'15\"W, 1010 m",
         regions=("Peru", "Peru-Lambayeque")),
]
KNOWN = {
    "ecuatoriana": ("Peru", "Peru-Madre de Dios", "Peru-Loreto", "Peru-Amazonas", "Peru-Pasco",
                    "Peru-Cusco", "Peru-Ucayali"),
    "neotropica": ("Peru", "Peru-Loreto", "Peru-Madre de Dios"),
}


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def add_records(cur, sid, src, regions, apply):
    for region in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
        have = sid and cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                                   (sid, rid)).fetchone()
        print(f"    record {region}{' (already present)' if have else ''}")
        if apply and not have:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                        (sid, rid, src, NOTE))
            cite(cur, "distributions", cur.lastrowid, src)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()

    row = cur.execute("SELECT id FROM sources WHERE doi = ? OR citation_key = ?",
                      (DOI, SOURCE["citation_key"])).fetchone()
    if row:
        src = row[0]
        print(f"source {SOURCE['citation_key']} already present ({src})")
    else:
        print(f"add source {SOURCE['citation_key']}")
        src = None
        if apply:
            cur.execute(f"INSERT INTO sources ({', '.join(SOURCE)}) VALUES ({', '.join('?' * len(SOURCE))})",
                        tuple(SOURCE.values()))
            src = cur.lastrowid

    genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subfamily_id = "
                           "(SELECT id FROM subfamilies WHERE name = 'PIMPLINAE')", (GENUS,)).fetchone()[0]

    for sp in NEW:
        ep = sp["epithet"]
        row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, ep)).fetchone()
        if row:
            sid = row[0]
            print(f"  {GENUS} {ep} already present ({sid})")
        else:
            print(f"  add {GENUS} {ep} {sp['author']}, {YEAR}; holotype female, MUSM")
            sid = None
            if apply:
                cur.execute("INSERT INTO species (genus_id, epithet, author, year, original_genus, status, source_id, "
                            "zoobank_lsid, type_institution, type_locality) "
                            "VALUES (?, ?, ?, ?, ?, 'valid', ?, ?, 'MUSM', ?)",
                            (genus_id, ep, sp["author"], YEAR, GENUS, src, sp["lsid"], sp["type_locality"]))
                sid = cur.lastrowid
                _log_change(cur, "species", sid, "insert", None,
                            dict(epithet=ep, author=sp["author"], year=YEAR, type_institution="MUSM",
                                 type_locality=sp["type_locality"]),
                            src, "new species, Pádua et al. 2026")
        if apply:
            cite(cur, "species", sid, src, "original_description")
            if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', ?)", (sid, GENUS, NOTE))
                cite(cur, "species_combinations", cur.lastrowid, src)
            if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", "Peru", None), ("depository",) + MUSM):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                    cite(cur, "species_type_data", cur.lastrowid, src)
        print("    type data: holotype, female, Peru, MUSM")
        add_records(cur, sid, src, sp["regions"], apply)

    for ep, regions in KNOWN.items():
        sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, ep)).fetchone()[0]
        print(f"  {GENUS} {ep} ({sid})")
        add_records(cur, sid, src, regions, apply)

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
