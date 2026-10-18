"""
Ingest Claridge 2021, Revision of Nearctic Heterischnus (J. Hymenopt. Res. 85: 57-79).

Read from the PDF in Zotero (item DFRLCNMX); the paper is CC BY 4.0.

The 2026-03-14 batch and the Pensoft scraper already put in H. mexicanus, the
distribution and host records, the key, the 12 figures and partial Pensoft
treatments (diagnosis, material, distribution; no descriptions). This adds:
  * mexicanus's holotype (female, EMUSENT00000197, 6 mi W Saltillo, Coahuila),
    ZooBank act, type data and current combination;
  * full treatments for the genus and the four species;
  * this paper as a citation on the species and on the records it confirms
    that were cited only to Taxapad (e.g. huardi in Alberta, New York);
  * the author's full name and the Zotero key on the source.
The partial Pensoft treatments are then deleted, so each taxon has one
treatment on IoNA.

The paper's plants (Pelargonium, Abies, Salix) stay in the text; Bragg's
Amblyptilia pica record for huardi was already in from Taxapad.

Kept as published: "Supraclypeal area rugulose-punctate" given twice in the
bicolorator head description; the mexicanus distribution cites Fig. 11 for the
map (Fig. 12); "ect.", "Müeller", "1♀♀".

    python3 scripts/ingest_claridge2021_heterischnus.py --dry-run
    python3 scripts/ingest_claridge2021_heterischnus.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/TRW5S6AW")
SOURCE_KEY = "Claridge2021a"
SOURCE = dict(authors="Claridge, Brandon", zotero_key="DFRLCNMX")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Heterischnus"
EMUS = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
MEXICANUS_TYPE = dict(type_institution="EMUS", type_catalog_no="EMUSENT00000197",
                      type_locality="6 mi. west of Saltillo, Coahuila, Mexico",
                      zoobank_lsid="urn:lsid:zoobank.org:act:C665E98C-D2E7-4EDB-A6AF-181C26B1DB50")

GENUS_HEADING = "Heterischnus Wesmael, 1859"
SPECIES = {  # epithet -> (heading, author_raw, pages, regions in the material examined)
    "bicolorator": ("Heterischnus bicolorator (Aubert)", "(Aubert)", "60-62",
                    ["Canada-British Columbia", "U.S.A.-Alaska"]),
    "coloradensis": ("Heterischnus coloradensis (Cushman)", "(Cushman)", "62-66",
                     ["U.S.A.", "U.S.A.-California", "U.S.A.-Colorado", "U.S.A.-Idaho", "U.S.A.-Montana",
                      "U.S.A.-Nevada", "U.S.A.-Oregon", "U.S.A.-Utah", "U.S.A.-Wyoming"]),
    "huardi": ("Heterischnus huardi (Provancher)", "(Provancher)", "66-73",
               ["Canada", "Canada-Alberta", "Canada-British Columbia", "Canada-Ontario", "Canada-Saskatchewan",
                "Canada-Yukon Territory", "U.S.A.", "U.S.A.-Alaska", "U.S.A.-California", "U.S.A.-Colorado",
                "U.S.A.-Idaho", "U.S.A.-Maine", "U.S.A.-Massachusetts", "U.S.A.-Michigan", "U.S.A.-New York",
                "U.S.A.-North Carolina", "U.S.A.-Ohio", "U.S.A.-Oregon", "U.S.A.-Pennsylvania", "U.S.A.-Utah",
                "U.S.A.-Washington", "U.S.A.-West Virginia"]),
    "mexicanus": ("Heterischnus mexicanus sp. nov.", "Claridge sp. nov.", "73-76",
                  ["Mexico", "Mexico-Coahuila", "Mexico-Puebla", "U.S.A.-Arizona", "U.S.A.-Texas"]),
}
HEADINGS = [GENUS_HEADING, "Key to the Nearctic species of Heterischnus"] + [h for h, *_ in SPECIES.values()] \
    + ["Acknowledgments"]
RUNNING_HEAD = (r"^Brandon Claridge / Journal of Hymenoptera Research 85: 57–79 \(2021\)$|"
                r"^Revision of Nearctic Heterischnus \(Hymenoptera, Ichneumonidae, Ichneumoninae\)$|^\d{2}$")
LABELS = ("Generic diagnosis", "Diagnosis", "Description", "Color", "Head", "Mesosoma", "Metasoma", "Male",
          "Material examined", "Distribution and biology", "Comments", "Etymology")
# Words split by a hyphen at a page break, which flow mode keeps.
PAGE_BREAKS = {"EMUSE-NT": "EMUSENT", "Na-tional": "National", "rugulose-punc-tate": "rugulose-punctate"}
BARE = ("Heterischnus Wesmael, 1859:", "Rhexidermus ", "Rhexidermis ", "Posocentrus ", "Ischnopsidea ",
        "Aethiopischnus ", "Phaeogenes ")


def cite(cur, table, record_id, src, role="primary"):
    """One record_sources row per record and source; an original description outranks 'primary'."""
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
        return True
    if role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))
    return False


def treatments():
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs? \d|^http://zoobank",
                                    strict=True, bare=BARE)
    for heading, body in found.items():
        for wrong, right in PAGE_BREAKS.items():
            body = body.replace(wrong, right)
        found[heading] = body
    return found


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


def complete_mexicanus(cur, sid, src, apply):
    keys = list(MEXICANUS_TYPE)
    old = cur.execute(f"SELECT {', '.join(keys)} FROM species WHERE id = ?", (sid,)).fetchone()
    if old != tuple(MEXICANUS_TYPE.values()):
        print(f"  mexicanus ({sid}): holotype ♀ {MEXICANUS_TYPE['type_catalog_no']}, "
              f"{MEXICANUS_TYPE['type_locality']}; ZooBank act")
        if apply:
            cur.execute(f"UPDATE species SET {', '.join(f'{k} = ?' for k in keys)}, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?", tuple(MEXICANUS_TYPE.values()) + (sid,))
            _log_change(cur, "species", sid, "update", dict(zip(keys, old)), MEXICANUS_TYPE, src,
                        "holotype data from the paper")
    if not apply:
        return
    cite(cur, "species", sid, src, OD_ROLE)
    if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
        for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                        ("locality", "Mexico-Coahuila", None), ("depository",) + EMUS):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge 2021"))
            cite(cur, "species_type_data", cur.lastrowid, src)
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)


def cite_records(cur, ids, src, apply):
    for epithet, (*_, regions) in SPECIES.items():
        sid = ids[epithet]
        missing = [name for name in regions if not cur.execute(
            "SELECT 1 FROM distributions d JOIN regions r ON r.id = d.region_id WHERE d.species_id = ? AND r.name = ?",
            (sid, name)).fetchone()]
        if missing:
            raise SystemExit(f"{epithet}: no distribution record for {missing}; add before citing")
        uncited = cur.execute(f"""SELECT d.id, r.name FROM distributions d JOIN regions r ON r.id = d.region_id
                                  WHERE d.species_id = ? AND r.name IN ({', '.join('?' * len(regions))})
                                    AND NOT EXISTS (SELECT 1 FROM record_sources rs
                                                    WHERE rs.table_name = 'distributions'
                                                      AND rs.record_id = d.id AND rs.source_id = ?)""",
                              [sid] + regions + [src]).fetchall()
        if uncited:
            print(f"  {epithet}: cite on {', '.join(name for _, name in uncited)}")
        if apply:
            cite(cur, "species", sid, src)
            for dist_id, _ in uncited:
                cite(cur, "distributions", dist_id, src)


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    entries = [(None, GENUS, "Wesmael, 1859", found[GENUS_HEADING], "58-59")]
    entries += [(ids[e], f"{GENUS} {e}", author, found[heading], pages)
                for e, (heading, author, pages, _) in SPECIES.items()]
    for sid, name, author, body, pages in entries:
        kind = "species" if sid else "genus"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, pp. {pages}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, sid, name, author, body, src, pages,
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
    g.add_argument("--show", choices=["genus"] + sorted(SPECIES), help="print one treatment and exit")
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
        src = update_source(cur, args.apply)
        complete_mexicanus(cur, ids["mexicanus"], src, args.apply)
        cite_records(cur, ids, src, args.apply)
        add_treatments(cur, genus_id, ids, src, args.apply)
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
