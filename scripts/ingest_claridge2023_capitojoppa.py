"""
Ingest Claridge, Kaunisto & Sääksjärvi 2023, Capitojoppa gen. nov. from Peru (ZooKeys 1178: 69-76).

Read from the PDF in Zotero (item WBWDV97D); the paper is CC BY 4.0.

The genus, C. amazonica, its Loreto record, the two Pensoft figures and two
partial Pensoft treatments were already in. This gives the genus its type
species and ZooBank act, the species its holotype (female, MUSM, Mishana,
Loreto), ZooBank act and type data, adds full genus and species treatments,
deletes the partial Pensoft treatments (one treatment per taxon), and
completes the source.

Kept as published: the paratype's "30°58'35"S" (Iquitos is near 3°58' S);
"Universidad Nacional Mayor de San Marco"; female flagellomere 1 "~3.0× as
wide as long"; "puncate".

    python3 scripts/ingest_claridge2023_capitojoppa.py --dry-run
    python3 scripts/ingest_claridge2023_capitojoppa.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/7U96TLBF")
SOURCE_KEY = "Claridge2023"
SOURCE = dict(authors="Claridge, Brandon R.; Kaunisto, Kari M.; Sääksjärvi, Ilari E.", zotero_key="WBWDV97D")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS, EPITHET = "Capitojoppa", "amazonica"
GENUS_LSID = "urn:lsid:zoobank.org:act:DCE30183-1262-42CE-A34C-6348D04AF9B3"
SPECIES_LSID = "urn:lsid:zoobank.org:act:6DB53656-D931-46FC-8972-D0E063D541A5"
TYPE = dict(type_institution="MUSM", type_catalog_no=None,
            type_locality="Mishana, Iquitos area, Dept. of Loreto, Peru", zoobank_lsid=SPECIES_LSID)
MUSM = ("Pru_lma_usm", "The Natural History Museum, University of San Marcos, Lima, Peru.")

GENUS_HEADING = "Capitojoppa Claridge, Sääksjärvi & Kaunisto, gen. nov."
SPECIES_HEADING = "Capitojoppa amazonica Claridge, Sääksjärvi & Kaunisto, sp. nov."
HEADINGS = [GENUS_HEADING, SPECIES_HEADING, "Acknowledgements"]
RUNNING_HEAD = (r"^Brandon R\. Claridge et al\.: Capitojoppa, a new genus of Ichneumoninae from Peruvian Amazonia$|"
                r"^ZooKeys 1178: 69–76 \(2023\), DOI: 10\.3897/zookeys\.1178\.108929$|^\d{2}$")
LABELS = ("Type species", "Diagnosis", "Description", "Head", "Mesosoma", "Wings", "Metasoma", "Etymology",
          "Comments", "Colour", "Male", "Materials examined", "Distribution", "Biology")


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
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^https://zoobank|^Figs? \d",
                                   strict=True)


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


def complete(cur, genus_id, sid, src, apply):
    g = cur.execute("SELECT type_species_id, zoobank_lsid FROM genera WHERE id = ?", (genus_id,)).fetchone()
    if g != (sid, GENUS_LSID):
        print(f"  genus: type species {EPITHET}, ZooBank act")
        if apply:
            cur.execute("UPDATE genera SET type_species_id = ?, zoobank_lsid = ?, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?", (sid, GENUS_LSID, genus_id))
            _log_change(cur, "genera", genus_id, "update", {"type_species_id": g[0], "zoobank_lsid": g[1]},
                        {"type_species_id": sid, "zoobank_lsid": GENUS_LSID}, src, "type species by original designation")
    keys = list(TYPE)
    old = cur.execute(f"SELECT {', '.join(keys)} FROM species WHERE id = ?", (sid,)).fetchone()
    if old != tuple(TYPE.values()):
        print(f"  {EPITHET} ({sid}): holotype ♀ MUSM, {TYPE['type_locality']}; ZooBank act")
        if apply:
            cur.execute(f"UPDATE species SET {', '.join(f'{k} = ?' for k in keys)}, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?", tuple(TYPE.values()) + (sid,))
            _log_change(cur, "species", sid, "update", dict(zip(keys, old)), TYPE, src, "holotype data from the paper")
    if not apply:
        return
    cite(cur, "genera", genus_id, src, OD_ROLE)
    cite(cur, "species", sid, src, OD_ROLE)
    if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
        for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                        ("locality", "Peru-Loreto", None), ("depository",) + MUSM):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge et al. 2023"))
            cite(cur, "species_type_data", cur.lastrowid, src)
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)


def add_treatments(cur, genus_id, sid, src, apply):
    found = treatments()
    for kind, name, author, heading, pages in (("genus", GENUS, "Claridge, Sääksjärvi & Kaunisto, gen. nov.",
                                                GENUS_HEADING, "70-72"),
                                               ("species", f"{GENUS} {EPITHET}",
                                                "Claridge, Sääksjärvi & Kaunisto, sp. nov.", SPECIES_HEADING,
                                                "72-74")):
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(found[heading])} chars, pp. {pages}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, sid if kind == "species" else None, name, author, found[heading], src, pages,
                         pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def drop_pensoft_treatments(cur, src, apply):
    """The scraper's partial treatments duplicate the full ones; keep only the full ones."""
    rows = cur.execute("""SELECT pt.id, pt.genus_name, pt.species_epithet FROM pensoft_treatments pt
                          JOIN pensoft_articles pa ON pa.id = pt.pensoft_article_id
                          WHERE pa.source_id = ?""", (src,)).fetchall()
    if rows:
        print(f"  delete {len(rows)} partial Pensoft treatments")
    if not apply:
        return
    for row_id, genus, epithet in rows:
        cur.execute("DELETE FROM pensoft_treatments WHERE id = ?", (row_id,))
        _log_change(cur, "pensoft_treatments", row_id, "delete", {"taxon": f"{genus} {epithet or ''}".strip()},
                    None, src, "partial; superseded by the full monograph treatment")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus", "species"], help="print one treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatments()[GENUS_HEADING if args.show == "genus" else SPECIES_HEADING])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, EPITHET)).fetchone()[0]
        src = update_source(cur, args.apply)
        complete(cur, genus_id, sid, src, args.apply)
        add_treatments(cur, genus_id, sid, src, args.apply)
        drop_pensoft_treatments(cur, src, args.apply)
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
