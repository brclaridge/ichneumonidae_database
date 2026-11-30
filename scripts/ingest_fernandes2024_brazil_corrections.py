"""
Apply Fernandes, Santos, Pádua & Araujo 2024: Darwin wasps erroneously reported for Brazil.

Zoologia (Curitiba) 41: e23104, DOI 10.1590/S1984-4689.v41.e23104, CC BY 4.0 (SciELO).

The paper removes 35 species from the Brazilian fauna. 34 trace to Yu et al.'s
catalogues misreading Costa Lima (1962), whose lists mix Brazilian species with
those of neighbouring countries. Hanauella armillata is the 35th: Enderlein's
type locality "Brasilien, Pebas" is Pebas, Loreto, Peru.

Every one carries a Brazil and a Brazil-main record from Taxapad. This script
deletes those rows (with their record_sources), writing each to change_log with
its old values and this paper as source, so any can be restored. Brandon chose
deletion over flagging on 2026-11-28. For Hanauella armillata it also adds Peru
and Peru-Loreto records and corrects the type locality.

Note Isdromas lycaenae's Brazil rows cite Townes 1966 as well as Costa Lima; they
are removed too, as the paper lists the species without exception.

    python3 scripts/ingest_fernandes2024_brazil_corrections.py --dry-run
    python3 scripts/ingest_fernandes2024_brazil_corrections.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOI = "10.1590/S1984-4689.v41.e23104"
SOURCE = dict(citation_key="Fernandes2024_zool",
              authors="Fernandes, Daniell R. R.; Santos, Bernardo F.; Pádua, Diego G.; Araujo, Rodrigo O.",
              year=2024,
              title="Refining the Taxonomic Catalog of the Brazilian Fauna: some species of Darwin wasps "
                    "(Hymenoptera: Ichneumonidae) erroneously reported for Brazil",
              journal="Zoologia (Curitiba)", volume="41", pages="e23104", doi=DOI,
              notes="SciELO, CC BY 4.0. Applied by scripts/ingest_fernandes2024_brazil_corrections.py")
NOTE = "Erroneous Brazil record removed per Fernandes et al. 2024"

SPECIES = """Ophionellus imitatorius; Podogaster cactorum; Meniscomorpha lopezi; Campoletis argentifrons;
Campoletis curvicauda; Campoplex daritis; Hyposoter christenseni; Hyposoter fugitivus; Hyposoter rubraniger;
Venturia bergi; Venturia pastranai; Hanauella armillata; Temelucha platensis; Baryceros eucleidis;
Basileucus venturii; Diapetimorpha brethesi; Neocryptopteryx metriurus; Neocryptopteryx orientalis;
Oecetiplex borsani; Polycyrtus giacomellii; Xiphonychidion horsti; Chirotica bruchii; Isdromas lycaenae;
Mastrus pastranai; Apechthis bazani; Calliephialtes argentinus; Clistopyga lopezrichinii; Itoplectis niobe;
Neotheronia bicincta; Pimpla fuscipes; Scambus holmbergi; Tromatobia huebrichi; Stethantyx argentinensis;
Stethantyx parkeri; Netelia oeceticola"""
# The paper spells it "giacomelli"; ichdb (Taxapad) has Schrottky's giacomellii.

HANAUELLA_TL = "Pebas, Loreto, Peru (labelled \"Brasilien, Pebas\")"


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def species_id(cur, name):
    genus, epithet = name.split()
    rows = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                       "WHERE g.name = ? AND s.epithet = ?", (genus, epithet)).fetchall()
    if len(rows) != 1:
        sys.exit(f"{name}: expected one species row, found {len(rows)}")
    return rows[0][0]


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
    src = row[0] if row else None
    print(f"source {SOURCE['citation_key']}: {'present' if row else 'add'}")
    if apply and not row:
        cur.execute(f"INSERT INTO sources ({', '.join(SOURCE)}) VALUES ({', '.join('?' * len(SOURCE))})",
                    tuple(SOURCE.values()))
        src = cur.lastrowid

    names = [n.strip() for n in SPECIES.replace("\n", " ").split(";")]
    assert len(names) == 35, len(names)
    removed = 0
    for name in names:
        sid = species_id(cur, name)
        rows = cur.execute("SELECT d.id, d.region_id, r.name, d.source_id, d.notes, d.created_at "
                           "FROM distributions d JOIN regions r ON r.id = d.region_id "
                           "WHERE d.species_id = ? AND r.name LIKE 'Brazil%'", (sid,)).fetchall()
        print(f"  {name:30} remove {', '.join(r[2] for r in rows) or '(none left)'}")
        for did, rid, rname, dsrc, dnotes, created in rows:
            removed += 1
            if apply:
                cites = cur.execute("SELECT source_id, role FROM record_sources "
                                    "WHERE table_name = 'distributions' AND record_id = ?", (did,)).fetchall()
                _log_change(cur, "distributions", did, "delete",
                            dict(species_id=sid, region_id=rid, region=rname, source_id=dsrc, notes=dnotes,
                                 created_at=created, record_sources=[list(c) for c in cites]),
                            None, src, NOTE)
                cur.execute("DELETE FROM record_sources WHERE table_name = 'distributions' AND record_id = ?", (did,))
                cur.execute("DELETE FROM distributions WHERE id = ?", (did,))
    print(f"  {removed} Brazil rows")

    sid = species_id(cur, "Hanauella armillata")
    print("  Hanauella armillata: add Peru, Peru-Loreto; type locality Pebas, Loreto, Peru")
    if apply:
        for region in ("Peru", "Peru-Loreto"):
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
            if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                               (sid, rid)).fetchone():
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                            (sid, rid, src, "Type locality Pebas, per Fernandes et al. 2024"))
                cite(cur, "distributions", cur.lastrowid, src)
        old = cur.execute("SELECT type_locality FROM species WHERE id = ?", (sid,)).fetchone()[0]
        if old != HANAUELLA_TL:
            cur.execute("UPDATE species SET type_locality = ? WHERE id = ?", (HANAUELLA_TL, sid))
            _log_change(cur, "species", sid, "update", dict(type_locality=old), dict(type_locality=HANAUELLA_TL),
                        src, "type locality is Pebas, Peru, per Fernandes et al. 2024")
        for tid, value in cur.execute("SELECT id, value FROM species_type_data WHERE species_id = ? "
                                      "AND category = 'locality' AND value LIKE 'Brazil%'", (sid,)).fetchall():
            cur.execute("UPDATE species_type_data SET value = 'Peru' WHERE id = ?", (tid,))
            _log_change(cur, "species_type_data", tid, "update", dict(value=value), dict(value="Peru"),
                        src, "type locality is Pebas, Peru, per Fernandes et al. 2024")
            cite(cur, "species_type_data", tid, src)

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
