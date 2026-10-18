"""
Ingest Khalaim & López-Ortega 2022, Acropimpla teoceloana from Mexico (Russian Entomol. J. 31: 407-410).

Read from the PDF in Zotero (item L8IHQBN3).

Nothing from the paper was in. This adds the source, A. teoceloana Khalaim
(holotype female, UNAM, Teocelo, Veracruz) with type data and records, its
treatment, and the key to the North American species. A. tequila Khalaim, 2022
is not in ichdb and this paper gives no type data for it, so its key lead is
left unlinked.

The PDF prints ♀ as "$"; the holotype is the female described.

Kept as published: the key gives the ovipositor sheath as 1.1 × the hind tibia,
the description 1.6 ×.

    python3 scripts/ingest_khalaim2022_acropimpla.py --dry-run
    python3 scripts/ingest_khalaim2022_acropimpla.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/LT9CBSF7")
PAPER = dict(citation_key="Khalaim2022_acropimpla", authors="Khalaim, Andrey I.; López-Ortega, Maurilio", year=2022,
             title="A new species of Acropimpla Townes, 1960 (Hymenoptera: Ichneumonidae: Pimplinae) from Mexico",
             journal="Russian Entomological Journal", volume="31(4)", pages="407-410",
             doi="10.15298/rusentj.31.4.10", zotero_key="L8IHQBN3")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
GENUS, EPITHET = "Acropimpla", "teoceloana"
TYPE = dict(type_institution="UNAM", type_locality="Municipality Teocelo, Veracruz, Mexico")
UNAM = ("Mxc_mxc_unam", "Universidad Nacional Autonoma de Mexico, Mexico City, Mexico.")
REGIONS = ["Mexico", "Mexico-Veracruz"]

HEADINGS = ["Acropimpla teoceloana Khalaim, sp.n.", "KEY TO SPECIES OF ACROPIMPLA OCCURRING IN NORTH AMERICA"]
RUNNING_HEAD = r"^A\.I\. Khalaim, M\. López-Ortega$|^A new species of Acropimpla from Mexico$|^\d{1,3}$"
LABELS = ("MATERIAL EXAMINED", "COMPARISON", "DESCRIPTION", "Male", "ETYMOLOGY", "DISTRIBUTION")
CAPTION = r"Figs \d+[–-]\d+\. Acropimpla|Рис\. \d"
FIXES = {"Holotype: $": "Holotype: ♀", "lateromedi-an": "lateromedian"}   # ♀ glyph; word split across a figure

KEY_TITLE = "Key to species of Acropimpla occurring in North America"
KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Submetapleural carina absent. Mexico", None, "A. tequila Khalaim, 2022", "tequila"),
    (101, "—", "Submetapleural carina complete", 2, None, None),
    (2, "2", "Scutellum, postscutellum and metasomal tergites 1–4 extensively marked with brownish yellow (Figs 4, 7, "
             "9). Hind femur entirely reddish brown, without fuscous markings (Fig. 8). Propodeum with lateromedian "
             "longitudinal carinae developed mediodorsally, absent anteriorly and posteriorly (Fig. 4). Ovipositor "
             "sheath 1.1 times as long as hind tibia (Fig. 1). Mexico", None, "A. teoceloana Khalaim, sp.n.",
     "teoceloana"),
    (201, "—", "Scutellum, postscutellum and metasomal tergites 1–4 black. Hind femur reddish brown, but with a "
               "distinct blackish mark apically. Propodeum with lateromedian longitudinal carinae developed "
               "anteriorly. Ovipositor sheath about twice as long as hind tibia. USA and Canada", 3, None, None),
    (3, "3", "Fore wing with areolet receiving vein 2m-cu at or near its outer corner. Apex of ovipositor with a weak "
             "but distinct angle dorsally (as in Fig. 5). Hind femur with blackish mark in apical approximately 0.25",
     None, "A. alboricta (Cresson)", "alboricta"),
    (301, "—", "Fore wing with areolet receiving vein 2m-cu distinctly before its outer corner. Apex of ovipositor "
               "with weak and even curvature dorsally. Hind femur with blackish mark in apical approximately 0.15",
     None, "A. pronexus Townes", "pronexus"),
]


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def treatment():
    body = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs \d", strict=True,
                                   caption=CAPTION)[HEADINGS[0]]
    for wrong, right in FIXES.items():
        body = body.replace(wrong, right)
    return body


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", action="store_true", help="print the treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatment())
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus IS NULL",
                                             (GENUS,)).fetchone()
        src = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (PAPER["doi"],)).fetchone()
        src = src[0] if src else None
        if not src:
            print(f"  add source {PAPER['citation_key']}")
            if args.apply:
                cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi,
                                                    zotero_key)
                               VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi,
                                       :zotero_key)""", PAPER)
                src = cur.lastrowid
                _log_change(cur, "sources", src, "insert", None, {"citation_key": PAPER["citation_key"]}, src,
                            "read from the PDF in Zotero")
                cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                            "VALUES (?, ?, 'auto')", (src, subfamily_id))
        sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, EPITHET)).fetchone()
        if not sid:
            print(f"  add {GENUS} {EPITHET} Khalaim, 2022; holotype ♀ UNAM, {TYPE['type_locality']}")
            if args.apply:
                cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id,
                                                    type_institution, type_locality)
                               VALUES (?, ?, 'Khalaim', 2022, 'valid', ?, ?, ?)""",
                            (genus_id, EPITHET, src, TYPE["type_institution"], TYPE["type_locality"]))
                sid = cur.lastrowid
                _log_change(cur, "species", sid, "insert", None,
                            {"genus_id": genus_id, "epithet": EPITHET, "author": "Khalaim", "year": 2022}, src, "sp. n.")
                cite(cur, "species", sid, src, OD_ROLE)
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", "Mexico-Veracruz", None), ("depository",) + UNAM):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Khalaim & López-Ortega 2022"))
                    cite(cur, "species_type_data", cur.lastrowid, src)
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', 'current combination')", (sid, GENUS))
                cite(cur, "species_combinations", cur.lastrowid, src)
                for name in REGIONS:
                    rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
                    cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                                (sid, rid, src))
                    cite(cur, "distributions", cur.lastrowid, src)
        else:
            sid = sid[0]
        if not (src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                                    (src, sid)).fetchone()):
            body = treatment()
            print(f"  species treatment: {len(body)} chars, pp. 408-410")
            if args.apply:
                cur.execute("""INSERT INTO monograph_treatments
                                   (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                    source_id, source_page, raw_ocr, extractor_model)
                               VALUES ('species', ?, ?, ?, 'Khalaim, sp.n.', ?, ?, '408-410', ?, ?)""",
                            (genus_id, sid, f"{GENUS} {EPITHET}", body, src, pdf_treatments.pdf_text(PDF, layout=True),
                             MODEL))
        if not (src and cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ?", (src,)).fetchone()):
            print(f"  add key ({len(KEY)} leads)")
            if args.apply:
                cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                                scope_region, num_couplets, notes)
                               VALUES (?, ?, 'species', 'genus', ?, 'North America', 3, ?)""",
                            (src, KEY_TITLE, genus_id, "A. tequila is not in ichdb. Figure numbers refer to the paper."))
                key_id = cur.lastrowid
                for order, (number, label, text, nxt, taxon, epithet) in enumerate(KEY):
                    row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                      (genus_id, epithet)).fetchone() if epithet else None
                    cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text,
                                                             result_type, result_couplet, result_taxon_name,
                                                             result_species_id, sort_order)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                                 row[0] if row else None, order))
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
