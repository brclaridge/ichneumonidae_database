"""
Ingest Herrera-Flórez 2018, three new Grotea from Colombia (Zootaxa 4444: 195-200), from Plazi.

Zotero lists the PDF (item H2GPMXDX) but the file was never synced to disk,
so the treatments are read from Plazi TreatmentBank (GBIF dataset
b3a5be9b-c6f9-46c2-9393-fa3b7be6e896, CC0):

  G. llanera          holotype female, ICN; PNN La Macarena, Meta
  G. santandereana    holotype female, ICN; Gambita, Santander
                      (paratype Pamplona, Norte de Santander)
  G. cundinamarquesa  holotype female, UNAB; Silvania, Cundinamarca

Plazi did not capture the paper's key to the Colombian species, so it is not
added. Two Ecuadorian females of G. villosissima are mentioned only as a
personal communication, without specimen data, and are not added as a record.

Run add_missing_regions.py --apply first for the Colombian departments.

    python3 scripts/ingest_herreraflorez2018_grotea.py --dry-run
    python3 scripts/ingest_herreraflorez2018_grotea.py --apply
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import plazi_treatments
from plazi_treatments import fetch, plazi_text

PAPER = dict(citation_key="HerreraFlorez2018_grotea", authors="Herrera-Flórez, Andrés Fabián", year=2018,
             title="Three new species of Grotea Cresson (Hymenoptera: Ichneumonidae: Labeninae) from Colombia",
             journal="Zootaxa", volume="4444(2)", pages="195-200", doi="10.11646/zootaxa.4444.2.8",
             zotero_key="H2GPMXDX",
             notes="Treatments read from Plazi TreatmentBank (GBIF dataset b3a5be9b-c6f9-46c2-9393-fa3b7be6e896); "
                   "the PDF in Zotero is not on disk.")
MODEL = "claude-opus-5-5 (Plazi TreatmentBank xhtml, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Grotea"
AUTHOR = "Herrera-Flórez"
ICN = ("Clb_bgt_icn", "Insect Collection, Instituto de Ciencias Naturales, Universidad Nacional de Colombia, Bogotá, "
                      "Colombia.")
UNAB = ("Clb_bgt_unab", "Museo entomologico, Facultad de Agronomia, Universidad Nacional de Colombia, Bogotá, "
                        "Colombia.")

# epithet -> (Plazi treatment, institution, type locality, type-data locality, depository, regions)
SPECIES = {
    "llanera": ("03B8704DFFE0FFED1FC1FE9A9894A9B5", "ICN", "PNN La Macarena, Sector La Curía, 450 m, Meta, Colombia",
                "Colombia-Meta", ICN, ["Colombia", "Colombia-Meta"]),
    "santandereana": ("03B8704DFFE3FFEE1FC1FF699DFFA8DB", "ICN",
                      "Vereda Cuevas, Gambita, 2400 m, Santander, Colombia", "Colombia-Santander", ICN,
                      ["Colombia", "Colombia-Santander", "Colombia-Norte de Santander"]),
    "cundinamarquesa": ("03B8704DFFE3FFE91FC1F9129DCCAC5B", "UNAB", "Silvania, 1470 m, Cundinamarca, Colombia",
                        "Colombia-Cundinamarca", UNAB, ["Colombia", "Colombia-Cundinamarca"]),
}
LABELS = ("Material examined", "Paratype", "Diagnosis", "Description", "Head", "Mesosoma", "Metasoma", "Coloration",
          "Remarks", "Etymology")
# The two plate captions sit inside cundinamarquesa's description on Plazi.
DROP = (r"PLATE 1 FIGURES 1–8\..*?(?= Metasoma\.)",)


def treatment(uuid):
    return plazi_treatments.to_markdown(plazi_text(fetch(uuid)), LABELS, DROP)


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def ensure_source(cur, subfamily_id, apply):
    row = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (PAPER["doi"],)).fetchone()
    if row:
        return row[0]
    print(f"  add source {PAPER['citation_key']}")
    if not apply:
        return None
    cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, zotero_key,
                                        notes)
                   VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi, :zotero_key,
                           :notes)""", PAPER)
    src = cur.lastrowid
    _log_change(cur, "sources", src, "insert", None, {"citation_key": PAPER["citation_key"]}, src, "from Plazi")
    cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                (src, subfamily_id))
    return src


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=sorted(SPECIES), help="print one cleaned treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatment(SPECIES[args.show][0]))
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus IS NULL",
                                             (GENUS,)).fetchone()
        src = ensure_source(cur, subfamily_id, args.apply)
        for epithet, (uuid, inst, locality, td_locality, depository, regions) in SPECIES.items():
            if cur.execute("SELECT 1 FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, epithet)).fetchone():
                continue
            page = fetch(uuid)
            time.sleep(0.5)
            body = plazi_treatments.to_markdown(plazi_text(page), LABELS, DROP)
            print(f"  add {GENUS} {epithet} {AUTHOR}, 2018  holotype ♀ {inst}, {locality}")
            print(f"    regions {', '.join(regions)}; treatment {len(body)} chars")
            if not args.apply:
                continue
            cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id, type_institution,
                                                type_locality)
                           VALUES (?, ?, ?, 2018, 'valid', ?, ?, ?)""",
                        (genus_id, epithet, AUTHOR, src, inst, locality))
            sid = cur.lastrowid
            _log_change(cur, "species", sid, "insert", None,
                        {"genus_id": genus_id, "epithet": epithet, "author": AUTHOR, "year": 2018}, src, "sp. nov.")
            cite(cur, "species", sid, src, OD_ROLE)
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", td_locality, None), ("depository",) + depository):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Herrera-Flórez 2018"))
                cite(cur, "species_type_data", cur.lastrowid, src)
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)
            for name in regions:
                rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                            (sid, rid, src))
                cite(cur, "distributions", cur.lastrowid, src)
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, 'Herrera-Flórez sp. n.', ?, ?, NULL, ?, ?)""",
                        (genus_id, sid, f"{GENUS} {epithet}", body, src, plazi_text(page), MODEL))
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
