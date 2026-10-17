"""
Ingest Bordera, Mazón & Sääksjärvi 2016, Neotropical Atractodes I (Zootaxa 4137: 108-120).

Read from the PDF in Zotero (item 58KLYX8J). The paper describes four species,
all with types in AEIC:

  A. verapacensis   Guatemala (Baja Verapaz), Mexico (Veracruz)
  A. reijoi         Ecuador (Napo), Venezuela (Mérida)
  A. propodeator    Brazil (Santa Catarina)
  A. altoandinus    Chile ("La Raya, 4300 m")

and gives two keys, to the Neotropical species-groups and to the females of
the A. propodeator group. The paper places none of the species in a subgenus;
they go under Atractodes (Atractodes), as other post-Taxapad species in split
genera have.

The treatments are taken from the PDF's text layer by section, with running
heads and figure captions dropped and lines rejoined, rather than retyped.

Run add_missing_regions.py --apply first for the Ecuador, Venezuela and
Guatemala subdivisions.

    python3 scripts/ingest_bordera2016_atractodes.py --dry-run
    python3 scripts/ingest_bordera2016_atractodes.py --apply
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

PDF_DIR = Path("/home/brandon/Zotero_2022-09-25/storage/9Z8Y96BW")
PAPER = dict(citation_key="Bordera2016_atractodes",
             authors="Bordera, Santiago; Mazón, Marina; Sääksjärvi, Ilari E.", year=2016,
             title="The Neotropical species of Atractodes (Hymenoptera, Ichneumonidae, Cryptinae), I: "
                   "the A. propodeator and A. altoandinus species-groups",
             journal="Zootaxa", volume="4137(1)", pages="108-120", doi="10.11646/zootaxa.4137.1.8",
             zotero_key="58KLYX8J")

GENUS, SUBGENUS = "Atractodes", "Atractodes"
AUTHOR = "Bordera, Mazón & Sääksjärvi"
YEAR = 2016
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
DEPOSITORY = ("Usa_gvl_aei", "American Entomological Institute, 3005 S.W. 56th Avenue, Gainesville, Florida, "
                             "32608, U.S.A.")

# epithet -> (type locality, type-data locality, regions, pages)
SPECIES = {
    "verapacensis": ("9 km S Purulhá, Baja Verapaz, Guatemala", "Guatemala-Baja Verapaz",
                     ["Guatemala", "Guatemala-Baja Verapaz", "Mexico", "Mexico-Veracruz"], "110-114"),
    "reijoi": ("Sierra Azul (Hacienda Aragón), 2300 m, Napo, Ecuador", "Ecuador-Napo",
               ["Ecuador", "Ecuador-Napo", "Venezuela", "Venezuela-Mérida"], "114-116"),
    "propodeator": ("Nova Teutonia, Santa Catarina, Brazil", "Brazil-Santa Catarina",
                    ["Brazil", "Brazil-Santa Catarina"], "116-118"),
    "altoandinus": ("La Raya, 4300 m, Chile", "Chile", ["Chile"], "118-119"),
}
HEADINGS = [f"Atractodes {e} sp. nov." for e in SPECIES] + ["The Atractodes altoandinus species-group",
                                                            "Acknowledgements"]
LABELS = ("Diagnosis.", "Description.", "Head.", "Mesosoma", "Wings.", "Metasoma", "Colouration", "Male:",
          "Etymology.", "Type material.", "Other features", "Remarks.")

KEYS = [
    ("Key to the Neotropical species-groups of Atractodes", None,
     "Species-groups A and B are named in the paper as in preparation by Bordera et al.", [
         (1, "1", "Propodeum with a short dorsal face and a flat posterior face abruptly sloped downwards (Fig. 2A). "
                  "Posterior part of area basalis strongly elevated, almost reaching the level of postscutellum in "
                  "lateral view (Fig. 2A). Apex of scutellum with vertical wrinkles (Figs 6C–F). Median area of "
                  "propodeum strongly strigose transversally (Figs 6C–F). Junction of posterior transverse carina "
                  "and lateral longitudinal carina forming an angulate crest (Fig. 2A). Central flagellomeres of "
                  "female usually thicker than the distal ones (Figs 4B–C)",
          None, "Atractodes propodeator species-group", None),
         (101, "1 ’", "Propodeum more or less convex and uniformly sloped downwards posteriorly (Figs 2B–D). Area "
                      "basalis not conspicuously raised posteriorly, sometimes absent. Median area of propodeum "
                      "smooth or sculptured, exceptionally transversally strongly strigose. Apex of scutellum smooth "
                      "or punctate. Junction of posterior transverse carina and lateral longitudinal carina not "
                      "forming an angulate crest (Figs 2B–D). Flagellum usually thicker distally than in central part",
          2, None, None),
         (2, "2", "Mesopleuron densely and strongly punctate (Fig. 3A). Median area of propodeum coarsely and strongly "
                  "punctate or transversally strigose. Hind femur about 6.3–7.7 × as long as deep",
          None, "Atractodes species-group A", None),
         (201, "2 ’", "Mesopleuron mostly smooth (Figs 3B–D). Median area of propodeum smooth and shiny or variously "
                      "microsculptured but never as above. Hind femur at most 6.0 × as long as deep",
          3, None, None),
         (3, "3", "Tergite I very short, 2.7 × as long as broad, in lateral view strongly curved dorsally (Fig. 8C). "
                  "Propodeum strongly rugose-granulate, mat. Sternaulus reaching hind rim of mesopleuron (Fig. 8B), "
                  "posteriorly granulate. First flagellomere very short, about 3.0 × as long as broad (Figs 4E, 8B)",
          None, "Atractodes altoandinus species-group (A. altoandinus)", "altoandinus"),
         (301, "3 ’", "Tergite I longer, more than 3.6 × as long as broad, in lateral view from almost flat to "
                      "moderately curved dorsally. Propodeum shiny, smooth or variously sculptured but never strongly "
                      "rugose-granulate. Sternaulus usually not reaching hind rim of mesopleuron, posteriorly not "
                      "granulate. First flagellomere clearly longer, more than 5.0 × as long as broad",
          None, "Atractodes species-group B", None),
     ]),
    ("Key to females of the Atractodes propodeator species-group", "Neotropical",
     "Males of A. reijoi and A. propodeator are unknown.", [
         (1, "1", "Antenna with 20–21 flagellomeres (Fig. 4A). Seventh flagellomere 2.6–2.7 × as long as broad "
                  "(Fig. 4A). Ventral part of mesopleuron with long silvery setae (Fig. 6A). Body length: 5.7–7.2 mm. "
                  "Guatemala, Mexico",
          None, "A. verapacensis sp. nov.", "verapacensis"),
         (101, "1 ’", "Antenna with 19 flagellomeres (Figs 4B–C). Seventh flagellomere 1.7–2.1 × as long as broad "
                      "(Figs 4B–C). Ventral part of mesopleuron with relatively short silvery setae (Fig. 6B). Body "
                      "length: 9.0–12.6 mm. South America",
          2, None, None),
         (2, "2", "Metasomal tergites I–II and anterior third or tergite III dark brown to black, rest of tergites, "
                  "light orange (Fig. 7B). Antenna entirely dark brown (Fig. 5C). Ecuador, Venezuela",
          None, "A. reijoi sp. nov.", "reijoi"),
         (201, "2 ’", "Metasoma, except the black tergite I, entirely red-orange (Fig. 7C). Basal half of antenna "
                      "bright yellow, the rest dark brown (Fig. 5D). Brazil",
          None, "A. propodeator sp. nov.", "propodeator"),
     ]),
]


def pdf_text(layout=False):
    pdf = next(PDF_DIR.glob("*.pdf"))
    return subprocess.run(["pdftotext"] + (["-layout"] if layout else []) + [str(pdf), "-"],
                          capture_output=True, text=True, check=True).stdout


def clean_lines(lines):
    """Drop running heads, folios and figure captions from a stretch of the text layer."""
    out, in_caption = [], False
    for line in lines:
        s = line.strip()
        if in_caption:
            in_caption = bool(s)
            continue
        if s.startswith("FIGURE "):
            in_caption = True
            continue
        if not s or re.search(r"Zootaxa 4137 \(1\) ©|^BORDERA ET AL\.$|^ATRACTODES PROPODEATOR AND", s):
            continue
        out.append(s)
    return out


def to_markdown(lines):
    """Rejoin wrapped lines into paragraphs, one per labelled section, label in bold."""
    paras = []
    for s in lines:
        if s.startswith(LABELS) or not paras:
            paras.append(s)
        elif paras[-1].endswith(("–", "-")) and not paras[-1].endswith(" -"):
            paras[-1] += s
        else:
            paras[-1] += " " + s
    md = []
    for p in paras:
        m = re.match(r"^(Diagnosis\.|Description\.|Head\.-?|Mesosoma(?: \([^)]*\))?\.|Wings\.|Metasoma(?: \([^)]*\))?\.|"
                     r"Colouration(?: \([^)]*\))?\.|Male:|Etymology\.|Type material\.|Other features|Remarks\.)", p)
        md.append(f"**{m.group(1)}**{p[m.end():]}" if m else p)
    return "\n\n".join(md) + "\n"


def restore_hyphens(text, layout):
    """pdftotext's flow mode drops the hyphen at every line break, compound or not.
    Put it back where the same compound is printed hyphenated mid-line elsewhere."""
    for a, b in set(re.findall(r"([A-Za-z]+)-[ \t]*\n\s*([a-z]+)", layout)):
        if re.search(rf"\b{a}-{b}\b", layout):
            text = re.sub(rf"\b{a}{b}\b", f"{a}-{b}", text)
    return text


def treatments():
    layout = pdf_text(layout=True)
    lines = restore_hyphens(pdf_text(), layout).splitlines()
    starts = {h: i for i, l in enumerate(lines) for h in HEADINGS if l.strip() == h}
    order = sorted(starts.items(), key=lambda kv: kv[1])
    out = {}
    for (heading, start), (_, end) in zip(order, order[1:]):
        if heading.endswith("sp. nov."):
            body = clean_lines(lines[start + 1:end])
            if body and body[0].startswith("(Fig"):
                body = body[1:]
            out[heading.split()[1]] = to_markdown(body)
    return out


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def ensure_source(cur, subfamily_id, apply):
    row = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (PAPER["doi"],)).fetchone()
    if row:
        return row[0]
    print(f"  add source {PAPER['citation_key']}")
    if not apply:
        return None
    cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, zotero_key)
                   VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi, :zotero_key)""",
                PAPER)
    src = cur.lastrowid
    _log_change(cur, "sources", src, "insert", None, {"citation_key": PAPER["citation_key"]}, src,
                "read from the PDF in Zotero")
    cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                (src, subfamily_id))
    return src


def add_species(cur, genus_id, src, texts, apply):
    for epithet, (type_locality, td_locality, regions, pages) in SPECIES.items():
        row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, epithet)).fetchone()
        if row:
            continue
        print(f"  add {GENUS} ({SUBGENUS}) {epithet} {AUTHOR}, {YEAR}  holotype ♀ AEIC, {type_locality}")
        print(f"    regions: {', '.join(regions)}; treatment {len(texts[epithet])} chars, pp. {pages}")
        if not apply:
            continue
        cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id,
                                            type_institution, type_locality)
                       VALUES (?, ?, ?, ?, 'valid', ?, 'AEIC', ?)""",
                    (genus_id, epithet, AUTHOR, YEAR, src, type_locality))
        sid = cur.lastrowid
        _log_change(cur, "species", sid, "insert", None,
                    {"genus_id": genus_id, "epithet": epithet, "author": AUTHOR, "year": YEAR}, src, "sp. nov.")
        cite(cur, "species", sid, src, OD_ROLE)
        for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                        ("locality", td_locality, None), ("depository",) + DEPOSITORY):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Bordera et al. 2016"))
            cite(cur, "species_type_data", cur.lastrowid, src)
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)
        for region in regions:
            region_id = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (sid, region_id, src))
            cite(cur, "distributions", cur.lastrowid, src)
        cur.execute("""INSERT INTO monograph_treatments
                           (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                            source_id, source_page, raw_ocr, extractor_model)
                       VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (genus_id, sid, f"{GENUS} {epithet}", f"{AUTHOR} sp. nov.", texts[epithet], src, pages,
                     pdf_text(layout=True), MODEL))


def add_keys(cur, genus_id, src, apply):
    for title, region, notes, leads in KEYS:
        if src and cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?",
                               (src, title)).fetchone():
            continue
        print(f"  add key '{title}' ({len(leads)} leads)")
        if not apply:
            continue
        cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                        scope_region, num_couplets, notes)
                       VALUES (?, ?, 'species', 'genus', ?, ?, ?, ?)""",
                    (src, title, genus_id, region or "Neotropical", len(leads) // 2, notes))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, taxon, epithet) in enumerate(leads):
            sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                              (genus_id, epithet)).fetchone() if epithet else None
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
    g.add_argument("--show", metavar="EPITHET", help="print one extracted treatment and exit")
    args = ap.parse_args()

    texts = treatments()
    if args.show:
        print(texts[args.show])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus = ?",
                                             (GENUS, SUBGENUS)).fetchone()
        src = ensure_source(cur, subfamily_id, args.apply)
        add_species(cur, genus_id, src, texts, args.apply)
        add_keys(cur, genus_id, src, args.apply)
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
