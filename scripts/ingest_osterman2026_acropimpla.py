"""
Ingest Österman et al. 2026, synopsis of the African Acropimpla (Biodiversity Data Journal 14: e215045).

Read from the PDF in Zotero (item F6CLV426); the paper is CC BY 4.0.

No new taxa. The three species were in (alboscutellaris and lucifugus from
Taxapad, lutea from the ZooBank import of Varga 2026). This adds the source,
genus and species treatments, the eleven figures (under a 'bdj' article row),
and the records: alboscutellaris from Côte d'Ivoire and Uganda (new) and
Kenya (in the paper's distribution, missing here), lutea from Uganda. The
existing Tanzania and Madagascar records get this paper as a second citation.
lucifugus gets its holotype (female, MNHN EY9433, Vatondrangy, Madagascar),
the combinations the paper lists go in, and the genus gets its type species,
Charitopimpla leucostoma Cameron.

The paper gives no type data for lutea, so it still has none.

Kept as published: lucifugus as "Acropimpla lucifuga" in the Townes & Townes
1960 line; lutea's material "county: Uganda"; the unbalanced parenthesis in
alboscutellaris's description.

    python3 scripts/ingest_osterman2026_acropimpla.py --dry-run
    python3 scripts/ingest_osterman2026_acropimpla.py --apply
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

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/XABFXYJH")
PAPER = dict(citation_key="Osterman2026_acropimpla",
             authors="Österman, Emil M.; Hopkins, Tapani; Kaunisto, Kari M.; Braet, Yves; Sääksjärvi, Ilari E.",
             year=2026, title="Synopsis of the African species of Acropimpla Townes, 1960 (Hymenoptera, Ichneumonidae), "
                              "with new faunistic records and descriptions of males",
             journal="Biodiversity Data Journal", volume="14", pages="e215045", doi="10.3897/BDJ.14.e215045",
             zotero_key="F6CLV426")
PENSOFT_ID = 215045
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
GENUS, TYPE_SPECIES = "Acropimpla", "leucostoma"

GENUS_HEADING = "Acropimpla Townes, 1960"
SPECIES = {  # epithet -> (heading, author_raw, pages, regions, new combinations)
    "alboscutellaris": ("Acropimpla alboscutellaris (Szépligeti, 1908)", "(Szépligeti, 1908)", "4-7",
                        ["Ivory Coast", "Uganda", "Kenya", "Tanzania"],
                        [("Hemipimpla", "original combination"), ("Selenaspis", "Roman 1910")]),
    "lucifugus": ("Acropimpla lucifugus (Seyrig, 1932)", "(Seyrig, 1932)", "7-9", ["Madagascar"],
                  [("Selenaspis", "original combination")]),
    "lutea": ("Acropimpla lutea Varga, 2026", "Varga, 2026", "9-12", ["Uganda"], [(GENUS, "current combination")]),
}
HEADINGS = [GENUS_HEADING] + [v[0] for v in SPECIES.values()] + ["Discussion"]
RUNNING_HEAD = (r"^Synopsis of the African species of Acropimpla Townes, 1960 \(Hymenoptera, \.\.\.\s*\d*$|"
                r"^\d*\s*Österman E et al$|^\d{1,2}$")
LABELS = ("Nomenclature", "Materials", "Material", "Description", "Diagnosis", "Distribution", "Ecology", "Biology", "Notes")
CAPTION = r"Figure \d+\."
FIXES = [  # text-layer damage: hyphens at line ends, lettered records out of order, a split catalogue number
    (r"2mcu", "2m-cu"), (r"B546CE3AD732AB17", "B546-CE3AD732AB17"), (r"8A4032F3D586", "8A4032F3-D586"),
    (r"\*\*Materials\*\* a\. b\. country", "**Materials** a. country"), (r"ZMUT\.49881 country", "ZMUT.49881 b. country"),
    (r"EY94$", "EY9433"), (r"Z ?M ?U ?T ?\. ?(?=\d)", "ZMUT."),
]
CAPTION_LINE = r"^Acropimpla\s*$|^(alboscutellaris|lucifugus|lutea), (male|female|holotype)|^\(ANR-11|^Muséum national"

LUCIFUGUS_TYPE = dict(type_institution="MNHN", type_catalog_no="EY9433", type_locality="Vatondrangy, Madagascar")

FIGURE_URL = "https://binary.pensoft.net/fig/{}"
FIGURES = [  # (number, image id, epithet)
    (1, 1751163, "alboscutellaris"), (2, 1751169, "alboscutellaris"), (3, 1751170, "alboscutellaris"),
    (4, 1751160, "alboscutellaris"), (5, 1746125, "lucifugus"), (6, 1746126, "lucifugus"),
    (7, 1746127, "lucifugus"), (8, 1751174, "lutea"), (9, 1751175, "lutea"), (10, 1751176, "lutea"),
    (11, 1751173, "lutea"),
]
CREDIT = (" Credit: RECOLNAT (ANR-11-INBS-0004) - Christophe Hervé - 2014. © Muséum national d'Histoire naturelle, "
          "Paris.")
CAPTIONS = {
    1: "Acropimpla alboscutellaris, male from Uganda (ZMUT.11680), habitus in lateral view.",
    2: "Acropimpla alboscutellaris, male from Uganda (ZMUT.11680), habitus in dorsolateral view.",
    3: "Acropimpla alboscutellaris, male from Uganda (ZMUT.11680), face in frontal view.",
    4: "Acropimpla alboscutellaris, female from Côte d'Ivoire (ZMUT.49881), habitus in lateral view.",
    5: "Acropimpla lucifugus, holotype female (EY9433), habitus in lateral view." + CREDIT,
    6: "Acropimpla lucifugus, holotype female (EY9433), habitus in dorsolateral view." + CREDIT,
    7: "Acropimpla lucifugus, holotype female (EY9433), face in frontal view." + CREDIT,
    8: "Acropimpla lutea, male from Uganda (ZMUT.2846), habitus in lateral view.",
    9: "Acropimpla lutea, male from Uganda (ZMUT.2846), habitus in dorsolateral view.",
    10: "Acropimpla lutea, male from Uganda (ZMUT.2846), face in frontal view.",
    11: "Acropimpla lutea, female from Uganda (ZMUT.20273), habitus in lateral view.",
}


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def treatments():
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=CAPTION_LINE, strict=True,
                                    caption=CAPTION)
    for heading, body in found.items():
        for wrong, right in FIXES:
            body = re.sub(wrong, right, body, flags=re.M)
        found[heading] = body
    return found


def ensure_source(cur, apply):
    row = cur.execute("SELECT id FROM sources WHERE doi = ? COLLATE NOCASE OR citation_key = ?",
                      (PAPER["doi"], PAPER["citation_key"])).fetchone()
    if row:
        return row[0]
    print(f"  add source {PAPER['citation_key']}")
    if not apply:
        return None
    cur.execute(f"INSERT INTO sources ({', '.join(PAPER)}) VALUES ({', '.join('?' * len(PAPER))})",
                tuple(PAPER.values()))
    src = cur.lastrowid
    _log_change(cur, "sources", src, "insert", None, PAPER, src, "from the PDF in Zotero")
    return src


def complete_genus(cur, genus_id, src, apply):
    ts = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, TYPE_SPECIES)).fetchone()[0]
    old = cur.execute("SELECT type_species_id FROM genera WHERE id = ?", (genus_id,)).fetchone()[0]
    if old != ts:
        print(f"  genus: type species {TYPE_SPECIES} ({ts})")
        if apply:
            cur.execute("UPDATE genera SET type_species_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (ts, genus_id))
            _log_change(cur, "genera", genus_id, "update", {"type_species_id": old}, {"type_species_id": ts}, src,
                        "Charitopimpla leucostoma Cameron, 1907, by original designation")
    if apply:
        cite(cur, "genera", genus_id, src)


def complete_species(cur, genus_id, epithet, sid, src, apply):
    _, _, _, regions, combos = SPECIES[epithet]
    for name in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
        row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid)).fetchone()
        if row and not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                                   "AND source_id = ?", (row[0], src)).fetchone():
            print(f"  {epithet}: cite {name} record")
        elif not row:
            print(f"  {epithet}: add {name} record")
        if not apply:
            continue
        if not row:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)", (sid, rid, src))
            row = (cur.lastrowid,)
        cite(cur, "distributions", row[0], src)
    for genus, note in combos:
        if cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ? "
                       "AND subgenus_name = ''", (sid, genus)).fetchone():
            continue
        print(f"  {epithet}: combination {genus} {epithet} ({note})")
        if apply:
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, genus, note))
            cite(cur, "species_combinations", cur.lastrowid, src)
    if epithet == "lucifugus":
        keys = list(LUCIFUGUS_TYPE)
        old = cur.execute(f"SELECT {', '.join(keys)} FROM species WHERE id = ?", (sid,)).fetchone()
        if old != tuple(LUCIFUGUS_TYPE.values()):
            print(f"  lucifugus: holotype ♀ MNHN EY9433, Vatondrangy")
            if apply:
                cur.execute(f"UPDATE species SET {', '.join(f'{k} = ?' for k in keys)}, "
                            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", tuple(LUCIFUGUS_TYPE.values()) + (sid,))
                _log_change(cur, "species", sid, "update", dict(zip(keys, old)), LUCIFUGUS_TYPE, src,
                            "holotype data from the paper")
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ? AND category = 'status'",
                           (sid,)).fetchone():
            print("  lucifugus: type status holotype")
            if apply:
                cur.execute("INSERT INTO species_type_data (species_id, category, value, notes) "
                            "VALUES (?, 'status', 'holotype', 'Österman et al. 2026')", (sid,))
                cite(cur, "species_type_data", cur.lastrowid, src)
    if apply:
        cite(cur, "species", sid, src)


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    rows = [("genus", None, GENUS, "Townes, 1960", GENUS_HEADING, "3-4")]
    rows += [("species", ids[e], f"{GENUS} {e}", a, h, p) for e, (h, a, p, _, _) in SPECIES.items()]
    for kind, sid, name, author, heading, pages in rows:
        if src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_name_raw = ?",
                               (src, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(found[heading])} chars, pp. {pages}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, sid, name, author, found[heading], src, pages,
                         pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def add_figures(cur, genus_id, ids, src, apply):
    row = cur.execute("SELECT id FROM pensoft_articles WHERE doi = ? COLLATE NOCASE", (PAPER["doi"],)).fetchone()
    article = row[0] if row else None
    if not article:
        print("  add article row (journal 'bdj') for the figures")
        if apply:
            cur.execute("""INSERT INTO pensoft_articles (pensoft_id, journal, doi, title, authors, year, volume, pages,
                                                         has_ichneumonidae, has_keys, xml_cached, source_id,
                                                         has_treatments, has_figures)
                           VALUES (?, 'bdj', ?, ?, ?, ?, ?, ?, 1, 0, 1, ?, 0, 1)""",
                        (PENSOFT_ID, PAPER["doi"], PAPER["title"], PAPER["authors"], PAPER["year"], PAPER["volume"],
                         PAPER["pages"], src))
            article = cur.lastrowid
    for number, image, epithet in FIGURES:
        url = FIGURE_URL.format(image)
        if article and cur.execute("SELECT 1 FROM pensoft_figures WHERE pensoft_article_id = ? AND image_url = ?",
                                   (article, url)).fetchone():
            continue
        print(f"  add figure {number} -> {epithet}: {url}")
        if apply:
            cur.execute("""INSERT INTO pensoft_figures (pensoft_article_id, figure_label, caption, image_url,
                                                        linked_species_id, linked_genus_id)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (article, f"Figure {number}.", CAPTIONS[number], url, ids[epithet], genus_id))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus", *SPECIES], help="print one treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatments()[GENUS_HEADING if args.show == "genus" else SPECIES[args.show][0]])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in SPECIES}
        src = ensure_source(cur, args.apply)
        complete_genus(cur, genus_id, src, args.apply)
        for epithet, sid in ids.items():
            complete_species(cur, genus_id, epithet, sid, src, args.apply)
        add_treatments(cur, genus_id, ids, src, args.apply)
        add_figures(cur, genus_id, ids, src, args.apply)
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
