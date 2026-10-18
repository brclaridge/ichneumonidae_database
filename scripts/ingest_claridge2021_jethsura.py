"""
Ingest Claridge 2021, Revision of the genus Jethsura (Zootaxa 5071: 223-241).

Read from the PDF in Zotero (item AHZ3VBZU).

The four new species and the records were already in (source Claridge2021,
from the 2026-03-14 batch), without type data, treatments or the key. This
gives the new species their holotypes (all female; IAVH for the Colombian
species, CNCI for rubricauda), ZooBank acts, type data and treatments; adds
the genus and J. pyriformis treatments and the key; and completes the source.
Jethsura sp. X stays an unlinked key lead.

The batch's Boyacá record for gonawindua rests on the one non-type male from
SFF Iguaque, which the paper calls suspect and leaves off the map; it is left
as it is and flagged. J. pyriformis's records come from a supplementary file
and are not changed.

No figures: the paper is not on Zenodo.

Kept as published: "J. gondawindua" in the abstract; the gonawindua holotype's
"10°48;N" and "IVAH"; the euthenia male measurements identical to the
female's; "sepentinus" in the serpentina etymology.

    python3 scripts/ingest_claridge2021_jethsura.py --dry-run
    python3 scripts/ingest_claridge2021_jethsura.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/HBFWB2UR")
SOURCE_KEY = "Claridge2021"
SOURCE = dict(authors="Claridge, Brandon", volume="5071(2)", zotero_key="AHZ3VBZU")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Jethsura"
IAVH = ("Clb_vdl_iah", "Instituto Alexander von Humbolt, Villa de Leyva, Colombia.")
CNCI = ("Cnd_otw_cnc", "Canadian National Collections, Agriculture & Agri-Food Canada, Ottawa, Ontario, K1A 0C6, "
                       "Canada.")

# epithet -> (institution, type locality, type-data region, depository, ZooBank act, pages)
NEW = {
    "euthenia": ("IAVH", "SFF Iguaque, Cabaña Mamarramos, Boyacá, Colombia, 2855 m", "Colombia-Boyacá", IAVH,
                 "66A98690-15A1-4345-8144-4FC0E8E24747", "224-227"),
    "gonawindua": ("IAVH", "PNN Santa Marta, El Ramo, Magdalena, Colombia, 2500 m", "Colombia-Magdalena", IAVH,
                   "0AB93066-4A28-45B8-A593-E272FE2A3168", "227-230"),
    "rubricauda": ("CNCI", "10 mi W El Salto, Durango, Mexico, 9000 ft", "Mexico-Durango", CNCI,
                   "82464EA0-0266-49CA-89F5-07BB00DC0182", "233-235"),
    "serpentina": ("IAVH", "SFF Iguaque, Lagunillas, Boyacá, Colombia, 3380 m", "Colombia-Boyacá", IAVH,
                   "8007935D-B445-499E-93D2-888B5EAE9AF5", "235-237"),
}
GENUS_HEADING = "Jethsura Cameron, 1902"
PYRIFORMIS_HEADING = "Jethsura pyriformis (Provancher)"
HEADINGS = [GENUS_HEADING, "Key to species of Jethsura", "Jethsura euthenia sp. nov.", "Jethsura gonawindua sp. nov.",
            PYRIFORMIS_HEADING, "Jethsura rubricauda sp. nov.", "Jethsura serpentina sp. nov.", "Jethsura sp. X"]
RUNNING_HEAD = (r"^\d{3} · Zootaxa 5071 \(2\) © 2021 Magnolia Press$|^CLARIDGE$|^Revision of the genus Jethsura Cameron$|"
                r"^Zootaxa 5071 \(2\) © 2021 Magnolia Press · \d{3}$")
LABELS = ("Generic diagnosis", "Diagnosis", "Description", "Color", "Head", "Mesosoma", "Metasoma", "Male",
          "Material examined", "Paratypes", "Non-type material", "Distribution", "Etymology", "Comments")
BARE = ("Jethsura Cameron, 1902:", "Ischnus pyriformis", "Jethsura ferruginea")

KEY_TITLE = "Key to species of Jethsura"
KEY_NOTES = "Jethsura sp. X is undescribed. Figure numbers refer to the paper."
SP = "sp. nov."
KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Body primarily brownish-red (Fig. 5A, 6A). Female flagellum with yellowish-white banding from "
             "flagellomeres 7/8–12/13 (Fig. 5A). Dorsal face of propodeum with carinae distinct (Fig. 5E)", None,
     "J. pyriformis", "pyriformis"),
    (101, "-", "Primarily black with at least head and mesosoma black (e.g. Figs 1A, 7A). Female flagellum black and "
               "without yellowish-white banding (e.g. Figs 1A, 7A). Dorsal face of propodeum with carinae obsolete "
               "(e.g. Figs 1E, 7E)", 2, None, None),
    (2, "2", "Head and mesosoma black with metasoma primarily brownish-red (Figs 7A, 8A). Gastrocoelus and thyridium of "
             "T2 subobsolete (Fig. 7F)", None, f"J. rubricauda {SP}", "rubricauda"),
    (201, "-", "Head, mesosoma, and metasoma black (e.g. Figs 1A, 9A). Gastrocoelus and thyridium of T2 well-developed "
               "(e.g. Figs 1E, 9F)", 3, None, None),
    (3, "3", "Body elongate and strongly laterally flattened (Figs 9A, 10A). Mandible broad (Fig. 9D)", 4, None, None),
    (301, "-", "Body of normal length, not strongly laterally flattened (e.g. Figs 1A, 2A). Mandible moderately wide "
               "(Fig. 1D) or slightly narrowed (Fig. 3D)", 5, None, None),
    (4, "4", "Mesopleuron smooth with a few coarse punctures (Fig. 9B)", None, f"J. serpentina {SP}", "serpentina"),
    (401, "-", "Ventral 0.6 of mesopleuron longitudinally rugulose, dorsal 0.4 smooth and coarsely punctate (Fig. 10B)",
     None, "Jethsura species X.", None),
    (5, "5", "Mandible black with dark reddish apex (Figs 1D, 2C). Clypeus and supraclypeal area slightly convex in "
             "profile (Fig. 1B). In female, head slightly tapering ventrally (Fig. 1C)", None, f"J. euthenia {SP}",
     "euthenia"),
    (501, "-", "Mandible brown to light brown with dark brown apex (Figs 3D, 4C). Clypeus and supraclypeal area nearly "
               "flat in profile (Fig. 3B). In female, head nearly quadrate (Fig. 3C)", None, f"J. gonawindua {SP}",
     "gonawindua"),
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
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs?\.? \d|^urn:lsid", strict=True,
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


def complete_new(cur, ids, src, apply):
    for epithet, (inst, locality, region, depository, act, _) in NEW.items():
        sid, lsid = ids[epithet], f"urn:lsid:zoobank.org:act:{act}"
        old = cur.execute("SELECT type_institution, type_locality, zoobank_lsid FROM species WHERE id = ?",
                          (sid,)).fetchone()
        new = (inst, locality, lsid)
        if old != new:
            print(f"  {epithet} ({sid}): holotype ♀ {inst}, {locality}; ZooBank act")
            if apply:
                keys = ("type_institution", "type_locality", "zoobank_lsid")
                cur.execute("UPDATE species SET type_institution = ?, type_locality = ?, zoobank_lsid = ?, "
                            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", new + (sid,))
                _log_change(cur, "species", sid, "update", dict(zip(keys, old)), dict(zip(keys, new)), src,
                            "holotype data from the paper")
        if not apply:
            continue
        cite(cur, "species", sid, src, OD_ROLE)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", region, None), ("depository",) + depository):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge 2021"))
                cite(cur, "species_type_data", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    entries = [(None, GENUS, "Cameron, 1902", found[GENUS_HEADING], "224"),
               (ids["pyriformis"], f"{GENUS} pyriformis", "(Provancher)", found[PYRIFORMIS_HEADING], "230-232")]
    entries += [(ids[e], f"{GENUS} {e}", "Claridge sp. nov.", found[f"{GENUS} {e} sp. nov."], v[5])
                for e, v in NEW.items()]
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
            if sid:
                cite(cur, "species", sid, src)


def add_key(cur, genus_id, ids, src, apply):
    if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, KEY_TITLE)).fetchone():
        return
    print(f"  add key ({len(KEY)} leads)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, 'World', ?, ?)""",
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
    g.add_argument("--show", choices=["genus", "pyriformis"] + sorted(NEW), help="print one treatment and exit")
    args = ap.parse_args()

    if args.show:
        heading = {"genus": GENUS_HEADING, "pyriformis": PYRIFORMIS_HEADING}.get(args.show,
                                                                               f"{GENUS} {args.show} sp. nov.")
        print(treatments()[heading])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in list(NEW) + ["pyriformis"]}
        src = update_source(cur, args.apply)
        complete_new(cur, ids, src, args.apply)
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
