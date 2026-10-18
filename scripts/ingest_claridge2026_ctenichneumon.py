"""
Ingest Claridge 2026, two new Ctenichneumon from southern Arizona (Insecta Mundi 1193: 1-6).

Read from the PDF in Zotero (item TTZ58G3W). Both species, C. elaiodes and
C. hesperis, were already in from a ZooBank import (source Claridge2026, no
DOI, no type data or records). This completes that source row and gives each
species its holotype (female, EMUS, Huachuca Mountains, Cochise Co.), the
Arizona record and its treatment.

The PDF's text layer drops ligatures: "flagellomere" reads "fagellomere",
"Thomson" reads "Tomson", "differs" reads "difers". Every damaged word in the
paper was listed by checking ligature repairs against a dictionary, and the
repairs are applied from LIGATURE_FIXES below. "few" and "four" are genuine.

    python3 scripts/ingest_claridge2026_ctenichneumon.py --dry-run
    python3 scripts/ingest_claridge2026_ctenichneumon.py --apply
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/C77ZH4F6")
SOURCE_KEY = "Claridge2026"
SOURCE = dict(authors="Claridge, Brandon R.", year=2026,
              title="Description of two new Ctenichneumon Thomson species from southern Arizona, USA "
                    "(Hymenoptera: Ichneumonidae: Ichneumoninae: Ichneumonini)",
              journal="Insecta Mundi", volume="1193", pages="1-6", doi="10.64338/im.1193.h56jd",
              zotero_key="TTZ58G3W")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"

GENUS = "Ctenichneumon"
DEPOSITORY = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
REGIONS = ["U.S.A.", "U.S.A.-Arizona"]
# epithet -> (catalog number, type locality, treatment pages)
SPECIES = {
    "elaiodes": ("EMUSENT00007951", "Huachuca Mtns, 0.8 rd mi SW Reef, Cochise Co., Arizona, USA", "2-3"),
    "hesperis": ("EMUSENT00007784", "Huachuca Mtns, 0.8 rd mi SW Reef, Cochise Co., Arizona, USA", "4-5"),
}

HEADINGS = ["Ctenichneumon elaiodes Claridge, new species", "Ctenichneumon hesperis Claridge, new species",
            "Discussion"]
RUNNING_HEAD = r"^Claridge · Two new species of Ichneumonidae|^Insecta Mundi 1193 · \d+$"
LABELS = ("Diagnosis", "Description", "Color", "Male", "Material examined", "Distribution", "Biology", "Etymology")
LIGATURE_FIXES = {
    "Te": "The", "Teir": "Their", "Tere": "There", "Tese": "These", "Tis": "This", "Tomson": "Thomson",
    "Tough": "Though", "afer": "after", "confuent": "confluent", "diferences": "differences",
    "diferentiated": "differentiated", "difers": "differs", "efort": "effort", "fagellomere": "flagellomere",
    "fagellomeres": "flagellomeres", "fagellum": "flagellum", "fash": "flash", "fattened": "flattened",
    "feld": "field", "fgures": "figures", "fliform": "filiform", "fnd": "find", "fne": "fine", "fnely": "finely",
    "frst": "first", "identifcation": "identification", "identifed": "identified",
    "magnifcation": "magnification", "ofen": "often", "signifcantly": "significantly",
}


def fix_ligatures(text):
    return re.sub(r"[A-Za-z]+", lambda m: LIGATURE_FIXES.get(m.group(0), m.group(0)), text)


def treatments():
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs?\.? \d")
    return {h.split()[1]: fix_ligatures(md) for h, md in found.items() if h != "Discussion"}


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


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


def complete_species(cur, genus_id, src, texts, apply):
    for epithet, (catalog, locality, pages) in SPECIES.items():
        sid, inst, cat, loc = cur.execute("SELECT id, type_institution, type_catalog_no, type_locality FROM species "
                                          "WHERE genus_id = ? AND epithet = ?", (genus_id, epithet)).fetchone()
        new = {"type_institution": DEPOSITORY[0], "type_catalog_no": catalog, "type_locality": locality}
        old = {"type_institution": inst, "type_catalog_no": cat, "type_locality": loc}
        changed = {k: v for k, v in new.items() if old[k] != v}
        if changed:
            print(f"  {epithet} ({sid}): holotype ♀ {DEPOSITORY[0]} {catalog}, {locality}")
            if apply:
                cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", (DEPOSITORY[0], catalog, locality, sid))
                _log_change(cur, "species", sid, "update", {k: old[k] for k in changed}, changed, src,
                            "holotype data from the paper")
        if not apply:
            if not cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_name_raw = ?",
                               (src, f"{GENUS} {epithet}")).fetchone():
                print(f"    regions {', '.join(REGIONS)}; treatment {len(texts[epithet])} chars, pp. {pages}")
            continue
        cite(cur, "species", sid, src, OD_ROLE)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", "U.S.A.-Arizona", None), ("depository",) + DEPOSITORY):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge 2026"))
                cite(cur, "species_type_data", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)
        for name in REGIONS:
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
            if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                               (sid, rid)).fetchone():
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                            (sid, rid, src))
                cite(cur, "distributions", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_name_raw = ?",
                           (src, f"{GENUS} {epithet}")).fetchone():
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, 'Claridge, new species', ?, ?, ?, ?, ?)""",
                        (genus_id, sid, f"{GENUS} {epithet}", texts[epithet], src, pages,
                         pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=sorted(SPECIES), help="print one extracted treatment and exit")
    args = ap.parse_args()

    texts = treatments()
    if args.show:
        print(texts[args.show])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus IS NULL",
                                             (GENUS,)).fetchone()
        src = update_source(cur, args.apply)
        if args.apply:
            cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                        "VALUES (?, ?, 'auto')", (src, subfamily_id))
        complete_species(cur, genus_id, src, texts, args.apply)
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
