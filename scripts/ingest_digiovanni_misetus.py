"""
Ingest Misetus strumiai from its two Zootaxa papers, both read from the PDFs in Zotero.

  Di Giovanni, Scaramozzino & Diller 2018 (Zootaxa 4374: 594-600), item DLS4E4AY
    * Misetus strumiai sp. nov., holotype female, Isola di Montecristo (ZSM)
    * key to the females of Palaearctic Misetus
    * first Lombardy records of M. oculatus (Bosco della Fontana, Mantua)
  Di Giovanni, Scaramozzino & Diller 2020 (Zootaxa 4810: 198-200), item H9WY7WMF
    * the male, from four more Montecristo specimens
    * an erratum: the upper mandibular tooth is the longer, not the lower

Each paper's treatment goes in as its own monograph_treatments row, which the
IoNA species page renders; the 2018 one carries a note at the corrected
sentence. The 2018 paper's Italian records of oculatus from Trentino-Alto
Adige and Sicily are cited from earlier work, so they are not added here.

    python3 scripts/ingest_digiovanni_misetus.py --dry-run
    python3 scripts/ingest_digiovanni_misetus.py --apply
"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

ZOTERO_STORAGE = Path("/home/brandon/Zotero_2022-09-25/storage")
GENUS = "Misetus"
EPITHET = "strumiai"
AUTHOR = "Di Giovanni, Scaramozzino & Diller"
YEAR = 2018
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
MODEL = "claude-opus-5-5 (read from PDF)"

AUTHORS = "Di Giovanni, Filippo; Scaramozzino, Pier Luigi; Diller, Erich"
PAPERS = {
    2018: dict(citation_key="DiGiovanni2018_misetus", authors=AUTHORS, year=2018,
               title="A new species of Misetus Wesmael, 1845 (Hymenoptera, Ichneumonidae, Ichneumoninae, "
                     "Phaeogenini) from Italy, with updated key to the females of Palaearctic species",
               journal="Zootaxa", volume="4374(4)", pages="594-600", doi="10.11646/zootaxa.4374.4.8",
               zotero_key="DLS4E4AY", pdf="UCDE99YR"),
    2020: dict(citation_key="DiGiovanni2020_misetus", authors=AUTHORS, year=2020,
               title="Description of the male of Misetus strumiai Di Giovanni, Scaramozzino & Diller, 2018 "
                     "(Hymenoptera, Ichneumonidae, Ichneumoninae, Phaeogenini) from Italy",
               journal="Zootaxa", volume="4810(1)", pages="198-200", doi="10.11646/zootaxa.4810.1.13",
               zotero_key="H9WY7WMF", pdf="BN3GL25B"),
}

TYPE_INSTITUTION = "ZSM"
TYPE_LOCALITY = "Isola di Montecristo, Livorno, Tuscany, Italy"
TYPE_DATA = [
    ("status", "holotype", None),
    ("sex", "female", None),
    ("locality", "Italy-Tuscany", None),
    ("depository", "Gmn_mcn_zs", "Zoologische Staatssammlung, Münchhausenstrasse 21, D-81247 München, Germany."),
]
# (paper, genus, epithet, region, note)
DISTRIBUTIONS = [
    (2018, GENUS, EPITHET, "Italy", "holotype, Montecristo"),
    (2018, GENUS, EPITHET, "Italy-Tuscany", "holotype, Montecristo"),
    (2020, GENUS, EPITHET, "Italy", "4 males, Montecristo"),
    (2020, GENUS, EPITHET, "Italy-Tuscany", "4 males, Montecristo"),
    (2018, GENUS, "oculatus", "Italy", "Bosco della Fontana, Mantua"),
    (2018, GENUS, "oculatus", "Italy-Lombardy", "Bosco della Fontana, Mantua; new to Lombardy"),
]

KEY_TITLE = "Key to the females of Palaearctic species of Misetus"
KEY_NOTES = ("Modified from Selfa & Diller 1995. Females of M. nigritulus and M. tyloidalis are unknown. "
             "Figure numbers refer to the paper.")
# (couplet, lead label, text, next couplet or None, taxon name or None, epithet or None)
KEY = [
    (1, "1", "Metasoma with apical tergites apically strongly concave", 2, None, None),
    (101, "1 ’", "Metasoma with apical tergites apically weakly concave (as in Fig. 12)", 3, None, None),
    (2, "2", "Metasoma with tergites III–VII concave apically. Occipital carina meeting hypostomal carina near the "
             "base of mandible. Propodeum with area basalis not delimited. Middle field of postpetiole punctate. "
             "Flagellum with 31–33 segments. Hind tibia completely blackish-brown",
     None, "M. borealis Kusigemati, 1974", "borealis"),
    (201, "2 ’", "Metasoma with tergites V–VII concave. Occipital carina meeting hypostomal carina far from the base "
                 "of mandible. Propodeum with area basalis delimited. Middle field of postpetiole strigose. Flagellum "
                 "with 27 segments. Hind tibia mostly red",
     None, "M. nordicator Selfa, 1995", "nordicator"),
    (3, "3", "Tergite II coriaceous-rugose on the basal 2/3, the remaining part of the tergite with a weak trace of "
             "coriaceous sculpture (Fig. 11). Postpetiole apically with punctures and rugae. Clypeus with apical "
             "medial tooth strong (Fig. 10). Scutellum red or red and more or less yellow marked (Fig. 11). Hind "
             "femur completely red; hind coxa red. Metasoma extensively red, sometimes with apical tergites "
             "brownish-black (Fig. 9)",
     None, "M. oculatus Wesmael, 1845", "oculatus"),
    (301, "3 ’", "Tergite II coriaceous-strigose only basally", 4, None, None),
    (4, "4", "Clypeus with apical median tooth visible in frontal view (Fig. 14). Postpetiole strongly punctate and "
             "less striated apically. Tergite II basally strigose (Fig. 16). Propodeum with area superomedia "
             "subpentagonal, anterior transverse carina strong (Fig. 15). Scutellum black. Hind femur apically brown "
             "marked; hind coxa reddish-brown. Metasoma from tergite II brownish marked (Fig. 13)",
     None, "M. hispanator Selfa, 1995", "hispanator"),
    (401, "4 ’", "Clypeus with apical median tooth weak, hardly visible in frontal view (Fig. 6). Postpetiole weakly "
                 "punctate. Tergite II almost entirely polished and with few scattered punctures, slightly coriaceous "
                 "only at the basal 0.1 (Fig. 8). Propodeum with area superomedia elongated, anterior transverse "
                 "carina weak (Fig. 7). Scutellum red. Mesosoma and metasoma entirely red (Fig. 5)",
     None, "M. strumiai sp. nov.", "strumiai"),
]

TREATMENTS = {
    2018: ("596-600", """\
**Type material.** Holotype, female. ITALY: Tuscany, Livorno, isle of Montecristo, 26.vi–13.vii.2012, Malaise trap, \
F. Strumia leg. (ZSM).

**Description. Female.** Body length 5.4 mm. Fore wing length 2.9 mm.

*Head.* Face about 0.4–0.5 × as high as wide (width between compound eyes at the level of clypeal suture; height \
from antennal sockets to clypeal suture), polished with well defined punctuation. Frons and vertex polished with \
dense and fine punctures; gena polished with few inconspicuous punctures. Temple sublinearly rounded in dorsal view; \
distance between lateral ocellus and eye about 0.8 × as long as interocellar distance. Clypeus polished and shining, \
without punctures, its apical margin slightly convex and with a small developed medial tooth. Malar space about \
1.0 × as long as mandible width; malar sulcus coriaceous. Mandible about 2.5 × as long as basally wide, teeth \
unequal, lower tooth clearly longer the upper one *[corrected by Di Giovanni et al. 2020: the upper tooth is the \
longer]*. Labial palps 4-segmented, maxillary palps 5-segmented, the first segment medially enlarged. Occipital \
carina complete, joining hypostomal carina at base of mandible. Antenna with 24 flagellomeres, first flagellomere \
about 2.1 × as long as apically wide.

*Mesosoma.* Pronotum smooth and polished, with just few undefined punctures on dorsal part and small fine wrinkles \
on anterior and posterior margins; epomia absent. Mesoscutum with dense punctures, notaulus deeply impressed in the \
anterior half; scutellum with dense punctures, without lateral carinae. Mesopleuron, except for smooth speculum, \
covered with fine longitudinal striae; sternaulus impressed in the anterior half of mesopleuron; epicnemial carina \
present and reaching anterior margin of mesopleuron; mesosternum coriaceous–punctate; posterior transverse carina of \
mesosternum complete but weak at level of middle coxa. Fore wing areolet regularly pentagonal; cu-a opposite Rs&M; \
length of Cu1 between 1m-cu and Cu1a about 1.7 × as long as Cu1b. Hind wing with distal abscissa of Cu1 present; \
length of Cu1 between cu-a and M about 2.2 × as long as cu-a. Coxae coriaceous–punctate, subpolished. Hind femur \
about 2.8 × as long as maximum width. Propodeum coriaceous, irregularly wrinkled, with propodeal carinae weakly \
marked, with the exception of posterior transverse carina and pleural carina; area superomedia about 1.3–1.4 × as \
long as wide and with costulae originating from basal half of the area superomedia; area basalis not defined; area \
petiolaris strongly concave and transversally striate; metapleuron smooth in the anterior half, coriaceous and with \
irregular wrinkles on posterior half.

*Metasoma.* Metasoma, seen from above, narrowed from tergite III to apex, covered with fine, short and sparse \
pubescence. Tergite I with dorsal longitudinal carinae weak, median and lateral parts of postpetiole not \
differentiated; postpetiole with few punctures medially. Metasomal tergite II about 1.3–1.4 × as long as apically \
wide, thyridia weakly marked and separated from the base, placed at about 0.25 the length of the tergite; tergite II \
slightly coriaceous at the basal 0.1, then polished, with very few scattered punctures. Remaining metasomal tergites \
polished and without punctures; metasomal tergites V–VII only weakly emarginate apically. Ovipositor short and \
upcurved, ovipositor sheaths about 0.2 × as long as hind basitarsus.

*Color.* Head entirely black, with the exception of clypeus reddish-brown, mandible yellowish-red (except red \
teeth), maxillary and labial palps yellowish-white; scapus and pedicellus red, flagellum red with flagellar segments \
5–9 whitish (seen from inner side). Mesosoma red (including scutellum and postscutellum), dorsal part of propleuron, \
anterior part of mesoscutum, metapleuron and propodeum somewhat darker; upper hind corner of propleuron, tegula and \
subalar prominence yellowish-white. Legs red, fore and middle coxae and all trochanters yellowish-red, hind femur \
slightly dark red on the apical half. Metasoma red, tergite II and III basally red, apically paler. Wings hyaline, \
veins and pterostigma yellowish.

**Male.** Unknown *[described by Di Giovanni et al. 2020]*.

**Etymology.** The new species is named in honour of Franco Strumia, a renowned Italian expert of Chrysididae who \
collected the specimen, in recognition of his efforts in sampling the entomological fauna of Tuscany.

**Differential diagnosis.** *Misetus strumiai* can be clearly distinguished by all the other species of the genus \
by having metasomal tergite II almost completely smooth and polished, slightly coriaceous only at the basal 0.1 and \
with few scattered punctures and clypeus with a small developed medial tooth. Other species of *Misetus* have \
metasomal tergite II longitudinally striate or wrinkled in the basal half, and usually more densely punctuate in the \
apical half, and clypeus with medial tooth strong and more developed (in *M. hispanator* relatively small but still \
clearly visible in frontal view). In addition: postpetiole with median and lateral parts not differentiated and with \
few punctures medially (median and lateral parts usually separated, or if weakly differentiated—as in male of \
*M. tyloidalis*—then more markedly striate); antenna relatively short, with fewer than 25 segments; propodeum with \
area superomedia longer than wide (area superomedia as long as wide in male of *M. nigritulus*); mesosoma, including \
scutellum, legs, including hind coxa, and metasoma entirely red (mesosoma in greater part black in other species; \
hind coxa red—as in *M. oculatus*—or brown to black in other species; metasoma more or less brownish-black in other \
species, extensively red in some specimens of *M. oculatus*).
"""),
    2020: ("198-200", """\
**Material examined.** ITALY: 3♂♂, Toscana, Livorno, Isola di Montecristo, 06.vi–26.vi.2012, Malaise trap, \
F. Strumia leg; same data: 1♂, 15.vi–07.vii.2011. Specimens are deposited in the entomological collection of the \
Zoologische Staatssammlung Museum (ZSM) in Munich (Germany) and in the personal collections of FDG and PLS (Pisa \
University, Italy).

**Description. Male.** Body length about 5.6 mm. Fore wing length 4 mm. Body covered with fine, short and silky \
pubescence.

*Head.* Face about 0.5–0.6 × as high as wide (width between compound eyes at the level of clypeal suture; height \
from antennal sockets to clypeal suture), smooth and shining with well defined and dense punctuation; clypeus smooth \
and shining, with scattered punctures, its apical margin slightly convex and with a small developed medial tooth; \
mandible about 2.5 × as long as basally wide, teeth unequal, upper tooth clearly longer the lower one; malar space \
about 0.7 × as long as mandible width; malar sulcus coriaceous; frons and vertex smooth with sparse and shallow \
punctures; gena smooth and shining with few inconspicuous punctures; gena roundly narrowed behind eye in dorsal \
view; distance between lateral ocellus and eye about 0.8–0.9 × as long as interocellar distance; occipital carina \
complete, dorsally pointed, joining hypostomal carina at base of mandible; antenna with 24–25 flagellomeres, first \
flagellomere about 2.2–2.3 × as long as apically wide; tyloids present, evident on 9th–12th flagellomeres.

*Mesosoma.* Pronotum smooth and shining, with just few undefined punctures on dorsal part and small fine wrinkles on \
anterior and posterior margins; epomia absent; mesoscutum with dense punctures, notaulus deeply impressed in the \
anterior half; scutellum with dense punctures, with a hint of lateral carinae only at level of scuto-scutellar \
groove; mesopleuron, except for smooth speculum, covered with fine longitudinal striae, with inconspicuous punctures \
between striae; sternaulus impressed in the anterior half of mesopleuron; epicnemial carina present and reaching \
anterior margin of mesopleuron; epicnemium and mesosternum coriaceous-punctate; posterior transverse carina of \
mesosternum complete but weak at level of middle coxa; metapleuron smooth and shining in anterior half, coriaceous \
and with irregular wrinkles on posterior half, pleural carina complete; propodeum irregularly wrinkled, with carinae \
difficult to discern on wrinkled background, with the exception of posterior transverse carina complete; area \
superomedia irregular, subsquared, costula originating from base of the area superomedia, distinct only at its base; \
area basalis not defined; area petiolaris concave and transversally striate. Fore wing areolet regularly pentagonal; \
cu-a opposite Rs&M; length of Cu1 between 1m-cu and Cu1a about 1.7–1.8 × as long as Cu1b. Hind wing with distal \
abscissa of Cu1 present; length of Cu1 between cu-a and M about 2.1–2.5 × as long as cu-a. Hind coxa subpolished, \
punctate; hind femur about 3.3 × as long as maximum width.

*Metasoma.* Metasoma not laterally compressed. Metasomal tergite I with dorsal longitudinal carinae weak, median and \
lateral parts of postpetiole not differentiated; postpetiole irregularly punctate on median part, strigose on lateral \
parts; metasomal tergite II about 1.8 × as long as apically wide, coriaceous in the middle, slightly strigose \
laterally, then on apical 2/3 smooth and shining and with dense punctures; thyridium on tergite II strong and \
separated from the base by a distance longer than its width; metasomal tergite III smooth and shining with dense \
punctures; remaining metasomal tergites smooth and with dense but shallow punctures, less evident on last tergites.

*Color.* Head black, margin of clypeus, small spots on inner orbits (sometimes absent) and scape ventrally \
reddish-brown, mandible (except teeth reddish), maxillary and labial palps yellow; flagellum dark brown dorsally, \
reddish-brown ventrally. Mesosoma black, scutellum apically and postscutellum reddish-brown, ventral hind corner of \
propleuron, ventral margin and dorsal hind corner of pronotum, subalar prominence, tegula yellow. Fore and mid coxae, \
trochanters and trochantelli yellowish-white; fore and mid legs reddish, tarsi reddish-brown; hind leg and coxa dark \
brown, apical part of coxa, base of femur, insertion of tibia and of all tarsomeres reddish-brown, hind trochanter, \
trochantellus and hind tibial spurs yellow. Metasoma with tergite I black with apical spot yellowish-red, following \
tergites dark brown with apical margin yellowish-red, thyridia on tergite II, tergite VII and parameres \
yellowish-red. Wings hyaline, veins and pterostigma yellowish-brown.

**Diagnosis.** The male of *M. strumiai* differs from the female in having metasoma not laterally compressed, \
postpetiole with few rugulose punctures and tergite II slightly longer than in female, slightly coriaceous at the \
base then polished with dense punctures, with thyridia strong; in the color pattern, it differs in having flagellum \
dark brown dorsally and reddish-brown ventrally, mesosoma mostly black, with scutellum apically and postscutellum \
reddish-brown and subalar prominence, ventral margin and dorsal hind corner of pronotum yellow, metasoma with \
abdominal tergites dark brown with apical margin yellowish-red, hind femur and tibia dark brown.

According to the key to the European males of *Misetus* by Selfa & Diller (1995: 801), the male of *M. strumiai* can \
be keyed out with *M. tyloidalis* Kolarov, 1985, as it has hind femur dark brown and propodeum with area superomedia \
not defined, but it can be distinguished from the latter by its smaller size, antenna with 24–25 flagellomeres and \
tyloidae starting from 8th flagellomere, temple shorter than eye width, mesopleuron covered with fine longitudinal \
striae, and metasomal tergite II basally slightly coriaceous-strigose. From *M. nigritulus* Kolarov, 1985 it differs \
by its smaller size and in having propodeum with costulae distinct only at the base, dorsolateral carina of \
postpetiolus weakly distinct, metasomal tergite II longer than apically wide, with thyridia separated from the base \
of the tergite to a distance longer than its width, and tegula yellow. From males of *M. oculatus* Wesmael, 1845, it \
can be separated by smaller size, antenna with only 24–25 flagellomeres, propodeum with area superomedia irregularly \
shaped, metasomal tergite II basally slightly coriaceous-strigose, scutellum apically and postscutellum \
reddish-brown, hind coxa and femur dark brown. Males of *M. strumiai* resemble in size, irregular shape of area \
superomedia and color pattern small specimens *M. hispanator* Selfa, 1995, but can be distinguished from this \
species by tegulae yellow, scutellum apically and postscutellum reddish-brown, hind femur and tibia entirely dark \
brown, metasomal tergite II basally comparatively less strigose, coriaceous in the middle.

**Erratum.** In the original description of the female (Di Giovanni et al. 2018: 596) the mandible is erroneously \
reported as "teeth unequal, lower tooth clearly longer the upper one", while it is the upper tooth that is clearly \
longer than the lower one.
"""),
}


def pdf_text(key):
    pdf = next((ZOTERO_STORAGE / key).glob("*.pdf"), None)
    try:
        return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True,
                              check=True).stdout
    except (OSError, TypeError, subprocess.CalledProcessError):
        return None


def cite(cur, table, record_id, src, role="primary"):
    cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? AND role = ?",
                (table, record_id, src, role))
    if not cur.fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def ensure_sources(cur, subfamily_id, apply):
    ids = {}
    for year, p in PAPERS.items():
        row = cur.execute("SELECT id FROM sources WHERE lower(doi) = ?", (p["doi"],)).fetchone()
        if row:
            ids[year] = row[0]
            continue
        print(f"  add source {p['citation_key']}: {p['title'][:70]}")
        if not apply:
            ids[year] = None
            continue
        cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, zotero_key)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (p["citation_key"], p["authors"], p["year"], p["title"], p["journal"], p["volume"], p["pages"],
                     p["doi"], p["zotero_key"]))
        ids[year] = cur.lastrowid
        _log_change(cur, "sources", ids[year], "insert", None, {"citation_key": p["citation_key"]}, ids[year],
                    "read from the PDF in Zotero")
        cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                    (ids[year], subfamily_id))
    return ids


def add_species(cur, genus_id, src, apply):
    row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, EPITHET)).fetchone()
    if row:
        return row[0]
    print(f"  add {GENUS} {EPITHET} {AUTHOR}, {YEAR}  holotype ♀ {TYPE_INSTITUTION}, {TYPE_LOCALITY}")
    if not apply:
        return None
    cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id,
                                        type_institution, type_locality)
                   VALUES (?, ?, ?, ?, 'valid', ?, ?, ?)""",
                (genus_id, EPITHET, AUTHOR, YEAR, src, TYPE_INSTITUTION, TYPE_LOCALITY))
    species_id = cur.lastrowid
    _log_change(cur, "species", species_id, "insert", None,
                {"genus_id": genus_id, "epithet": EPITHET, "author": AUTHOR, "year": YEAR}, src, "sp. nov.")
    cite(cur, "species", species_id, src, OD_ROLE)
    for category, value, detail in TYPE_DATA:
        cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) VALUES (?, ?, ?, ?, ?)",
                    (species_id, category, value, detail, "Di Giovanni et al. 2018"))
        cite(cur, "species_type_data", cur.lastrowid, src)
    cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) VALUES (?, ?, '', ?)",
                (species_id, GENUS, COMBINATION_NOTE))
    cite(cur, "species_combinations", cur.lastrowid, src)
    return species_id


def species_id_of(cur, genus_id, epithet):
    row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, epithet)).fetchone()
    return row[0] if row else None


def add_distributions(cur, genus_id, srcs, apply):
    for year, _genus, epithet, region, note in DISTRIBUTIONS:
        sid, src = species_id_of(cur, genus_id, epithet), srcs[year]
        region_id = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
        # One row per species and region; a further paper is cited on the existing row.
        row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                          (sid, region_id)).fetchone() if sid else None
        if row:
            if src and not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' "
                                       "AND record_id = ? AND source_id = ?", (row[0], src)).fetchone():
                print(f"    cite {year} on distribution {GENUS} {epithet}: {region}")
                cite(cur, "distributions", row[0], src)
            continue
        print(f"    distribution {GENUS} {epithet}: {region} ({year})")
        if apply:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                        (sid, region_id, src, note))
            cite(cur, "distributions", cur.lastrowid, src)


def add_treatments(cur, genus_id, species_id, srcs, apply):
    name = f"{GENUS} {EPITHET}"
    for year, (pages, body) in TREATMENTS.items():
        src = srcs[year]
        if src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = 'species' "
                               "AND taxon_name_raw = ?", (src, name)).fetchone():
            continue
        print(f"  add {year} treatment for {name} ({len(body)} chars, pp. {pages})")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (genus_id, species_id, name, AUTHOR + (" sp. nov." if year == YEAR else ", male"), body, src,
                         pages, pdf_text(PAPERS[year]["pdf"]), MODEL))


def add_key(cur, genus_id, src, apply):
    if src and cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?",
                           (src, KEY_TITLE)).fetchone():
        return
    print(f"  add key '{KEY_TITLE}' ({len(KEY)} leads)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, 'Palaearctic', ?, ?)""",
                (src, KEY_TITLE, genus_id, len(KEY) // 2, KEY_NOTES))
    key_id = cur.lastrowid
    for order, (number, label, text, next_couplet, taxon, epithet) in enumerate(KEY):
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_species_id, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key_id, number, label, text, "taxon" if taxon else "couplet", next_couplet, taxon,
                     species_id_of(cur, genus_id, epithet) if epithet else None, order))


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
        srcs = ensure_sources(cur, subfamily_id, args.apply)
        species_id = add_species(cur, genus_id, srcs[YEAR], args.apply)
        if species_id and srcs[2020]:
            cite(cur, "species", species_id, srcs[2020])
        add_distributions(cur, genus_id, srcs, args.apply)
        add_treatments(cur, genus_id, species_id, srcs, args.apply)
        add_key(cur, genus_id, srcs[YEAR], args.apply)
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
