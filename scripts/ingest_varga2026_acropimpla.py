"""
Ingest Varga 2026, new Acropimpla records from the Afrotropical Region (Zoodiversity 60(2): 121-126).

Not in Zotero; the PDF (CC BY-NC-ND 4.0) was downloaded from the journal site
via DOI 10.15407/zoo2026.02.121 and kept at data/pdfs/Varga2026_acropimpla.pdf.

The source (Varga2026_1) and A. lutea came in from ZooBank with names only;
the source had the pub LSID in its doi field and nothing cited it. This
completes the source, gives lutea its holotype (female, TUZ023023, Kanyawara,
Kibale National Park, Uganda) and type data, records alboscutellaris's holotype
(NHRS-HEVA000023062) on the species row, cites the paper for the lutea Uganda
and alboscutellaris Kenya records (added from Österman et al. 2026, which cite
this paper for them), and adds both treatments. The PDF prints ♀ as "}".

Kept as published: the masthead's "60(1)" (DOI, footer and ZooBank say issue 2);
alboscutellaris's holotype "designated by Townes, 1972"; the Kenya longitude
"38.34162°" without E; Varga & Reshchikov 2015 cited as Zootaxa 4013(4) (it is
4103(4)); the unbalanced parenthesis in the lutea remarks.

    python3 scripts/ingest_varga2026_acropimpla.py --dry-run
    python3 scripts/ingest_varga2026_acropimpla.py --apply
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

PDF = Path(__file__).resolve().parent.parent / "data" / "pdfs" / "Varga2026_acropimpla.pdf"
SOURCE_KEY = "Varga2026_1"
SOURCE = dict(title="New records of the genus Acropimpla (Hymenoptera, Ichneumonidae, Pimplinae) from the Afrotropical "
                    "Region", volume="60(2)", doi="10.15407/zoo2026.02.121")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
GENUS = "Acropimpla"

LUTEA = dict(type_institution="TUZ", type_catalog_no="TUZ023023",
             type_locality="Kanyawara Biological Station, Kibale National Park, Uganda, 00°33'55.6\" N, "
                           "30°21'29.0\" E, 1510 m")
TUZ = ("Est_trt_tuz", "Natural History Museum of Tartu University, Tartu, Estonia.")
ALBOSCUTELLARIS = dict(type_institution="NHRS", type_catalog_no="NHRS-HEVA000023062",
                       type_locality="Kibonoto, Kilimanjaro, Tanzania")
RECORDS = {"alboscutellaris": "Kenya", "lutea": "Uganda"}

HEADINGS = ["Acropimpla alboscutellaris (Szépligeti, 1908) (Fig. 1, a–b)",
            "Acropimpla lutea Varga, sp. n. (Figs 2, a–e, 3, a–f)", "REFERENCES"]
TREATMENTS = {  # epithet -> (heading, author_raw, pages)
    "alboscutellaris": (HEADINGS[0], "(Szépligeti, 1908)", "122"),
    "lutea": (HEADINGS[1], "Varga, sp. n.", "122-126"),
}
RUNNING_HEAD = (r"^ISSN 2707-725X\. Zoodiversity\. 2026\. Vol\. 60, No\. 2$|^O\. Varga$|^\d{3}$|^[a-f]$|"
                r"^New records of the genus Acropimpla \(Hymenoptera, Ichneumonidae, Pimplinae\)$")
LABELS = ("Mat e r i a l e x a m i n e d", "Diagnosis", "Distribution", "Description", "Head", "Mesosoma", "Legs",
          "Wings", "Metasoma", "Colour", "Male", "Etymolog y", "Remarks")
BARE = ("Head (", "Mesosoma (", "Legs relatively", "Metasoma (")
CAPTION = r"Fig\. \d\."
SKIP = ((r"^Acknowledgements\.", r"^REFERENCES$"),)
FIXES = [  # spaced headings, the ♀ glyph, soft hyphens, a running head inside a hyphenated word
    (r"\*\*Mat e r i a l e x a m i n e d\*\* \.", "**Material examined.**"), ("\u00ad", ""), (r"Etymolog y\.", "Etymology."), (r"\}", "♀"),
    (r"beISSN 2707-725X\. Zoodiversity\. 2026\. Vol\. 60, No\. 2 hind", "behind"),
    (r"^urn:lsid:zoobank\.org:act:\S+\n\n", ""),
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
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, strict=True, bare=BARE, caption=CAPTION,
                                    skip=SKIP)
    for heading, body in found.items():
        for wrong, right in FIXES:
            body = re.sub(wrong, right, body, flags=re.M)
        found[heading] = body
    return found


def update_source(cur, apply):
    row = cur.execute(f"SELECT id, {', '.join(SOURCE)} FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()
    src, old = row[0], dict(zip(SOURCE, row[1:]))
    changed = {k: v for k, v in SOURCE.items() if old[k] != v}
    if changed:
        print(f"  source {SOURCE_KEY} ({src}): set {', '.join(changed)}")
        if apply:
            cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?",
                        list(changed.values()) + [src])
            _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                        "completed from the PDF")
    return src


def set_type(cur, sid, epithet, values, src, apply):
    keys = list(values)
    old = cur.execute(f"SELECT {', '.join(keys)} FROM species WHERE id = ?", (sid,)).fetchone()
    if old == tuple(values.values()):
        return
    print(f"  {epithet}: holotype {values['type_catalog_no']}, {values['type_locality']}")
    if apply:
        cur.execute(f"UPDATE species SET {', '.join(f'{k} = ?' for k in keys)}, updated_at = CURRENT_TIMESTAMP "
                    "WHERE id = ?", tuple(values.values()) + (sid,))
        _log_change(cur, "species", sid, "update", dict(zip(keys, old)), values, src, "holotype data from the paper")


def complete(cur, ids, src, apply):
    set_type(cur, ids["lutea"], "lutea", LUTEA, src, apply)
    set_type(cur, ids["alboscutellaris"], "alboscutellaris", ALBOSCUTELLARIS, src, apply)
    if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (ids["lutea"],)).fetchone():
        print("  lutea: type data (holotype, female, Uganda, TUZ)")
        if apply:
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", "Uganda", None), ("depository",) + TUZ):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (ids["lutea"], category, value, detail, "Varga 2026"))
                cite(cur, "species_type_data", cur.lastrowid, src)
    for epithet, region in RECORDS.items():
        row = cur.execute("SELECT d.id FROM distributions d JOIN regions r ON r.id = d.region_id "
                          "WHERE d.species_id = ? AND r.name = ?", (ids[epithet], region)).fetchone()
        if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                           "AND source_id = ?", (row[0], src)).fetchone():
            print(f"  {epithet}: cite {region} record")
            if apply:
                cite(cur, "distributions", row[0], src)
    if apply:
        cite(cur, "species", ids["lutea"], src, OD_ROLE)
        cite(cur, "species", ids["alboscutellaris"], src)
        comb = cur.execute("SELECT id FROM species_combinations WHERE species_id = ? AND genus_name = ? "
                           "AND subgenus_name = ''", (ids["lutea"], GENUS)).fetchone()
        cite(cur, "species_combinations", comb[0], src)


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    for epithet, (heading, author, pages) in TREATMENTS.items():
        name = f"{GENUS} {epithet}"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_name_raw = ?",
                       (src, name)).fetchone():
            continue
        print(f"  species treatment {name}: {len(found[heading])} chars, pp. {pages}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (genus_id, ids[epithet], name, author, found[heading], src, pages,
                         pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=list(TREATMENTS), help="print one treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatments()[TREATMENTS[args.show][0]])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in TREATMENTS}
        src = update_source(cur, args.apply)
        complete(cur, ids, src, args.apply)
        add_treatments(cur, genus_id, ids, src, args.apply)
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
