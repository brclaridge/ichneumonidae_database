"""
Reinstate Orientoglypta Kuslitzky, 1973 as a valid genus of Glyptini.

Taxapad 2016 lists Orientoglypta as a junior synonym of Glyptopimpla
(Gupta 2002). Watanabe (2017, The Insects of Japan 8) recognised it again on
three characters (frons smooth area, carina junction, vein 3rs-m) and moved
aditiae, lota and watanabei into it. Gong et al. (2025, BDJ 13: e174852)
follow him and add four new species. Until the genus row exists, that paper's
key, treatments and figures have nothing to link to.

The species transfers go through reclassify.move_species, so they land in
taxonomic_changes and change_log like any transfer made in the admin app.
Pensoft linking, distributions and the key scope are left to their own
scripts, run afterwards:

    python3 scripts/revalidate_orientoglypta.py --apply
    python3 scripts/scrape_pensoft_keys.py --relink
    python3 scripts/backfill_key_scope.py --apply
    python3 scripts/ingest_bdj_occurrences.py --doi 10.3897/bdj.13.e174852 --apply
    python3 scripts/import_pensoft_distributions.py --apply

Safe to re-run: every step checks for its own earlier result first.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change, move_species

GENUS = "Orientoglypta"
SENIOR = "Glyptopimpla"
PAPER_KEY = "Gong2025_pensoft174852"
PAPER_DOI = "10.3897/BDJ.13.e174852"

WATANABE = {
    "citation_key": "Watanabe2017_4",
    "authors": "Watanabe, Kyohei",
    "year": 2017,
    "title": "The Insects of Japan. Vol. 8. Ichneumonidae (Banchinae, Glyptini)",
    "journal": "Touka Shobo, Fukuoka",
    "pages": "402 pp.",
    "notes": "In Japanese. Reinstates Orientoglypta and transfers aditiae, lota and "
             "watanabei from Glyptopimpla. Reference as cited by Gong et al. 2025 "
             "(10.3897/BDJ.13.e174852); not seen.",
}

TRANSFERRED = ["aditiae", "lota", "watanabei"]
NEW_SPECIES = ["laevis", "absenta", "densipunctata", "aureocincta"]
NEW_AUTHOR = "Gong & Chen"
NEW_YEAR = 2025
COMBINATION_NOTE = "current combination"


def ensure_source(cur, apply):
    cur.execute("SELECT id FROM sources WHERE citation_key = ?", (WATANABE["citation_key"],))
    row = cur.fetchone()
    if row:
        return row[0]
    print(f"  add source {WATANABE['citation_key']}: {WATANABE['title']}")
    if not apply:
        return None
    cur.execute("""
        INSERT INTO sources (citation_key, authors, year, title, journal, pages, notes)
        VALUES (:citation_key, :authors, :year, :title, :journal, :pages, :notes)
    """, WATANABE)
    _log_change(cur, "sources", cur.lastrowid, "insert", None,
                {"citation_key": WATANABE["citation_key"]}, cur.lastrowid,
                "cited by Gong et al. 2025 for the reinstatement of Orientoglypta")
    return cur.lastrowid


def reinstate_genus(cur, watanabe_id, apply):
    cur.execute("SELECT id, status FROM genera WHERE name = ?", (GENUS,))
    row = cur.fetchone()
    if row:
        if row[1] != "valid":
            raise SystemExit(f"{GENUS} exists with status {row[1]!r}; resolve that by hand")
        return row[0]

    cur.execute("SELECT id, tribe_id, subfamily_id FROM genera WHERE name = ?", (SENIOR,))
    senior_id, tribe_id, subfamily_id = cur.fetchone()
    cur.execute("SELECT id, author, year FROM genus_synonyms WHERE synonym_name = ? AND valid_genus_id = ?",
                (GENUS, senior_id))
    syn = cur.fetchone()
    author, year = (syn[1], syn[2]) if syn else ("Kuslitzky", 1973)

    print(f"  add genus {GENUS} {author}, {year} to tribe_id={tribe_id}, subfamily_id={subfamily_id}")
    if syn:
        print(f"  drop genus_synonyms id={syn[0]} ({GENUS} under {SENIOR})")
    if not apply:
        return None

    cur.execute("""
        INSERT INTO genera (tribe_id, subfamily_id, name, author, year, source_id, status)
        VALUES (?, ?, ?, ?, ?, ?, 'valid')
    """, (tribe_id, subfamily_id, GENUS, author, year, watanabe_id))
    genus_id = cur.lastrowid
    _log_change(cur, "genera", genus_id, "insert", None,
                {"name": GENUS, "author": author, "year": year, "tribe_id": tribe_id},
                watanabe_id, f"reinstated from synonymy with {SENIOR}")

    if syn:
        cur.execute("DELETE FROM genus_synonyms WHERE id = ?", (syn[0],))
        _log_change(cur, "genus_synonyms", syn[0], "delete",
                    {"valid_genus_id": senior_id, "synonym_name": GENUS, "author": author, "year": year},
                    None, watanabe_id, "synonymy rejected by Watanabe 2017")

    _record_taxonomic_change(cur, watanabe_id, "revalidate_genus", "genus", GENUS, {
        "genus_id": genus_id,
        "former_senior_genus_id": senior_id,
        "former_senior_genus_name": SENIOR,
        "removed_genus_synonym_id": syn[0] if syn else None,
    }, f"Orientoglypta reinstated as a valid genus, followed by Gong et al. 2025 ({PAPER_DOI})")
    return genus_id


def add_combination(cur, species_id, source_id, apply):
    """The Orientoglypta combination, cited to the paper that made it."""
    cur.execute("SELECT id FROM species_combinations WHERE species_id = ? AND genus_name = ? "
                "AND COALESCE(subgenus_name, '') = ''", (species_id, GENUS))
    row = cur.fetchone()
    if not apply:
        return
    if row:
        combo_id = row[0]
    else:
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (species_id, GENUS, COMBINATION_NOTE))
        combo_id = cur.lastrowid
    cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species_combinations' "
                "AND record_id = ? AND source_id = ?", (combo_id, source_id))
    if not cur.fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                    "VALUES ('species_combinations', ?, ?, 'primary')", (combo_id, source_id))


def transfer_species(conn, genus_id, watanabe_id, apply):
    cur = conn.cursor()
    for epithet in TRANSFERRED:
        cur.execute("""SELECT s.id, g.name FROM species s JOIN genera g ON g.id = s.genus_id
                       WHERE s.epithet = ? AND g.name IN (?, ?)""", (epithet, SENIOR, GENUS))
        rows = cur.fetchall()
        if len(rows) != 1:
            raise SystemExit(f"expected one {epithet} under {SENIOR}/{GENUS}, found {rows}")
        species_id, current = rows[0]
        if current == GENUS:
            add_combination(cur, species_id, watanabe_id, apply)
            continue
        print(f"  move {SENIOR} {epithet} (id={species_id}) -> {GENUS}")
        if apply:
            # move_species commits on its own, so everything before it lands too.
            move_species(conn, species_id, genus_id, watanabe_id,
                         notes=f"transferred by Watanabe 2017; followed by Gong et al. 2025")
            add_combination(cur, species_id, watanabe_id, apply)


def cite_type_data(cur, type_data_id, source_id, apply):
    cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species_type_data' "
                "AND record_id = ? AND source_id = ?", (type_data_id, source_id))
    if apply and not cur.fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                    "VALUES ('species_type_data', ?, ?, 'primary')", (type_data_id, source_id))


def holotype(material):
    """The holotype block of a dwc-marked material list, as (catalog no, province, locality, sex)."""
    m = re.search(r"Type status: Holotype\.(.*?)(?:Type status:|$)", material or "", re.S)
    if not m:
        return None
    block = m.group(1)

    def field(name):
        f = re.search(rf"{name}: ([^;]+);", block)
        return f.group(1).strip().rstrip(".") if f else None

    catalog = field("catalogNumber")
    catalog = re.sub(r"\s*\(ZJUH\)\.?$", "", catalog or "") or None
    return catalog, field("stateProvince"), field("locality"), field("sex")


def add_new_species(cur, genus_id, apply):
    cur.execute("SELECT id FROM sources WHERE citation_key = ?", (PAPER_KEY,))
    paper_id = cur.fetchone()[0]
    for epithet in NEW_SPECIES:
        cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, epithet))
        existing = cur.fetchone() if genus_id else None
        if existing:
            add_combination(cur, existing[0], paper_id, apply)
            for (td_id,) in cur.execute("SELECT id FROM species_type_data WHERE species_id = ?",
                                        (existing[0],)).fetchall():
                cite_type_data(cur, td_id, paper_id, apply)
            continue
        cur.execute("""SELECT pt.id, pt.material_examined FROM pensoft_treatments pt
                       JOIN pensoft_articles pa ON pa.id = pt.pensoft_article_id
                       WHERE pa.source_id = ? AND pt.species_epithet = ? AND pt.treatment_type = 'new_species'""",
                    (paper_id, epithet))
        treat_id, material = cur.fetchone()
        ht = holotype(material)
        if not ht:
            raise SystemExit(f"no holotype block for {epithet}")
        catalog, province, locality, sex = ht
        region = f"China-{province}"
        print(f"  add {GENUS} {epithet} {NEW_AUTHOR}, {NEW_YEAR}  holotype {sex} ZJUH {catalog}, "
              f"{locality}, {province}")
        if not apply:
            continue

        cur.execute("""
            INSERT INTO species (genus_id, epithet, author, year, status, source_id,
                                 type_institution, type_catalog_no, type_locality)
            VALUES (?, ?, ?, ?, 'valid', ?, 'ZJUH', ?, ?)
        """, (genus_id, epithet, NEW_AUTHOR, NEW_YEAR, paper_id, catalog, f"{locality}, {province}, China"))
        species_id = cur.lastrowid
        _log_change(cur, "species", species_id, "insert", None,
                    {"genus_id": genus_id, "epithet": epithet, "author": NEW_AUTHOR, "year": NEW_YEAR},
                    paper_id, "sp. nov.")
        cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) "
                    "VALUES ('species', ?, ?, 'primary')", (species_id, paper_id))
        for category, value in (("status", "holotype"), ("sex", sex),
                                ("locality", region), ("depository", "Cna_hzu_zjuh")):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, notes) "
                        "VALUES (?, ?, ?, ?)", (species_id, category, value, "Gong et al. 2025"))
            cite_type_data(cur, cur.lastrowid, paper_id, apply)
        add_combination(cur, species_id, paper_id, apply)
        cur.execute("UPDATE pensoft_treatments SET linked_species_id = ?, linked_genus_id = ? WHERE id = ?",
                    (species_id, genus_id, treat_id))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        watanabe_id = ensure_source(cur, args.apply)
        genus_id = reinstate_genus(cur, watanabe_id, args.apply)
        transfer_species(conn, genus_id, watanabe_id, args.apply)
        add_new_species(cur, genus_id, args.apply)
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
