"""
Ingest V. Graf's Revista Brasileira de Zoologia papers (1995-2002), one paper at a time.

SciELO, CC BY-NC 4.0. The full texts are scanned PDFs (no JATS body), so the data
below was read from the page images. Taxapad already holds each paper as a source
(Graf1995 etc.) with Brazil-level records only. This script sets the DOI and adds
what Taxapad lacks: state records, hosts, and new taxa where a paper has them.

    python3 scripts/ingest_graf_rbz.py --paper Graf1995 --dry-run
    python3 scripts/ingest_graf_rbz.py --paper Graf1995 --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

PAPERS = {
    # Nota sobre Xorides Latreille no Brasil. Rev. Bras. Zool. 12(1): 31-35.
    # First Brazil records of X. euthrix and X. xanthisma (Taxapad has them at country
    # level), males of xanthisma and magnificus described, host of euthrix reared.
    "Graf1995": dict(
        doi="10.1590/S0101-81751995000100006",
        title="Nota sobre <em>Xorides</em> Latreille (Ichneumonidae, Hymenoptera) no Brasil",
        records={
            ("Xorides", "xanthisma"): ("Paraná", "Santa Catarina"),
            ("Xorides", "magnificus"): ("Espírito Santo", "Paraná", "Santa Catarina"),
            ("Xorides", "plumicornis"): ("Rondônia",),
            ("Xorides", "euthrix"): ("Espírito Santo", "Paraná", "Santa Catarina", "Rio Grande do Sul"),
        },
        hosts={
            # reared in the lab from Alphus sp. in trunks of Fagara sp. (Rutaceae), Curitiba
            ("Xorides", "euthrix"): [("Cerambycidae", "Alphus", None, "reared from trunks of Fagara sp. (Rutaceae)")],
        },
    ),
}


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def species_id(cur, genus, epithet):
    rows = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                       "WHERE g.name = ? AND s.epithet = ? AND s.status = 'valid'", (genus, epithet)).fetchall()
    if len(rows) != 1:
        sys.exit(f"{genus} {epithet}: expected one valid species row, found {len(rows)}")
    return rows[0][0]


def add_record(cur, sid, region, src, note, apply):
    rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()
    if not rid:
        sys.exit(f"no region {region!r}")
    have = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid[0])).fetchone()
    print(f"    {region}{' (present; cite added)' if have else ''}")
    if not apply:
        return
    if have:
        cite(cur, "distributions", have[0], src)
    else:
        cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                    (sid, rid[0], src, note))
        cite(cur, "distributions", cur.lastrowid, src)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True, choices=sorted(PAPERS))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apply, key, paper = args.apply, args.paper, PAPERS[args.paper]
    note = f"{key[:-4]} {key[-4:]}"

    conn = connect()
    cur = conn.cursor()
    src = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (key,)).fetchone()[0]
    print(f"source {key} ({src}): doi {paper['doi']}")
    if apply:
        cur.execute("UPDATE sources SET doi = ?, title = ? WHERE id = ?", (paper["doi"], paper["title"], src))

    for (genus, ep), states in paper.get("records", {}).items():
        sid = species_id(cur, genus, ep)
        print(f"  {genus} {ep} ({sid})")
        for region in ("Brazil", "Brazil-main") + tuple(f"Brazil-{s}" for s in states):
            add_record(cur, sid, region, src, note, apply)

    for (genus, ep), hosts in paper.get("hosts", {}).items():
        sid = species_id(cur, genus, ep)
        for family, hgenus, hspecies, hnote in hosts:
            print(f"  {genus} {ep}: host {hgenus} {hspecies or 'sp.'} ({family})")
            if not apply:
                continue
            hid = cur.execute("SELECT id FROM host_taxa WHERE genus = ? AND species IS ? AND subspecies IS NULL",
                              (hgenus, hspecies)).fetchone()
            if hid:
                hid = hid[0]
            else:
                cur.execute("INSERT INTO host_taxa (family, genus, species) VALUES (?, ?, ?)", (family, hgenus, hspecies))
                hid = cur.lastrowid
            if not cur.execute("SELECT 1 FROM host_records WHERE parasitoid_species_id = ? AND host_id = ?",
                               (sid, hid)).fetchone():
                cur.execute("INSERT INTO host_records (parasitoid_species_id, host_id, source_id, notes) "
                            "VALUES (?, ?, ?, ?)", (sid, hid, src, hnote))
                rec = cur.lastrowid
                cite(cur, "host_records", rec, src)
                _log_change(cur, "host_records", rec, "insert", None,
                            dict(parasitoid_species_id=sid, host=f"{hgenus} {hspecies or 'sp.'}"), src, note)

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
