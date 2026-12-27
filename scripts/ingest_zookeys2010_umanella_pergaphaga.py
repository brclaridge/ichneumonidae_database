"""
Fill what Taxapad left out of two 2010 ZooKeys papers that serve no XML (PDF only):

  Broad, Sääksjärvi & Palacio 2010, a new Umanella from Ecuador. ZooKeys 35: 77-90,
      DOI 10.3897/zookeys.35.326 (sources row Broad2010b)
  Wharton, Cammack & Mullins 2010, revision of Pergaphaga. ZooKeys 37: 35-68,
      DOI 10.3897/zookeys.37.313 (sources row Wharton2010)

Taxapad already has every name, type data, host and country record. This adds:
  - the DOIs on both sources rows
  - U. caerulea department records in Colombia (Amazonas, Nariño, Chocó, Valle del Cauca)
  - U. giacometti province records in Ecuador (Morona Santiago, Orellana), and its holotype
    locality and depository (BMNH)
Pergaphaga needs nothing: every state and host in the paper is already in ichdb.
The key and figures go to the site directly.

    python3 scripts/ingest_zookeys2010_umanella_pergaphaga.py --dry-run
    python3 scripts/ingest_zookeys2010_umanella_pergaphaga.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOIS = {"Broad2010b": "10.3897/zookeys.35.326", "Wharton2010": "10.3897/zookeys.37.313"}
NOTE = "Broad et al. 2010"
RECORDS = {
    "caerulea": ("Colombia-Amazonas", "Colombia-Nariño", "Colombia-Chocó", "Colombia-Valle del Cauca"),
    "giacometti": ("Ecuador-Morona Santiago", "Ecuador-Orellana"),
}
GIACOMETTI_TL = "Ecuador, Morona-Santiago, Cordillera de Cutucú 6 km E of Macas, 1100 m"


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

    for key, doi in DOIS.items():
        sid, have = cur.execute("SELECT id, doi FROM sources WHERE citation_key = ?", (key,)).fetchone()
        if have:
            print(f"{key} already has doi {have}")
            continue
        print(f"{key}: doi {doi}")
        if apply:
            cur.execute("UPDATE sources SET doi = ? WHERE id = ?", (doi, sid))
            _log_change(cur, "sources", sid, "update", dict(doi=None), dict(doi=doi), sid, "doi from Crossref")

    src = cur.execute("SELECT id FROM sources WHERE citation_key = 'Broad2010b'").fetchone()[0]
    genus_id = cur.execute("SELECT id FROM genera WHERE name = 'Umanella'").fetchone()[0]
    for ep, regions in RECORDS.items():
        sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, ep)).fetchone()[0]
        print(f"  Umanella {ep} ({sid})")
        for region in regions:
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
            have = cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                               (sid, rid)).fetchone()
            print(f"    record {region}{' (already present)' if have else ''}")
            if apply and not have:
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                            (sid, rid, src, NOTE))
                cite(cur, "distributions", cur.lastrowid, src)
        if ep == "giacometti":
            old = cur.execute("SELECT type_locality, type_institution FROM species WHERE id = ?", (sid,)).fetchone()
            if old == (None, None):
                print(f"    type locality: {GIACOMETTI_TL}; BMNH")
                if apply:
                    cur.execute("UPDATE species SET type_locality = ?, type_institution = 'BMNH' WHERE id = ?",
                                (GIACOMETTI_TL, sid))
                    _log_change(cur, "species", sid, "update", dict(type_locality=None, type_institution=None),
                                dict(type_locality=GIACOMETTI_TL, type_institution="BMNH"), src, NOTE)

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
