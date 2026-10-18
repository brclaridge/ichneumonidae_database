"""
Ingest Bordera, González-Moreno, Khalaim & Sääksjärvi 2014, North American Clistopyga (Can. Entomol. 146: 355-414).

Read from the PDF in Zotero (item XLES87YP), the journal's early-view version
(pages 1-60; the printed pages are 354 higher, which is what source_page
holds). The paper is in two columns, so it is read a column at a time.

Taxapad already cites this paper for the five new species, their type data,
combinations, the 99 distribution records and the two synonymies
(covarrubiasi under recurva, sauberi under canadensis), so none of that is
touched. This adds the DOI, the genus treatment, treatments for all 19
species and the key to North American species (32 couplets, parsed from the
text and checked couplet by couplet).

The PDF's font maps ♀, ♂ and = to "~", "#" and "5" (as in "4700 ft (=1430 m)",
checked against the page image); they are put back, and the decomposed
accents are recomposed.

Kept as published: C. henryi "Gauld, 1991" in its heading and the key
(Gauld, Ugalde & Hanson, 1998 in the abstract); "synonymysed", "puctures",
"Constance Bay, 9.VIII.1033".

    python3 scripts/ingest_bordera2014_clistopyga.py --dry-run
    python3 scripts/ingest_bordera2014_clistopyga.py --apply
"""

import argparse
import functools
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/RLTMH358")
COLUMNS = 252
PAGE_OFFSET = 354
SOURCE_KEY = "Bordera2014"
SOURCE = dict(doi="10.4039/tce.2013.74")
MODEL = "claude-opus-5-5 (text layer of the early-view PDF, read by column, cleaned)"
GENUS = "Clistopyga"

GENUS_HEADING = "Genus Clistopyga Gravenhorst, 1829"
KEY_HEADING = "Key to North American species of Clistopyga"
# epithet -> (first line of its heading, author_raw, early-view start page)
SPECIES = {
    "aenigmatica": ("Clistopyga aenigmatica Bordera", "Bordera and González-Moreno, new species", 9),
    "alutaria": ("Clistopyga alutaria Townes, 1960", "Townes, 1960", 19),
    "arizonica": ("Clistopyga arizonica Bordera and", "Bordera and González-Moreno, new species", 21),
    "atrata": ("Clistopyga atrata Cushman, 1922", "Cushman, 1922", 26),
    "californica": ("Clistopyga californica Khalaim and", "Khalaim and Hernández, 2008", 31),
    "calixtoi": ("Clistopyga calixtoi Gauld, 1991", "Gauld, 1991", 32),
    "canadensis": ("Clistopyga canadensis Provancher,", "Provancher, 1880", 34),
    "chaconi": ("Clistopyga chaconi Gauld, 1991", "Gauld, 1991", 36),
    "fernandezi": ("Clistopyga fernandezi Gauld, 1991", "Gauld, 1991", 38),
    "henryi": ("Clistopyga henryi Gauld, 1991", "Gauld, 1991", 39),
    "juliana": ("Clistopyga juliana Bordera and", "Bordera and González-Moreno, new species", 41),
    "maculifrons": ("Clistopyga maculifrons Cushman,", "Cushman, 1922", 42),
    "manni": ("Clistopyga manni Cushman, 1922", "Cushman, 1922", 44),
    "maya": ("Clistopyga maya González-Moreno", "González-Moreno and Bordera, new species", 46),
    "moraviae": ("Clistopyga moraviae Gauld, Ugalde,", "Gauld, Ugalde, and Hanson, 1998", 47),
    "nigrifrons": ("Clistopyga nigrifrons Cushman,", "Cushman, 1922", 49),
    "oaxacana": ("Clistopyga oaxacana GonzálezMoreno and Bordera, new species",
                 "González-Moreno and Bordera, new species", 50),
    "recurva": ("Clistopyga recurva (Say, 1835)", "(Say, 1835)", 52),
    "serricauda": ("Clistopyga serricauda Khalaim and", "Khalaim and Hernández, 2008", 56),
}
END_PAGE = 57   # Discussion


def nfd(s):
    return unicodedata.normalize("NFD", s)


HEADINGS = ([GENUS_HEADING, KEY_HEADING] + [nfd(h) for h, _, _ in SPECIES.values()] + ["Discussion"])
RUNNING_HEAD = r"^Can\. Entomol\. Vol\. 00, 2014$|^䉷 2014 Entomological Society of Canada$|^Bordera et al\.$|^\d{1,2}$"
LEAD = r"^\(Figs?\. |^and Gonz|^Moreno and Bordera|^and Bordera, new|^Gonz.*new species$|^and Hern.ndez, 2008$|^Hanson, 1998$|" \
       r"^1880$|^1922$|^Hern.ndez, 2008$"
LABELS = ("Material examined", "Paratypes", "Diagnosis", "Description", "Head", "Mesosoma", "Metasoma", "Colouration",
          "Female", "Male", "Variation", "Distribution", "Hosts", "Host", "Remarks", "Etymology")
# Nomenclature lines (name, author, year: page) open their own paragraphs.
NOMENCLATURE = r"^[A-Z][a-z]+( [a-z]+)? [A-Z].*\d{4}: \d"
GLYPHS = [("~", "♀"), ("#", "♂"), ("ı́", "í"),
          ("whitemarked", "white-marked")]   # printed "white-" at a line end; flow mode drops the hyphen


def fix_text(text):
    for wrong, right in GLYPHS:
        text = text.replace(wrong, right)
    text = re.sub(r"\(5(?=\d[\d.–-]* ?m\))", "(=", text)      # "(=1430 m)", "(=1070–1220 m)" after feet
    text = text.replace("(5tribe", "(=tribe")
    return unicodedata.normalize("NFC", text)


@functools.cache
def flow_lines():
    layout = pdf_treatments.pdf_text(PDF, layout=True, columns=COLUMNS)
    return pdf_treatments.restore_hyphens(pdf_treatments.pdf_text(PDF, columns=COLUMNS), layout).splitlines()


@functools.cache
def layout_text():
    return pdf_treatments.pdf_text(PDF, layout=True, columns=COLUMNS)


def treatments():
    bare = tuple(sorted({l.strip() for l in flow_lines() if re.match(NOMENCLATURE, l.strip())}))
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=LEAD, strict=True, bare=bare,
                                    caption=r"Fig\. \d+\.", columns=COLUMNS)
    out = {"genus": fix_text(found[GENUS_HEADING])}
    for epithet, (heading, _, _) in SPECIES.items():
        out[epithet] = fix_text(found[nfd(heading)])
    return out


def key_leads():
    """The key's leads in order, as (text, terminal), terminal being a couplet number or a taxon name."""
    lines = flow_lines()
    start = next(i for i, l in enumerate(lines) if l.strip() == KEY_HEADING)
    end = next(i for i, l in enumerate(lines) if l.strip() == nfd(SPECIES["aenigmatica"][0]))
    leads, buf = [], []
    for raw in lines[start + 1:end]:
        s = raw.strip()
        if not s or re.search(RUNNING_HEAD, s) or re.match(r"^\d+( \(\d+\))?\.$|^—$", s):
            continue
        buf.append(s)
        m = re.search(r"(?:\. ){2,}\.?\s*([^.\s].*)$", s)   # dot leaders, then a couplet number or a taxon
        if m:
            text = " ".join(buf)
            body, terminal = re.split(r"\s*(?:\. ){2,}\.?\s*", text, maxsplit=1)[0], m.group(1).strip()
            leads.append((fix_text(body.strip()), fix_text(terminal)))
            buf = []
    return leads


def build_key(ids):
    """Number the leads: couplet n's second lead is n*100+1; terminals are couplets or taxa."""
    leads = key_leads()
    if len(leads) != 64:
        raise SystemExit(f"parsed {len(leads)} key leads, expected 64")
    rows = []
    for k in range(32):
        n = k + 1
        for j, (text, terminal) in enumerate(leads[2 * k:2 * k + 2]):
            nxt = int(terminal) if terminal.isdigit() else None
            epithet = None if nxt else terminal.split()[1]
            if epithet and epithet not in ids:
                raise SystemExit(f"key lead {n}: unknown taxon {terminal!r}")
            rows.append((n if j == 0 else n * 100 + 1, str(n) if j == 0 else "—", text, nxt,
                         None if nxt else terminal, ids.get(epithet)))
    return rows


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


def pages(epithet):
    first = SPECIES[epithet][2]
    nxt = min(p for p in [q for _, _, q in SPECIES.values()] + [END_PAGE] if p > first)
    return f"{first + PAGE_OFFSET}-{max(first, nxt - 1) + PAGE_OFFSET}"


def add_treatments(cur, genus_id, ids, src, apply):
    texts = treatments()
    entries = [(None, GENUS, "Gravenhorst, 1829", texts["genus"], f"{4 + PAGE_OFFSET}-{6 + PAGE_OFFSET}")]
    entries += [(ids[e], f"{GENUS} {e}", author, texts[e], pages(e)) for e, (_, author, _) in SPECIES.items()]
    for sid, name, author, body, pp in entries:
        kind = "species" if sid else "genus"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, pp. {pp}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, sid, name, author, body, src, pp, layout_text(), MODEL))


def add_key(cur, genus_id, ids, src, apply):
    title = KEY_HEADING
    if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, title)).fetchone():
        return
    rows = build_key(ids)
    print(f"  add key ({len(rows)} leads, {sum(1 for r in rows if r[5])} linked)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, 'North America', 32, ?)""",
                (src, title, genus_id, "Couplets 1-19 for females, 20-32 for males. Figure numbers refer to the "
                                       "paper."))
    key_id = cur.lastrowid
    for order, (number, label, text, nxt, taxon, sid) in enumerate(rows):
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_species_id, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon, sid, order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus", "key"] + sorted(SPECIES), help="print a treatment or the key and exit")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in SPECIES}
        if args.show == "key":
            for row in build_key(ids):
                print(row[0], row[1], row[3] or row[4], "|", row[2])
            return
        if args.show:
            print(treatments()[args.show])
            return
        src = update_source(cur, args.apply)
        add_treatments(cur, genus_id, ids, src, args.apply)
        add_key(cur, genus_id, ids, src, args.apply)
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
