"""
Apply Fernandes 2015: two new replacement names in Neotropical Ichneumonidae.

Zoologia (Curitiba) 32(6): 539-540, DOI 10.1590/S1984-46702015000600013, CC BY 4.0 (SciELO).

Trathala enderleini Fernandes, 2015, nom. nov. for Cremastus flaviceps Enderlein, 1921,
    a junior secondary homonym of Androna flaviceps Cameron, 1911 once both sat in Trathala.
    Taxapad lists both as valid Trathala flaviceps; the name-keyed import merged them
    into row 5782 (one of the 33 pairs held on 2026-10-12). This script renames that row
    to enderleini (Enderlein's taxon, Brazil) and gives Cameron's South African species
    its own row, moving the records that are only Cameron's or Townes 1973's
    (South Africa record, South Africa / NHM type data, their citations).

Enicospilus innominatus Fernandes, 2015, nom. nov. for Ophion flavus Brullé, 1846,
    preoccupied by E. flavus (Fabricius); Townes's replacement E. laevis 1966 is itself
    preoccupied by Amesospilus laevis Seyrig, 1935. Row 131273 (status 'homonym' since
    the 2026-10-12 split) becomes valid E. innominatus.

In both cases the replaced name becomes a ["homonym"] synonym carrying its original
description and Taxapad id, following split_pimpla_rufipes.py (Pimpla patirrufa).

    python3 scripts/ingest_fernandes2015_replacement_names.py --dry-run
    python3 scripts/ingest_fernandes2015_replacement_names.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change

DOI = "10.1590/S1984-46702015000600013"
SOURCE = dict(citation_key="Fernandes2015_zool", authors="Fernandes, Daniell R. R.", year=2015,
              title="Two new replacement names in Ichneumonidae (Insecta: Hymenoptera) from the Neotropical Region",
              journal="Zoologia (Curitiba)", volume="32(6)", pages="539-540", doi=DOI,
              notes="SciELO, CC BY 4.0. Applied by scripts/ingest_fernandes2015_replacement_names.py")
AUTHOR = "Fernandes"

TRATHALA_ID = 5782          # Taxapad 12562 (Enderlein) merged with 20515 (Cameron)
ENICOSPILUS_ID = 131273     # Taxapad 12675, Ophion flavus Brullé
CAMERON_TAXAPAD = 20515
# Rows on 5782 that belong to Cameron's taxon alone.
CAMERON_DIST = [108978]                 # South Africa
CAMERON_TYPE = [45861, 45862]           # locality South Africa, depository NHM
CAMERON_SPECIES_CITES = ("Cameron1911b", "Townes1973a")   # moved from species 5782
SHARED_SPECIES_CITES = ("taxapad_2016", "Yu1997")         # copied to the new row


def src_id(cur, key):
    return cur.execute("SELECT id FROM sources WHERE citation_key = ?", (key,)).fetchone()[0]


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def rename(cur, sid, new_epithet, old, syn_genus, src, note, apply):
    """Rename species sid to a nom. nov.; the replaced name becomes a homonym synonym."""
    epithet, author, year, og, status, tp, notes = old
    print(f"  species {sid}: {epithet} {author}, {year} -> {new_epithet} {AUTHOR}, 2015 (valid)")
    if not apply:
        return
    cur.execute("UPDATE species SET epithet = ?, author = ?, year = 2015, original_genus = NULL, status = 'valid', "
                "taxapad_taxon_id = NULL, notes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_epithet, AUTHOR, note, sid))
    _log_change(cur, "species", sid, "update",
                dict(epithet=epithet, author=author, year=year, original_genus=og, status=status,
                     taxapad_taxon_id=tp, notes=notes),
                dict(epithet=new_epithet, author=AUTHOR, year=2015, original_genus=None, status="valid",
                     taxapad_taxon_id=None, notes=note), src, "nom. nov., Fernandes 2015")
    cur.execute("INSERT INTO species_synonyms (valid_species_id, synonym_epithet, author, year, original_genus, "
                "annotations, source_id, taxapad_taxon_id) VALUES (?, ?, ?, ?, ?, '[\"homonym\"]', ?, ?)",
                (sid, epithet, author, year, syn_genus, src, tp))
    syn = cur.lastrowid
    _log_change(cur, "species_synonyms", syn, "insert", None,
                dict(valid_species_id=sid, synonym_epithet=epithet, author=author, year=year, original_genus=syn_genus),
                src, "replaced junior homonym, Fernandes 2015")
    cite(cur, "species_synonyms", syn, src)
    # The original description now belongs to the replaced name.
    for rs_id, in cur.execute("SELECT id FROM record_sources WHERE table_name = 'species' AND record_id = ? "
                              "AND role = 'taxapad_original_description'", (sid,)).fetchall():
        cur.execute("UPDATE record_sources SET table_name = 'species_synonyms', record_id = ? WHERE id = ?", (syn, rs_id))
    cite(cur, "species", sid, src, "original_description")
    _record_taxonomic_change(cur, src, "replacement_name", "species",
                             f"{'Trathala' if sid == TRATHALA_ID else 'Enicospilus'} {new_epithet}",
                             dict(species_id=sid, replaces=f"{syn_genus} {epithet} {author}, {year}"), note)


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

    q = "SELECT epithet, author, year, original_genus, status, taxapad_taxon_id, notes FROM species WHERE id = ?"

    # --- Trathala -----------------------------------------------------------------
    old = cur.execute(q, (TRATHALA_ID,)).fetchone()
    if old[0] == "enderleini":
        print("  Trathala: already applied")
    else:
        assert old[:3] == ("flaviceps", "Enderlein", 1921) and old[5] == 12562, old
        genus_id = cur.execute("SELECT genus_id FROM species WHERE id = ?", (TRATHALA_ID,)).fetchone()[0]
        if apply:   # park Cameron's OD under role 'cameron_od' so rename() leaves it on the species
            cur.execute("UPDATE record_sources SET role = 'cameron_od' WHERE table_name = 'species' AND record_id = ? "
                        "AND source_id = ?", (TRATHALA_ID, src_id(cur, "Cameron1911b")))
        rename(cur, TRATHALA_ID, "enderleini", old, "Cremastus", src,
               "nom. nov. for Cremastus flaviceps Enderlein, 1921, junior secondary homonym of "
               "Androna flaviceps Cameron, 1911 in Trathala (Fernandes 2015)", apply)
        print("  species (new): Trathala flaviceps (Cameron, 1911), Androna, Taxapad 20515")
        print(f"    move distributions {CAMERON_DIST}, type data {CAMERON_TYPE}, "
              f"species cites {CAMERON_SPECIES_CITES}; copy {SHARED_SPECIES_CITES}")
        if apply:
            taxapad = src_id(cur, "taxapad_2016")
            cur.execute("INSERT INTO species (genus_id, epithet, author, year, original_genus, status, source_id, "
                        "taxapad_taxon_id) VALUES (?, 'flaviceps', 'Cameron', 1911, 'Androna', 'valid', ?, ?)",
                        (genus_id, taxapad, CAMERON_TAXAPAD))
            cam = cur.lastrowid
            _log_change(cur, "species", cam, "insert", None,
                        dict(genus_id=genus_id, epithet="flaviceps", author="Cameron", year=1911,
                             original_genus="Androna", taxapad_taxon_id=CAMERON_TAXAPAD), src,
                        "Cameron's Trathala flaviceps split from Enderlein's (merged on Taxapad import)")
            cur.execute("UPDATE record_sources SET role = 'taxapad_original_description' WHERE role = 'cameron_od'")
            for key in CAMERON_SPECIES_CITES:
                cur.execute("UPDATE record_sources SET record_id = ? WHERE table_name = 'species' AND record_id = ? "
                            "AND source_id = ?", (cam, TRATHALA_ID, src_id(cur, key)))
            for key in SHARED_SPECIES_CITES:
                role = cur.execute("SELECT role FROM record_sources WHERE table_name = 'species' AND record_id = ? "
                                   "AND source_id = ?", (TRATHALA_ID, src_id(cur, key))).fetchone()[0]
                cite(cur, "species", cam, src_id(cur, key), role)
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, 'Trathala', '', 'taxapad combination')", (cam,))
            for table, ids in (("distributions", CAMERON_DIST), ("species_type_data", CAMERON_TYPE)):
                for i in ids:
                    cur.execute(f"UPDATE {table} SET species_id = ? WHERE id = ? AND species_id = ?",
                                (cam, i, TRATHALA_ID))
                    assert cur.rowcount == 1, (table, i)
                    _log_change(cur, table, i, "update", dict(species_id=TRATHALA_ID), dict(species_id=cam), src,
                                "Cameron's Trathala flaviceps record, merged into Enderlein's row on import")
            # The male holotype row cites Cameron too, but it is Enderlein's (Townes 1966).
            cur.execute("DELETE FROM record_sources WHERE table_name = 'species_type_data' AND record_id = 32264 "
                        "AND source_id = ?", (src_id(cur, "Cameron1911b"),))

    # Cameron's own names and citations. Idempotent, and also repairs the first apply
    # (2026-11-30), where rename() carried Cameron's original description to the
    # flaviceps Enderlein synonym and his two subspecies names stayed on 5782.
    cam = cur.execute("SELECT id FROM species WHERE taxapad_taxon_id = ?", (CAMERON_TAXAPAD,)).fetchone()
    if cam:
        cam = cam[0]
        syn_enderlein = cur.execute("SELECT id FROM species_synonyms WHERE valid_species_id = ? "
                                    "AND synonym_epithet = 'flaviceps'", (TRATHALA_ID,)).fetchone()[0]
        cameron = src_id(cur, "Cameron1911b")
        moved = cur.execute("UPDATE record_sources SET table_name = 'species', record_id = ? "
                            "WHERE table_name = 'species_synonyms' AND record_id = ? AND source_id = ?",
                            (cam, syn_enderlein, cameron)).rowcount
        print(f"  Cameron1911b original description -> species {cam}{'' if moved else ' (already)'}")
        # flavoorbitalis Cameron and duplicata Kerrich are Taxapad children of Cameron's taxon.
        for sid_, ep, tp in cur.execute("SELECT id, synonym_epithet, taxapad_taxon_id FROM species_synonyms "
                                        "WHERE valid_species_id = ? AND taxapad_taxon_id IN (20516, 20517)",
                                        (TRATHALA_ID,)).fetchall():
            print(f"  synonym {ep} ({sid_}) -> species {cam}")
            if apply:
                cur.execute("UPDATE species_synonyms SET valid_species_id = ? WHERE id = ?", (cam, sid_))
                _log_change(cur, "species_synonyms", sid_, "update", dict(valid_species_id=TRATHALA_ID),
                            dict(valid_species_id=cam), src, "subspecies name of Cameron's Trathala flaviceps")
        # Kerrich 1959 put Cameron's species in Trathala; Townes 1966 did Enderlein's.
        comb = cur.execute("SELECT id FROM species_combinations WHERE species_id = ?", (cam,)).fetchone()[0]
        for key in ("Kerrich1959", "Yu1997"):
            s_ = src_id(cur, key)
            if key == "Kerrich1959":
                cur.execute("UPDATE record_sources SET record_id = ? WHERE table_name = 'species_combinations' "
                            "AND record_id = 13527 AND source_id = ?", (comb, s_))
            cite(cur, "species_combinations", comb, s_, "taxapad_combination")
        print(f"  combination cites Kerrich 1959, Yu 1997 -> combination {comb}")

    # --- Enicospilus --------------------------------------------------------------
    old = cur.execute(q, (ENICOSPILUS_ID,)).fetchone()
    if old[0] == "innominatus":
        print("  Enicospilus: already applied")
    else:
        assert old[:3] == ("flavus", "Brullé", 1846) and old[5] == 12675, old
        rename(cur, ENICOSPILUS_ID, "innominatus", old, "Ophion", src,
               "nom. nov. for Ophion flavus Brullé, 1846, preoccupied by Enicospilus flavus (Fabricius, 1775); "
               "Townes's replacement E. laevis 1966 is preoccupied by E. laevis (Seyrig, 1935) (Fernandes 2015)",
               apply)

    if apply:
        conn.commit()
        print("applied")
    else:
        print("dry run, nothing written")


if __name__ == "__main__":
    main()
