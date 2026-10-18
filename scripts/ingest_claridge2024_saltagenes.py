"""
Ingest Claridge 2024, Review of the Costa Rican Saltagenes (Zootaxa 5405: 93-115).

Read from the PDF in Zotero (item W488KCA2).

The seven new species and their records were already in (source
Claridge2024, from the 2026-03-14 batch), without type data, treatments or
the key, and the source had no DOI, pages or Zotero key. This completes the
source; gives each species its holotype (all female, EMUS), ZooBank act, type
data and treatment; adds the genus treatment and the key; and corrects the
batch's records against the material examined:
  * atrosomus: Heredia and Guatemala (Quetzaltenango) are not in the paper;
  * pseudatrosomus (holotype only, Cartago): Heredia, San José and Guatemala
    are not in the paper;
  * modicus (all material from Cartago): San José is not in the paper;
  * alboannulatus: Guatemala department (San José Pinula) was missing.
The unsupported records are deleted unless another source also cites them.

No figures: the paper is not on Zenodo.

Kept as published: the abstract's "S. modicum" (modicus elsewhere); the key
has no couplet 3 (2 leads to 4); the alboannulatus holotype is from Guatemala
in a review of Costa Rican species; a rotundiceps paratype from "San José
Province, Sant Vito, Las Alturas" (Las Alturas is in Puntarenas); the
pseudatrosomus figure caption spells it "pseudatromus"; "Generic diagnsois"
and "Schönizter".

    python3 scripts/ingest_claridge2024_saltagenes.py --dry-run
    python3 scripts/ingest_claridge2024_saltagenes.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/9NJ2ZEYD")
SOURCE_KEY = "Claridge2024"
SOURCE = dict(authors="Claridge, Brandon", journal="Zootaxa", volume="5405(1)", pages="93-115",
              doi="10.11646/zootaxa.5405.1.4", zotero_key="W488KCA2")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Saltagenes"
EMUS = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
VILLA_MILLS = "Cerro de la Muerte, Villa Mills, Cartago Province, Costa Rica, 3000 m"

# epithet -> (catalog no, type locality, type-data region, ZooBank act, pages)
SPECIES = {
    "alboannulatus": ("EMUSENT00005016", "Zunil, Quetzaltenango, Guatemala, 2200 m", "Guatemala-Quetzaltenango",
                      "749516A2-30EE-4E14-9963-5D01D52A25EF", "95-99"),
    "atrosomus": ("EMUSENT00000745", "Cerro de la Muerte, 20 km south of Empalme, San José Province, Costa Rica, "
                                     "2800 m", "Costa Rica-San José", "32BD45B8-5761-43DD-BE2A-4F2A01CD5460",
                  "99-101"),
    "escazuensis": ("EMUSENT00005020", "Escazú, Costa Rica", "Costa Rica-San José",
                    "6211B602-0317-49FF-8180-709FB0389AEF", "101-103"),
    "gauldi": ("EMUSENT00005530", VILLA_MILLS, "Costa Rica-Cartago", "4F7E6E0C-FFC3-442F-AB8B-5D9E38A3867C",
               "103-106"),
    "modicus": ("EMUSENT00000348", VILLA_MILLS, "Costa Rica-Cartago", "2D6AA559-B0B6-4B74-9436-4AAE8234A94D",
                "106-108"),
    "pseudatrosomus": ("EMUSENT00004825", "Cerro de la Muerte, Villa Mills, Cartago Province, Costa Rica",
                       "Costa Rica-Cartago", "F95C53B4-92F9-4A98-9E3B-D83B1DC17924", "108-110"),
    "rotundiceps": ("EMUSENT00004816", "San Vito, Las Cruces, Puntarenas Province, Costa Rica",
                    "Costa Rica-Puntarenas", "DD921B72-A1B8-476C-8F52-9D4B0C68CBDE", "110-112"),
}
UNSUPPORTED = {"atrosomus": ["Costa Rica-Heredia", "Guatemala-Quetzaltenango"],
               "pseudatrosomus": ["Costa Rica-Heredia", "Costa Rica-San José", "Guatemala-Quetzaltenango"],
               "modicus": ["Costa Rica-San José"]}
MISSING = {"alboannulatus": ["Guatemala-Guatemala"]}

GENUS_HEADING = "Saltagenes Diller, 1995"
KEY_HEADING = "Key to the Costa Rican species of Saltagenes (males of S. modicus and S. pseudatrosomus are unknown)"
HEADINGS = [GENUS_HEADING, KEY_HEADING] + [f"{GENUS} {e} sp. nov." for e in SPECIES] + ["Discussion"]
RUNNING_HEAD = (r"^\d{2,3} · Zootaxa 5405 \(1\) © 2024 Magnolia Press$|^CLARIDGE$|"
                r"^Taxonomic review of Costa Rican Saltagenes$|^Zootaxa 5405 \(1\) © 2024 Magnolia Press · \d{2,3}$")
LABELS = ("Generic diagnsois", "Distribution and diversity", "Comments", "Diagnosis", "Description", "Female", "Male",
          "Color", "Head", "Mesosoma", "Metasoma", "Material examined", "Etymology")
BARE = ("Saltagenes Diller, 1995:",)

KEY_TITLE = KEY_HEADING
KEY_NOTES = "As published, the key has no couplet 3 (couplet 2 leads to 4). Figure numbers refer to the paper."
SP = "sp. nov."
KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Propodeum sloping without distinct dorsal and posterior faces (Figs 7D, 8D)", None,
     f"Saltagenes gauldi {SP}", "gauldi"),
    (101, "-", "Propodeum not sloping and with distinct dorsal and posterior faces (e.g., Figs 2D, 3D)", 2, None, None),
    (2, "2", "Propodeal carinae on dorsal face well developed (Figs 1D, 2D). Female flagellum with yellowish-white "
             "banding on flagellomeres 7–12 (Fig. 1A)", None, f"Saltagenes alboannulatus {SP}", "alboannulatus"),
    (201, "-", "Propodeal carinae on dorsal face obsolete (e.g., Figs 3D, 11E). Female flagellum either uniformly brown "
               "or dark brown, or at most with incomplete yellowish-white banding on flagellomeres 8–11 (e.g., Figs 3A, "
               "11A)", 4, None, None),
    (4, "4", "Primarily black with yellowish-white markings on mesosoma (Figs 3A, 10A)", 5, None, None),
    (401, "-", "Tricolored with black, yellowish-white and brownish-red areas (e.g., Figs 5A, 6A)", 6, None, None),
    (5, "5", "Propodeum long (Fig. 3D). Metasoma granulate and impunctate or with shallow punctation (Fig. 3E)", None,
     f"Saltagenes atrosomus {SP}", "atrosomus"),
    (501, "-", "Propodeum short (Fig. 10D). Metasoma smooth with shallow punctation (Fig. 10E.)", None,
     f"Saltagenes pseudatrosomus {SP}", "pseudatrosomus"),
    (6, "6", "Clypeus entirely yellowish-white in both males and females (Figs 11B, 12B). Female metasoma "
             "semi-amblypygous with short, stout ovipositor sheaths (Fig. 11G). Supra-antennal area smooth with only "
             "ventral 0.1 transversely rugulose and remainder finely, sparsely punctate", None,
     f"Saltagenes rotundiceps {SP}", "rotundiceps"),
    (601, "-", "Clypeus dark brown in females and in males either entirely dark brown or dark brown with ventral margin "
               "yellowish-white (Figs 5B, 6B, 9B). Female metasomal apex oxypygous with moderately long ovipositor "
               "sheaths (Figs 5G, 9G). Supra-antennal area rugulose or punctate-rugulose", 7, None, None),
    (7, "7", "Body length 7.4–7.5. Female flagellum uniformly brown to dark brown with at most flagelomeres 10–11 light "
             "brownish dorsomedially (Fig. 9A). Mesopeluron brownish-red with small yellowish-white mark at "
             "posteroventral corner", None, f"Saltagenes modicus {SP}", "modicus"),
    (701, "-", "Body length 5.5–5.8. Female flagellum brown with incomplete yellowish-white banding on flagellomeres "
               "8–11(Fig. 5A). Mesopleuron entirely brownish-red", None, f"Saltagenes escazuensis {SP}",
     "escazuensis"),
]


def cite(cur, table, record_id, src, role="primary"):
    """One record_sources row per record and source; an original description outranks 'primary'."""
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^urn:lsid|^Figs? \d", strict=True,
                                   bare=BARE)


def update_source(cur, apply):
    cur.execute(f"SELECT id, {', '.join(SOURCE)} FROM sources WHERE citation_key = ?", (SOURCE_KEY,))
    row = cur.fetchone()
    src, old = row[0], dict(zip(SOURCE, row[1:]))
    changed = {k: v for k, v in SOURCE.items() if old[k] != v}
    if changed:
        print(f"  source {SOURCE_KEY} ({src}): set {', '.join(changed)}")
        if apply:
            cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?",
                        list(changed.values()) + [src])
            _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                        "completed from the PDF in Zotero")
    return src


def complete_species(cur, ids, src, apply):
    for epithet, (catalog, locality, region, act, _) in SPECIES.items():
        sid, lsid = ids[epithet], f"urn:lsid:zoobank.org:act:{act}"
        old = cur.execute("SELECT type_institution, type_catalog_no, type_locality, zoobank_lsid FROM species "
                          "WHERE id = ?", (sid,)).fetchone()
        new = ("EMUS", catalog, locality, lsid)
        if old != new:
            print(f"  {epithet} ({sid}): holotype ♀ {catalog}, {locality}; ZooBank act")
            if apply:
                keys = ("type_institution", "type_catalog_no", "type_locality", "zoobank_lsid")
                cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                            "zoobank_lsid = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", new + (sid,))
                _log_change(cur, "species", sid, "update", dict(zip(keys, old)), dict(zip(keys, new)), src,
                            "holotype data from the paper")
        if not apply:
            continue
        cite(cur, "species", sid, src, OD_ROLE)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", region, None), ("depository",) + EMUS):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge 2024"))
                cite(cur, "species_type_data", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)


def correct_records(cur, ids, src, apply):
    for epithet, regions in UNSUPPORTED.items():
        for name in regions:
            row = cur.execute("SELECT d.id FROM distributions d JOIN regions r ON r.id = d.region_id "
                              "WHERE d.species_id = ? AND r.name = ?", (ids[epithet], name)).fetchone()
            if not row:
                continue
            others = cur.execute("SELECT count(*) FROM record_sources WHERE table_name = 'distributions' "
                                 "AND record_id = ? AND source_id <> ?", (row[0], src)).fetchone()[0]
            if others:
                print(f"  {epithet} {name}: not in the paper, but cited elsewhere too; drop only this citation")
                if apply:
                    cur.execute("DELETE FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                                "AND source_id = ?", (row[0], src))
                continue
            print(f"  {epithet} {name}: not in the paper; delete")
            if apply:
                cur.execute("DELETE FROM distributions WHERE id = ?", (row[0],))   # the trigger drops its citations
                _log_change(cur, "distributions", row[0], "delete", {"species_id": ids[epithet], "region": name},
                            None, src, "batch misattribution; not in the paper's material examined")
    for epithet, regions in MISSING.items():
        for name in regions:
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
            if cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                           (ids[epithet], rid)).fetchone():
                continue
            print(f"  {epithet} {name}: add")
            if apply:
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                            (ids[epithet], rid, src))
                cite(cur, "distributions", cur.lastrowid, src)


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    entries = [(None, GENUS, "Diller, 1995", found[GENUS_HEADING], "94-95")]
    entries += [(ids[e], f"{GENUS} {e}", "Claridge sp. nov.", found[f"{GENUS} {e} sp. nov."], v[4])
                for e, v in SPECIES.items()]
    for sid, name, author, body, pages in entries:
        kind = "species" if sid else "genus"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, pp. {pages}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, sid, name, author, body, src, pages, pdf_treatments.pdf_text(PDF, layout=True),
                         MODEL))


def add_key(cur, genus_id, ids, src, apply):
    if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, KEY_TITLE)).fetchone():
        return
    print(f"  add key ({len(KEY)} leads)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, 'Costa Rica', ?, ?)""",
                (src, KEY_TITLE, genus_id, len(KEY) // 2, KEY_NOTES))
    key_id = cur.lastrowid
    for order, (number, label, text, nxt, taxon, epithet) in enumerate(KEY):
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_species_id, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon, ids.get(epithet),
                     order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus"] + sorted(SPECIES), help="print one treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatments()[GENUS_HEADING if args.show == "genus" else f"{GENUS} {args.show} sp. nov."])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in SPECIES}
        src = update_source(cur, args.apply)
        complete_species(cur, ids, src, args.apply)
        correct_records(cur, ids, src, args.apply)
        add_treatments(cur, genus_id, ids, src, args.apply)
        add_key(cur, genus_id, ids, src, args.apply)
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
