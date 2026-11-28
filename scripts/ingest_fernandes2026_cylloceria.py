"""
Ingest Fernandes, Nascimento, Pádua, Araujo, Mazariegos & Mazón 2026, Cylloceria of the Northern Andes.

Zoologia (Curitiba) 43: e25061, DOI 10.1590/S1984-4689.v43.e25061, CC BY 4.0 (SciELO).

The three new species were already in ichdb from the ZooBank import (source 851,
'Fernandes2026'), but bare: no type data, records or combination, and the source row
carried the ZooBank publication LSID in its doi field. This script corrects the
source row and fills in, for each species, combination, type data and records:
    C. andesilvana Mazón, 2026                          Ecuador: Zamora Chinchipe (holotype), Loja; LOUNAZ
    C. jaramilloi Fernandes, Nascimento & Pádua, 2026   Colombia: Antioquia; CEUA
    C. murrayblumi Fernandes, Nascimento & Pádua, 2026  Colombia: Antioquia; CEUA
plus the Cusco record for C. tincochacae Viereck, 1913 (holotype re-examined from photographs).

    python3 scripts/ingest_fernandes2026_cylloceria.py --dry-run
    python3 scripts/ingest_fernandes2026_cylloceria.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOI = "10.1590/S1984-4689.v43.e25061"
SOURCE_KEY = "Fernandes2026"
SOURCE_FIX = dict(
    authors="Fernandes, Daniell R. R.; Nascimento, Alexsandra C.; Pádua, Diego G.; Araujo, Rodrigo O.; "
            "Mazariegos, Luis A.; Mazón, Marina",
    title="Three new species, first country records, and a key to South American <em>Cylloceria</em> "
          "(Hymenoptera: Ichneumonidae) from the Northern Andes",
    journal="Zoologia (Curitiba)", volume="43", pages="e25061", doi=DOI)
GENUS = "Cylloceria"
NOTE = "Fernandes et al. 2026"
LOUNAZ = ("Ecd_lja_lounaz", "Universidad Nacional de Loja, Loja, Ecuador.")
CEUA = ("Clb_mdl_ceua", "Colección Entomológica de la Universidad de Antioquia, Medellín, Colombia.")

NEW = [
    dict(epithet="andesilvana", inst="LOUNAZ", dep=LOUNAZ, country="Ecuador",
         type_locality="Ecuador, Zamora Chinchipe, Tapichalaca Reserve, 4°29'20.8\"S 79°07'34.1\"W, 2574 m",
         regions=("Ecuador", "Ecuador-Zamora Chinchipe", "Ecuador-Loja")),
    dict(epithet="jaramilloi", inst="CEUA", dep=CEUA, country="Colombia",
         type_locality="Colombia, Antioquia, Andes, Mesenia-Paramillo Nature Reserve, 5°29'55.5\"N 75°54'14.0\"W, 2501 m",
         regions=("Colombia", "Colombia-Antioquia")),
    dict(epithet="murrayblumi", inst="CEUA", dep=CEUA, country="Colombia",
         type_locality="Colombia, Antioquia, Andes, Mesenia-Paramillo Nature Reserve, 5°29'55.5\"N 75°54'14.0\"W, 2501 m",
         regions=("Colombia", "Colombia-Antioquia")),
]
KNOWN = {"tincochacae": ("Peru", "Peru-Cusco")}


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def add_records(cur, sid, src, regions, apply):
    for region in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
        have = cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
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

    src = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()[0]
    print(f"source {SOURCE_KEY} ({src}): set doi {DOI}, full author list, plain title")
    if apply:
        cur.execute(f"UPDATE sources SET {', '.join(k + ' = ?' for k in SOURCE_FIX)} WHERE id = ?",
                    (*SOURCE_FIX.values(), src))

    genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subfamily_id = "
                           "(SELECT id FROM subfamilies WHERE name = 'CYLLOCERIINAE')", (GENUS,)).fetchone()[0]

    for sp in NEW:
        ep = sp["epithet"]
        sid, inst = cur.execute("SELECT id, type_institution FROM species WHERE genus_id = ? AND epithet = ?",
                                (genus_id, ep)).fetchone()
        print(f"  {GENUS} {ep} ({sid}): holotype female, {sp['inst']}")
        if apply:
            if not inst:
                cur.execute("UPDATE species SET original_genus = ?, type_institution = ?, type_locality = ? "
                            "WHERE id = ?", (GENUS, sp["inst"], sp["type_locality"], sid))
                _log_change(cur, "species", sid, "update", None,
                            dict(original_genus=GENUS, type_institution=sp["inst"], type_locality=sp["type_locality"]),
                            src, "type data, Fernandes et al. 2026")
            cite(cur, "species", sid, src, "original_description")
            if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', ?)", (sid, GENUS, NOTE))
                cite(cur, "species_combinations", cur.lastrowid, src)
            if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", sp["country"], None), ("depository",) + sp["dep"]):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                    cite(cur, "species_type_data", cur.lastrowid, src)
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
