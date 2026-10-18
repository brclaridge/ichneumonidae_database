"""
Ingest Claridge & Dal Pos 2024, Revision of Nearctic Eparces (Zootaxa 5453: 549-557).

Read from the PDF in Zotero (item IKTZSQS8).

  * Eparces australis sp. nov. was already in from a ZooBank import (source
    Claridge2024_1, no DOI). That source row is completed from the paper and
    the species gets its holotype (EMUS, Sapelo Island), ZooBank act, records
    (Arkansas, Florida, Georgia) and treatment.
  * E. quadriceps: the paper finds Cresson's lectotype is a male, not the
    female Taxapad records, and gives new state records. Its treatment and the
    New Hampshire record are added.

The 2026-03-14 batch had already entered this paper's quadriceps records but
cited them to Claridge2024 (the Saltagenes review); they are re-cited here. It
also entered Carex and Spartina as hosts of quadriceps and of a since-deleted
species. The paper names them only as plants the wasps were collected on and
says the hosts are unknown, so those host records are deleted.

The holotype label as printed reads "Florida; Alachua Co.; Georgia; McIntosh
Co.; Sapelo Island"; its coordinates and the paratypes with the same data are
Sapelo Island, Georgia, which is used as the type locality.

    python3 scripts/ingest_claridge2024_eparces.py --dry-run
    python3 scripts/ingest_claridge2024_eparces.py --apply
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/7DETHJM6")
SOURCE_KEY = "Claridge2024_1"
SOURCE = dict(authors="Claridge, Brandon; Dal Pos, Davide", year=2024,
              title="Revision of Nearctic Eparces (Hymenoptera: Ichneumonidae: Ichneumoninae): description Eparces "
                    "australis Claridge & Dal Pos sp. nov., nomenclatural notes, and new records of Eparces "
                    "quadriceps (Cresson, 1867)",
              journal="Zootaxa", volume="5453(4)", pages="549-557", doi="10.11646/zootaxa.5453.4.5",
              zotero_key="IKTZSQS8")
MISCITED_SOURCE = "Claridge2024"   # the Saltagenes review
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"

GENUS = "Eparces"
AUSTRALIS = dict(epithet="australis", zoobank_lsid="urn:lsid:zoobank.org:act:3376AB81-240F-4F7E-934B-5381DA43EBFC",
                 type_institution="EMUS", type_catalog_no="EMUSENT00006396",
                 type_locality="Sapelo Island, McIntosh Co., Georgia, USA")
AUSTRALIS_TYPE_DATA = [
    ("status", "holotype", None),
    ("sex", "female", None),
    ("locality", "U.S.A.-Georgia", None),
    ("depository", "Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA."),
]
AUSTRALIS_REGIONS = ["U.S.A.", "U.S.A.-Arkansas", "U.S.A.-Florida", "U.S.A.-Georgia"]
QUADRICEPS_NEW_REGIONS = ["U.S.A.-New Hampshire"]

HEADINGS = ["Eparces australis Claridge & Dal Pos sp. nov.", "Eparces quadriceps (Cresson, 1867)", "Acknowledgments"]
RUNNING_HEAD = r"Zootaxa 5453 \(4\) ©|^CLARIDGE & DAL POS$|^Revision of Nearctic Eparces$"
LABELS = ("Ichneumon quadriceps", "Original type series", "Diagnosis", "Description", "Color", "Head", "Mesosoma",
          "Metasoma", "Male", "Material examined", "Distribution", "Etymology", "Comments")
TREATMENT_PAGES = {"australis": "550-552", "quadriceps": "552-555"}
HOST_PLANTS = ("Carex", "Spartina")


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def region_id(cur, name):
    return cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]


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


def complete_australis(cur, genus_id, src, apply):
    sid, *old = cur.execute("SELECT id, zoobank_lsid, type_institution, type_catalog_no, type_locality FROM species "
                            "WHERE genus_id = ? AND epithet = ?", (genus_id, AUSTRALIS["epithet"])).fetchone()
    fields = {k: v for k, v in AUSTRALIS.items() if k != "epithet"}
    old = dict(zip(fields, old))
    changed = {k: v for k, v in fields.items() if old[k] != v}
    if changed:
        print(f"  australis ({sid}): set {', '.join(changed)}")
        if apply:
            cur.execute(f"UPDATE species SET {', '.join(f'{k} = ?' for k in changed)}, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?", list(changed.values()) + [sid])
            _log_change(cur, "species", sid, "update", {k: old[k] for k in changed}, changed, src,
                        "holotype data from the paper")
    if apply:
        cite(cur, "species", sid, src, OD_ROLE)
    if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
        print(f"    type data: holotype ♀ EMUS, U.S.A.-Georgia")
        if apply:
            for category, value, detail in AUSTRALIS_TYPE_DATA:
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge & Dal Pos 2024"))
                cite(cur, "species_type_data", cur.lastrowid, src)
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone() and apply:
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)
    add_regions(cur, sid, "australis", AUSTRALIS_REGIONS, src, apply)
    return sid


def add_regions(cur, sid, label, regions, src, apply):
    for name in regions:
        rid = region_id(cur, name)
        if cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid)).fetchone():
            continue
        print(f"    {label}: distribution {name}")
        if apply:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, rid, src))
            cite(cur, "distributions", cur.lastrowid, src)


def fix_quadriceps(cur, genus_id, src, apply):
    sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = 'quadriceps'", (genus_id,)).fetchone()[0]
    wrong = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (MISCITED_SOURCE,)).fetchone()[0]

    for dist_id, name in cur.execute("""SELECT d.id, r.name FROM distributions d JOIN regions r ON r.id = d.region_id
                                        WHERE d.species_id = ? AND d.source_id = ?""", (sid, wrong)).fetchall():
        print(f"    quadriceps: re-cite {name} from {MISCITED_SOURCE} to {SOURCE_KEY}")
        if apply:
            cur.execute("UPDATE distributions SET source_id = ? WHERE id = ?", (src, dist_id))
            cur.execute("UPDATE record_sources SET source_id = ? WHERE table_name = 'distributions' AND record_id = ? "
                        "AND source_id = ?", (src, dist_id, wrong))
            _log_change(cur, "distributions", dist_id, "update", {"source_id": wrong}, {"source_id": src}, src,
                        "record from the Eparces revision, miscited by the 2026-03-14 batch")
    add_regions(cur, sid, "quadriceps", QUADRICEPS_NEW_REGIONS, src, apply)

    row = cur.execute("SELECT id, value FROM species_type_data WHERE species_id = ? AND category = 'sex'",
                      (sid,)).fetchone()
    if row and row[1] != "male":
        print(f"    quadriceps: lectotype sex {row[1]} -> male")
        if apply:
            cur.execute("UPDATE species_type_data SET value = 'male', notes = ? WHERE id = ?",
                        ("Claridge & Dal Pos 2024: the lectotype is a male", row[0]))
            cite(cur, "species_type_data", row[0], src)
            _log_change(cur, "species_type_data", row[0], "update", {"value": row[1]}, {"value": "male"}, src,
                        "lectotype examined by Dal Pos")
    return sid


def delete_plant_hosts(cur, src, apply):
    wrong = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (MISCITED_SOURCE,)).fetchone()[0]
    rows = cur.execute(f"""SELECT h.id, h.parasitoid_species_id, h.host_id, ht.family, ht.genus
                           FROM host_records h JOIN host_taxa ht ON ht.id = h.host_id
                           WHERE h.source_id = ? AND ht.genus IN ({', '.join('?' * len(HOST_PLANTS))})""",
                       (wrong,) + HOST_PLANTS).fetchall()
    for hid, parasitoid, host_id, family, genus in rows:
        print(f"  delete host record {hid}: {genus} ({family}) on species {parasitoid}")
        if apply:
            cur.execute("DELETE FROM record_sources WHERE table_name = 'host_records' AND record_id = ?", (hid,))
            cur.execute("DELETE FROM host_records WHERE id = ?", (hid,))
            _log_change(cur, "host_records", hid, "delete",
                        {"parasitoid_species_id": parasitoid, "host_id": host_id, "source_id": wrong}, None, src,
                        "a plant the wasps were collected on, not a host (Claridge & Dal Pos 2024)")
    for host_id in {r[2] for r in rows}:
        if apply and not cur.execute("SELECT 1 FROM host_records WHERE host_id = ?", (host_id,)).fetchone():
            old = cur.execute("SELECT family, genus FROM host_taxa WHERE id = ?", (host_id,)).fetchone()
            cur.execute("DELETE FROM host_taxa WHERE id = ?", (host_id,))
            _log_change(cur, "host_taxa", host_id, "delete", {"family": old[0], "genus": old[1]}, None, src,
                        "no host records left")


def add_treatments(cur, genus_id, ids, src, apply):
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs? |^urn:lsid")
    for heading, body in found.items():
        epithet = heading.split()[1]
        name = f"{GENUS} {epithet}"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_name_raw = ?",
                       (src, name)).fetchone():
            continue
        print(f"  add treatment for {name} ({len(body)} chars, pp. {TREATMENT_PAGES[epithet]})")
        if apply:
            author = "Claridge & Dal Pos sp. nov." if epithet == "australis" else "(Cresson, 1867)"
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (genus_id, ids[epithet], name, author, body, src, TREATMENT_PAGES[epithet],
                         pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["australis", "quadriceps"], help="print one extracted treatment and exit")
    args = ap.parse_args()

    if args.show:
        found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs? |^urn:lsid")
        print(next(md for h, md in found.items() if h.split()[1] == args.show))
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
        ids = {"australis": complete_australis(cur, genus_id, src, args.apply),
               "quadriceps": fix_quadriceps(cur, genus_id, src, args.apply)}
        delete_plant_hosts(cur, src, args.apply)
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
