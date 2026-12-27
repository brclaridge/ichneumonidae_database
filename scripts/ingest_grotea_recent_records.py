"""
Distribution, type data and a host for three recent Grotea that came in from
ZooBank with a name and a citation only, so the site placed them nowhere.

  * G. ambarosa Sandoval & Santos, 2021 (J. Hymenoptera Res. 81: 1-8), read
    from the Pensoft XML in data/pensoft_cache/jhr/59769.xml. Holotype female
    and paratypes 1 female 1 male, Dominican Republic, Duarte, 20 km NE San
    Francisco de Macorís, Loma Quita Espuela, 300 m, VII.1991, L. Masner (USUC).
  * G. acunae Zuñiga & Hanson, 2025 (Zootaxa 5728(3): 579-587). Costa Rica,
    from the abstract (10.11646/zootaxa.5728.3.8). The paper itself not seen.
  * G. coca Ramello, Aquino & Lucia, 2025 (Zootaxa 5575(1): 151-158).
    Argentina, a parasitoid of Ceratina (Crewella) rupestris Holmberg, from the
    abstract (10.11646/zootaxa.5575.1.6). The same paper records G. eburnea
    (Porter) from southern Argentina for the first time. Paper not seen.

Province, depository and holotype sex for acunae and coca wait for the PDFs.

    python3 scripts/ingest_grotea_recent_records.py --dry-run
    python3 scripts/ingest_grotea_recent_records.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

GENUS = "Grotea"
NOTE = "ingest_grotea_recent_records.py"

# citation_key of the source row the ZooBank import already made for each paper
SANDOVAL, ZUNIGA, RAMELLO = "Sandoval2021", "Zuiga2025", "Ramello2025"

RECORDS = [  # (epithet, region, source key, note)
    ("ambarosa", "Dominican Republic", SANDOVAL, "type locality"),
    ("acunae", "Costa Rica", ZUNIGA, "from the abstract"),
    ("coca", "Argentina", RAMELLO, "from the abstract"),
    ("eburnea", "Argentina", RAMELLO, "first record for southern Argentina, from the abstract"),
]

AMBAROSA_TYPE_LOCALITY = ("Dominican Republic, Duarte, 20 km NE San Francisco de Macorís, Loma Quita Espuela, "
                          "300 m")
USUC = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
AMBAROSA_TYPE_DATA = [  # (category, value, detail)
    ("status", "holotype", None),
    ("sex", "female", None),
    ("locality", "Dominican Republic", AMBAROSA_TYPE_LOCALITY),
    ("depository", USUC[0], USUC[1]),
]

HOST = ("Apidae", "Ceratina", "rupestris", "Ceratina (Crewella) rupestris Holmberg; from the abstract of "
                                           "Ramello et al. 2025")


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def one(cur, sql, args):
    row = cur.execute(sql, args).fetchone()
    if not row:
        sys.exit(f"not found: {sql} {args}")
    return row[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = one(cur, "SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,))
        sp = lambda ep: one(cur, "SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, ep))
        src = lambda key: one(cur, "SELECT id FROM sources WHERE citation_key = ?", (key,))

        for epithet, region, key, note in RECORDS:
            sid, rid, s = sp(epithet), one(cur, "SELECT id FROM regions WHERE name = ?", (region,)), src(key)
            if cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                           (sid, rid)).fetchone():
                print(f"  {epithet}: {region} already recorded")
                continue
            print(f"  {epithet}: distribution {region} ({key}, {note})")
            if apply:
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                            (sid, rid, s, note))
                did = cur.lastrowid
                cite(cur, "distributions", did, s)
                _log_change(cur, "distributions", did, "insert", None,
                            {"species_id": sid, "region": region}, s, NOTE)

        sid, s = sp("ambarosa"), src(SANDOVAL)
        if cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            print("  ambarosa: type data already present")
        else:
            for category, value, detail in AMBAROSA_TYPE_DATA:
                print(f"  ambarosa: type data {category} = {value}" + (f" ({detail})" if detail else ""))
                if apply:
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Sandoval & Santos 2021"))
                    cite(cur, "species_type_data", cur.lastrowid, s)
            old = cur.execute("SELECT type_institution, type_locality FROM species WHERE id = ?", (sid,)).fetchone()
            if not any(old):
                print(f"  ambarosa: species.type_institution = {USUC[0]}, type_locality = {AMBAROSA_TYPE_LOCALITY}")
                if apply:
                    cur.execute("UPDATE species SET type_institution = ?, type_locality = ?, "
                                "updated_at = CURRENT_TIMESTAMP WHERE id = ?", (USUC[0], AMBAROSA_TYPE_LOCALITY, sid))
                    _log_change(cur, "species", sid, "update", {"type_institution": None, "type_locality": None},
                                {"type_institution": USUC[0], "type_locality": AMBAROSA_TYPE_LOCALITY}, s, NOTE)

        sid, s = sp("coca"), src(RAMELLO)
        family, hgenus, hspecies, hnote = HOST
        row = cur.execute("SELECT id FROM host_taxa WHERE genus = ? AND species = ? AND subspecies IS NULL",
                          (hgenus, hspecies)).fetchone()
        host_id = row[0] if row else None
        if host_id and cur.execute("SELECT 1 FROM host_records WHERE parasitoid_species_id = ? AND host_id = ?",
                                   (sid, host_id)).fetchone():
            print("  coca: host already recorded")
        else:
            print(f"  coca: host {family} {hgenus} {hspecies}" + ("" if host_id else " (new host taxon)"))
            if apply:
                if not host_id:
                    cur.execute("INSERT INTO host_taxa (family, genus, species) VALUES (?, ?, ?)",
                                (family, hgenus, hspecies))
                    host_id = cur.lastrowid
                    _log_change(cur, "host_taxa", host_id, "insert", None,
                                {"family": family, "genus": hgenus, "species": hspecies}, s, NOTE)
                cur.execute("INSERT INTO host_records (parasitoid_species_id, host_id, source_id, notes) "
                            "VALUES (?, ?, ?, ?)", (sid, host_id, s, hnote))
                hr = cur.lastrowid
                cite(cur, "host_records", hr, s)
                _log_change(cur, "host_records", hr, "insert", None, {"species_id": sid, "host_id": host_id}, s, NOTE)

        if apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
