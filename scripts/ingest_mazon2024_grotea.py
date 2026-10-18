"""
Ingest Mazón, Bordera & Broad 2024, new Grotea from Ecuador with a key to the Neotropical species (Neotrop. Entomol. 53: 868-879).

Read from the PDF in Zotero (item PH28HVGW), a column at a time.

Nothing from the paper was in. This adds the source; G. akakana and
G. romeri (holotypes female, LOUNAZ, Loja and Zamora Chinchipe) with type data
and records; the first Ecuadorian records of G. cundinamarquesa (with the
first description of its male), G. santandereana and G. surinamese; the
treatments; and the 26-couplet key to the Neotropical species, parsed from
the text and checked lead by lead. LOUNAZ had no depository code; it gets
Ecd_lja_lounaz.

Kept as published: the akakana diagnosis gives the ovipositor as about 3 × the
hind tibia, its description 2.6 ×; the romeri diagnosis 2.4-2.5 ×, its
description 2.0 ×; the cundinamarquesa male has 36 flagellomeres in the
description (26 dark plus 10 yellow in its colour notes) but 39 in the key;
"male nov." in the Fig. 2 caption.

    python3 scripts/ingest_mazon2024_grotea.py --dry-run
    python3 scripts/ingest_mazon2024_grotea.py --apply
"""

import argparse
import functools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/IWQN8EGR")
COLUMNS = 298
PAPER = dict(citation_key="Mazon2024_grotea", authors="Mazón, Marina; Bordera, Santiago; Broad, Gavin R.", year=2024,
             title="New Species of Grotea (Hymenoptera, Ichneumonidae, Labeninae) from Ecuador, with New Records and a "
                   "Key to the Neotropical Species",
             journal="Neotropical Entomology", volume="53(4)", pages="868-879", doi="10.1007/s13744-024-01166-1",
             zotero_key="PH28HVGW")
MODEL = "claude-opus-5-5 (text layer of the PDF, read by column, cleaned)"
OD_ROLE = "original_description"
GENUS = "Grotea"
LOUNAZ = ("Ecd_lja_lounaz", "Universidad Nacional de Loja, Loja, Ecuador.")
NB = "‑"   # the paper's non-breaking hyphen in Herrera-Flórez

NEW = {  # epithet -> (author, type locality, type-data region, records)
    "akakana": ("Mazón & Bordera", "Akakana community, San Lucas, Loja, Ecuador, 2940 m", "Ecuador-Loja",
                ["Ecuador", "Ecuador-Loja"]),
    "romeri": ("Mazón", "San Francisco Scientific Station, Zamora Chinchipe, Ecuador, 1858 m",
               "Ecuador-Zamora Chinchipe", ["Ecuador", "Ecuador-Zamora Chinchipe", "Ecuador-Pichincha"]),
}
RECORDS = {
    "cundinamarquesa": ["Ecuador", "Ecuador-Tungurahua"],
    "santandereana": ["Ecuador", "Ecuador-Zamora Chinchipe", "Ecuador-Loja"],
    "surinamese": ["Ecuador", "Ecuador-Zamora Chinchipe", "Ecuador-Sucumbíos"],
}
SPECIES = {  # heading -> (epithet, author_raw, pages)
    "Grotea akakana Mazón & Bordera, sp. nov.": ("akakana", "Mazón & Bordera, sp. nov.", "869-871"),
    f"Grotea cundinamarquesa Herrera{NB}Flórez, 2018": ("cundinamarquesa", "Herrera-Flórez, 2018", "871-872"),
    "Grotea romeri Mazón, sp. nov.": ("romeri", "Mazón, sp. nov.", "871-874"),
    f"Grotea santandereana Herrera{NB}Flórez, 2018": ("santandereana", "Herrera-Flórez, 2018", "875"),
    f"Grotea surinamese Herrera{NB}Flórez, 2019": ("surinamese", "Herrera-Flórez, 2019", "875"),
}
KEY_HEADING = "Key to the Neotropical species of Grotea"
HEADINGS = list(SPECIES) + ["New records for Ecuador", KEY_HEADING]
RUNNING_HEAD = (r"^New Species of Grotea \(Hymenoptera, Ichneumonidae, Labeninae\) from Ecuador, with New Records…$|"
                r"^M\. Mazón et al\.$|^\d{3}$|^Vol:\.\(1234567890\)$")
LABELS = ("Diagnosis", "Description of the male", "Description", "Head", "Mesosoma", "Metasoma", "Colour", "Color",
          "Male", "Variation", "Etymology", "Distribution", "Type material", "Material examined")
CAPTION = r"Fig\. \d+\s"   # the paper puts an en space and a thin space after the number


@functools.cache
def lines():
    layout = pdf_treatments.pdf_text(PDF, layout=True, columns=COLUMNS)
    return pdf_treatments.restore_hyphens(pdf_treatments.pdf_text(PDF, columns=COLUMNS), layout).splitlines()


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, strict=True, caption=CAPTION, columns=COLUMNS)


def key_leads():
    """The key's leads in order as (couplet, text, terminal)."""
    ls = lines()
    start = next(i for i, l in enumerate(ls) if l.strip() == KEY_HEADING)
    end = next(i for i, l in enumerate(ls) if l.startswith("Acknowledgements"))
    kept = pdf_treatments.clean_lines(ls[start + 1:end], RUNNING_HEAD, caption=CAPTION)
    leads, cur = [], None
    for s in kept:
        m = re.match(r"^(\d+)\. (.*)$|^-\. (.*)$", s)
        if m:
            cur = [int(m.group(1)) if m.group(1) else None, m.group(2) or m.group(3)]
            leads.append(cur)
        else:
            cur[1] += ("" if cur[1].endswith("…") else " ") + s
    out = []
    for number, text in leads:
        body, terminal = re.split(r"\s*…+\s*", text, maxsplit=1)
        out.append((number, body.strip().rstrip("."), re.sub(r"^[.…\s]+|[.…\s]+$", "", terminal)))
    return out


def build_key(ids):
    leads = key_leads()
    if len(leads) != 52:
        raise SystemExit(f"parsed {len(leads)} key leads, expected 52")
    rows = []
    for k in range(26):
        (n1, t1, x1), (n2, t2, x2) = leads[2 * k], leads[2 * k + 1]
        if n1 != k + 1 or n2 is not None:
            raise SystemExit(f"key couplet {k + 1} out of order: {n1}, {n2}")
        for number, label, text, terminal in ((k + 1, str(k + 1), t1, x1), ((k + 1) * 100 + 1, "-", t2, x2)):
            nxt = int(terminal) if terminal.isdigit() else None
            epithet = None if nxt else terminal.split()[1]
            if epithet and epithet not in ids:
                raise SystemExit(f"key couplet {k + 1}: unknown taxon {terminal!r}")
            rows.append((number, label, text, nxt, None if nxt else terminal, ids.get(epithet)))
    return rows


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def add_records(cur, sid, regions, src, apply):
    added = []
    for name in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
        row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?", (sid, rid)).fetchone()
        if row:
            if apply:
                cite(cur, "distributions", row[0], src)
            continue
        added.append(name)
        if apply:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, rid, src))
            cite(cur, "distributions", cur.lastrowid, src)
    return added


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", metavar="EPITHET_OR_key", help="print a treatment, or the key, and exit")
    args = ap.parse_args()
    apply = args.apply

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus IS NULL",
                                             (GENUS,)).fetchone()

        def ids():
            return {e: i for e, i in cur.execute("SELECT epithet, id FROM species WHERE genus_id = ?", (genus_id,))}

        if args.show == "key":
            known = dict(ids(), akakana=-1, romeri=-1)
            for r in build_key(known):
                print(r[0], r[1], r[3] or r[4], "|", r[2][:110])
            return
        if args.show:
            print(treatments()[next(h for h, v in SPECIES.items() if v[0] == args.show)])
            return

        src = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (PAPER["doi"],)).fetchone()
        src = src[0] if src else None
        if not src:
            print(f"  add source {PAPER['citation_key']}")
            if apply:
                cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi,
                                                    zotero_key)
                               VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi,
                                       :zotero_key)""", PAPER)
                src = cur.lastrowid
                _log_change(cur, "sources", src, "insert", None, {"citation_key": PAPER["citation_key"]}, src,
                            "read from the PDF in Zotero")
                cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                            "VALUES (?, ?, 'auto')", (src, subfamily_id))

        for epithet, (author, locality, region, regions) in NEW.items():
            if epithet in ids():
                continue
            print(f"  add {GENUS} {epithet} {author}, 2024; holotype ♀ LOUNAZ, {locality}")
            if not apply:
                continue
            cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id, type_institution,
                                                type_locality)
                           VALUES (?, ?, ?, 2024, 'valid', ?, 'LOUNAZ', ?)""", (genus_id, epithet, author, src, locality))
            sid = cur.lastrowid
            _log_change(cur, "species", sid, "insert", None, {"epithet": epithet, "author": author, "year": 2024}, src,
                        "sp. nov.")
            cite(cur, "species", sid, src, OD_ROLE)
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", region, None), ("depository",) + LOUNAZ):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Mazón et al. 2024"))
                cite(cur, "species_type_data", cur.lastrowid, src)
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', 'current combination')", (sid, GENUS))
            cite(cur, "species_combinations", cur.lastrowid, src)
            add_records(cur, sid, regions, src, apply)

        for epithet, regions in RECORDS.items():
            sid = ids()[epithet]
            added = add_records(cur, sid, regions, src, apply)
            if added:
                print(f"  {GENUS} {epithet}: add {', '.join(added)}")
            if apply:
                cite(cur, "species", sid, src)

        if not (src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ?", (src,)).fetchone()):
            found = treatments()
            for heading, (epithet, author, pages) in SPECIES.items():
                print(f"  species treatment {GENUS} {epithet}: {len(found[heading])} chars, pp. {pages}")
                if apply:
                    cur.execute("""INSERT INTO monograph_treatments
                                       (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw,
                                        body_md, source_id, source_page, raw_ocr, extractor_model)
                                   VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (genus_id, ids()[epithet], f"{GENUS} {epithet}", author, found[heading], src, pages,
                                 pdf_treatments.pdf_text(PDF, layout=True, columns=COLUMNS), MODEL))

        if not (src and cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ?", (src,)).fetchone()):
            rows = build_key(dict(ids(), akakana=None, romeri=None) if not apply else ids())
            print(f"  add key ({len(rows)} leads)")
            if apply:
                cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                                scope_region, num_couplets, notes)
                               VALUES (?, ?, 'species', 'genus', ?, 'Neotropical', 26, ?)""",
                            (src, KEY_HEADING, genus_id, "For females; most characters also work for males. Figure "
                                                         "numbers refer to the paper."))
                key_id = cur.lastrowid
                for order, (number, label, text, nxt, taxon, sid) in enumerate(rows):
                    cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text,
                                                             result_type, result_couplet, result_taxon_name,
                                                             result_species_id, sort_order)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon, sid, order))
        if apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
