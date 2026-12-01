"""
Ingest Supeleto, Santos, Basilio & Aguiar 2020, the new Neotropical cryptine genus Cryptoxenodon.

PLOS ONE 15(10): e0237233, DOI 10.1371/journal.pone.0237233, CC BY 4.0.
ZooBank pub urn:lsid:zoobank.org:pub:B4F31941-37D5-4D48-B007-0A388C08063B.
Not a Pensoft paper, so this script adds the sources row itself. The diagnostic
key and figures go to the site directly
(data/keys/Cryptoxenodon_genera_Neotropical_Supeleto_2020.csv, data/figures/cryptinae_figures.json).

Adds, both authored "Supeleto, Santos & Aguiar" (Basilio is not an author of the names):
    Cryptoxenodon gen. nov., Cryptini, type species C. metamorphus by original designation
    C. metamorphus sp. nov., holotype female in UFES (FAS1127), Brazil, ES, Cariacica, Duas Bocas
and the records from the type series: Brazil (AM, BA, ES, PA, RR), Colombia (Amazonas),
French Guiana, Venezuela (Amazonas).

    python3 scripts/ingest_supeleto2020_cryptoxenodon.py --dry-run
    python3 scripts/ingest_supeleto2020_cryptoxenodon.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOI = "10.1371/journal.pone.0237233"
SOURCE = dict(citation_key="Supeleto2020_plos",
              authors="Supeleto, Fernanda A.; Santos, Bernardo F.; Basilio, Leandro A.; Aguiar, Alexandre P.",
              year=2020,
              title="Species delimitation, environmental cline and phylogeny for a new Neotropical genus "
                    "of Cryptinae (Ichneumonidae)",
              journal="PLOS ONE", volume="15", pages="e0237233", doi=DOI,
              notes="PLOS ONE 15(10), CC BY 4.0. ZooBank urn:lsid:zoobank.org:pub:"
                    "B4F31941-37D5-4D48-B007-0A388C08063B. Ingested by scripts/ingest_supeleto2020_cryptoxenodon.py")
GENUS = "Cryptoxenodon"
EPITHET = "metamorphus"
AUTHOR = "Supeleto, Santos & Aguiar"
YEAR = 2020
NOTE = "Supeleto et al. 2020"
TRIBE = "CRYPTINI"
UFES = ("Bzl_vtr_ufes", "Universidade Federal do Espirito Santo, Avenida Marechal Campos 1468, Eucalipto, "
                        "Vitória, Espirito Santo, Brazil.")
TYPE_LOCALITY = ("Brazil, Espírito Santo, Cariacica, Duas Bocas, Alto Alegre, 20°17'26.4\"S 40°31'08.2\"W, 561 m")
REGIONS = ("Brazil", "Brazil-Amazonas", "Brazil-Bahia", "Brazil-Espírito Santo", "Brazil-Pará", "Brazil-Roraima",
           "Colombia", "Colombia-Amazonas", "French Guiana", "Venezuela", "Venezuela-Amazonas")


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

    subfamily_id = cur.execute("SELECT id FROM subfamilies WHERE name = 'CRYPTINAE'").fetchone()[0]
    tribe_id = cur.execute("SELECT id FROM tribes WHERE name = ?", (TRIBE,)).fetchone()[0]

    row = cur.execute("SELECT id FROM genera WHERE name = ?", (GENUS,)).fetchone()
    if row:
        genus_id = row[0]
        print(f"genus {GENUS} already present ({genus_id})")
    else:
        print(f"add genus {GENUS} {AUTHOR}, {YEAR} (Cryptinae, Cryptini)")
        genus_id = None
        if apply:
            cur.execute("INSERT INTO genera (tribe_id, subfamily_id, name, author, year, source_id, status, notes) "
                        "VALUES (?, ?, ?, ?, ?, ?, 'valid', ?)",
                        (tribe_id, subfamily_id, GENUS, AUTHOR, YEAR, src, f"new genus, {NOTE}"))
            genus_id = cur.lastrowid
            _log_change(cur, "genera", genus_id, "insert", None,
                        dict(name=GENUS, author=AUTHOR, year=YEAR, tribe=TRIBE), src, f"new genus, {NOTE}")
            cite(cur, "genera", genus_id, src, "original_description")

    row = genus_id and cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                   (genus_id, EPITHET)).fetchone()
    if row:
        sid = row[0]
        print(f"  {GENUS} {EPITHET} already present ({sid})")
    else:
        print(f"  add {GENUS} {EPITHET} {AUTHOR}, {YEAR}; holotype female, UFES FAS1127")
        sid = None
        if apply:
            cur.execute("INSERT INTO species (genus_id, epithet, author, year, status, source_id, "
                        "type_institution, type_catalog_no, type_locality) "
                        "VALUES (?, ?, ?, ?, 'valid', ?, 'UFES', 'FAS1127', ?)",
                        (genus_id, EPITHET, AUTHOR, YEAR, src, TYPE_LOCALITY))
            sid = cur.lastrowid
            _log_change(cur, "species", sid, "insert", None,
                        dict(epithet=EPITHET, author=AUTHOR, year=YEAR, type_institution="UFES",
                             type_locality=TYPE_LOCALITY), src, f"new species, {NOTE}")
    if apply:
        cite(cur, "species", sid, src, "original_description")
        cur.execute("UPDATE genera SET type_species_id = ? WHERE id = ?", (sid, genus_id))
        if not cur.execute("SELECT 1 FROM type_designations WHERE genus_id = ?", (genus_id,)).fetchone():
            cur.execute("INSERT INTO type_designations (genus_id, type_species_id, designation_type, source_id, notes) "
                        "VALUES (?, ?, 'original designation', ?, ?)", (genus_id, sid, src, NOTE))
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", "Brazil", None), ("depository",) + UFES):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                cite(cur, "species_type_data", cur.lastrowid, src)
    print("    type species by original designation; type data: holotype, female, Brazil, UFES")

    for region in REGIONS:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
        have = sid and cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                                   (sid, rid)).fetchone()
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
