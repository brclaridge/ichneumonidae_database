"""
Ingest Dal Pos, Heilman & Welter-Schultes 2022, Platylabini of the south-eastern United States (J. Nat. Hist. 56: 1869-1938).

Read from the PDF in Zotero (item KSQ4DN8C).

Nothing cited this paper yet. It is an annotated catalogue of the 16
Platylabini of the south-eastern United States. This:
  * completes the source;
  * adds each species' "updated distribution" records that ichdb lacks
    (the 9 new state and province records, and earlier published records the
    paper gathers, e.g. Ambloplisus ornatus in Maryland and Mexico), and cites
    the paper on the ones it already has;
  * carries out its act: Neolinycus michaelis arkansae Heinrich, 1977 is a
    junior synonym of the nominate subspecies (the subspecies row becomes a
    synonym of N. michaelis); georgianus was already a synonym;
  * adds genus and species treatments (a subspecies treated in the paper is
    linked to its subspecies row, or to its species if it is the nominate
    one), and the three keys.

Two records the paper rejects are deleted (Brandon, 2026-10-18): A. ornatus in
Idaho (the specimen is from Iowa) and Cyclolabus carolinensis in Florida
(Porter's specimens are Neolinycus michaelis). See REJECTED.

Corrected (Brandon, 2026-11-30): the genera key prints "Tropicolabus Heinrich,
1859" and "Cyclolabus Heinrich, 1836". The terminals read 1959 and 1936 (the
ichdb genus years) with the printed year in brackets, and the key's notes say
so. Kept as published: "Figure 43d" cited for a
propodeum (Fig. 43 is a map); "Postepetiole"; "Ichenumonini" in a caption.

    python3 scripts/ingest_dalpos2022_platylabini.py --dry-run
    python3 scripts/ingest_dalpos2022_platylabini.py --apply
"""

import argparse
import functools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/JAF65KEI")
SOURCE_KEY = "DalPos2022"
SOURCE = dict(authors="Dal Pos, Davide; Heilman, Victoria; Welter-Schultes, Francisco", volume="56(45-48)",
              zotero_key="KSQ4DN8C")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"

US, CA = "U.S.A.-", "Canada-"
# (genus, epithet in ichdb) -> regions of the paper's updated distribution
DISTRIBUTION = {
    ("Ambloplisus", "ornatus"): ["Mexico"] + [US + s for s in ("Florida", "Georgia", "Iowa", "Illinois", "Maryland",
                                                              "Massachusetts", "New York", "North Carolina")],
    ("Apaeleticus", "americanus"): [CA + "Alberta"] + [US + s for s in ("Alabama", "Arizona", "District of Columbia",
                                                                       "Florida", "Louisiana", "Maine", "Maryland",
                                                                       "Tennessee")],
    ("Asthenolabus", "canadensis"): [CA + "Alberta", CA + "British Columbia"] + [
        US + s for s in ("Maine", "Michigan", "North Carolina", "Pennsylvania", "Washington", "West Virginia")],
    ("Cyclolabus", "carolinensis"): [US + "Michigan", US + "South Carolina"],
    ("Cyclolabus", "gracilicornis"): [CA + s for s in ("British Columbia", "Newfoundland & Labrador", "Nova Scotia",
                                                      "Ontario", "Quebec")] + [
        US + s for s in ("Maine", "Michigan", "New Hampshire", "New York", "North Carolina")],
    ("Linycus", "exhortator"): [CA + "Ontario"] + [US + s for s in (
        "Georgia", "Indiana", "Maine", "Massachusetts", "Michigan", "Missouri", "New Hampshire", "New Jersey",
        "New York", "Ohio", "Pennsylvania", "Rhode Island", "Tennessee", "Virginia")],
    ("Neolinycus", "michaelis"): [US + s for s in ("Arkansas", "Florida", "Georgia", "Louisiana", "Mississippi",
                                                  "Tennessee")],
    ("Platylabus", "clarus"): [CA + s for s in ("Alberta", "British Columbia", "Newfoundland & Labrador", "Ontario",
                                               "Quebec", "Saskatchewan")] + [US + s for s in (
        "Alabama", "Florida", "Georgia", "Louisiana", "Maine", "Massachusetts", "New Hampshire", "North Carolina",
        "Pennsylvania", "Virginia", "West Virginia")],
    ("Platylabus", "flavidoclarus"): [US + "Louisiana"],
    ("Platylabus", "hyperetis"): [CA + "British Columbia", CA + "Saskatchewan"] + [
        US + s for s in ("Arkansas", "Maine", "West Virginia")],
    ("Platylabus", "opaculus"): [CA + s for s in ("Alberta", "British Columbia", "Quebec", "Newfoundland & Labrador",
                                                 "Ontario")] + [US + s for s in (
        "Maine", "Massachusetts", "Michigan", "New York", "North Carolina", "Oregon", "Washington")],
    ("Platylabus", "ornatus"): [CA + s for s in ("Alberta", "British Columbia", "Manitoba", "New Brunswick",
                                                "Newfoundland & Labrador", "Nova Scotia", "Ontario", "Quebec",
                                                "Saskatchewan")] + [
        US + s for s in ("California", "Maine", "New York", "North Carolina", "Washington")],
    ("Platylabus", "rubricapensis"): [CA + s for s in ("Alberta", "Newfoundland & Labrador", "Ontario", "Quebec")] + [
        US + s for s in ("Georgia", "Idaho", "Michigan", "New York", "Oregon", "South Dakota")],
    ("Platylabus", "rubristernatus"): [US + s for s in ("Connecticut", "Illinois", "New York", "North Carolina",
                                                       "Ohio")],
    ("Probolus", "detritus"): [CA + "Ontario", CA + "Quebec"] + [US + s for s in (
        "Arkansas", "Delaware", "Florida", "Georgia", "Louisiana", "Maine", "Massachusetts", "New Hampshire",
        "New Jersey", "New York", "North Carolina", "Pennsylvania", "Rhode Island", "South Carolina")],
    ("Tropicolabus", "foxi"): [US + "New Jersey", US + "Florida"],
}
REJECTED = {("Ambloplisus", "ornatus"): [US + "Idaho"], ("Cyclolabus", "carolinensis"): [US + "Florida"]}

GENERA = {  # heading -> (genus, author_raw, pages)
    "Ambloplisus Heinrich, 1930": ("Ambloplisus", "Heinrich, 1930", "1878-1879"),
    "Apaeleticus Wesmael, 1845": ("Apaeleticus", "Wesmael, 1845", "1880-1881"),
    "Asthenolabus Heinrich, 1951": ("Asthenolabus", "Heinrich, 1951", "1882-1884"),
    "Cyclolabus Heinrich, 1935": ("Cyclolabus", "Heinrich, 1935", "1886-1887"),
    "Linycus Cameron, 1903": ("Linycus", "Cameron, 1903", "1892-1893"),
    "Neolinycus Heinrich, 1971": ("Neolinycus", "Heinrich, 1971", "1896"),
    "Platylabus Wesmael, 1845": ("Platylabus", "Wesmael, 1845", "1903-1904"),
    "Probolus Wesmael, 1845": ("Probolus", "Wesmael, 1845", "1920-1921"),
    "Tropicolabus Heinrich, 1959": ("Tropicolabus", "Heinrich, 1959", "1925-1927"),
}
SPECIES = {  # heading -> (genus, epithet in ichdb, name as treated, author_raw, pages)
    "Ambloplisus ornatus (Cresson, 1868)": ("Ambloplisus", "ornatus", None, "(Cresson, 1868)", "1879-1880"),
    "Apaeleticus americanus Cushman, 1926": ("Apaeleticus", "americanus", None, "Cushman, 1926", "1881-1882"),
    "Asthenolabus canadensis (Cresson, 1877)": ("Asthenolabus", "canadensis", None, "(Cresson, 1877)", "1884-1886"),
    "Cyclolabus carolinensis Heinrich, 1962": ("Cyclolabus", "carolinensis", None, "Heinrich, 1962", "1887-1888"),
    "Cyclolabus gracilicornis gracilicornis (Provancher, 1886)": ("Cyclolabus", "gracilicornis",
                                                                  "Cyclolabus gracilicornis gracilicornis",
                                                                  "(Provancher, 1886)", "1888-1892"),
    "Linycus exhortator thoracicus (Cresson, 1864)": ("Linycus", "exhortator", "Linycus exhortator thoracicus",
                                                      "(Cresson, 1864)", "1893-1896"),
    "Neolinycus michaelis Heinrich, 1971": ("Neolinycus", "michaelis", None, "Heinrich, 1971", "1896-1903"),
    "Platylabus clarus(Cresson, 1867)": ("Platylabus", "clarus", None, "(Cresson, 1867)", "1905-1907"),
    "Platylabus flavidoclarus Heinrich, 1977": ("Platylabus", "flavidoclarus", None, "Heinrich, 1977", "1907-1908"),
    "Platylabus hyperetis Heinrich, 1962": ("Platylabus", "hyperetis", None, "Heinrich, 1962", "1909-1911"),
    "Platylabus opaculus americanus Heinrich, 1962": ("Platylabus", "opaculus", "Platylabus opaculus americanus",
                                                      "Heinrich, 1962", "1911-1913"),
    "Platylabus ornatus (Provancher, 1875)": ("Platylabus", "ornatus", None, "(Provancher, 1875)", "1913-1915"),
    "Platylabus rubricapensis Provancher, 1882": ("Platylabus", "rubricapensis", None, "Provancher, 1882",
                                                  "1916-1918"),
    "Platylabus rubristernatus Heinrich, 1962": ("Platylabus", "rubristernatus", None, "Heinrich, 1962",
                                                 "1918-1920"),
    "Probolus detritus (Brullé, 1846)": ("Probolus", "detritus", None, "(Brullé, 1846)", "1921-1925"),
    "Tropicolabus foxi (Davis 1898)": ("Tropicolabus", "foxi", None, "(Davis 1898)", "1927-1931"),
}
END_MARKERS = ["Key to the tribes of Ichneumoninae of North America and genera of",
               "Key to the species of Cyclolabus from the south-eastern United States (adapted from",
               "Key to the species of Platylabus from the south-eastern United States", "Discussion"]
HEADINGS = list(GENERA) + list(SPECIES) + END_MARKERS
RUNNING_HEAD = r"^JOURNAL OF NATURAL HISTORY$|^D\. DAL POS ET AL\.$|^\d{4}$"
LABELS = ("Comparative diagnosis", "Range and diversity", "Notes", "Original type series", "Type locality",
          "Type specimens examined", "Material examined", "Updated distribution", "Current distribution", "Host",
          "Male", "Female", "Comments", "Description of female", "Colour", "Head", "Mesosoma", "Metasoma")
# Nomenclature lines (name, author, year: page) open their own paragraphs; "Gahan and Rohwer 1918a: 168" does not.
NOMENCLATURE = (r"^\??\[?[A-Z][a-z]+\]?( \([A-Za-z]+\))?( (?!and\b)[A-Za-z]+){1,3}( \[sic\])?[;,]? (in )?"
                r"[A-Z][A-Za-z'’ .&-]*,? \d{4}[a-z]?: \d")
SKIP = [(r"^Table 1\. Morphological differentiation", r"^Arkansas$")]
FIXES = {"Arkansas N. michaelis michaelis and confirm": "N. michaelis michaelis and confirm"}  # the table's last cell

KEY_NOTES = "Figure numbers refer to the paper."
GENERA_KEY_NOTE = (" Two genus dates are misprinted in the paper and corrected here, with the printed year in "
                   "brackets: Tropicolabus Heinrich, 1859 (for 1959) and Cyclolabus Heinrich, 1836 (for 1936).")
KEYS = [  # (title, key_type, scope genus or None, leads: (couplet, label, text, next, taxon, link))
    ("Key to the tribes of Ichneumoninae of North America and genera of Platylabini of the south-eastern United "
     "States", "genera", None, [
         (1, "1", "First metasomal tergite wider than high with postpetiole dorsally strongly flattened (Figure 2a); "
                  "clypeus gently to strongly convex (Figure 3a); metasoma of females amblypygous (Figures 13b, 22b, "
                  "26b, 32b, 34b, 36a) (Platylabini)", 2, None, None),
         (101, "-", "First metasomal tergite not wider than high with postpetiole not dorsally strongly flattened "
                    "(Figure 2b); clypeus either gently to strongly convex or entirely flat and wide (Figure 3b); "
                    "metasoma of females amblypygous, oxypygous or semyamblypygous (fig. 2 in Santos et al. (2021))",
          10, None, None),
         (2, "2", "Postpetiolus, in lateral view, with an anterior hump medially (Figure 4b); sternites strongly "
                  "sclerotised (Figure 34b); horizontal part of propodeum lacking distinct carinae (Figure 43d)",
          None, "Probolus Wesmael, 1845", "Probolus"),
         (201, "-", "Postpetiolus, in lateral view, without an anterior hump medially (Figure 4a); sternites not "
                    "strongly sclerotised (Figures 5a, 7c, 9b, 11b, 13b, 40a, 40d); horizontal part of propodeum with "
                    "distinct carinae or with a rough reticulate-cellular sculpture (Figures 5d, 7a, 15d, 26d)", 3,
          None, None),
         (3, "3", "Propodeum with long, pointed apophyses in both sexes (Figures 5d, 37a); area superomedia and area "
                  "basalis not separated but forming together an area gradually widening towards the scutellum "
                  "(Figure 5d); gastrocoeli relatively superficial, with thyridia smaller than the space between them "
                  "(Figure 5d)", None, "Ambloplisus Heinrich, 1930", "Ambloplisus"),
         (301, "-", "Propodeum without long apophyses, or at most with short, tooth-like projections (Figures 22b, "
                    "26d, 32b, 37b); area superomedia otherwise shaped, not fused with area basalis (Figures 13e, 20b, "
                    "22d, 26d); gastrocoeli and thryridia of various shapes", 4, None, None),
         (4, "4", "Spiracles of propodeum elongate, usually considerably longer than wide (ovate or linear) (Figures "
                  "9b, 22b, 22d, 37b)", 5, None, None),
         (401, "-", "Spiracles of propodeum small and circular (Figures 11b, 13e)", 7, None, None),
         (5, "5", "Gastrocoeli superficial; thyridia indistinct (Figure 9d)", None, "Asthenolabus Heinrich, 1951",
          "Asthenolabus"),
         (501, "-", "Gastrocoeli large and rather deep; thyridia usually larger than the space between them (Figures "
                    "4a, 22d, 36c)", 6, None, None),
         (6, "6", "Mandible not twisted, appearing bidentate in frontal view; propodeal carinae not lamellate (Figure "
                  "22d); face not broad in frontal view, genae not strongly inflated (Figure 22c)", None,
          "Platylabus Wesmael, 1845", "Platylabus"),
         (601, "-", "Mandibles twisted, appearing unidentate in frontal view; propodeal carinae strong and lamellate "
                    "(Figure 37b); face broad in frontal view, genae strongly inflated (Figure 38b)", None,
          "Tropicolabus Heinrich, 1959 [printed 1859]", "Tropicolabus"),
         (7, "7", "Propodeum with rough reticulate-cellular sculpture, carinae of propodeal areas indistinct, sinuate "
                  "(Figure 7a); middle field of face strongly protruding (Figure 7c); gastrocoeli transverse and "
                  "rather distinct; in females tergites 6 and 7 retracted under the 5th tergite (Figure 7c)", None,
          "Apaeleticus Wesmael, 1845", "Apaeleticus"),
         (701, "-", "Propodeum usually without rough reticulate-cellular sculpture, carinae of propodeum distinct "
                    "(Figures 13e, 15d, 20b); gastrocoeli either distinct or subobsolete (Figures 13e, 15d); apical "
                    "tergites of females not retracted (Figures 13b, 5b)", 8, None, None),
         (8, "8", "Gastrocoeli strongly impressed; thyridia larger than the space between them (Figure 13e)", None,
          "Cyclolabus Heinrich, 1936 [printed 1836]", "Cyclolabus"),
         (801, "-", "Gastrocoeli superficial; thyridia indistinct or at most as large as the space between them "
                    "(Figures 15d, 20b)", 9, None, None),
         (9, "9", "Gastrocoeli represented by a narrow and superficial, oblique, longitudinal depression, bearing some "
                  "coarse, irregular, longitudinal rugae, their interspace and anterior half of 2nd tergite coarsely "
                  "and densely, irregularly rugose; thyridia indistinct (Figure 15d); areolet clearly pentagonal "
                  "(Figure 15b); temples not very reduced in lateral view (Figure 15b)", None,
          "Linycus Cameron, 1903", "Linycus"),
         (901, "-", "Gastrocoeli superficial and thyridia transverse, each about as wide as their interspace; anterior "
                    "part of 2nd tergite, including space of gastrocoeli, without rugosity (Figures 17a, 18, 19, 20b, "
                    "20c, 20f); areolet rhomboidal (Figure 20e); temples very reduced in lateral view (Figures 20a, "
                    "20d, 20e)", None, "Neolinycus Heinrich, 1971", "Neolinycus"),
         (10, "10", "Spiracles of propodeum small and circular (Figures 9b, 22b, 26d, 37b); clypeus from gently to "
                    "strongly convex (Figures 3a, 7b)", 11, None, None),
         (1001, "-", "Spiracles of propodeum elongate, usually considerably longer than wide (ovate or linear) "
                     "(Figures 22b, 26d); clypeus flat and wide or slighlty convex (Figures 3b, 34c)", 12, None, None),
         (11, "11", "Propodeum with rough reticulate-cellular sculpture, carinae and propodeal areas indistinct, "
                    "sinuate (Figure 13c)", None, "Apaeleticus Wesmael, 1845 (Platylabini)", "Apaeleticus"),
         (1101, "-", "Propodeum without rough reticulate-cellular sculpture, carinae and propodeal areas distinct",
          None, "Phaeogenini (not treated here)", None),
         (12, "12", "Horizontal part of the propodeum without distinct carinae (Figure 34b); postpetiolus, in lateral "
                    "view, with an anterior hump medially (Figure 5b); sternites strongly sclerotised (Figure 34b); "
                    "clypeus slightly convex (Figure 34c); female metasoma always amblypygous (Figure 34b)", None,
          "Probolus Wesmael, 1845 (Platylabini)", "Probolus"),
         (1201, "-", "Horizontal part of the propodeum with distinct carinae; postpetiolus, in lateral view, usually "
                     "without an anterior hump medially, if hump present (e.g. Patrocloides montanus (Cresson, "
                     "1864)), then propodeum with distinct carinae; sternites from strongly sclerotised to completely "
                     "unsclerotised; female metasoma amblypygous, semiamblypygous or oxypygous (fig. 2 in Santos et "
                     "al. (2021))", None, "Ichneumonini (not treated here)", None),
     ]),
    ("Key to the species of Cyclolabus from the south-eastern United States", "species", "Cyclolabus", [
        (1, "1", "Scutellum and mesoscutum ferruginous (Figures 13a–13e); pronotal ridge ferruginous (Figure 13a); "
                 "inner orbit ferruginous or light ferruginous (Figure 13c)", None,
         "gracilicornis gracilicornis (Provancher, 1886)", ("Cyclolabus", "gracilicornis")),
        (101, "-", "Scutellum yellowish white, mesoscutum ferruginous (Figure 11a); pronotal ridge yellowish white "
                   "(Figure 11a); entire face yellowish white (Figure 11c)", None, "carolinensis (Heinrich, 1962)",
         ("Cyclolabus", "carolinensis")),
    ]),
    ("Key to the species of Platylabus from the south-eastern United States", "species", "Platylabus", [
        (1, "1", "Female", 2, None, None),
        (101, "-", "Male", 8, None, None),
        (2, "2", "Metasoma bright metallic blue (Figure 22d)", 3, None, None),
        (201, "-", "Metasoma of different colour (Figures 26d, 28c, 30c, 32b, 32d)", 5, None, None),
        (3, "3", "Postepetiole and hind femur with apical yellow bands; malar space yellow; sculpture of tergites fine",
         None, "flavidoclarus Heinrich, 1977", ("Platylabus", "flavidoclarus")),
        (301, "-", "Postpetiole and hind femur without apical yellow bands (Figure 22b); malar space not yellow marked "
                   "(Figure 22c); sculpture of tergites coarse", 4, None, None),
        (4, "4", "Flagellum distinctly to considerably widened beyond the middle (Figures 22a, 22b)", None,
         "clarus (Cresson, 1867)", ("Platylabus", "clarus")),
        (401, "-", "Flagellum not at all widened beyond the middle", None, "hyperetis Heinrich, 1962",
         ("Platylabus", "hyperetis")),
        (5, "5", "Metasoma ferruginous, with yellow posterior bands on tergites 1–3 (Figure 28c)", None,
         "ornatus (Provancher, 1875)", ("Platylabus", "ornatus")),
        (501, "-", "Metasoma black (Figure 26d)", 6, None, None),
        (6, "6", "Coxae entirely black (Figure 26b)", None, "opaculus americanus Heinrich, 1962",
         ("Platylabus", "opaculus")),
        (601, "-", "Coxae entirely ferruginous or sometimes with white spots, never with black markings (Figures 30c, "
                   "32b)", 7, None, None),
        (7, "7", "Scutellum entirely white, convex, laterally not carinated except anteriorly (Figure 32a); gastrocoeli "
                 "less marked and not as distinctly wider than the interval between them as in the following species; "
                 "reddish-orange colouration on the mesopleuron, metapleuron and mesosternum more extensive (Figure "
                 "32b)", None, "rubristernatus Heinrich, 1962", ("Platylabus", "rubristernatus")),
        (701, "-", "Scutellum apically white and anteriorly black, carinate beyond the middle (Figure 30a); gastrocoeli "
                   "strongly marked, distinctly wider than the interval between them (Figure 30a); reddish-orange "
                   "colouration on the mesopleuron reduced to a spot in the postero-ventral corner (Figure 30c)", None,
         "rubricapensis (Provancher, 1882)", ("Platylabus", "rubricapensis")),
        (8, "8", "Metasoma bright metallic blue (Figure 22d)", 9, None, None),
        (801, "-", "Metasoma of different colour (Figures 26d, 28c, 30c, 32b, 32d)", 10, None, None),
        (9, "9", "Outer orbits white from temple region down to base of mandibles, white colour gradually widening "
                 "downward over most of the surface of apical part of cheeks; flagellum without annulus", None,
         "clarus (Cresson, 1867)", ("Platylabus", "clarus")),
        (901, "-", "Face and clypeus entirely white; flagellum with annulus", None, "hyperetis Heinrich, 1962",
         ("Platylabus", "hyperetis")),
        (10, "10", "Metasoma ferruginous-red, with a yellow posterior band on tergites 1–3", None,
         "ornatus (Provancher, 1875)", ("Platylabus", "ornatus")),
        (1001, "-", "Metasoma black", 11, None, None),
        (11, "11", "Coxa III entirely or predominantly black; face black with inner orbit white", None,
         "opaculus americanus Heinrich, 1962", ("Platylabus", "opaculus")),
        (1101, "-", "Coxa III entirely or predominantly red or ferruginous; face either entirely white or black with "
                    "inner orbits white", None, "rubricapensis Provancher, 1882", ("Platylabus", "rubricapensis")),
    ]),
]


def genus_id(cur, name):
    row = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (name,)).fetchone()
    return row[0] if row else None


def species_id(cur, genus, epithet):
    return cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id WHERE g.name = ? "
                       "AND g.subgenus IS NULL AND s.epithet = ?", (genus, epithet)).fetchone()[0]


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
        return True
    return False


@functools.cache
def layout_text():
    return pdf_treatments.pdf_text(PDF, layout=True)


def treatments():
    lines = pdf_treatments.restore_hyphens(pdf_treatments.pdf_text(PDF), layout_text()).splitlines()
    bare = tuple(sorted({l.strip() for l in lines if re.match(NOMENCLATURE, l.strip())}))
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^\(Figures? \d", strict=True,
                                    bare=bare, caption=r"Figure \d+\.", skip=SKIP)
    for heading, body in found.items():
        body = re.sub("\u00ad\\s*", "", body)   # soft hyphens at line breaks
        for wrong, right in FIXES.items():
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


def add_records(cur, src, apply):
    for (genus, epithet), regions in DISTRIBUTION.items():
        sid = species_id(cur, genus, epithet)
        countries = sorted({"U.S.A." if r.startswith(US) else "Canada" if r.startswith(CA) else r for r in regions})
        added, cited = [], 0
        for name in dict.fromkeys(countries + regions):
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
            row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                              (sid, rid)).fetchone()
            if row:
                if apply:
                    cited += cite(cur, "distributions", row[0], src)
                continue
            added.append(name.replace(US, "").replace(CA, ""))
            if apply:
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                            (sid, rid, src))
                cite(cur, "distributions", cur.lastrowid, src)
        if added:
            print(f"  {genus} {epithet}: add {', '.join(added)}")
        if apply:
            cite(cur, "species", sid, src)
    for (genus, epithet), regions in REJECTED.items():
        sid = species_id(cur, genus, epithet)
        for name in regions:
            row = cur.execute("SELECT d.id FROM distributions d JOIN regions r ON r.id = d.region_id "
                              "WHERE d.species_id = ? AND r.name = ?", (sid, name)).fetchone()
            if not row:
                continue
            print(f"  {genus} {epithet}: delete {name}, rejected by the paper")
            if apply:
                cur.execute("DELETE FROM distributions WHERE id = ?", (row[0],))   # the trigger drops its citations
                _log_change(cur, "distributions", row[0], "delete", {"species_id": sid, "region": name}, None, src,
                            "record rejected by Dal Pos et al. 2022")


def sink_arkansae(cur, src, apply):
    """N. michaelis arkansae Heinrich, 1977 = N. michaelis michaelis (new synonym)."""
    sid = species_id(cur, "Neolinycus", "michaelis")
    row = cur.execute("SELECT id, author, year, original_genus FROM subspecies WHERE species_id = ? "
                      "AND epithet = 'arkansae'", (sid,)).fetchone()
    if not row:
        return
    print("  N. michaelis arkansae: subspecies -> synonym of N. michaelis (new synonym)")
    if not apply:
        return
    sub_id, author, year, original_genus = row
    cur.execute("INSERT INTO species_synonyms (valid_species_id, synonym_epithet, author, year, original_genus, "
                "source_id) VALUES (?, 'arkansae', ?, ?, ?, ?)", (sid, author, year, original_genus, src))
    syn_id = cur.lastrowid
    _log_change(cur, "species_synonyms", syn_id, "insert", None,
                {"valid_species_id": sid, "synonym_epithet": "arkansae", "author": author, "year": year}, src,
                "subspecies synonymized with the nominate subspecies")
    # Move the subspecies' citations before deleting it; the delete trigger would drop them.
    for rs_id, rs_src in cur.execute("SELECT id, source_id FROM record_sources WHERE table_name = 'subspecies' "
                                     "AND record_id = ?", (sub_id,)).fetchall():
        cur.execute("UPDATE record_sources SET table_name = 'species_synonyms', record_id = ? WHERE id = ?",
                    (syn_id, rs_id))
    cite(cur, "species_synonyms", syn_id, src)
    cur.execute("DELETE FROM subspecies WHERE id = ?", (sub_id,))
    _log_change(cur, "subspecies", sub_id, "delete", {"species_id": sid, "epithet": "arkansae"}, None, src,
                "synonymized with the nominate subspecies")
    _record_taxonomic_change(cur, src, "merge_taxa", "subspecies", "Neolinycus michaelis arkansae",
                             {"junior": "N. michaelis arkansae Heinrich, 1977",
                              "senior": "N. michaelis michaelis Heinrich, 1971", "valid_species_id": sid},
                             "new synonym")


def add_treatments(cur, src, apply):
    found = treatments()
    entries = [(genus_id(cur, g), None, g, author, found[h], pp) for h, (g, author, pp) in GENERA.items()]
    for h, (g, e, treated, author, pp) in SPECIES.items():
        entries.append((genus_id(cur, g), species_id(cur, g, e), treated or f"{g} {e}", author, found[h], pp))
    for gid, sid, name, author, body, pp in entries:
        # A subspecies the paper treats goes on its own subspecies row when
        # ichdb has one (L. exhortator thoracicus, P. opaculus americanus).
        # A nominate one (C. gracilicornis gracilicornis) has none and stays
        # on the species. Relinked 2026-11-30.
        words = name.split()
        ssid = None
        if sid and len(words) == 3:
            row = cur.execute("SELECT id FROM subspecies WHERE species_id = ? AND epithet = ?",
                              (sid, words[2])).fetchone()
            ssid = row[0] if row else None
        kind = "subspecies" if ssid else "species" if sid else "genus"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? "
                       "AND taxon_name_raw = ?", (src, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, pp. {pp}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, linked_subspecies_id, taxon_name_raw,
                                author_raw, body_md, source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, gid, sid, ssid, name, author, body, src, pp, layout_text(), MODEL))


def add_keys(cur, src, apply):
    tribe_id, subfamily_id = cur.execute("SELECT tribe_id, subfamily_id FROM genera WHERE name = 'Platylabus' "
                                         "AND subgenus IS NULL").fetchone()
    existing = {t for (t,) in cur.execute("SELECT title FROM identification_keys WHERE source_id = ?", (src,))}
    for title, key_type, scope_genus, leads in KEYS:
        if title in existing:
            continue
        print(f"  add key '{title}' ({len(leads)} leads)")
        if not apply:
            continue
        if scope_genus:
            cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                            scope_region, num_couplets, notes)
                           VALUES (?, ?, ?, 'genus', ?, 'south-eastern United States', ?, ?)""",
                        (src, title, key_type, genus_id(cur, scope_genus), len(leads) // 2, KEY_NOTES))
        else:
            cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_subfamily_id,
                                                            scope_tribe_id, scope_region, num_couplets, notes)
                           VALUES (?, ?, ?, 'tribe', ?, ?, 'North America', ?, ?)""",
                        (src, title, key_type, subfamily_id, tribe_id, len(leads) // 2, KEY_NOTES + GENERA_KEY_NOTE))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, taxon, link) in enumerate(leads):
            gid = genus_id(cur, link) if isinstance(link, str) else None
            sid = species_id(cur, *link) if isinstance(link, tuple) else None
            cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                     result_couplet, result_taxon_name, result_genus_id,
                                                     result_species_id, sort_order)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon, gid, sid, order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", metavar="HEADING_WORD", help="print the treatment whose heading contains this word")
    args = ap.parse_args()

    if args.show:
        found = treatments()
        print(found[next(h for h in list(GENERA) + list(SPECIES) if args.show in h)])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        src = update_source(cur, args.apply)
        add_records(cur, src, args.apply)
        sink_arkansae(cur, src, args.apply)
        add_treatments(cur, src, args.apply)
        add_keys(cur, src, args.apply)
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
