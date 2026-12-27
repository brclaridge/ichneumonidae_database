"""
Apply Humala 2025 to Eusterinx: subfamily placement, one replacement name, four Mexican species.

Zoosystematica Rossica 34(1): 149-159, DOI 10.31610/zsr/2025.34.1.149.

1. Placement. "It has been mistakenly included in the subfamily Microleptinae in the
   Catalogue of World Ichneumonoidea (Yu et al., 2016)." All six subgenera go to
   Orthocentrinae, logged as a correction of Taxapad. ichdb has no Orthocentrinae
   tribes, so Humala's Helictini is not recorded.
2. Eusterinx americana Humala, 2025, nom. nov. for E. arcuata Dasch, 1992, preoccupied
   by E. arcuata (Cockerell, 1921), a fossil. Row 131296 (status 'homonym' since the
   2026-10-12 split) becomes valid americana; arcuata Dasch becomes its ["homonym"]
   synonym. Humala's Tamaulipas male is only tentatively this species, so Mexico is
   not added to its distribution.
3. E. longipes, E. tenuiventris, E. madorae and E. apicicornis, absent from Taxapad 2016.
   Records are as Humala 2025 gives them. The holotype depository of madorae is not
   stated there, so it is left out.

    python3 scripts/ingest_humala2025_eusterinx.py --dry-run
    python3 scripts/ingest_humala2025_eusterinx.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change, move_genus

HUMALA25 = dict(citation_key="Humala2025_eusterinx", authors="Humala, A.E.", year=2025,
                title="A review of Mexican species of the genus Eusterinx (Hymenoptera: Ichneumonidae: Orthocentrinae)",
                journal="Zoosystematica Rossica", volume="34(1)", pages="149-159", doi="10.31610/zsr/2025.34.1.149")
HUMALA17 = dict(citation_key="Humala2017_eusterinx", authors="Humala, A.E.; Ruíz-Cancino, E.", year=2017,
                title="Two new species of the genus Eusterinx Förster (Hymenoptera: Ichneumonidae: Orthocentrinae) "
                      "from Mexico",
                journal="Zoosystematica Rossica", volume="26(1)", pages="161-166", doi="10.31610/zsr/2017.26.1.161")
# Present since the GBIF import, but with no authors.
KHALAIM18 = dict(citation_key="gbif_10_11646_zootaxa_4486_1_1",
                 authors="Khalaim, A.I.; Kasparyan, D.R.; López-Ortega, M.", year=2018,
                 title="New records and descriptions of Ichneumonidae (Hymenoptera) from Mexico",
                 journal="Zootaxa", volume="4486(1)", pages="1-30", doi="10.11646/zootaxa.4486.1.1")

ARCUATA_ID = 131296
UAT = ("Mxc_cdv_uat", "Universidad Autónoma de Tamaulipas, Ciudad Victoria, Tamaulipas, Mexico.")
UNAM = ("Mxc_mxc_unam", "Universidad Nacional Autonoma de Mexico, Mexico City, Mexico.")

# epithet: author, year, subgenus, original description, type sex, institution, depository,
#          type locality, its region, states recorded
SPECIES = {
    "longipes": ("Humala & Ruíz-Cancino", 2017, "Divinatrix", HUMALA17, "male", "UAT", UAT,
                 "Conrado Castillo, Hidalgo, Tamaulipas, Mexico", "Mexico-Tamaulipas", ["Mexico-Tamaulipas"]),
    "tenuiventris": ("Humala & Ruíz-Cancino", 2017, "Ischyracis", HUMALA17, "male", "UAT", UAT,
                     "Alta Cima, Gómez Farías, Tamaulipas, Mexico", "Mexico-Tamaulipas", ["Mexico-Tamaulipas"]),
    "madorae": ("Khalaim & Kasparyan", 2018, "Eusterinx", KHALAIM18, "female", None, None,
                None, None, ["Mexico-Veracruz", "Mexico-Jalisco"]),
    "apicicornis": ("Humala", 2025, "Eusterinx", HUMALA25, "female", "UNAM", UNAM,
                    "San Felipe Hidalgo, Nanacamilpa, Tlaxcala, Mexico", "Mexico-Tlaxcala", ["Mexico-Tlaxcala"]),
}
# Regions first published in Humala 2025, not in the original description.
NEW_IN_2025 = {("madorae", "Mexico-Jalisco")}


def cite(cur, table, record_id, src, role="primary"):
    cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                (table, record_id, src, role))


def ensure_source(cur, paper, subfamily_id, apply):
    row = cur.execute("SELECT id, authors FROM sources WHERE lower(doi) = ? OR citation_key = ?",
                      (paper["doi"], paper["citation_key"])).fetchone()
    if row:
        if not row[1]:
            print(f"  source {paper['citation_key']}: fill in missing authors, journal, volume, pages")
            if apply:
                cur.execute("UPDATE sources SET authors = ?, journal = COALESCE(journal, ?), "
                            "volume = COALESCE(volume, ?), pages = COALESCE(pages, ?) WHERE id = ?",
                            (paper["authors"], paper["journal"], paper["volume"], paper["pages"], row[0]))
                _log_change(cur, "sources", row[0], "update", dict(authors=None), dict(authors=paper["authors"]),
                            row[0], "authors were missing from the GBIF import")
        src = row[0]
    else:
        print(f"  add source {paper['citation_key']}")
        if not apply:
            return None
        cur.execute(f"INSERT INTO sources ({', '.join(paper)}) VALUES ({', '.join('?' * len(paper))})",
                    tuple(paper.values()))
        src = cur.lastrowid
        _log_change(cur, "sources", src, "insert", None, dict(citation_key=paper["citation_key"]), src)
    if apply:
        cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                    (src, subfamily_id))
    return src


def replace_arcuata(cur, src, apply):
    old = cur.execute("SELECT epithet, author, year, status, taxapad_taxon_id, notes FROM species WHERE id = ?",
                      (ARCUATA_ID,)).fetchone()
    if old[0] == "americana":
        print("  americana: already applied")
        return
    assert old[:4] == ("arcuata", "Dasch", 1992, "homonym"), old
    print("  arcuata Dasch, 1992 (homonym) -> americana Humala, 2025 (valid)")
    if not apply:
        return
    note = "nom. nov. for Eusterinx arcuata Dasch, 1992, junior homonym of E. arcuata (Cockerell, 1921) (Humala 2025)"
    cur.execute("UPDATE species SET epithet = 'americana', author = 'Humala', year = 2025, status = 'valid', "
                "source_id = ?, taxapad_taxon_id = NULL, notes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (src, note, ARCUATA_ID))
    _log_change(cur, "species", ARCUATA_ID, "update",
                dict(zip(("epithet", "author", "year", "status", "taxapad_taxon_id", "notes"), old)),
                dict(epithet="americana", author="Humala", year=2025, status="valid", taxapad_taxon_id=None,
                     notes=note), src, "nom. nov., Humala 2025")
    cur.execute("INSERT INTO species_synonyms (valid_species_id, synonym_epithet, author, year, original_genus, "
                "annotations, source_id, taxapad_taxon_id) VALUES (?, 'arcuata', 'Dasch', 1992, 'Eusterinx', "
                "'[\"homonym\"]', ?, ?)", (ARCUATA_ID, src, old[4]))
    syn = cur.lastrowid
    _log_change(cur, "species_synonyms", syn, "insert", None,
                dict(valid_species_id=ARCUATA_ID, synonym_epithet="arcuata", author="Dasch", year=1992), src,
                "replaced junior homonym, Humala 2025")
    cite(cur, "species_synonyms", syn, src)
    # The original description belongs to the replaced name.
    cur.execute("UPDATE record_sources SET table_name = 'species_synonyms', record_id = ? WHERE table_name = 'species' "
                "AND record_id = ? AND role = 'taxapad_original_description'", (syn, ARCUATA_ID))
    cite(cur, "species", ARCUATA_ID, src, "original_description")
    _record_taxonomic_change(cur, src, "replacement_name", "species", "Eusterinx americana",
                             dict(species_id=ARCUATA_ID, replaces="Eusterinx arcuata Dasch, 1992"), note)


def add_species(cur, genera, srcs, h25, apply):
    for ep, (author, year, sub, paper, sex, inst, depository, tloc, tregion, regions) in SPECIES.items():
        if cur.execute(f"SELECT 1 FROM species WHERE epithet = ? AND genus_id IN ({','.join('?' * len(genera))})",
                       (ep, *genera.values())).fetchone():
            print(f"  {ep}: already present")
            continue
        print(f"  add Eusterinx ({sub}) {ep} {author}, {year}: {', '.join(regions)}")
        if not apply:
            continue
        src = srcs[paper["citation_key"]]
        cur.execute("INSERT INTO species (genus_id, epithet, author, year, status, source_id, type_institution, "
                    "type_locality) VALUES (?, ?, ?, ?, 'valid', ?, ?, ?)",
                    (genera[sub], ep, author, year, src, inst, tloc))
        sid = cur.lastrowid
        _log_change(cur, "species", sid, "insert", None,
                    dict(genus_id=genera[sub], epithet=ep, author=author, year=year), src, "per Humala 2025")
        cite(cur, "species", sid, src, "original_description")
        if src != h25:
            cite(cur, "species", sid, h25)
        rows = [("status", "holotype", None), ("sex", sex, None)]
        if tregion:
            rows += [("locality", tregion, None), ("depository", *depository)]
        for category, value, detail in rows:
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, 'Humala 2025')", (sid, category, value, detail))
            cite(cur, "species_type_data", cur.lastrowid, h25)
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, 'Eusterinx', '', 'Humala 2025')", (sid,))
        cite(cur, "species_combinations", cur.lastrowid, h25)
        for region in ["Mexico"] + regions:
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
            rsrc = h25 if (ep, region) in NEW_IN_2025 else src
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, rid, rsrc))
            did = cur.lastrowid
            cite(cur, "distributions", did, rsrc)
            cite(cur, "distributions", did, h25)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()
    subs = {n.upper(): i for i, n in cur.execute("SELECT id, name FROM subfamilies")}
    ortho, micro = subs["ORTHOCENTRINAE"], subs["MICROLEPTINAE"]

    print("Sources")
    srcs = {p["citation_key"]: ensure_source(cur, p, ortho, apply) for p in (HUMALA25, HUMALA17, KHALAIM18)}
    h25 = srcs[HUMALA25["citation_key"]]

    print("Placement")
    genera = {}
    for gid, sub, sf in cur.execute("SELECT id, subgenus, subfamily_id FROM genera WHERE name = 'Eusterinx'").fetchall():
        genera[sub] = gid
        if sf == ortho:
            print(f"  Eusterinx ({sub}): already in Orthocentrinae")
            continue
        assert sf == micro, (gid, sf)
        print(f"  Eusterinx ({sub}) [{gid}]: Microleptinae -> Orthocentrinae")
        if apply:
            move_genus(conn, gid, None, ortho, h25,
                       "Mistakenly included in Microleptinae by Yu et al. 2016 (Humala 2025)", is_correction=True)
    assert len(genera) == 6, genera

    print("Replacement name")
    replace_arcuata(cur, h25, apply)
    print("Species")
    add_species(cur, genera, srcs, h25, apply)

    if apply:
        conn.commit()
        print("applied")
    else:
        conn.rollback()
        print("dry run, nothing written")
    conn.close()


if __name__ == "__main__":
    main()
