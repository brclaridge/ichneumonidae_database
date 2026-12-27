"""
Fill what Taxapad left out of four early ZooKeys papers that serve no XML (PDF only):

  Khalaim & Ruíz-Cancino 2009, Mexican Labena. ZooKeys 5: 65-74, 10.3897/zookeys.5.62 (Khalaim2009a)
  Khalaim & Sheng 2009, Tersilochinae of China. ZooKeys 14: 67-81, 10.3897/zookeys.14.141 (Khalaim2009c)
  Gómez et al. 2009, two new Xanthopimpla. ZooKeys 14: 55-65, 10.3897/zookeys.14.193 (Gomez2009)
  Sheng & Sun 2010, Dentifemura gen. n. ZooKeys 49: 87-93, 10.3897/zookeys.49.408 (Sheng2010)

Taxapad already has every name and the holotype data. This adds the DOIs, the holotype
localities and depositories, and the state/province records from material examined
(first-record and literature-only statements are left alone).
The keys and figures go to the site directly.

    python3 scripts/ingest_zookeys2009_10_pdf_only.py --dry-run
    python3 scripts/ingest_zookeys2009_10_pdf_only.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOIS = {"Khalaim2009a": "10.3897/zookeys.5.62", "Khalaim2009c": "10.3897/zookeys.14.141",
        "Gomez2009": "10.3897/zookeys.14.193", "Sheng2010": "10.3897/zookeys.49.408"}

LIUPANSHAN = "China, Ningxia Hui Autonomous Region, Liupanshan, 35°24'N 106°23'E, 1820 m"
TYPES = {  # (genus, epithet): (type_locality, type_institution, source key)
    ("Labena", "acerba"): ("Mexico, Jalisco, La Huerta, Estación Biológica Chamela UNAM, Vereda Tejón, "
                           "19°29.941'N 105°02.591'W", "UAT", "Khalaim2009a"),
    ("Diaparsis", "nitidulentis"): (LIUPANSHAN, "GSFPM", "Khalaim2009c"),
    ("Probles", "vulnificus"): (LIUPANSHAN, "GSFPM", "Khalaim2009c"),
    ("Tersilochus", "ningxiator"): (LIUPANSHAN, "GSFPM", "Khalaim2009c"),
    ("Tersilochus", "runatus"): (LIUPANSHAN, "GSFPM", "Khalaim2009c"),
    ("Xanthopimpla", "amazonica"): ("Peru, Madre de Dios, Concesión para la conservación Los Amigos, "
                                    "12°34'07\"S 70°05'57\"W, 240 m", "ZMUT", "Gomez2009"),
    ("Xanthopimpla", "jussilai"): ("Ecuador, Orellana, Onkone Gare, 00°39'25.7\"S 076°27'10.8\"W, 220 m",
                                   "USNM", "Gomez2009"),
    ("Dentifemura", "maculata"): ("China, Jiangxi, Quannan County, 530 m", None, "Sheng2010"),
}
RECORDS = {  # (genus, epithet): (regions, source key)
    ("Labena", "acerba"): (("Mexico-Jalisco",), "Khalaim2009a"),
    ("Labena", "eremica"): (("Mexico-Tamaulipas",), "Khalaim2009a"),
    ("Labena", "espinita"): (("Mexico-Tamaulipas", "Mexico-Yucatan"), "Khalaim2009a"),
    ("Labena", "marginata"): (("Mexico-Tamaulipas",), "Khalaim2009a"),
    ("Labena", "schausi"): (("Mexico-Tamaulipas", "Mexico-Yucatan"), "Khalaim2009a"),
    ("Labena", "tarsata"): (("Mexico-Tamaulipas", "Mexico-Jalisco"), "Khalaim2009a"),
    ("Labena", "zerita"): (("Mexico-Tamaulipas",), "Khalaim2009a"),
    ("Diaparsis", "rara"): (("China", "China-Ningxia"), "Khalaim2009c"),
    ("Xanthopimpla", "amazonica"): (("Peru-Madre de Dios",), "Gomez2009"),
    ("Xanthopimpla", "jussilai"): (("Ecuador-Orellana", "Ecuador-Napo"), "Gomez2009"),
}
NOTES = {"Khalaim2009a": "Khalaim & Ruíz-Cancino 2009", "Khalaim2009c": "Khalaim & Sheng 2009",
         "Gomez2009": "Gómez et al. 2009", "Sheng2010": "Sheng & Sun 2010"}


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def species_id(cur, genus, epithet):
    rows = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                       "WHERE g.name = ? AND s.epithet = ? AND s.status = 'valid'", (genus, epithet)).fetchall()
    if len(rows) != 1:
        raise SystemExit(f"{genus} {epithet}: {len(rows)} valid rows")
    return rows[0][0]


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()
    src = {}
    for key, doi in DOIS.items():
        sid, have = cur.execute("SELECT id, doi FROM sources WHERE citation_key = ?", (key,)).fetchone()
        src[key] = sid
        if have:
            print(f"{key} already has doi {have}")
            continue
        print(f"{key}: doi {doi}")
        if apply:
            cur.execute("UPDATE sources SET doi = ? WHERE id = ?", (doi, sid))
            _log_change(cur, "sources", sid, "update", dict(doi=None), dict(doi=doi), sid, "doi from Crossref")

    for (genus, ep), (tl, inst, key) in TYPES.items():
        sid = species_id(cur, genus, ep)
        old = cur.execute("SELECT type_locality, type_institution FROM species WHERE id = ?", (sid,)).fetchone()
        if old[0]:
            print(f"  {genus} {ep}: type locality already set")
            continue
        print(f"  {genus} {ep}: type locality {tl}; {inst or 'depository not stated'}")
        if apply:
            cur.execute("UPDATE species SET type_locality = ?, type_institution = COALESCE(type_institution, ?) "
                        "WHERE id = ?", (tl, inst, sid))
            _log_change(cur, "species", sid, "update", dict(type_locality=old[0], type_institution=old[1]),
                        dict(type_locality=tl, type_institution=old[1] or inst), src[key], NOTES[key])

    for (genus, ep), (regions, key) in RECORDS.items():
        sid = species_id(cur, genus, ep)
        for region in regions:
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
            have = cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                               (sid, rid)).fetchone()
            print(f"  {genus} {ep}: record {region}{' (already present)' if have else ''}")
            if apply and not have:
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                            (sid, rid, src[key], NOTES[key]))
                cite(cur, "distributions", cur.lastrowid, src[key])

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
