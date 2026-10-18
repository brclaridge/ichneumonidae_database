"""
Ingest Nascimento et al. 2024, Synopsis of Lusius from South America (Zootaxa 5410: 289-296).

Read from the PDF in Zotero (item 87REBFJA).

L. castanoi and the source were in only as ZooBank stubs: the source had one
author, the pub LSID in its doi field and no Zotero key; the species had no
citation, combination, type data or records. This completes the source,
gives L. castanoi its holotype (female, UNIANDES, Mesenia-Paramillo Nature
Reserve, Antioquia), records and treatment, adds the L. ferrugineus treatment
and Brazilian state records, and the key to the Neotropical species.

UNIANDES had no depository code; coined Clb_bgt_uniandes.

Kept as published: the holotype coordinates are garbled ("N°5, 29°57.7”–E
75°54’00.3”"; the methods give the reserve as 5°29′46.1″N, 75°53′20.5″W); the
key dates L. anguinus 1873, ichdb 1874; the discussion once spells
"L. ferruginous".

    python3 scripts/ingest_nascimento2024_lusius.py --dry-run
    python3 scripts/ingest_nascimento2024_lusius.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/NAVFVVKK")
SOURCE_ID = 11499
SOURCE = dict(authors="Nascimento, Alexsandra C.; Pádua, Diego G.; Araujo, Rodrigo O.; Mazariegos, Luis A.; "
                      "Fernandes, Daniell R. R.",
              volume="5410(2)", doi="10.11646/zootaxa.5410.2.9", zotero_key="87REBFJA")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
GENUS = "Lusius"
TYPE = dict(type_institution="UNIANDES", type_locality="Mesenia-Paramillo Nature Reserve, Andes, Antioquia, Colombia")
UNIANDES = ("Clb_bgt_uniandes", "Universidad de los Andes, Bogotá, Colombia.")
REGIONS = {"castanoi": ["Colombia", "Colombia-Antioquia"],
           "ferrugineus": ["Brazil", "Brazil-Bahia", "Brazil-Minas Gerais", "Brazil-Paraná",
                           "Brazil-Rio Grande do Sul", "Brazil-Santa Catarina"]}

HEADINGS = ["Lusius castanoi Nascimento & Fernandes sp. nov.", "Lusius ferrugineus Graf, 2000", "Acknowledgments"]
TREATMENTS = {"castanoi": (HEADINGS[0], "Nascimento & Fernandes sp. nov.", "291-293"),
              "ferrugineus": (HEADINGS[1], "Graf, 2000", "293-294")}
RUNNING_HEAD = (r"^Synopsis of Lusius from South America$|^Zootaxa 5410 \(2\) © 2024 Magnolia Press · \d+$"
                r"|^\d+ · Zootaxa 5410 \(2\) © 2024 Magnolia Press$|^NASCIMENTO ET AL\.$")
LABELS = ("Type material", "Diagnosis", "Description of female", "Head", "Mesosoma", "Metasoma", "Coloration",
          "Discussion", "Biological note", "Male", "Distribution", "Etymology", "Material examined", "Variation",
          "Geographical record")
CAPTION = r"FIGURE \d"

KEY_TITLE = "Key to Neotropical species of Lusius Tosquinet, 1903"
KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Clypeus large, convex, apex truncate; scutellum smooth and convex; head orange-yellow, with dorsally "
             "black area extending from the vertex to the occipital area (Figs 1, 2 in Graf 2000)",
     None, "Lusius anguinus (Cresson, 1873)", "anguinus"),
    (101, "1’", "Clypeus wide, about twice as wide as high, strongly pointed apico-laterally; median lobe moderately "
                "protruding; scutellum laterally carinate; head completely orange-yellow, without black area dorsally "
                "(Figs 1B, 1E, 3B, 3E)", 2, None, None),
    (2, "2", "Epomia long and distinct on the side of the pronotum; area spiracularis smooth with few marginal "
             "punctuation; anterior transverse carina incomplete near the spiracles; mesoscutum and propodeum orange "
             "(Figs 3E, 3C, respectively); antenna black with a white band medially (Fig. 3A)",
     None, "Lusius ferrugineus Graf, 2000", "ferrugineus"),
    (201, "2’", "Epomia present anteriorly in the pronotum; area spiracularis weakly rugose; anterior transverse "
                "carina complete to pleural carina; mesoscutum orange (Fig. 2E) and propodeum black (Fig. 2E); "
                "antenna black without any trace of white band medially (Fig. 2A)",
     None, "Lusius castanoi sp. nov.", "castanoi"),
]


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs \d", strict=True,
                                   caption=CAPTION)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", action="store_true", help="print the treatments and exit")
    args = ap.parse_args()

    if args.show:
        for heading, body in treatments().items():
            print(f"===== {heading}\n{body}\n")
        return

    conn = connect()
    cur = conn.cursor()
    src = SOURCE_ID
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        old = dict(zip(SOURCE, cur.execute(f"SELECT {', '.join(SOURCE)} FROM sources WHERE id = ?", (src,)).fetchone()))
        if old != SOURCE:
            print(f"  complete source {src}: {', '.join(k for k in SOURCE if old[k] != SOURCE[k])}")
            if args.apply:
                cur.execute(f"UPDATE sources SET {', '.join(f'{k} = :{k}' for k in SOURCE)} WHERE id = {src}", SOURCE)
                _log_change(cur, "sources", src, "update", old, SOURCE, src,
                            "ZooBank stub completed from the PDF in Zotero (pub LSID kept in notes)")
        species = {}
        for epithet in REGIONS:
            species[epithet] = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                           (genus_id, epithet)).fetchone()[0]

        sid = species["castanoi"]
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            print(f"  L. castanoi: holotype ♀ UNIANDES, {TYPE['type_locality']}; citation, combination")
            if args.apply:
                cur.execute("UPDATE species SET type_institution = ?, type_locality = ? WHERE id = ?",
                            (TYPE["type_institution"], TYPE["type_locality"], sid))
                _log_change(cur, "species", sid, "update", {"type_institution": None, "type_locality": None}, TYPE,
                            src, "type data from the original description")
                cite(cur, "species", sid, src, OD_ROLE)
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", "Colombia-Antioquia", None), ("depository",) + UNIANDES):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Nascimento et al. 2024"))
                    cite(cur, "species_type_data", cur.lastrowid, src)
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', 'current combination')", (sid, GENUS))
                cite(cur, "species_combinations", cur.lastrowid, src)

        for epithet, regions in REGIONS.items():
            for name in regions:
                rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
                row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                                  (species[epithet], rid)).fetchone()
                if row and cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' "
                                       "AND record_id = ? AND source_id = ?", (row[0], src)).fetchone():
                    continue
                print(f"  {'cite' if row else 'add'} L. {epithet} {name}")
                if args.apply:
                    if not row:
                        cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                                    (species[epithet], rid, src))
                    cite(cur, "distributions", row[0] if row else cur.lastrowid, src)

        bodies = None
        for epithet, (heading, author, pages) in TREATMENTS.items():
            if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, species[epithet])).fetchone():
                continue
            bodies = bodies or treatments()
            print(f"  L. {epithet} treatment: {len(bodies[heading])} chars, pp. {pages}")
            if args.apply:
                cur.execute("""INSERT INTO monograph_treatments
                                   (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                    source_id, source_page, raw_ocr, extractor_model)
                               VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (genus_id, species[epithet], f"{GENUS} {epithet}", author, bodies[heading], src, pages,
                             pdf_treatments.pdf_text(PDF, layout=True), MODEL))

        if not cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ?", (src,)).fetchone():
            print(f"  add key ({len(KEY)} leads)")
            if args.apply:
                cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                                scope_region, num_couplets, notes)
                               VALUES (?, ?, 'species', 'genus', ?, 'Neotropical', 2, ?)""",
                            (src, KEY_TITLE, genus_id, "Figure numbers refer to the paper."))
                key_id = cur.lastrowid
                for order, (number, label, text, nxt, taxon, epithet) in enumerate(KEY):
                    cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text,
                                                             result_type, result_couplet, result_taxon_name,
                                                             result_species_id, sort_order)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                                 species.get(epithet) or (cur.execute(
                                     "SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                     (genus_id, epithet)).fetchone() or [None])[0] if epithet else None, order))
        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
