"""
Ingest Broad & Kuslitzky 2019, a new Rodrigama from Israel (Zootaxa 4567: 193-200).

The paper does two things:

  * describes Rodrigama freidbergi Broad & Kuslitzky sp. nov. from 11 Israeli
    specimens (holotype female, Zomet haEla, TAU);
  * transfers Pimplaetus taishanensis He 1996 to Rodrigama (comb. nov.).

Zootaxa has no XML feed, so everything here was read off the PDF in Zotero
(item RXI2TGV2). The species gets its type data, its Israeli records and the
treatment prose (diagnosis, description, etymology) as a monograph_treatments
row, which the IoNA species page renders. The transfer goes through
reclassify.move_species like any other.

Paratype localities are filed under the districts they fall in where that is
unambiguous (Carmel: Haifa; Almagor, Har Meron, Allone Abba: Northern). The
Elah Valley sites (holotype, one paratype) are left at country level.

The authors spell the new combination "taishanense", treating Rodrigama as
neuter. We treat it as feminine (an arbitrary name ending in -a, ICZN 30.2.4;
followed by longissima, maculata and koreana), so the epithet stays taishanensis.

    python3 scripts/ingest_broad2019_rodrigama.py --dry-run
    python3 scripts/ingest_broad2019_rodrigama.py --apply
"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, move_species

PAPER_DOI = "10.11646/zootaxa.4567.1.12"
ZOTERO_KEY = "RXI2TGV2"
PDF = Path("/home/brandon/Zotero_2022-09-25/storage/E6GIR2MP/"
           "Broad and Kuslitzky - 2019 - A new species of Rodrigama Gauld (Hymenoptera Ich.pdf")
PAGES = "193-200"
AUTHORS = "Broad, Gavin R.; Kuslitzky, Wolf S."

GENUS = "Rodrigama"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"

NEW_EPITHET = "freidbergi"
NEW_AUTHOR = "Broad & Kuslitzky"
NEW_YEAR = 2019
TYPE_INSTITUTION = "TAU"
TYPE_LOCALITY = "Ẕomet haEla, Israel"
TYPE_DATA = [
    ("status", "holotype", None),
    ("sex", "female", None),
    ("locality", "Israel", None),
    ("depository", "Isr_tlv_tau", "The Steinhardt Museum of Natural History, Tel Aviv University, Israel."),
]
REGIONS = {
    "Israel": "holotype and paratypes",
    "Israel-Haifa District": "paratype: Carmel",
    "Israel-Northern District": "paratypes: Almagor, Har Meron, Allone Abba",
}

TRANSFER_EPITHET = "taishanensis"
TRANSFER_FROM = "Pimplaetus"

TREATMENT_PAGES = "194-199"
TREATMENT_MD = """\
**Type material.** Holotype ♀: 'ISRAEL: Ẕomet haEla 2.iv.1999 A. FREIDBERG' (TAU). Paratypes: 1♀, Carmel \
29.iii.1988, P. Rapid (TAU); 1♀, Almagor, N. of Kineret, Malaise trap 1–6.vi.2001, W. Kuslitzky (NHMUK); 1♂, Har \
Meron 32°58'N 35°26'E, 25.iv.2002, camping under Kefar Meron, 600m, A. Freidberg (TAU); 1♀, Emeq haEla 31°41'N \
34°58'E, 10.iv.2006, W. Kuslitzky (TAU); 1♂, Har Meron 32°59'N 35°24'E, Malaise trap 20.iv.2007, T. Levanony (TAU); \
1♂, same data (NHMUK); 1♀, same data (ZIN); 1♀, same data except 30.iv.2007 (TAU); 1♀, Allone Abba, 32°43'N \
35°09'E, Malaise trap 5–31.iii.2013, W. Kuslitzky (TAU); 1♀, same data (ZIN).

**Diagnosis.** This species can be distinguished from all congeners by the combination of a strongly striate groove \
across the pronotum, strongly transversely rugose mesoscutum, the lack of an epicnemial carina, the slightly clavate \
antenna and (in females) the strongly strigose/striate metasoma. *Rodrigama freidbergi* is most similar to \
*R. taishanense* (He 1996) new combination, but the latter species has the ventral section of the epicnemial carina \
and lacks transverse striae across the notauli. These two species share a relatively short first metasomal segment \
and slightly clavate antennae.

**Description. Female.** Head and mesosoma with long, dense setae. Malar space about 0.4× basal width of mandible; \
mandibles twisted so that inner edge is angled dorsally when mandible open; inner edge carinate; eyes slightly \
converging ventrally; frons parallel-sided, slightly wider than face; transverse width of eye twice width of temple \
in lateral view; in dorsal view temples strongly narrowed, curved; occipital carina medially interrupted, ends \
sharply bent downwards; antenna with 29–31 flagellomeres, sub-clavate, distal flagellomeres slightly wider than \
proximal, distal ~4 flagellomeres (except very distal one) wider than long; scape truncate at very sharp angle, \
shortest (outer) length of scape equal to half width of first flagellar segment. Mesosoma twice as long as high. \
Pronotum with strongly impressed and transversely striate groove from epomia to ventroposterior corner, striate \
along posterior edge; area dorsal to this groove puncto-striate to rugose; pronotal collar long, medially with \
smooth raised projections anteriorly and posteriorly, with costate groove delimiting anteriorly-pointing triangle. \
Mesoscutum in front of scuto-scutellar groove 1.5× as long as wide in dorsal view; length of pubescence at centre of \
middle lobe about 2.8× as long as distance between adjoining punctures; with transverse rugae, strongest along path \
of notauli, weaker medio-laterally and absent medio-anteriorly; mesopleuron mostly punctate, striate anteriorly and \
ventral to subtegular ridge, speculum more sparsely punctate; mesopleural furrow costate ventrally, up to episternal \
scrobe; epicnemial carina absent; metapleuron reticulate-rugose to strigose; propodeum dorsally strigose, \
posteriorly and laterally rugose, with anterior part of lateromedian longitudinal carinae present, without swelling \
above spiracle; posterior transverse carina slightly stronger than strigosity, present medially, smooth and shining \
posterior to carina; legs elongate, hind coxa 2.5× maximum width; fore tibia with 4 widely spaced tooth-like \
projections on anterior face, fore and mid tibiae with two apical teeth on outer face, hind tibia with 3 or 4; all \
tarsi on inner side with thick brown bristles, 4th segment of hind tarsus with long bristle reaching middle of 5th \
segment. Metasoma with long setae but becoming shorter posteriorly; first metasomal tergite 3.4× as long as \
posteriorly wide, ⅔ length of mesosoma, evenly narrowing anterior of spiracles, very gradually widening posterior to \
spiracles, spiracle at anterior 0.4 of tergite, not protruding; posterior end of first metasomal sternite at \
posterior 0.55 of tergite; tergites 2–4 with median diamond-shaped convexities, delimited by grooves, as in other \
*Rodrigama* species; tergites with complex sculpture, mixture of diagonal and transverse striae, tergite 1 with \
transverse/arced striae on anterior half, mainly longitudinal striae in posterior half, strongly curving anteriorly, \
similar pattern on tergite 2 but striae mainly longitudinal/diagonal anteriorly, with some punctures, no striae \
posterior to arched groove, some indistinct rugosity, anterior thyridium present on tergite 2, same colour as rest \
of tergite, tergite 3 with mainly transverse striae except for strongly curved striae at posterior of raised central \
area, with admixed punctures noticeable on tergites 3–4, tergites 5–7 with mostly transverse strigosity/striae, \
tergite 8 smoother, punctate; ovipositor sheath 2.2× length of fore wing, setae gradually shorter towards apex, \
ovipositor tip with proximal 5 ridges inclivous and many more reclivous teeth distally.

**Colour.** Head black with inner orbit narrowly creamy white or pale yellow ventrally and dorsally, outer orbit \
narrowly creamy white / pale yellow ventrally. Mesosoma reddish brown with following parts black, including all \
edges between sclerites: propleuron, pronotum anteriorly, ventrally and narrowly posteriorly, notaular lines, narrow \
edges of mesoscutum, scuto-scutellar groove, speculum, mesopleural furrow, medial sternal groove; upper division of \
metapleuron, submetapleural carina and posterior rim of propodeum; tegula white on inner side. Fore and mid legs red \
with darkened trochanters, trochantelli and tarsi, coxae with dark stripes on outer (fore coxa) and inner (fore and \
mid coxae) faces, tibiae slightly darker, fore tibia with white patches proximally, distally and at proximal 0.4 (or \
lacking in smaller specimens), tarsi all dark brown; hind leg black with coxa mostly red (black on inner face and \
distally), small red patches distally on trochantellus and proximally on femur. Wings hyaline, veins and pterostigma \
black. Metasomal tergites black. Ovipositor brown, sheath black.

Fore wing 8.0–9.8 mm (8.5 mm in holotype), body length about 12–14 mm, ovipositor 15–18 mm.

**Male.** Similar to female but slightly smaller, fore wing length 7.0 mm, antenna with 33 flagellomeres. Colour \
pattern similar to that of female but darker, red of mesosoma restricted to small patches on mesoscutum, metapleuron \
and propodeum; fore leg with anterior face of fore tibia and first tarsomere entirely white, with white distal patch \
on femur, mid tibia with white proximal, sub-proximal and distal patches, hind tarsomeres 1–4 white (1st tarsomere \
black proximally). Metasoma mostly smooth and shining with small, shallow punctures dorsally, more punctate \
laterally, except 1st tergite mostly striate, laterally rugose; 8th tergite protruding, rounded posteriorly with \
stiff setae along rim, noticeably narrower than tergite 7 and edges strongly rolled; paramere largely membranous \
dorsally.

**Distribution.** Israel.

**Etymology.** This species is named after the dipterist Dr Amnon Freidberg (TAU) who collected the holotype and \
whose collecting efforts have made a great contribution to our knowledge of Israeli Ichneumonidae.
"""


def pdf_text():
    """The paper's text layer, kept with the treatment for audit."""
    try:
        return subprocess.run(["pdftotext", "-layout", str(PDF), "-"], capture_output=True, text=True,
                              check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def update_source(cur, apply):
    cur.execute("SELECT id, authors, pages, zotero_key FROM sources WHERE lower(doi) = ?", (PAPER_DOI,))
    src, authors, pages, zkey = cur.fetchone()
    if (authors, pages, zkey) != (AUTHORS, PAGES, ZOTERO_KEY):
        print(f"  source {src}: authors {authors!r} -> {AUTHORS!r}, pages {pages!r} -> {PAGES!r}, "
              f"zotero_key {zkey!r} -> {ZOTERO_KEY!r}")
        if apply:
            cur.execute("UPDATE sources SET authors = ?, pages = ?, zotero_key = ? WHERE id = ?",
                        (AUTHORS, PAGES, ZOTERO_KEY, src))
            _log_change(cur, "sources", src, "update", {"authors": authors, "pages": pages, "zotero_key": zkey},
                        {"authors": AUTHORS, "pages": PAGES, "zotero_key": ZOTERO_KEY}, src, "checked against the PDF")
    return src


def cite(cur, table, record_id, src, role="primary"):
    cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? AND role = ?",
                (table, record_id, src, role))
    if not cur.fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def add_combination(cur, species_id, src, apply):
    cur.execute("SELECT id FROM species_combinations WHERE species_id = ? AND genus_name = ? "
                "AND COALESCE(subgenus_name, '') = ''", (species_id, GENUS))
    row = cur.fetchone()
    if not apply:
        return
    if row:
        combo_id = row[0]
    else:
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (species_id, GENUS, COMBINATION_NOTE))
        combo_id = cur.lastrowid
    cite(cur, "species_combinations", combo_id, src)


def add_new_species(cur, genus_id, subfamily_id, src, apply):
    cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, NEW_EPITHET))
    row = cur.fetchone()
    if row:
        return row[0]
    print(f"  add {GENUS} {NEW_EPITHET} {NEW_AUTHOR}, {NEW_YEAR}  holotype ♀ {TYPE_INSTITUTION}, {TYPE_LOCALITY}")
    for name in REGIONS:
        print(f"    distribution {name}")
    if not apply:
        return None

    cur.execute("""
        INSERT INTO species (genus_id, epithet, author, year, status, source_id,
                             type_institution, type_locality)
        VALUES (?, ?, ?, ?, 'valid', ?, ?, ?)
    """, (genus_id, NEW_EPITHET, NEW_AUTHOR, NEW_YEAR, src, TYPE_INSTITUTION, TYPE_LOCALITY))
    species_id = cur.lastrowid
    _log_change(cur, "species", species_id, "insert", None,
                {"genus_id": genus_id, "epithet": NEW_EPITHET, "author": NEW_AUTHOR, "year": NEW_YEAR},
                src, "sp. nov.")
    cite(cur, "species", species_id, src, OD_ROLE)
    cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                (src, subfamily_id))

    for category, value, detail in TYPE_DATA:
        cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                    "VALUES (?, ?, ?, ?, ?)", (species_id, category, value, detail, "Broad & Kuslitzky 2019"))
        cite(cur, "species_type_data", cur.lastrowid, src)

    for name, note in REGIONS.items():
        region_id = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
        cur.execute("INSERT OR IGNORE INTO distributions (species_id, region_id, source_id, notes) "
                    "VALUES (?, ?, ?, ?)", (species_id, region_id, src, note))

    add_combination(cur, species_id, src, apply)
    return species_id


def add_treatment(cur, genus_id, species_id, src, apply):
    name = f"{GENUS} {NEW_EPITHET}"
    cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = 'species' "
                "AND taxon_name_raw = ?", (src, name))
    if cur.fetchone():
        return
    print(f"  add treatment for {name} ({len(TREATMENT_MD)} chars, pp. {TREATMENT_PAGES})")
    if not apply:
        return
    cur.execute("""
        INSERT INTO monograph_treatments
            (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
             source_id, source_page, raw_ocr, extractor_model)
        VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (genus_id, species_id, name, f"{NEW_AUTHOR} sp. nov.", TREATMENT_MD, src, TREATMENT_PAGES,
          pdf_text(), "claude-opus-5-5 (read from PDF)"))


def transfer(conn, genus_id, src, apply):
    cur = conn.cursor()
    cur.execute("""SELECT s.id, g.name FROM species s JOIN genera g ON g.id = s.genus_id
                   WHERE s.epithet = ? AND g.name IN (?, ?)""", (TRANSFER_EPITHET, TRANSFER_FROM, GENUS))
    rows = cur.fetchall()
    if len(rows) != 1:
        raise SystemExit(f"expected one {TRANSFER_EPITHET} under {TRANSFER_FROM}/{GENUS}, found {rows}")
    species_id, current = rows[0]
    if current != GENUS:
        print(f"  move {TRANSFER_FROM} {TRANSFER_EPITHET} (id={species_id}) -> {GENUS}")
        if apply:
            # move_species commits on its own, so everything before it lands too.
            move_species(conn, species_id, genus_id, src, notes="comb. nov. in Broad & Kuslitzky 2019")
    add_combination(cur, species_id, src, apply)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? "
                                             "AND subgenus IS NULL", (GENUS,)).fetchone()
        src = update_source(cur, args.apply)
        species_id = add_new_species(cur, genus_id, subfamily_id, src, args.apply)
        add_treatment(cur, genus_id, species_id, src, args.apply)
        transfer(conn, genus_id, src, args.apply)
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
