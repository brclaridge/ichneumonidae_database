"""
Ingest Khalaim & Ruíz-Cancino 2020, Mexican Tersilochinae with five new species (ZooKeys 974: 1-21).

Read from the PDF in Zotero (item HL3R5TT7); the paper is CC BY 4.0.

The five new species were already in (with no year), with the Pensoft
scraper's partial treatments, figures and two keys. This:
  * completes the source (second author) and gives the species their year,
    holotypes, ZooBank acts, type data and combinations;
  * corrects their records against the material examined: M. whartoni gains
    Mexico (Chiapas, its holotype), St. covida gains the Mexican states and the
    Guatemalan department of its type series;
  * adds Gelanes contrerasi (Khalaim & Ruíz-Cancino, 2019), comb. nov. from
    Probles: the 2019 paper that described it is not in ichdb, so it is added
    from this paper's citation of the holotype;
  * adds full genus and species treatments, deleting the partial Pensoft ones;
  * links the Meggoleus key's leads, which the scraper left unlinked.

Kept as published: St. covida's distribution leaves out Morelos, though a
paratype is from there (the record is added from the material); "my friend" in
the belovi etymology of a two-author paper; "occipital carica".

    python3 scripts/ingest_khalaim2020_tersilochinae.py --dry-run
    python3 scripts/ingest_khalaim2020_tersilochinae.py --apply
"""

import argparse
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/7U2FCLR5")
SOURCE_KEY = "Khalaim2020"
SOURCE = dict(authors="Khalaim, Andrey I.; Ruíz-Cancino, Enrique", zotero_key="HL3R5TT7")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
UNAM = ("Mxc_mxc_unam", "Universidad Nacional Autonoma de Mexico, Mexico City, Mexico.")
TAMU = ("Usa_cls_tamu", "Department of Entomology, Texas A & M University, College Station, Texas, U.S.A.")
UAT = ("Mxc_cdv_uat", "Universidad Autónoma de Tamaulipas, Ciudad Victoria, Tamaulipas, Mexico.")

# (genus, epithet) -> (institution, type locality, type-data region, depository, ZooBank act, records)
NEW = {
    ("Meggoleus", "hidalgoensis"): ("UNAM", "Huasca de Ocampo, Rancho Santa Elena, Hueyapan River, Hidalgo, Mexico, "
                                            "2330–2535 m", "Mexico-Hidalgo", UNAM,
                                    "1C8E9237-B9EC-47D4-9897-774F77C429B6",
                                    ["Mexico", "Mexico-Tamaulipas", "Mexico-Hidalgo", "Mexico-Morelos",
                                     "Mexico-Veracruz", "Mexico-Oaxaca"]),
    ("Meggoleus", "whartoni"): ("TAMU", "Chiapas, Mexico", "Mexico-Chiapas", TAMU,
                                "489674A1-97D4-47FB-95D7-98CD4C7601F9", ["Mexico", "Mexico-Chiapas", "Panama"]),
    ("Phradis", "belovi"): ("TAMU", "3 mi. south Pacheco, Nuevo León, Mexico", "Mexico-Nuevo León", TAMU,
                            "08038E88-9796-418C-9758-111496BA7E0A", ["Mexico", "Mexico-Nuevo León"]),
    ("Stethantyx", "covida"): ("UAT", "6 km NE of Miquihuana, Tamaulipas, Mexico, 2200–2600 m", "Mexico-Tamaulipas",
                               UAT, "FCCA3517-3788-403B-9FC9-4ED17AF839EF",
                               ["Mexico", "Mexico-Tamaulipas", "Mexico-Hidalgo", "Mexico-Tlaxcala", "Mexico-Mexico",
                                "Mexico-Morelos", "Mexico-Guerrero", "Mexico-Oaxaca", "Guatemala",
                                "Guatemala-Sacatepéquez"]),
    ("Stethantyx", "oaxacana"): ("UNAM", "Santiago Comaltepec, Oaxaca, Mexico, 2332 m", "Mexico-Oaxaca", UNAM,
                                 "56BC0231-F72C-4D74-B9AC-DBBEC699674D", ["Mexico", "Mexico-Oaxaca"]),
}
CONTRERASI = dict(epithet="contrerasi", author="Khalaim & Ruíz-Cancino", year=2019, original_genus="Probles",
                  type_institution="UNAM",
                  type_locality="Huasca de Ocampo, Rancho Santa Elena, Hueyapan River, Hidalgo, Mexico, 2330–2535 m")

GENERA = {"Genus Gelanes Horstmann, 1981": ("Gelanes", "Horstmann, 1981", "3"),
          "Genus Meggoleus Townes, 1971": ("Meggoleus", "Townes, 1971", "3-4"),
          "Genus Phradis Förster, 1869": ("Phradis", "Förster, 1869", "9-10"),
          "Genus Stethantyx Townes, 1971": ("Stethantyx", "Townes, 1971", "13")}
SPECIES = {  # heading -> (genus, epithet, author_raw, pages)
    "Gelanes contrerasi (Khalaim & Ruíz-Cancino, 2019), comb. nov.": ("Gelanes", "contrerasi",
                                                                      "(Khalaim & Ruíz-Cancino, 2019), comb. nov.",
                                                                      "3"),
    "Meggoleus hidalgoensis Khalaim & Ruíz-Cancino, sp. nov.": ("Meggoleus", "hidalgoensis",
                                                                "Khalaim & Ruíz-Cancino, sp. nov.", "4-7"),
    "Meggoleus whartoni Khalaim, sp. nov.": ("Meggoleus", "whartoni", "Khalaim, sp. nov.", "7-9"),
    "Phradis belovi Khalaim, sp. nov.": ("Phradis", "belovi", "Khalaim, sp. nov.", "10-13"),
    "Stethantyx covida Khalaim & Ruíz-Cancino, sp. nov.": ("Stethantyx", "covida", "Khalaim & Ruíz-Cancino, sp. nov.",
                                                           "13-17"),
    "Stethantyx oaxacana Khalaim & Ruíz-Cancino, sp. nov.": ("Stethantyx", "oaxacana",
                                                             "Khalaim & Ruíz-Cancino, sp. nov.", "17-19"),
}
END_MARKERS = ["Key to species of Meggoleus (partial)", "Key to species of Phradis occurring in Mexico",
               "Acknowledgements"]
HEADINGS = list(GENERA) + list(SPECIES) + END_MARKERS
RUNNING_HEAD = (r"^Andrey I\. Khalaim & Enrique Ruíz-Cancino / ZooKeys 974: 1–21 \(2020\)$|"
                r"^Contribution to taxonomy of Mexican Tersilochinae$|^\d{1,2}$")
LABELS = ("Type species", "Remarks", "Differential diagnosis", "Description", "Male", "Variation", "Etymology",
          "Material examined", "Paratypes", "Distribution")
BARE = ("Probles (Euporizon) contrerasi",)


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def genus_id(cur, name):
    return cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (name,)).fetchone()[0]


def species_id(cur, genus, epithet):
    row = cur.execute("SELECT s.id FROM species s WHERE s.genus_id = ? AND s.epithet = ?",
                      (genus_id(cur, genus), epithet)).fetchone()
    return row[0] if row else None


@functools.cache
def layout_text():
    return pdf_treatments.pdf_text(PDF, layout=True)


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^http://zoobank|^Figures? \d",
                                   strict=True, bare=BARE, caption=r"Figures? \d+[–-]?\d*\.")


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


def add_records(cur, sid, regions, src, apply):
    added = []
    for name in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
        row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid)).fetchone()
        if row:
            if apply:
                cite(cur, "distributions", row[0], src)
            continue
        added.append(name)
        if apply:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, rid, src))
            cite(cur, "distributions", cur.lastrowid, src)
    return added


def type_data(cur, sid, region, depository, note, src):
    if cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
        return
    for category, value, detail in (("status", "holotype", None), ("sex", "female", None), ("locality", region, None),
                                    ("depository",) + depository):
        cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) VALUES (?, ?, ?, ?, ?)",
                    (sid, category, value, detail, note))
        cite(cur, "species_type_data", cur.lastrowid, src)


def combination(cur, sid, genus, note, src):
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ?",
                       (sid, genus)).fetchone():
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (sid, genus, note))
        cite(cur, "species_combinations", cur.lastrowid, src)


def complete_new(cur, src, apply):
    for (genus, epithet), (inst, locality, region, depository, act, regions) in NEW.items():
        sid, lsid = species_id(cur, genus, epithet), f"urn:lsid:zoobank.org:act:{act}"
        old = cur.execute("SELECT year, type_institution, type_locality, zoobank_lsid FROM species WHERE id = ?",
                          (sid,)).fetchone()
        new = (2020, inst, locality, lsid)
        if old != new:
            print(f"  {genus} {epithet} ({sid}): year 2020; holotype ♀ {inst}, {locality}; ZooBank act")
            if apply:
                keys = ("year", "type_institution", "type_locality", "zoobank_lsid")
                cur.execute("UPDATE species SET year = ?, type_institution = ?, type_locality = ?, zoobank_lsid = ?, "
                            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", new + (sid,))
                _log_change(cur, "species", sid, "update", dict(zip(keys, old)), dict(zip(keys, new)), src,
                            "year and holotype data from the paper")
        added = add_records(cur, sid, regions, src, apply)
        if added:
            print(f"    add records: {', '.join(added)}")
        if apply:
            cite(cur, "species", sid, src, OD_ROLE)
            type_data(cur, sid, region, depository, "Khalaim & Ruíz-Cancino 2020", src)
            combination(cur, sid, genus, COMBINATION_NOTE, src)


def add_contrerasi(cur, src, apply):
    gid = genus_id(cur, "Gelanes")
    sid = species_id(cur, "Gelanes", "contrerasi")
    if not sid:
        print("  add Gelanes contrerasi (Khalaim & Ruíz-Cancino, 2019), comb. nov. from Probles; holotype ♀ UNAM, "
              "Hidalgo")
        if not apply:
            return
        cur.execute("""INSERT INTO species (genus_id, epithet, author, year, original_genus, status, source_id,
                                            type_institution, type_locality)
                       VALUES (?, ?, ?, ?, ?, 'valid', ?, ?, ?)""",
                    (gid, CONTRERASI["epithet"], CONTRERASI["author"], CONTRERASI["year"],
                     CONTRERASI["original_genus"], src, CONTRERASI["type_institution"], CONTRERASI["type_locality"]))
        sid = cur.lastrowid
        _log_change(cur, "species", sid, "insert", None, CONTRERASI, src,
                    "comb. nov.; described in Probles by Khalaim & Ruíz-Cancino 2019 (not in ichdb)")
        _record_taxonomic_change(cur, src, "move_species", "species", "Probles contrerasi",
                                 {"species_id": sid, "epithet": "contrerasi", "old_genus_name": "Probles",
                                  "new_genus_id": gid, "new_genus_name": "Gelanes"}, "comb. nov.")
    if not apply:
        return
    cite(cur, "species", sid, src)
    type_data(cur, sid, "Mexico-Hidalgo", UNAM, "Khalaim & Ruíz-Cancino 2019, cited in Khalaim & Ruíz-Cancino 2020",
              src)
    combination(cur, sid, "Gelanes", COMBINATION_NOTE, src)
    combination(cur, sid, "Probles", "original combination, as Probles (Euporizon)", src)
    add_records(cur, sid, ["Mexico", "Mexico-Hidalgo"], src, apply)


def add_treatments(cur, src, apply):
    found = treatments()
    entries = [(genus_id(cur, g), None, g, author, found[h], pp) for h, (g, author, pp) in GENERA.items()]
    for h, (g, e, author, pp) in SPECIES.items():
        entries.append((genus_id(cur, g), species_id(cur, g, e), f"{g} {e}", author, found[h], pp))
    for gid, sid, name, author, body, pp in entries:
        kind = "genus" if name.count(" ") == 0 else "species"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, pp. {pp}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, gid, sid, name, author, body, src, pp, layout_text(), MODEL))


def drop_pensoft_treatments(cur, src, apply):
    rows = cur.execute("""SELECT pt.id, pt.genus_name, pt.species_epithet FROM pensoft_treatments pt
                          JOIN pensoft_articles pa ON pa.id = pt.pensoft_article_id WHERE pa.source_id = ?""",
                       (src,)).fetchall()
    if rows:
        print(f"  delete {len(rows)} partial Pensoft treatments")
    if not apply:
        return
    for row_id, genus, epithet in rows:
        cur.execute("DELETE FROM pensoft_treatments WHERE id = ?", (row_id,))
        _log_change(cur, "pensoft_treatments", row_id, "delete", {"taxon": f"{genus} {epithet or ''}".strip()},
                    None, src, "partial; superseded by the full monograph treatment")


def link_key_leads(cur, src, apply):
    rows = cur.execute("""SELECT kc.id, kc.result_taxon_name FROM key_couplets kc
                          JOIN identification_keys k ON k.id = kc.key_id
                          WHERE k.source_id = ? AND kc.result_type = 'taxon' AND kc.result_species_id IS NULL""",
                       (src,)).fetchall()
    for lead_id, taxon in rows:
        epithet = taxon.split()[1]
        sid = species_id(cur, "Meggoleus", epithet) or species_id(cur, "Phradis", epithet)
        if not sid:
            continue
        print(f"  key lead '{taxon}' -> species {sid}")
        if apply:
            cur.execute("UPDATE key_couplets SET result_species_id = ? WHERE id = ?", (sid, lead_id))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", metavar="HEADING_WORD", help="print the treatment whose heading contains this word")
    args = ap.parse_args()

    if args.show:
        found = treatments()
        print(found[next(h for h in list(GENERA) + list(SPECIES) if args.show in h)])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        src = update_source(cur, args.apply)
        complete_new(cur, src, args.apply)
        add_contrerasi(cur, src, args.apply)
        add_treatments(cur, src, args.apply)
        drop_pensoft_treatments(cur, src, args.apply)
        link_key_leads(cur, src, args.apply)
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
