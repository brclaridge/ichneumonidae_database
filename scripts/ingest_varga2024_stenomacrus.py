"""
Ingest Varga 2024, Stenomacrus of Kenya and Burundi (Eur. J. Taxon. 958: 177-202).

Read from the PDF in Zotero (item SKCC3J8S); the paper is CC BY 4.0.

The eight new species were already in from a ZooBank import (source
Varga2024), with names and ZooBank acts only, and the source had the pub LSID
in its doi field. This adds the DOI and Zotero key; each species gets its
holotype (all female; MRAC for clypeatus, ICIPE for the rest), type locality,
country record and treatment; the genus gets the paper's diagnosis; and the key
to females of the Afrotropical species goes in, with its Chilocyrtus hortorum
and S. payet leads linked.

The paper gives Kenyan localities by the old provinces, which ichdb has no
regions for, so the records are by country. ICIPE has no Taxapad depository
code; the depository is stored as the paper's acronym.

Plazi deposited Figs 1-9 on Zenodo; they go into pensoft_figures under an
article row (journal 'ejt'), as for Montichneumon.

Kept as published: the communis remarks cite "Fig. 2H" for a paratype tergite
(Fig. 3H in the caption); scutellaris's diagnosis gives T2 2.0 x as long as wide,
its description 1.6-2.0 x.

    python3 scripts/ingest_varga2024_stenomacrus.py --dry-run
    python3 scripts/ingest_varga2024_stenomacrus.py --apply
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

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/YCGXVXN2")
SOURCE_KEY = "Varga2024"
SOURCE = dict(doi="10.5852/ejt.2024.958.2669", zotero_key="SKCC3J8S")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Stenomacrus"

MRAC = ("Bgm_tvr_mrac", "Musée Royal de l'Afrique Centrale, (Congo Museum), Tervuren, Belgium.")
ICIPE = ("ICIPE", "International Centre of Insect Physiology and Ecology, Nairobi, Kenya.")
VURIA = "Vuria Forest, Taita Hills, Coast Province, Kenya, 2162 m"
KULAL = "Mt Kulal Forest, Eastern Province, Kenya, 1810 m"
ITIENI = "Itieni Forest, Nyambene Hills, Eastern Province, Kenya, 2142 m"

# epithet -> (institution, type locality, country, depository, treatment pages, figure)
SPECIES = {
    "clypeatus": ("MRAC", "Kibira National Park, Burundi, 2177 m", "Burundi", MRAC, "180-182", 2),
    "communis": ("ICIPE", VURIA, "Kenya", ICIPE, "183-185", 3),
    "glabratus": ("ICIPE", ITIENI, "Kenya", ICIPE, "185-188", 4),
    "luteus": ("ICIPE", KULAL, "Kenya", ICIPE, "188-190", 5),
    "pronotalis": ("ICIPE", "Kakamega Forest, Western Province, Kenya, 1620 m", "Kenya", ICIPE, "190-192", 6),
    "scutellaris": ("ICIPE", KULAL, "Kenya", ICIPE, "193-195", 7),
    "valvator": ("ICIPE", VURIA, "Kenya", ICIPE, "195-197", 8),
    "vuriaensis": ("ICIPE", VURIA, "Kenya", ICIPE, "198-200", 9),
}

GENUS_HEADING = "Genus Stenomacrus Förster, 1869"
KEY_HEADING = ("Key to females of the Afrotropical species of Stenomacrus Förster, 1869 (including similar")
HEADINGS = [GENUS_HEADING, KEY_HEADING] + [f"{GENUS} {e} sp. nov." for e in SPECIES] + ["Discussion"]
RUNNING_HEAD = (r"^VARGA O\., Review of the genus Stenomacrus \(Ichneumonidae: Orthocentrinae\)$|"
                r"^European Journal of Taxonomy 958: 177–202 \(2024\)$|^\d{3}$")
LABELS = ("Diagnosis", "Etymology", "Type material", "Holotype", "Paratypes", "Paratype", "Other material examined",
          "Description", "Female", "Male", "Remarks", "Distribution")
# Every "1cu-a" in the paper breaks at its hyphen, so restore_hyphens never sees it printed whole.
VEIN_FIXES = {"1cua": "1cu-a"}

ZENODO = "https://zenodo.org/records/{}/files/figure.png"
FIGURE_RECORDS = {1: 13903210, 2: 13903212, 3: 13903214, 4: 13903218, 5: 13903222, 6: 13903224, 7: 13903226,
                  8: 13903228, 9: 13903232}
ARTICLE_ID = 2669

KEY_TITLE = ("Key to females of the Afrotropical species of Stenomacrus Förster, 1869 (including similar species of "
             "Chilocyrtus Townes, 1971)")
KEY_NOTES = "Figure numbers refer to the paper."
KEY = [  # (couplet, label, text, next, taxon, (genus, epithet))
    (1, "1", "Antenna with a white ring. Réunion", None, "S. payet Rousse, 2012", ("Stenomacrus", "payet")),
    (101, "–", "Antenna without a white ring. Madagascar and African mainland", 2, None, None),
    (2, "2", "Eye orbits with white spots on vertex. Madagascar", None, "Chilocyrtus hortorum (Seyrig, 1934)",
     ("Chilocyrtus", "hortorum")),
    (201, "–", "Vertex entirely black. African mainland", 3, None, None),
    (3, "3", "Ovipositor long and upcurved, its sheath about 0.9 × as long as hind tibia (Fig. 8A). First metasomal "
             "tergite 1.2 × as long as its apical width, rugulose (Fig. 8I)", None, "S. valvator sp. nov.",
     ("Stenomacrus", "valvator")),
    (301, "–", "Ovipositor shorter, sheath at most 0.6 × as long as hind tibia (e.g., Figs 2A, 3A, 6A). First "
               "metasomal tergite 1.3–2.8 × as long as its apical width, with different sculpture, but not rugulose "
               "(e.g., Figs 2F, 9F)", 4, None, None),
    (4, "4", "Propodeum with lateromedian longitudinal carinae present. First tergite 1.3 × as long as its apical "
             "width, sculptured only subapically (Fig. 4F). Pronotum longitudinally wrinkled (Fig. 4C). Temples 0.7 × "
             "the maximum diameter of eye in dorsal view, weakly narrowed (Fig. 4D)", None, "S. glabratus sp. nov.",
     ("Stenomacrus", "glabratus")),
    (401, "–", "Propodeum with lateromedian longitudinal carinae absent (e.g., Figs 2F, 3E). First tergite 1.4–2.8 × "
               "as long as its apical width, with different sculpture (e.g., Figs 2F, 9F). Pronotum with at most some "
               "wrinkles distally (e.g., Figs 7C, 9C). Temples at most 0.6 × the maximum diameter of eye in dorsal "
               "view, more strongly narrowed (e.g., Figs 2D, 5D, 7F)", 5, None, None),
    (5, "5", "Mesosoma ventrally yellow (Fig. 5C). Mesoscutum pubescent anteriorly (Fig. 5D). Face smooth (Fig. 5B). "
             "First metasomal tergite smooth and wrinkled (Fig. 5G)", None, "S. luteus sp. nov.",
     ("Stenomacrus", "luteus")),
    (501, "–", "Mesosoma with at most pronotum yellow/orange (Figs 2C, 6C). Other characters different", 6, None,
     None),
    (6, "6", "First metasomal tergite 2.3–2.8 × as long as its apical width, longitudinally wrinkled (Figs 2F, 7G)",
     7, None, None),
    (601, "–", "If the first metasomal tergite longitudinally wrinkled, then at most 1.7 × as long as its apical width "
               "(Figs 3G–H)", 8, None, None),
    (7, "7", "Face aciculate; clypeus convex, distinctly separated from face, yellow (Fig. 2B). Mesosoma not laterally "
             "compressed (Fig. 2D). Antenna with 27 flagellomeres", None, "S. clypeatus sp. nov.",
     ("Stenomacrus", "clypeatus")),
    (701, "–", "Face smooth; clypeus flat, not separated from face, the same colour as face (Fig. 7B). Mesosoma "
               "laterally compressed (Fig. 7D). Antenna with 19–20 flagellomeres", None, "S. scutellaris sp. nov.",
     ("Stenomacrus", "scutellaris")),
    (8, "8", "First metasomal tergite evenly longitudinally wrinkled on smooth background. Second tergite wrinkled at "
             "least on basal 0.5 (Figs 3G–H). Antenna with 18–19 flagellomeres", None, "S. communis sp. nov.",
     ("Stenomacrus", "communis")),
    (801, "–", "First metasomal tergite with at most single wrinkles on granulate background. Second tergite "
               "sculptured at most on basal 0.2 (Figs 6G, 9F). Antenna with 20–22 flagellomeres", 9, None, None),
    (9, "9", "First metasomal tergite 1.4 × as long as its apical width, with latero-median longitudinal carinae and "
             "wrinkles present distally (Fig. 6G). Pronotum distinctly paler than the rest of mesosoma (Fig. 6C)",
     None, "S. pronotalis sp. nov.", ("Stenomacrus", "pronotalis")),
    (901, "–", "First metasomal tergite 1.9–2.0 × as long as its apical width, with latero-median longitudinal carinae "
               "and wrinkles indistinct (Fig. 9F). Pronotum with at most yellow distal marks (Fig. 9C)", None,
     "S. vuriaensis sp. nov.", ("Stenomacrus", "vuriaensis")),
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


def fix_veins(text):
    for wrong, right in VEIN_FIXES.items():
        text = re.sub(rf"\b{wrong}\b", right, text)
    return text


def treatments():
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^urn:lsid|^Figs?\.? \d", strict=True,
                                    caption=r"Fig\. \d+\.")
    return {h: fix_veins(md) for h, md in found.items()}


def captions():
    text = pdf_treatments.pdf_text(PDF)
    return {int(n): " ".join(body.split())
            for n, body in re.findall(r"^Fig\. (\d)\. (.*?)(?=\n\n|\n\d{3}\n)", text, re.S | re.M)}


def update_source(cur, apply):
    cur.execute(f"SELECT id, {', '.join(SOURCE)} FROM sources WHERE citation_key = ?", (SOURCE_KEY,))
    row = cur.fetchone()
    src, old = row[0], dict(zip(SOURCE, row[1:]))
    changed = {k: v for k, v in SOURCE.items() if old[k] != v}
    if changed:
        print(f"  source {SOURCE_KEY} ({src}): set {', '.join(changed)} (doi held the ZooBank pub LSID)")
        if apply:
            cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?",
                        list(changed.values()) + [src])
            _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                        "completed from the PDF in Zotero")
    return src


def complete_species(cur, genus_id, ids, src, texts, apply):
    for epithet, (inst, locality, country, depository, pages, _) in SPECIES.items():
        sid = ids[epithet]
        old = cur.execute("SELECT type_institution, type_locality FROM species WHERE id = ?", (sid,)).fetchone()
        if old != (inst, locality):
            print(f"  {epithet} ({sid}): holotype ♀ {inst}, {locality}")
            if apply:
                cur.execute("UPDATE species SET type_institution = ?, type_locality = ?, updated_at = CURRENT_TIMESTAMP "
                            "WHERE id = ?", (inst, locality, sid))
                _log_change(cur, "species", sid, "update", dict(zip(("type_institution", "type_locality"), old)),
                            {"type_institution": inst, "type_locality": locality}, src, "holotype data from the paper")
        coined = cur.execute("SELECT id FROM species_type_data WHERE species_id = ? AND category = 'depository' "
                             "AND value = 'Kny_nrb_icipe'", (sid,)).fetchone()
        if coined:
            print(f"    depository Kny_nrb_icipe -> {depository[0]}")
            if apply:
                cur.execute("UPDATE species_type_data SET value = ? WHERE id = ?", (depository[0], coined[0]))
                _log_change(cur, "species_type_data", coined[0], "update", {"value": "Kny_nrb_icipe"},
                            {"value": depository[0]}, src, "use the paper's acronym, not a coined code")
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            print(f"    type data, {country} record")
            if apply:
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", country, None), ("depository",) + depository):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Varga 2024"))
                    cite(cur, "species_type_data", cur.lastrowid, src)
        heading = f"{GENUS} {epithet} sp. nov."
        if not cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, sid)).fetchone():
            print(f"    treatment {len(texts[heading])} chars, pp. {pages}")
            if apply:
                cur.execute("""INSERT INTO monograph_treatments
                                   (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                    source_id, source_page, raw_ocr, extractor_model)
                               VALUES ('species', ?, ?, ?, 'Varga sp. nov.', ?, ?, ?, ?, ?)""",
                            (genus_id, sid, f"{GENUS} {epithet}", texts[heading], src, pages,
                             pdf_treatments.pdf_text(PDF, layout=True), MODEL))
        if not apply:
            continue
        cite(cur, "species", sid, src, OD_ROLE)
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (country,)).fetchone()[0]
        if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid)).fetchone():
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, rid, src))
            cite(cur, "distributions", cur.lastrowid, src)


def add_genus_treatment(cur, genus_id, src, texts, apply):
    if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = 'genus' "
                   "AND linked_genus_id = ?", (src, genus_id)).fetchone():
        return
    print(f"  genus diagnosis ({len(texts[GENUS_HEADING])} chars, p. 179)")
    if apply:
        cur.execute("""INSERT INTO monograph_treatments
                           (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                            source_id, source_page, raw_ocr, extractor_model)
                       VALUES ('genus', ?, NULL, ?, 'Förster, 1869', ?, ?, '179', ?, ?)""",
                    (genus_id, GENUS, texts[GENUS_HEADING], src, pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def add_figures(cur, genus_id, ids, src, apply):
    row = cur.execute("SELECT id, title, authors, year, volume, pages FROM sources WHERE id = ?", (src,)).fetchone()
    found = cur.execute("SELECT id FROM pensoft_articles WHERE doi = ?", (SOURCE["doi"],)).fetchone()
    article = found[0] if found else None
    if not article:
        print("  add article row (journal 'ejt') for the figures")
        if apply:
            cur.execute("""INSERT INTO pensoft_articles (pensoft_id, journal, doi, title, authors, year, volume, pages,
                                                         has_ichneumonidae, has_keys, xml_cached, source_id,
                                                         has_treatments, has_figures)
                           VALUES (?, 'ejt', ?, ?, ?, ?, ?, ?, 1, 1, 1, ?, 1, 1)""",
                        (ARTICLE_ID, SOURCE["doi"], re.sub(r"</?em>", "", row[1]), row[2], row[3], row[4], row[5],
                         src))
            article = cur.lastrowid
    by_figure = {fig: ids[e] for e, (*_, fig) in SPECIES.items()}
    for number, caption in sorted(captions().items()):
        url = ZENODO.format(FIGURE_RECORDS[number])
        if article and cur.execute("SELECT 1 FROM pensoft_figures WHERE pensoft_article_id = ? AND image_url = ?",
                                   (article, url)).fetchone():
            continue
        sid = by_figure.get(number)
        print(f"  add figure Fig. {number} -> {'species ' + str(sid) if sid else 'genus'}: {url}")
        if apply:
            cur.execute("""INSERT INTO pensoft_figures (pensoft_article_id, figure_label, caption, image_url,
                                                        linked_species_id, linked_genus_id)
                           VALUES (?, ?, ?, ?, ?, ?)""", (article, f"Fig. {number}", caption, url, sid, genus_id))


def add_key(cur, genus_id, src, apply):
    if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, KEY_TITLE)).fetchone():
        return
    print(f"  add key to females of the Afrotropical species ({len(KEY)} leads)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, 'Afrotropical', ?, ?)""",
                (src, KEY_TITLE, genus_id, len(KEY) // 2, KEY_NOTES))
    key_id = cur.lastrowid
    for order, (number, label, text, nxt, taxon, name) in enumerate(KEY):
        sid = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id WHERE g.name = ? "
                          "AND g.subgenus IS NULL AND s.epithet = ?", name).fetchone() if name else None
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_species_id, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                     sid[0] if sid else None, order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus"] + sorted(SPECIES), help="print one extracted treatment and exit")
    args = ap.parse_args()

    texts = treatments()
    if args.show:
        print(texts[GENUS_HEADING if args.show == "genus" else f"{GENUS} {args.show} sp. nov."])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in SPECIES}
        src = update_source(cur, args.apply)
        complete_species(cur, genus_id, ids, src, texts, args.apply)
        add_genus_treatment(cur, genus_id, src, texts, args.apply)
        add_figures(cur, genus_id, ids, src, args.apply)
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
