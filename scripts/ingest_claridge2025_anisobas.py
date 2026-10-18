"""
Ingest Claridge & Forman 2025, Anisobas irwini and A. coloradensis records (Insecta Mundi 1123: 1-5).

Read from the PDF in Zotero (item GJYD54IA).

The paper was in twice: as Claridge2025 (2026-03-14 batch: the coloradensis
Arizona and Utah records and its hosts) and as a ZooBank stub, Claridge2025_1,
which held only A. irwini. The stub is folded into Claridge2025 and deleted.

  * A. irwini gets its holotype (female, EMUSENT00007951, 21 km S Globe, Gila
    Co., Arizona), Arizona record and treatment. The batch's Arizona record
    for it points at a species row that no longer exists; it is dropped.
  * A. coloradensis gets its treatment. Its two hosts were each entered twice,
    once with the subspecies run into the species field ("pallescens emmeli")
    and once split out; the run-together pair is dropped. The food plants
    (Eriogonum, Astragalus) stay in the text only.

Heinrich's (1962) South Dakota specimen of coloradensis, cited in the paper,
is not in ichdb; it is not added here, as it is Heinrich's record.

Kept as published: irwini has 26 flagellomeres in the diagnosis, 27 in the
description; the description's colour section says "Mesosoma brownish-red
except T7-8" for the metasoma; the second Emery Co. lot gives -110.945 for
the same locality as -110.415; "Schudder" and "leptocladom".

    python3 scripts/ingest_claridge2025_anisobas.py --dry-run
    python3 scripts/ingest_claridge2025_anisobas.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/QDE8FXCV")
SOURCE_KEY = "Claridge2025"
STUB_KEY = "Claridge2025_1"
SOURCE = dict(authors="Claridge, Brandon R.; Forman, Kyri A.", zotero_key="GJYD54IA")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Anisobas"
EMUS = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
IRWINI_TYPE = dict(type_institution="EMUS", type_catalog_no="EMUSENT00007951",
                   type_locality="21 km S Globe, Gila Co., Arizona, USA")
ORPHAN_DISTRIBUTION = 154943     # Arizona, species 77658 (no longer exists)
RUN_TOGETHER_HOSTS = ("pallescens emmeli", "shasta minihaha")

HEADINGS = ["Anisobas coloradensis (Cresson, 1877)", "Anisobas irwini Claridge, new species", "Acknowledgments"]
RUNNING_HEAD = r"^\d · May 30, 2025$|^Claridge and Forman$|^New species of Ichneumonidae$|^Insecta Mundi 1123 · \d$"
LABELS = ("Material examined", "Distribution", "Biology", "Diagnosis", "Description", "Male", "Etymology")
TREATMENTS = {  # epithet -> (heading, author_raw, page)
    "coloradensis": ("Anisobas coloradensis (Cresson, 1877)", "(Cresson, 1877)", "2-3"),
    "irwini": ("Anisobas irwini Claridge, new species", "Claridge, new species", "3-5"),
}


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
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Fig\. \d", strict=True)


def merge_sources(cur, irwini, apply):
    src = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()[0]
    cur.execute(f"SELECT {', '.join(SOURCE)} FROM sources WHERE id = ?", (src,))
    old = dict(zip(SOURCE, cur.fetchone()))
    changed = {k: v for k, v in SOURCE.items() if old[k] != v}
    if changed:
        print(f"  source {SOURCE_KEY} ({src}): set {', '.join(changed)}")
        if apply:
            cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?",
                        list(changed.values()) + [src])
            _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                        "completed from the PDF in Zotero")
    stub = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (STUB_KEY,)).fetchone()
    if stub:
        print(f"  fold ZooBank stub {STUB_KEY} ({stub[0]}) into {SOURCE_KEY}: irwini re-cited, stub deleted")
        if apply:
            cur.execute("UPDATE species SET source_id = ? WHERE id = ? AND source_id = ?", (src, irwini, stub[0]))
            _log_change(cur, "species", irwini, "update", {"source_id": stub[0]}, {"source_id": src}, src,
                        "duplicate ZooBank source")
            cur.execute("DELETE FROM sources WHERE id = ?", (stub[0],))
            _log_change(cur, "sources", stub[0], "delete", {"citation_key": STUB_KEY}, None, src,
                        f"duplicate of {SOURCE_KEY}")
    return src


def complete_irwini(cur, irwini, src, apply):
    old = cur.execute("SELECT type_institution, type_catalog_no, type_locality FROM species WHERE id = ?",
                      (irwini,)).fetchone()
    if old != tuple(IRWINI_TYPE.values()):
        print(f"  irwini ({irwini}): holotype ♀ {IRWINI_TYPE['type_catalog_no']}, {IRWINI_TYPE['type_locality']}")
        if apply:
            cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = ?", tuple(IRWINI_TYPE.values()) + (irwini,))
            _log_change(cur, "species", irwini, "update", dict(zip(IRWINI_TYPE, old)), IRWINI_TYPE, src,
                        "holotype data from the paper")
    if cur.execute("SELECT 1 FROM distributions WHERE id = ?", (ORPHAN_DISTRIBUTION,)).fetchone():
        print(f"  drop orphaned Arizona record {ORPHAN_DISTRIBUTION} (species 77658 no longer exists)")
        if apply:
            cur.execute("DELETE FROM record_sources WHERE table_name = 'distributions' AND record_id = ?",
                        (ORPHAN_DISTRIBUTION,))
            cur.execute("DELETE FROM distributions WHERE id = ?", (ORPHAN_DISTRIBUTION,))
            _log_change(cur, "distributions", ORPHAN_DISTRIBUTION, "delete",
                        {"species_id": 77658, "region": "U.S.A.-Arizona"}, None, src, "species row no longer exists")
    if not apply:
        return
    cite(cur, "species", irwini, src, OD_ROLE)
    if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (irwini,)).fetchone():
        for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                        ("locality", "U.S.A.-Arizona", None), ("depository",) + EMUS):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (irwini, category, value, detail, "Claridge & Forman 2025"))
            cite(cur, "species_type_data", cur.lastrowid, src)
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (irwini,)).fetchone():
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (irwini, GENUS, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)
    rid = cur.execute("SELECT id FROM regions WHERE name = 'U.S.A.-Arizona'").fetchone()[0]
    if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?", (irwini, rid)).fetchone():
        cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)", (irwini, rid, src))
        cite(cur, "distributions", cur.lastrowid, src)


def drop_duplicate_hosts(cur, coloradensis, src, apply):
    rows = cur.execute(f"""SELECT h.id, h.host_id, t.genus, t.species FROM host_records h
                           JOIN host_taxa t ON t.id = h.host_id
                           WHERE h.parasitoid_species_id = ? AND h.source_id = ?
                             AND t.species IN ({', '.join('?' * len(RUN_TOGETHER_HOSTS))})""",
                       (coloradensis, src) + RUN_TOGETHER_HOSTS).fetchall()
    for record_id, host_id, genus, species in rows:
        print(f"  drop duplicate host {genus} {species} (record {record_id}; kept with subspecies split out)")
        if not apply:
            continue
        cur.execute("DELETE FROM record_sources WHERE table_name = 'host_records' AND record_id = ?", (record_id,))
        cur.execute("DELETE FROM host_records WHERE id = ?", (record_id,))
        _log_change(cur, "host_records", record_id, "delete", {"host": f"{genus} {species}"}, None, src,
                    "duplicate of the record with the subspecies split out")
        if not cur.execute("SELECT 1 FROM host_records WHERE host_id = ?", (host_id,)).fetchone():
            cur.execute("DELETE FROM host_taxa WHERE id = ?", (host_id,))


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    for epithet, (heading, author, pages) in TREATMENTS.items():
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                       (src, ids[epithet])).fetchone():
            continue
        print(f"  {epithet}: treatment {len(found[heading])} chars, pp. {pages}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (genus_id, ids[epithet], f"{GENUS} {epithet}", author, found[heading], src, pages,
                         pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=sorted(TREATMENTS), help="print one treatment and exit")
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
        src = merge_sources(cur, ids["irwini"], args.apply)
        complete_irwini(cur, ids["irwini"], src, args.apply)
        drop_duplicate_hosts(cur, ids["coloradensis"], src, args.apply)
        add_treatments(cur, genus_id, ids, src, args.apply)
        if args.apply:
            cite(cur, "species", ids["coloradensis"], src)
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
