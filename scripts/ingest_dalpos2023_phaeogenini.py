"""
Ingest Dal Pos, Claridge, Diller, van Noort & Di Giovanni 2023, Afrotropical Phaeogenini (Eur. J. Taxon. 868: 1-71).

Read from the PDF in Zotero (item FWHVL69W); the paper is CC BY 4.0.

Only a ZooBank stub (DalPos2023) was in, holding the three new species. This:
  * completes the source;
  * gives Centeterichneumon nambi, Chauvinia ganota and Kibalus nonnaritae
    their holotypes, type data, country records and treatments;
  * adds the new records: H. mfongosi in Kenya and Tanzania, C. nyanga in
    Kenya, L. tenuissimus in Uganda, and new Malagasy provinces for C. nitida
    (Diana region, Antsiranana), H. olsoufieffi (Amoron'i Mania and
    Vatovavy-Fitovinany, Fianarantsoa) and Hoplophaeogenes curticornis
    (Analamanga, Antananarivo); ichdb holds Madagascar by the old provinces,
    so the paper's regions are mapped to them;
  * cites the paper on the records it confirms;
  * carries out its nomenclatural acts: C. denticoxatus obscutatus syn. nov.
    (the subspecies becomes a synonym), Heterischnus mkomazi to
    Nesostenodontus (comb. nov.), and Heterischnus olsoufieffi dated 1938, the
    1936 name being a nomen nudum;
  * adds genus and species treatments, the eight keys, and Plazi's Figs 1-34
    from Zenodo.

TUZ had no depository code; it gets Est_trt_tuz. The genera key's Dicaelotus
lead is unlinked: ichdb has Dicaelotus only as its two subgenera.

Kept as published: the nonnaritae holotype is a male but its condition note
says "Female, in perfect condition"; its diagnosis and key use "labial palpus"
where the description has maxillary palpi; "H. karusi" for krausi in the
Heterischnus remarks; "Centerichneumon", "Henrich" and "Heterischnus
Heinrich, 1938" in key titles and leads; "Nesostenodentus" in the genus
heading; the ganota variation is "based on the 24 paratypes" of the 70-odd
listed, and its male section cites Fig. 13B (C. nyanga) for Fig. 13A.

    python3 scripts/ingest_dalpos2023_phaeogenini.py --dry-run
    python3 scripts/ingest_dalpos2023_phaeogenini.py --apply
"""

import argparse
import functools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change, move_species
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/G2K7BJBB")
SOURCE_KEY = "DalPos2023"
SOURCE = dict(authors="Dal Pos, Davide; Claridge, Brandon; Diller, Erich; van Noort, Simon; Di Giovanni, Filippo",
              title="Still counting: new records, nomenclatural notes, and three new species of Phaeogenini "
                    "(Hymenoptera, Ichneumonidae, Ichneumoninae) from the Afrotropical region",
              journal="European Journal of Taxonomy", volume="868", pages="1-71", doi="10.5852/ejt.2023.868.2105",
              zotero_key="FWHVL69W")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
NOTE = "Dal Pos et al. 2023"

ZSM = ("Gmn_mcn_zs", "Zoologische Staatssammlung, Münchhausenstrasse 21, D-81247 München, Germany.")
TUZ = ("Est_trt_tuz", "Natural History Museum of Tartu University, Tartu, Estonia.")
EMUS = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
KIBALE = "Kibale N. P., Kanyawara Bio. Station, Uganda, 1509 m"
NEW = {  # (genus, epithet) -> (institution, catalog, locality, sex, country, depository)
    ("Centeterichneumon", "nambi"): ("ZSM", None, KIBALE, "female", "Uganda", ZSM),
    ("Chauvinia", "ganota"): ("EMUS", "EMUSENT00006497", "Karen, Nairobi, Kenya, 2000± m", "female", "Kenya", EMUS),
    ("Kibalus", "nonnaritae"): ("TUZ", None, KIBALE, "male", "Uganda", TUZ),
}
# Records the paper adds (new) or confirms from examined material (cite): (genus, epithet) -> regions
NEW_RECORDS = {
    ("Chauvinia", "nitida"): ["Madagascar-Antsiranana"],
    ("Chauvinia", "nyanga"): ["Kenya"],
    ("Heterischnus", "mfongosi"): ["Kenya", "Tanzania"],
    ("Heterischnus", "olsoufieffi"): ["Madagascar-Fianarantsoa"],
    ("Hoplophaeogenes", "curticornis"): ["Madagascar-Antananarivo"],
    ("Lusius", "tenuissimus"): ["Uganda"],
}
CONFIRMED = {
    ("Arearia", "oxymoron"): ["South Africa", "South Africa-Free State"],
    ("Chauvinia", "nitida"): ["Madagascar"],
    ("Heterischnus", "mfongosi"): ["Zimbabwe"],
    ("Heterischnus", "olsoufieffi"): ["Madagascar"],
    ("Hoplophaeogenes", "curticornis"): ["Madagascar"],
    ("Lusius", "tenuissimus"): ["Zimbabwe"],
    ("Heterischnus", "mkomazi"): ["Tanzania"],
}

HEADINGS = [
    "Genus Arearia Seyrig, 1952", "Arearia oxymoron Rousse & van Noort, 2013",
    "Key to the species of Arearia Seyrig, 1952 (from Rousse et al. 2013)",
    "Genus Centeterichneumon Heinrich, 1938", "Centeterichneumon denticoxatus Heinrich, 1938",
    "Centeterichneumon nambi Dal Pos, Diller & Di Giovanni sp. nov.",
    "Key to the species of Centerichneumon Heinrich, 1938",
    "Chauvinia Heinrich, 1938", "Chauvinia ganota Claridge sp. nov.", "Chauvinia nitida (Heinrich, 1938)",
    "Chauvinia nyanga Rousse & van Noort, 2013",
    "Key to the species of Chauvinia Heinrich, 1938 (updated from Rousse et al. 2013)",
    "Genus Heterischnus Wesmael, 1859", "Heterischnus mfongosi Rousse & van Noort, 2013",
    "Heterischnus olsoufieffi (Heinrich, 1938)",
    "Key to the Afrotropical species of Heterischnus Heinrich, 1938 (modified from Rousse et al. 2013)",
    "Hoplophaeogenes Heinrich, 1938", "Hoplophaeogenes curticornis Heinrich, 1938",
    "Key to the species of Hoplophaeogenes Heinrich, 1938 (updated from Rousse et al. 2013)",
    "Genus Kibalus Rousse, van Noort & Diller, 2013", "Kibalus nonnaritae Dal Pos & Di Giovanni sp. nov.",
    "Key to the species of Kibalus Rousse, van Noort & Diller, 2013 (updated from Rousse et al. 2013)",
    "Lusius Tosquinet, 1903", "Lusius tenuissimus (Heinrich, 1938)",
    "Key to the Afrotropical species of Lusius Tosquinet, 1903 (updated from Rousse et al. 2013)",
    "Genus Nesostenodentus Cushman, 1922", "Nesostenodontus mkomazi (Rousse & van Noort, 2013) comb. nov.",
    "Discussion",
]
# heading -> (kind, genus, epithet as in ichdb before the transfer, author_raw, pages)
TREATMENTS = {
    "Genus Arearia Seyrig, 1952": ("genus", "Arearia", None, "Seyrig, 1952", "12"),
    "Arearia oxymoron Rousse & van Noort, 2013": ("species", "Arearia", "oxymoron", "Rousse & van Noort, 2013",
                                                  "12-14"),
    "Genus Centeterichneumon Heinrich, 1938": ("genus", "Centeterichneumon", None, "Heinrich, 1938", "15"),
    "Centeterichneumon denticoxatus Heinrich, 1938": ("species", "Centeterichneumon", "denticoxatus",
                                                      "Heinrich, 1938", "15-19"),
    "Centeterichneumon nambi Dal Pos, Diller & Di Giovanni sp. nov.": ("species", "Centeterichneumon", "nambi",
                                                                      "Dal Pos, Diller & Di Giovanni sp. nov.",
                                                                      "20-24"),
    "Chauvinia Heinrich, 1938": ("genus", "Chauvinia", None, "Heinrich, 1938", "25"),
    "Chauvinia ganota Claridge sp. nov.": ("species", "Chauvinia", "ganota", "Claridge sp. nov.", "26-31"),
    "Chauvinia nitida (Heinrich, 1938)": ("species", "Chauvinia", "nitida", "(Heinrich, 1938)", "31-33"),
    "Chauvinia nyanga Rousse & van Noort, 2013": ("species", "Chauvinia", "nyanga", "Rousse & van Noort, 2013",
                                                  "34-36"),
    "Genus Heterischnus Wesmael, 1859": ("genus", "Heterischnus", None, "Wesmael, 1859", "38-39"),
    "Heterischnus mfongosi Rousse & van Noort, 2013": ("species", "Heterischnus", "mfongosi",
                                                       "Rousse & van Noort, 2013", "39-42"),
    "Heterischnus olsoufieffi (Heinrich, 1938)": ("species", "Heterischnus", "olsoufieffi", "(Heinrich, 1938)",
                                                  "42-44"),
    "Hoplophaeogenes Heinrich, 1938": ("genus", "Hoplophaeogenes", None, "Heinrich, 1938", "47"),
    "Hoplophaeogenes curticornis Heinrich, 1938": ("species", "Hoplophaeogenes", "curticornis", "Heinrich, 1938",
                                                   "47-49"),
    "Genus Kibalus Rousse, van Noort & Diller, 2013": ("genus", "Kibalus", None, "Rousse, van Noort & Diller, 2013",
                                                       "50-51"),
    "Kibalus nonnaritae Dal Pos & Di Giovanni sp. nov.": ("species", "Kibalus", "nonnaritae",
                                                          "Dal Pos & Di Giovanni sp. nov.", "51-55"),
    "Lusius Tosquinet, 1903": ("genus", "Lusius", None, "Tosquinet, 1903", "57"),
    "Lusius tenuissimus (Heinrich, 1938)": ("species", "Lusius", "tenuissimus", "(Heinrich, 1938)", "57-59"),
    "Genus Nesostenodentus Cushman, 1922": ("genus", "Nesostenodontus", None, "Cushman, 1922", "60-61"),
    "Nesostenodontus mkomazi (Rousse & van Noort, 2013) comb. nov.": ("species", "Heterischnus", "mkomazi",
                                                                      "(Rousse & van Noort, 2013) comb. nov.",
                                                                      "61-63"),
}
RUNNING_HEAD = (r"^DAL POS D\. et al\., On the Phaeogenini \(Hymenoptera, Ichneumonidae, Ichneumoninae\) of Africa$|"
                r"^European Journal of Taxonomy 868: 1–71 \(2023\)$|^\d{1,2}$")
LABELS = ("Differential diagnosis", "Diagnosis of female", "Diagnosis (male)", "Diagnosis", "Remarks",
          "Original type series", "Type material", "Holotype", "Paratypes", "Paratype", "Syntypes", "Syntype",
          "Material examined", "Type localities", "Type locality", "Distribution", "Etymology", "Description",
          "Female", "Male", "Host", "Measurements", "Head", "Mesosoma", "Legs", "Wings", "Metasoma", "Coloration",
          "Variation")
BARE = ("Arearia Seyrig, 1952:", "Arearia oxymoron Rousse & van Noort in", "Arearia oxymoron –",
        "Centeterichneumon Heinrich, 1938:", "Centeterichneumon denticoxatus Heinrich, 1938:",
        "Centeterichneumon denticoxatus form", "Centeterichneumon denticoxatus denticoxatus –",
        "Centeterichneumon denticoxatus obscutatus –", "Chauvinia Heinrich, 1938:", "Chauviniella Heinrich",
        "Chauviniella nitida", "Chauvinia nitida –", "Chauvinia nyanga Rousse & van Noort in", "Chauvinia nyanga –",
        "Heterischnus Wesmael, 1859:", "[Aethiopischnus", "Aethiopischnus Heinrich, 1938:", "Ischnopsidea Viereck",
        "Posocentrus Provancher", "Rhexidermus Förster", "Heterischnus mfongosi Rousse & van Noort, 2013:",
        "Heterischnus mfongosi –", "Aethiopischnus olsoufieffi Heinrich, 1938:", "Heterischnus olsoufieffi –",
        "Hoplophaeogenes Heinrich, 1938:", "Hoplophaeogenes curticornis Heinrich, 1938:",
        "Hoplophaeogenes curticornis –", "Kibalus Rousse, van Noort & Diller in", "Lusius Tosquinet, 1903:",
        "Mesochorischnus ", "Lusius tenuissimus –", "Nesostenodontus Cushman, 1922:",
        "Heterischnus mkomazi Rousse & van Noort, 2013:", "Heterischnus mkomazi –")

ZENODO = "https://zenodo.org/records/{}/files/figure.png"
FIGURE_RECORDS = [7891591, 7891593, 7891597, 7891599, 7891603, 7891607, 7891611, 7891613, 7891615, 7891619,
                  7891621, 7891627, 7891629, 7891633, 7891637, 7891641, 7891643, 7891647, 7891649, 7891653,
                  7891655, 7891659, 7891661, 7891663, 7891667, 7891671, 7891673, 7891675, 7891677, 7891679,
                  7891681, 7891683, 7891685, 7891687]   # Figs 1-34; Fig. 35 (species per country) has no taxon
FIGURE_TAXA = {  # figure numbers -> (genus, epithet as in ichdb before the transfer)
    (1,): ("Arearia", "oxymoron"), (2, 3, 4, 5, 6): ("Centeterichneumon", "denticoxatus"),
    (7, 8, 9): ("Centeterichneumon", "nambi"), (10, 11, 12, 13, 14): ("Chauvinia", "ganota"),
    (15, 16): ("Chauvinia", "nitida"), (17, 18): ("Chauvinia", "nyanga"),
    (19, 20, 21): ("Heterischnus", "mfongosi"), (22, 23): ("Heterischnus", "olsoufieffi"),
    (24, 25): ("Hoplophaeogenes", "curticornis"), (26, 27, 28): ("Kibalus", "nonnaritae"),
    (29, 30, 31): ("Lusius", "tenuissimus"), (32, 33, 34): ("Heterischnus", "mkomazi"),
}
ARTICLE_ID = 2105

KEY_NOTE = "Capital and lower-case letters refer to the key's own illustrations; figure numbers to the paper."
KEYS = [  # (title, key_type, scope genus or None, notes, leads: (couplet, label, text, next, taxon, link))
    ("Key to the genera of Afrotropical Phaeogenini Förster, 1869", "genera", None,
     "Includes Nesostenodontus (Ichneumonini) for N. mkomazi. " + KEY_NOTE, [
         (1, "1", "Clypeus irregularly emarginate, with a median notch (A); mandibles unidentate (B); genae strongly "
                  "swollen (A, B, C); gastrocoeli obsolete (C); propodeum lacking distinct carinae (C)", None,
          "Nesostenodontus Cushman, 1922 (Ichneumonini)", "Nesostenodontus"),
         (101, "–", "Clypeus either lenticular (e.g., Figs 4B, 21B, 23B) or squared (a), never irregularly "
                    "emarginated or with a median notch; mandibles either bidentate (b) or unidentate (Figs 11C, "
                    "14B); genae various, usually not as strongly inflated (e.g., Figs 6C, 19A, 25A); gastrocoeli "
                    "and thyridia various, from obsolete (Fig. 14C) to distinctly present (c, Fig. 26B); propodeum "
                    "with either distinct (c, Fig. 23C), partial (Fig. 6B) or indistinct carinae (Fig. 19B) "
                    "(Phaeogenini)", 2, None, None),
         (2, "2", "Mandibles unidentate, falcate (A, B)", 3, None, None),
         (201, "–", "Mandibles bidentate, shape various (a, b)", 4, None, None),
         (3, "3", "Areolet open, 3rs-m absent (A); hind wing with distal abscissa of CU absent (B)", None,
          "Lusius Tosquinet, 1903", "Lusius"),
         (301, "–", "Areolet closed, 3rs-m present (a), sometimes non-tubular (b); hind wing with distal abscissa of "
                    "CU present (a), sometimes very faint (b)", None, "Heterischnus Wesmael, 1859", "Heterischnus"),
         (4, "4", "Metasomal tergite 2 with gastrocoeli and thyridia totally absent (A, B)", 5, None, None),
         (401, "–", "Metasomal tergite 2 with gastrocoeli present, and thyridia differentiated (a, b)", 8, None,
          None),
         (5, "5", "Propodeal apophyses strong, spine-like, at least as long as basally wide (A, B)", None,
          "Hoplophaeogenes Heinrich, 1938", "Hoplophaeogenes"),
         (501, "–", "Propodeum without spine-like apophyses, or apophyses hardly distinct (a, b)", 6, None, None),
         (6, "6", "Sternaulus deep and long, reaching beyond mid-length of mesopleuron (A); areolet open, 3rs-m "
                  "absent (B); hind wing with distal abscissa of CU absent (B)", None, "Arearia Seyrig, 1952",
          "Arearia"),
         (601, "–", "Sternaulus absent or at least much weaker and shorter (a); areolet closed, 3rs-m present (b); "
                    "hind wing with distal abscissa of CU present (b), sometimes non pigmented", 7, None, None),
         (7, "7", "Propodeum smooth, unsculptured (at least anteriorly) with median areas fused into one single "
                  "mid-longitudinal area (A, B)", None, "Chauvinia Heinrich, 1938", "Chauvinia"),
         (701, "–", "Propodeum punctate, or coarsely sculptured with area superomedia delimited (a, b)", None,
          "Dicaelotus Wesmael, 1845", "Dicaelotus"),
         (8, "8", "Hypostomal carina in female elevated into a flange and strongly curved or bent at its apex to "
                  "join the ventral base of the mandible (A, B); in males, the ventral part of the genae strongly "
                  "excavate", None, "Aethecerus Wesmael, 1845 (only Afrotropical species: A. foveolatus Gregor, "
                                    "1940)", "Aethecerus"),
         (801, "–", "Hypostomal carina in female normal, not elevated into a flange nor strongly curved or bent "
                    "(a, b); in males, the ventral part of the genae not strongly excavate (Fig. 25C)", 9, None, None),
         (9, "9", "Hypostomal and occipital carinae joining distinctly above mandibular base (A); posterior "
                  "transverse carina ventrally widely interrupted in front of mid coxae (B); face short and "
                  "transverse with a strong mid-longitudinal bulge, laterally limited by grooves (C)", None,
          "Tycherus Förster, 1869", "Tycherus"),
         (901, "–", "Hypostomal and occipital carinae joining at mandibular base (a); posterior transverse carina "
                    "complete (b); face quadrate without distinct mid-longitudinal bulge (c)", 10, None, None),
         (10, "10", "Metasomal tergite 2 elongate, more than 2 × as long as apically wide (A); thyridia shallow and "
                    "lighter than remainder of tergite (A); flagellum slender, longer than fore wing (B)", None,
          "Kibalus Rousse, van Noort & Diller, 2013", "Kibalus"),
         (1001, "–", "Metasomal tergite 2 stout, less than 1.5 × as long as apically wide (a); thyridia strongly "
                     "marked and concolorous with remainder of tergite (a); flagellum shorter than or as long as fore "
                     "wing (b)", 11, None, None),
         (11, "11", "Clypeus not distinctly separated from face (epistomal sulcus obsolete) (A); median field of "
                    "face indistinct (A); malar space long, > 0.5 × the base of mandible (A); thyridia strongly "
                    "marked (B); hind coxa of female without a longitudinal carina/tooth on the ventral side (C)",
          None, "Diadromus Wesmael, 1845 (only Afrotropical species: D. collaris (Gravenhorst, 1829))",
          "Diadromus"),
         (1101, "–", "Clypeus well separated from face (epistomal sulcus distinct) (a); median field of face "
                     "distinct and protruding, delimited by carinae (a); malar space short, < 0.5 × the base of "
                     "mandible (a); thyridia shallow (b); hind coxa of female with a longitudinal carina/tooth on the "
                     "ventral side (c)", None, "Centeterichneumon Heinrich, 1938", "Centeterichneumon"),
     ]),
    ("Key to the species of Arearia Seyrig, 1952 (from Rousse et al. 2013)", "species", "Arearia", KEY_NOTE, [
        (1, "1", "Mesoscutum and propodeum smooth (A); mesosoma mostly brown with pronotum yellow (A, C); propodeal "
                 "carination developed, with area superomedia and petiolaris fused (B); ovipositor 0.1 × as long as "
                 "metasoma (C); Madagascar", None, "A. paradoxa Seyrig, 1952", ("Arearia", "paradoxa")),
        (101, "–", "Mesoscutum transversely striate (a); mesosoma mostly yellow, dorsally black (a, c); propodeal "
                   "carination indistinct, overall coarsely reticulate (b); ovipositor 0.25–0.3 × as long as "
                   "metasoma (c); South Africa", None, "A. oxymoron Rousse & van Noort, 2013",
         ("Arearia", "oxymoron")),
    ]),
    ("Key to the species of Centerichneumon Heinrich, 1938", "species", "Centeterichneumon", KEY_NOTE, [
        (1, "1", "Head strongly transverse, face about 3.7 × as wide as medially high (width measured as the maximum "
                 "distance of the inner orbits, height measured in the center from the edge of the clypeus to the "
                 "level of the antennal sockets) (A); area superomedial not clearly separated from area basalis, "
                 "forming an elongated continuous area (shaded area) (B); area externa and area dentipara not "
                 "separate (anterior transverse carina not distinct) (B); mesoscutum flat in lateral view (Fig. 7A, "
                 "C); clypeus and face pale yellow (A), frons orange-brown (Fig. 8A); metasoma entirely orange, "
                 "except for the 7th tergite which is dorsally brown with a white apical margin (Fig. 7B); 2nd and "
                 "3rd tergites densely but superficially punctate (C)", None,
         "C. nambi Dal Pos, Diller & Di Giovanni sp. nov.", ("Centeterichneumon", "nambi")),
        (101, "–", "Head not strongly transverse, face about 3.0 × as wide as medially high (a); area superomedia "
                   "inverted heart-shaped (shaded area), weakly separated from area basalis (red arrow), and not "
                   "forming an elongated continuous area (b); area externa and area dentipara distinctly separated "
                   "(anterior transverse carina clearly present) (b); mesoscutum convex in lateral view (Figs 2B, D, "
                   "5A, D); clypeus, face and frons pale white (a); metasoma with white posterior band on apical "
                   "tergites (Figs 2A–D, 4A–B); 2nd tergite shagreen with sparse punctures posteriorly, 3rd tergite "
                   "shagreen (c)", None, "C. denticoxatus Henrich, 1938", ("Centeterichneumon", "denticoxatus")),
    ]),
    ("Key to the species of Chauvinia Heinrich, 1938 (updated from Rousse et al. 2013)", "species", "Chauvinia",
     KEY_NOTE, [
         (1, "1", "Dorsal margin of pronotum predominantly yellowish-white (A, B); female antenna with annulus "
                  "spanning 2 flagellomeres (B); tropical Africa", 2, None, None),
         (101, "–", "Dorsal margin of pronotum orangish-brown, concolorous with the rest of pronotum (a, b); female "
                    "antennae with annulus on 6 flagellomeres (a, b); Madagascar", 3, None, None),
         (2, "2", "Female predominantly black to dark brown (A); 2nd tergite of metasoma shorter, 2 × as long as wide "
                  "(B); male generally darker in colour (predominantly black to dark brown) with a more restricted "
                  "yellowish-white to yellow longitudinal area on the mesopleuron (Fig. 13B); mesopleuron finely, "
                  "sparsely punctate (C)", None, "C. nyanga Rousse & van Noort, 2013", ("Chauvinia", "nyanga")),
         (201, "–", "Female predominantly brownish-orange (a); 2nd tergites of metasoma longer, 3 × as long as wide "
                    "(b); male generally lighter in colour (predominantly light to dark brown) with a more extensive "
                    "yellowish-white area on the mesopleuron (Fig. 13A); mesopleuron impunctate except for a few "
                    "scattered, nearly indistinct punctures (c)", None, "C. ganota Claridge sp. nov.",
          ("Chauvinia", "ganota")),
         (3, "3", "Apex of propodeum elongated between hind coxae, reaching half their length (A); clypeus strongly "
                  "transverse, less than 3 × as wide as long (B); metasoma of female strongly elongated, longer than "
                  "hind leg, with ventral margins of 3rd and following tergites overlapping (C)", None,
          "C. pelecinoides Heinrich, 1938", ("Chauvinia", "pelecinoides")),
         (301, "–", "Apex of propodeum hardly elongated between hind coxae (a); clypeus extremely transverse, more "
                    "than 3 × as wide as long (b); metasoma of female shorter than or as long as hind leg, with "
                    "ventral margins of 4th and following tergites overlapping (c)", None, "C. nitida Heinrich, 1938",
          ("Chauvinia", "nitida")),
     ]),
    ("Key to the Afrotropical species of Heterischnus Heinrich, 1938 (modified from Rousse et al. 2013)", "species",
     "Heterischnus", KEY_NOTE, [
         (1, "1", "Frons transversely striate (A); head yellowish-orange (B)", None, "H. krausi Schönitzer, 1999",
          ("Heterischnus", "krausi")),
         (101, "–", "Frons not transversely striate, either punctate (a), or almost entirely polished (b); head black "
                    "(a, b)", 2, None, None),
         (2, "2", "Frons polished with fine isolated punctures (A); occiput polished (B)", None,
          "H. olsoufieffi (Heinrich, 1938)", ("Heterischnus", "olsoufieffi")),
         (201, "–", "Frons punctate (a); occiput punctate (b)", 3, None, None),
         (3, "3", "Mesosoma uniformly orange (A, B); white median ring on flagellum present in females (B), absent "
                  "in males", None, "H. mfongosi Rousse & van Noort, 2013", ("Heterischnus", "mfongosi")),
         (301, "–", "Mesosoma multi-colored, black, yellowish and testaceous (a, b); white median ring on flagellum "
                    "absent in both sexes (b)", None, "H. africanus (Heinrich, 1936)", ("Heterischnus", "africanus")),
     ]),
    ("Key to the species of Hoplophaeogenes Heinrich, 1938 (updated from Rousse et al. 2013)", "species",
     "Hoplophaeogenes", KEY_NOTE, [
         (1, "1", "Antenna short, with less than 25 flagellomeres (A); head mostly dark brown to black with mandibles, "
                  "clypeus and frons pale yellow (B)", None, "H. curticornis Heinrich, 1938",
          ("Hoplophaeogenes", "curticornis")),
         (101, "–", "Antenna longer, with more than 25 flagellomeres (a); head mostly pale yellow with occiput and "
                    "vertex black (b)", None, "H. amoenus Heinrich, 1938", ("Hoplophaeogenes", "amoenus")),
     ]),
    ("Key to the species of Kibalus Rousse, van Noort & Diller, 2013 (updated from Rousse et al. 2013)", "species",
     "Kibalus", KEY_NOTE, [
         (1, "1", "Propodeum without any longitudinal carina, no area defined, punctate rugulose (A); head mostly "
                  "black (B)", None, "K. toro Rousse, van Noort, & Diller, 2013", ("Kibalus", "toro")),
         (101, "–", "Propodeum with longitudinal carina present, area superomedia complete, weakly rugose (a); head "
                    "mostly yellowish-orange or white (b)", 2, None, None),
         (2, "2", "Labial palpus short, not reaching fore coxa (A); mesopleuron and metapleuron densely punctate (A); "
                  "frons, ocellar triangle, and vertex distinctly punctate (B); first flagellomeres as long as the "
                  "second (A); head and mesosoma entirely orangish-yellow (A, B); antennae without white annulus (C)",
          None, "K. mubfs Rousse & van Noort, 2013", ("Kibalus", "mubfs")),
         (201, "–", "Labial palpus elongated, reaching past fore coxa (a); mesopleuron and metapleuron completely "
                    "smooth (a); frons, ocellar triangle, and vertex smooth (b); first flagellomeres 2 × as long as "
                    "the second (c); head mostly white with frons, ocellar triangle, and vertex black (a, b, c); "
                    "mesosoma and propodeum with black markings (a, c); antennae with white annulus (c)", None,
          "K. nonnaritae Dal Pos & Di Giovanni sp. nov.", ("Kibalus", "nonnaritae")),
     ]),
    ("Key to the Afrotropical species of Lusius Tosquinet, 1903 (updated from Rousse et al. 2013)", "species",
     "Lusius", KEY_NOTE, [
         (1, "1", "Clypeus as wide as high, strongly pointed apico-laterally (A); flagellum entirely testaceous (male "
                  "unknown) (B)", None, "L. flummox Rousse & van Noort, 2013", ("Lusius", "flummox")),
         (101, "–", "Clypeus wider, about one and a half times wider than high, weakly pointed apico-laterally (a); "
                    "flagellum tri-coloured in both sexes: basally testaceous, medially white and apically black (b)",
          None, "L. tenuissimus (Heinrich, 1938)", ("Lusius", "tenuissimus")),
     ]),
]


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


def genus_id(cur, name):
    row = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (name,)).fetchone()
    return row[0] if row else None


def species_id(cur, genus, epithet):
    """Looks in Nesostenodontus too, so mkomazi is found before and after its transfer."""
    for g in (genus, "Nesostenodontus") if epithet == "mkomazi" else (genus,):
        row = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id WHERE g.name = ? "
                          "AND g.subgenus IS NULL AND s.epithet = ?", (g, epithet)).fetchone()
        if row:
            return row[0]
    return None


def region_id(cur, name):
    return cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]


@functools.cache
def layout_text():
    return pdf_treatments.pdf_text(PDF, layout=True)


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^urn:lsid|^Figs? \d", strict=True,
                                   bare=BARE, caption=r"Fig\. \d+\.")


def captions():
    text = pdf_treatments.pdf_text(PDF)
    return {int(n): " ".join(body.split()) for n, body in
            re.findall(r"^Fig\. (\d+)\.\s*(.*?)(?=\n\n|\n\d{1,2}\n)", text, re.S | re.M)}


def update_source(cur, apply):
    cur.execute(f"SELECT id, {', '.join(SOURCE)} FROM sources WHERE citation_key = ?", (SOURCE_KEY,))
    row = cur.fetchone()
    src, old = row[0], dict(zip(SOURCE, row[1:]))
    changed = {k: v for k, v in SOURCE.items() if old[k] != v}
    if changed:
        print(f"  source {SOURCE_KEY} ({src}): set {', '.join(changed)} (doi held the ZooBank pub LSID)")
        if apply:
            cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?",
                        list(changed.values()) + [src])
            _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                        "completed from the PDF in Zotero")
        tribe_sf = cur.execute("SELECT subfamily_id FROM genera WHERE name = 'Chauvinia'").fetchone()[0]
        if apply:
            cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                        "VALUES (?, ?, 'auto')", (src, tribe_sf))
    return src


def add_record(cur, sid, name, src, apply):
    """Add a distribution record or cite the paper on the existing one; returns what was done."""
    row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                      (sid, region_id(cur, name))).fetchone()
    if row:
        cited = cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                            "AND source_id = ?", (row[0], src)).fetchone()
        if apply and not cited:
            cite(cur, "distributions", row[0], src)
        return None if cited else "cite"
    if apply:
        cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                    (sid, region_id(cur, name), src))
        cite(cur, "distributions", cur.lastrowid, src)
    return "add"


def complete_new(cur, src, apply):
    for (genus, epithet), (inst, catalog, locality, sex, country, depository) in NEW.items():
        sid = species_id(cur, genus, epithet)
        old = cur.execute("SELECT type_institution, type_catalog_no, type_locality FROM species WHERE id = ?",
                          (sid,)).fetchone()
        if old != (inst, catalog, locality):
            print(f"  {genus} {epithet} ({sid}): holotype {'♀' if sex == 'female' else '♂'} {inst}"
                  f"{' ' + catalog if catalog else ''}, {locality}")
            if apply:
                cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", (inst, catalog, locality, sid))
                keys = ("type_institution", "type_catalog_no", "type_locality")
                _log_change(cur, "species", sid, "update", dict(zip(keys, old)),
                            dict(zip(keys, (inst, catalog, locality))), src, "holotype data from the paper")
        if add_record(cur, sid, country, src, apply):
            print(f"    {country} record")
        if not apply:
            continue
        cite(cur, "species", sid, src, OD_ROLE)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", sex, None),
                                            ("locality", country, None), ("depository",) + depository):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                cite(cur, "species_type_data", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, genus, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)


def add_records(cur, src, apply):
    for table, label in ((NEW_RECORDS, "new"), (CONFIRMED, "confirmed")):
        for (genus, epithet), regions in table.items():
            sid = species_id(cur, genus, epithet)
            done = [(name, add_record(cur, sid, name, src, apply)) for name in regions]
            done = [f"{name} ({what})" for name, what in done if what]
            if done:
                print(f"  {genus} {epithet}: {label} records {', '.join(done)}")
            if apply:
                cite(cur, "species", sid, src)


def sink_obscutatus(cur, src, apply):
    """C. denticoxatus obscutatus Heinrich, 1938 syn. nov.: the subspecies becomes a synonym of the species."""
    sid = species_id(cur, "Centeterichneumon", "denticoxatus")
    row = cur.execute("SELECT id, author, year, original_genus FROM subspecies WHERE species_id = ? "
                      "AND epithet = 'obscutatus'", (sid,)).fetchone()
    if not row:
        return
    print("  C. denticoxatus obscutatus: subspecies -> synonym (syn. nov.)")
    if not apply:
        return
    sub_id, author, year, original_genus = row
    # Orphaned citations sit on ids above the table's maximum; take an id past them so none are inherited.
    syn_id = 1 + max(cur.execute("SELECT max(id) FROM species_synonyms").fetchone()[0],
                     cur.execute("SELECT max(record_id) FROM record_sources WHERE table_name = 'species_synonyms'")
                     .fetchone()[0])
    cur.execute("INSERT INTO species_synonyms (id, valid_species_id, synonym_epithet, author, year, original_genus, "
                "source_id) VALUES (?, ?, 'obscutatus', ?, ?, ?, ?)", (syn_id, sid, author, year, original_genus, src))
    _log_change(cur, "species_synonyms", syn_id, "insert", None,
                {"valid_species_id": sid, "synonym_epithet": "obscutatus", "author": author, "year": year}, src,
                "subspecies synonymized, syn. nov.")
    for rs_id, rs_src in cur.execute("SELECT id, source_id FROM record_sources WHERE table_name = 'subspecies' "
                                     "AND record_id = ?", (sub_id,)).fetchall():
        cur.execute("UPDATE record_sources SET table_name = 'species_synonyms', record_id = ? WHERE id = ?",
                    (syn_id, rs_id))
    cite(cur, "species_synonyms", syn_id, src)
    cur.execute("DELETE FROM subspecies WHERE id = ?", (sub_id,))
    _log_change(cur, "subspecies", sub_id, "delete", {"species_id": sid, "epithet": "obscutatus"}, None, src,
                "synonymized under the nominate subspecies, syn. nov.")
    _record_taxonomic_change(cur, src, "merge_taxa", "subspecies", "Centeterichneumon denticoxatus obscutatus",
                             {"junior": "C. denticoxatus obscutatus Heinrich, 1938",
                              "senior": "C. denticoxatus Heinrich, 1938", "valid_species_id": sid}, "syn. nov.")


def date_olsoufieffi(cur, src, apply):
    sid = species_id(cur, "Heterischnus", "olsoufieffi")
    year = cur.execute("SELECT year FROM species WHERE id = ?", (sid,)).fetchone()[0]
    if year == 1938:
        return
    print(f"  H. olsoufieffi: year {year} -> 1938 (Heinrich 1936 a nomen nudum)")
    if apply:
        cur.execute("UPDATE species SET year = 1938, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (sid,))
        _log_change(cur, "species", sid, "update", {"year": year}, {"year": 1938}, src,
                    "Aethiopischnus olsoufieffi Heinrich, 1936 a nomen nudum; available from Heinrich 1938")
        _record_taxonomic_change(cur, src, "correction", "species", "Heterischnus olsoufieffi",
                                 {"species_id": sid, "old_year": year, "new_year": 1938},
                                 "authorship dated from Heinrich 1938")


def add_treatments(cur, src, apply):
    found = treatments()
    for heading, (kind, genus, epithet, author, pages) in TREATMENTS.items():
        gid = genus_id(cur, genus)
        sid = species_id(cur, genus, epithet) if epithet else None
        name = heading.split(" (")[0] if kind == "species" else genus
        name = " ".join(name.split()[:2]) if kind == "species" else name
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(found[heading])} chars, pp. {pages}")
        if apply:
            if kind == "species":
                gid = cur.execute("SELECT genus_id FROM species WHERE id = ?", (sid,)).fetchone()[0]
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, gid, sid, name, author, found[heading], src, pages, layout_text(), MODEL))


def add_figures(cur, src, apply):
    found = cur.execute("SELECT id FROM pensoft_articles WHERE doi = ?", (SOURCE["doi"],)).fetchone()
    article = found[0] if found else None
    if not article:
        print("  add article row (journal 'ejt') for the figures")
        if apply:
            cur.execute("""INSERT INTO pensoft_articles (pensoft_id, journal, doi, title, authors, year, volume, pages,
                                                         has_ichneumonidae, has_keys, xml_cached, source_id,
                                                         has_treatments, has_figures)
                           VALUES (?, 'ejt', ?, ?, ?, 2023, ?, ?, 1, 1, 1, ?, 1, 1)""",
                        (ARTICLE_ID, SOURCE["doi"], SOURCE["title"], SOURCE["authors"], SOURCE["volume"],
                         SOURCE["pages"], src))
            article = cur.lastrowid
    caps = captions()
    added = 0
    for numbers, (genus, epithet) in FIGURE_TAXA.items():
        sid = species_id(cur, genus, epithet)
        gid = cur.execute("SELECT genus_id FROM species WHERE id = ?", (sid,)).fetchone()[0]
        for n in numbers:
            url = ZENODO.format(FIGURE_RECORDS[n - 1])
            if article and cur.execute("SELECT 1 FROM pensoft_figures WHERE pensoft_article_id = ? AND image_url = ?",
                                       (article, url)).fetchone():
                continue
            added += 1
            if apply:
                cur.execute("""INSERT INTO pensoft_figures (pensoft_article_id, figure_label, caption, image_url,
                                                            linked_species_id, linked_genus_id)
                               VALUES (?, ?, ?, ?, ?, ?)""", (article, f"Fig. {n}", caps[n], url, sid, gid))
    if added:
        print(f"  add {added} figures from Zenodo")


def add_keys(cur, src, apply):
    tribe_id, subfamily_id = cur.execute("SELECT tribe_id, subfamily_id FROM genera WHERE name = 'Chauvinia'").fetchone()
    for title, key_type, scope_genus, notes, leads in KEYS:
        if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, title)).fetchone():
            continue
        print(f"  add key '{title}' ({len(leads)} leads)")
        if not apply:
            continue
        if scope_genus:
            cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                            scope_region, num_couplets, notes)
                           VALUES (?, ?, ?, 'genus', ?, 'Afrotropical', ?, ?)""",
                        (src, title, key_type, genus_id(cur, scope_genus), len(leads) // 2, notes))
        else:
            cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_subfamily_id,
                                                            scope_tribe_id, scope_region, num_couplets, notes)
                           VALUES (?, ?, ?, 'tribe', ?, ?, 'Afrotropical', ?, ?)""",
                        (src, title, key_type, subfamily_id, tribe_id, len(leads) // 2, notes))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, taxon, link) in enumerate(leads):
            gid = genus_id(cur, link) if isinstance(link, str) else None
            sid = species_id(cur, *link) if isinstance(link, tuple) else None
            cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                     result_couplet, result_taxon_name, result_genus_id,
                                                     result_species_id, sort_order)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon, gid, sid, order))


def transfer_mkomazi(conn, src, apply):
    cur = conn.cursor()
    sid = species_id(cur, "Heterischnus", "mkomazi")
    target = genus_id(cur, "Nesostenodontus")
    if cur.execute("SELECT genus_id FROM species WHERE id = ?", (sid,)).fetchone()[0] == target:
        return
    print("  Heterischnus mkomazi -> Nesostenodontus (comb. nov.)")
    if not apply:
        return
    combo = cur.execute("SELECT id FROM species_combinations WHERE species_id = ? AND genus_name = 'Nesostenodontus'",
                        (sid,)).fetchone()
    if not combo:
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, 'Nesostenodontus', '', ?)", (sid, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)
    # move_species commits on its own, so everything before it lands too.
    move_species(conn, sid, target, src, notes="comb. nov. in Dal Pos et al. 2023")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", metavar="HEADING_WORD", help="print the treatment whose heading contains this word")
    args = ap.parse_args()

    if args.show:
        found = treatments()
        print(found[next(h for h in TREATMENTS if args.show in h)])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        src = update_source(cur, args.apply)
        complete_new(cur, src, args.apply)
        add_records(cur, src, args.apply)
        sink_obscutatus(cur, src, args.apply)
        date_olsoufieffi(cur, src, args.apply)
        add_treatments(cur, src, args.apply)
        add_figures(cur, src, args.apply)
        add_keys(cur, src, args.apply)
        if args.apply:
            conn.commit()
        transfer_mkomazi(conn, src, args.apply)
        if args.apply:
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
