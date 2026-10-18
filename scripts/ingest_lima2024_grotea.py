"""
Ingest Lima & Kumagai 2024, two new Grotea from Brazil (Zootaxa 5403: 104-114).

Read from the PDF in Zotero (item V9SDZF65).

  * Grotea claudiae Kumagai and G. fernandoi Lima, spp. nov., holotypes female
    in CCT-UFMG (Pará: Carajás; Minas Gerais: Mariana).
  * First Minas Gerais records of G. delicator and G. paulista.
  * Key to the Brazilian species.
  * G. amazonensis Herrera-Flórez, 2019 is a nomen nudum: Herrera-Flórez &
    Penteado-Dias (2019) used it in their abstract and key for G. manausi.

The four species of Herrera-Flórez & Penteado-Dias 2019 (goianiense, manausi,
paulista, surinamese) were not in the database, and that paper is not in
Zotero. They are added as this paper cites them, with the 2019 paper entered
from its reference list as their original description; their type data and
records wait for the 2019 paper itself. The nomen nudum goes in manausi's
notes and in the genus treatment.

Two existing Grotea rows are also corrected: the Ramello et al. 2025 species
was stored with epithet "grotea coca", and ambarosa's author held a citation
string instead of "Sandoval & Santos".

    python3 scripts/ingest_lima2024_grotea.py --dry-run
    python3 scripts/ingest_lima2024_grotea.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/6DP94Q47")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Grotea"

PAPER = dict(citation_key="Lima2024_grotea", authors="Lima, Alessandro Rodrigues; Kumagai, Alice Fumi", year=2024,
             title="Two new species of Grotea Cresson (Hymenoptera, Ichneumonidae, Labeninae) from Brazil",
             journal="Zootaxa", volume="5403(1)", pages="104-114", doi="10.11646/zootaxa.5403.1.7",
             zotero_key="V9SDZF65", notes=None)
HERRERA2019 = dict(citation_key="HerreraFlorez2019_grotea", authors="Herrera-Flórez, A.F.; Penteado-Dias, A.",
                   year=2019, title="New species of Grotea Cresson (Hymenoptera: Ichneumonidae: Labeninae) from "
                                    "Brazil and Suriname",
                   journal="Zootaxa", volume="4613(1)", pages="53-70", doi="10.11646/zootaxa.4613.1.2",
                   zotero_key=None,
                   notes="Entered from the reference list of Lima & Kumagai 2024 (10.11646/zootaxa.5403.1.7); "
                         "not seen.")

DEPOSITORY = ("Bzl_blh_ufmg", "Coleção Entomológica do Centro de Coleções Taxonômicas, Universidade Federal de Minas "
                          "Gerais, Belo Horizonte, Brazil.")
# epithet -> (author, catalog no, type locality, type-data locality, regions)
NEW_SPECIES = {
    "claudiae": ("Kumagai", "CCT-UFMG-IHY-2204329", "FLONA Carajás, Parauapebas, Pará, Brazil", "Brazil-Pará",
                 ["Brazil", "Brazil-Pará"]),
    "fernandoi": ("Lima", "CCT-UFMG-IHY-2202827", "Mariana, Minas Gerais, Brazil", "Brazil-Minas Gerais",
                  ["Brazil", "Brazil-Minas Gerais"]),
}
HERRERA_SPECIES = ["goianiense", "manausi", "paulista", "surinamese"]
HERRERA_AUTHOR = "Herrera-Flórez"   # as Lima & Kumagai cite them
MANAUSI_NOTE = ("G. amazonensis, used for this species in the abstract and key of Herrera-Flórez & Penteado-Dias "
                "2019, is a nomen nudum (Lima & Kumagai 2024).")
NEW_RECORDS = {"delicator": ["Brazil-Minas Gerais"], "paulista": ["Brazil", "Brazil-Minas Gerais"]}
CORRECTIONS = [  # (current epithet, column, old value, new value)
    ("grotea coca", "epithet", "grotea coca", "coca"),
    ("ambarosa", "author", "Sandoval, Marissa; Santos, Bernardo F.", "Sandoval & Santos"),
]

RUNNING_HEAD = r"Zootaxa 5403 \(1\) ©|^LIMA & KUMAGAI$|^Two new species of Brazilian Grotea$"
HEADINGS = ["Grotea Cresson, 1864", "Key to Brazilian species of Grotea Cresson, 1864",
            "Grotea claudiae Kumagai sp. nov.", "Grotea delicator (Thunberg, 1822)", "Grotea fernandoi Lima sp. nov.",
            "Grotea paulista Herrera-Flórez, 2019", "Discussion"]
LABELS = ("Grotea Cresson", "Macrogrotea", "Echthropsis", "Labenidea", "Grotea amazonensis nomen nudum",
          "Ichneumon delicator", "Atractodes lineatus", "Grotea lineata", "Labenidea delicator", "Type locality", "Diagnosis", "Description",
          "Head", "Mesosoma", "Metasoma", "Coloration", "Remarks", "Comments", "Male", "Etymology", "Distribution",
          "Material examined", "Holotype condition")
# Synonymy lines and the unpunctuated openings of claudiae's and fernandoi's descriptions.
BARE = ("Grotea Cresson", "Macrogrotea", "Echthropsis", "Labenidea", "Ichneumon delicator", "Atractodes lineatus",
        "Grotea lineata", "Herrera-Flórez and Penteado-Dias (2019)", "Head subglobose", "Mesosoma 4.1 mm",
        "Mesosoma 2.0 mm")
TREATMENTS = {  # heading -> (kind, epithet, author_raw, pages)
    "Grotea Cresson, 1864": ("genus", None, "Cresson, 1864", "105-106"),
    "Grotea claudiae Kumagai sp. nov.": ("species", "claudiae", "Kumagai sp. nov.", "105-108"),
    "Grotea delicator (Thunberg, 1822)": ("species", "delicator", "(Thunberg, 1822)", "108-109"),
    "Grotea fernandoi Lima sp. nov.": ("species", "fernandoi", "Lima sp. nov.", "109-112"),
    "Grotea paulista Herrera-Flórez, 2019": ("species", "paulista", "Herrera-Flórez, 2019", "113-114"),
}

KEY_TITLE = "Key to Brazilian species of Grotea Cresson, 1864"
KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Gena close to the junction of occipital and hypostomal carinae projected into a lobe of varying shapes "
             "(Figs 2D, 3B); head subglobose in frontal view (Figs 1, 2F)", 2, None, None),
    (101, "1’", "Gena close to junction of occipital and hypostomal carinae not projected (Fig. 4B); head narrow in "
                "frontal view, distinctly higher than wide (Fig. 4C)", None, "Grotea fernandoi sp. n.", "fernandoi"),
    (2, "2", "Fore wing with postnervulus straight or evenly arched anteriorly (Figs 2A, 3A)", 3, None, None),
    (201, "2’", "Fore wing with postnervulus broken, with abscissas forming a distinct obtuse angle (Fig. 5B)",
     5, None, None),
    (3, "3", "Pronotum mediodorsally with a transverse crest (Figs 2D, 2E). Hind wing nervellus with CU abscissa "
             "distinctly shorter than cu-a (Fig. 2A)", 4, None, None),
    (301, "3’", "Pronotum mediodorsally virtually flat, without crest (Fig. 3C). Hind wing nervellus with CU abscissa "
                "equal or longer than cu-a (Fig. 3A)", None, "Grotea delicator (Thunberg, 1822)", "delicator"),
    (4, "4", "Fore wing hyaline with apical brownish spot (apex of 4th submarginal and 3rd discal cells). Metasomal "
             "tergite I as long as mesosoma. Metapleuron mostly black, posterior margin yellow",
     None, "Grotea manausi Herrera-Flórez, 2019", "manausi"),
    (401, "4’", "Fore wing completely hyaline (Fig. 2A). Metasomal tergite I about 0.9x as long as mesosoma (Fig. 2A). "
                "Metapleuron mostly yellow, anterior and inferior margins black (Fig. 2A)",
     None, "Grotea claudiae sp. n.", "claudiae"),
    (5, "5", "Fore wing with areolet intercepted by 2m-cu closer to 3rs-m than to 2rs-m (Fig. 5B)", 6, None, None),
    (501, "5’", "Fore wing with areolet intercepted by 2m-cu at middle, equally far from 3rs-m and 2rs-m",
     None, "Grotea perplexa Slobodchikoff, 1970", "perplexa"),
    (6, "6", "Propodeal lateral longitudinal carinae absent. Mesopleuron orange, most of its anterodorsal part, a spot "
             "at the ventroposterior margin, and area delineated by the mesopleural suture yellow",
     None, "Grotea goianiense Herrera-Flórez, 2019", "goianiense"),
    (601, "6’", "Propodeal lateral longitudinal carinae present posterior to anterior transverse carina. Mesopleuron "
                "entirely orange (Fig. 5A)", None, "Grotea paulista Herrera-Flórez, 2019", "paulista"),
]


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def species_id(cur, genus_id, epithet):
    row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, epithet)).fetchone()
    return row[0] if row else None


def ensure_source(cur, paper, subfamily_id, apply):
    row = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (paper["doi"],)).fetchone()
    if row:
        return row[0]
    print(f"  add source {paper['citation_key']}")
    if not apply:
        return None
    cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, zotero_key,
                                        notes)
                   VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi, :zotero_key,
                           :notes)""", paper)
    src = cur.lastrowid
    _log_change(cur, "sources", src, "insert", None, {"citation_key": paper["citation_key"]}, src,
                "Lima & Kumagai 2024 import")
    cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                (src, subfamily_id))
    return src


def correct_existing(cur, genus_id, src, apply):
    for epithet, column, old, new in CORRECTIONS:
        sid = species_id(cur, genus_id, epithet)
        if not sid or cur.execute(f"SELECT {column} FROM species WHERE id = ?", (sid,)).fetchone()[0] != old:
            continue
        print(f"  correct {GENUS} {epithet} ({sid}): {column} {old!r} -> {new!r}")
        if apply:
            cur.execute(f"UPDATE species SET {column} = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND {column} = ?",
                        (new, sid, old))
            _log_change(cur, "species", sid, "update", {column: old}, {column: new}, None, "malformed import value")


def add_species(cur, genus_id, epithet, author, year, src, apply, **extra):
    sid = species_id(cur, genus_id, epithet)
    if sid:
        return sid
    print(f"  add {GENUS} {epithet} {author}, {year}" + (f"  holotype ♀ {extra['type_institution']}, "
                                                         f"{extra['type_locality']}" if extra else ""))
    if not apply:
        return None
    cols = ["genus_id", "epithet", "author", "year", "status", "source_id"] + list(extra)
    cur.execute(f"INSERT INTO species ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                [genus_id, epithet, author, year, "valid", src] + list(extra.values()))
    sid = cur.lastrowid
    _log_change(cur, "species", sid, "insert", None,
                {"genus_id": genus_id, "epithet": epithet, "author": author, "year": year}, src, "sp. nov.")
    cite(cur, "species", sid, src, OD_ROLE)
    cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) VALUES (?, ?, '', ?)",
                (sid, GENUS, COMBINATION_NOTE))
    cite(cur, "species_combinations", cur.lastrowid, src)
    return sid


def add_regions(cur, sid, label, regions, src, apply):
    for name in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
        if sid and cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                               (sid, rid)).fetchone():
            continue
        print(f"    {label}: distribution {name}")
        if apply:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, rid, src))
            cite(cur, "distributions", cur.lastrowid, src)


def add_new_species(cur, genus_id, src, apply):
    for epithet, (author, catalog, locality, td_locality, regions) in NEW_SPECIES.items():
        existed = species_id(cur, genus_id, epithet)
        sid = add_species(cur, genus_id, epithet, author, 2024, src, apply, type_institution=DEPOSITORY[0],
                          type_catalog_no=catalog, type_locality=locality)
        if existed or not apply:
            if not existed:
                print(f"    regions: {', '.join(regions)}")
            continue
        for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                        ("locality", td_locality, None), ("depository",) + DEPOSITORY):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Lima & Kumagai 2024"))
            cite(cur, "species_type_data", cur.lastrowid, src)
        add_regions(cur, sid, epithet, regions, src, apply)


def add_herrera_species(cur, genus_id, herrera, apply):
    for epithet in HERRERA_SPECIES:
        sid = add_species(cur, genus_id, epithet, HERRERA_AUTHOR, 2019, herrera, apply)
        if epithet == "manausi" and sid and apply:
            note = cur.execute("SELECT notes FROM species WHERE id = ?", (sid,)).fetchone()[0]
            if not note:
                cur.execute("UPDATE species SET notes = ? WHERE id = ?", (MANAUSI_NOTE, sid))


def add_records(cur, genus_id, src, apply):
    for epithet, regions in NEW_RECORDS.items():
        add_regions(cur, species_id(cur, genus_id, epithet), epithet, regions, src, apply)


def add_treatments(cur, genus_id, src, apply):
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^\(Figs? ", strict=True, bare=BARE)
    for heading, (kind, epithet, author, pages) in TREATMENTS.items():
        body = found[heading]
        name = f"{GENUS} {epithet}" if epithet else GENUS
        if src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                               "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  add {kind} treatment for {name} ({len(body)} chars, pp. {pages})")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, species_id(cur, genus_id, epithet) if epithet else None, name, author, body,
                         src, pages, pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def add_key(cur, genus_id, src, apply):
    if src and cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?",
                           (src, KEY_TITLE)).fetchone():
        return
    print(f"  add key '{KEY_TITLE}' ({len(KEY)} leads)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, 'Brazil', ?, ?)""",
                (src, KEY_TITLE, genus_id, len(KEY) // 2, "Figure numbers refer to the paper."))
    key_id = cur.lastrowid
    for order, (number, label, text, nxt, taxon, epithet) in enumerate(KEY):
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_species_id, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                     species_id(cur, genus_id, epithet) if epithet else None, order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", metavar="HEADING_WORD", help="print the treatment whose heading contains this word")
    args = ap.parse_args()

    if args.show:
        found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^\(Figs? ", strict=True, bare=BARE)
        print(next(md for h, md in found.items() if args.show in h))
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus IS NULL",
                                             (GENUS,)).fetchone()
        src = ensure_source(cur, PAPER, subfamily_id, args.apply)
        herrera = ensure_source(cur, HERRERA2019, subfamily_id, args.apply)
        correct_existing(cur, genus_id, src, args.apply)
        add_new_species(cur, genus_id, src, args.apply)
        add_herrera_species(cur, genus_id, herrera, args.apply)
        add_records(cur, genus_id, src, args.apply)
        add_treatments(cur, genus_id, src, args.apply)
        add_key(cur, genus_id, src, args.apply)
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
