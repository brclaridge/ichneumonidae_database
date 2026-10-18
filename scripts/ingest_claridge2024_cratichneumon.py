"""
Ingest Claridge et al. 2024, Cratichneumon of Arizona's Sky Islands (W. N. Am. Nat. 84: 269-319).

Read from the PDF in Zotero (item 4FTFICPL), a two-column paper, so the text
is read a column at a time (pdf_treatments columns=252).

The 11 new species, their distributions and the russatus synonym row were
already in (source Claridge2024a), without type data or treatments, and the
source had no DOI, pages or full author names. This completes the source;
gives each new species its holotype (all EMUS), ZooBank act and treatment;
adds treatments for C. arizonensis, astutus and flaschkai and the genus
diagnosis; and adds the female and male keys. Cratichneumon females A and B
are left as unlinked key leads.

The paper sinks russatus under astutus, but russatus is still a valid species
row (with its Taxapad records and its own synonym citrinifacialis); that is
left for a separate decision.

No figures: the paper was not processed by Plazi, so nothing is on Zenodo.

The PDF's font maps ♀ and ♂ to Ɋ and ɉ; they are put back. The ZooBank
LSIDs wrap at a hyphen, which flow mode drops; they are stored whole.

Kept as published: "Chiracahua Mts." (antichromus holotype); C. flaschkai
dated 1973 (1971 in ichdb, from Taxapad); astutus called a new combination
though Taxapad already lists it in Cratichneumon; the female B comments say
"female A may represent the female of C. symmixtus" where the symmixtus
comments name female B.

    python3 scripts/ingest_claridge2024_cratichneumon.py --dry-run
    python3 scripts/ingest_claridge2024_cratichneumon.py --apply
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

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/MESVEJW2")
COLUMNS = 252
SOURCE_KEY = "Claridge2024a"
SOURCE = dict(authors="Claridge, Brandon; Helcoski, Ryan; Wahl, David B.; Pitts, James", volume="84(3)",
              pages="269-319", doi="10.3398/064.084.0301", zotero_key="4FTFICPL")
MODEL = "claude-opus-5-5 (text layer of the PDF, read by column, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
GENUS = "Cratichneumon"
EMUS = ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA.")
ARIZONA = "U.S.A.-Arizona"

# epithet -> (sex, catalog no, type locality, ZooBank act, treatment pages)
NEW = {
    "antichromus": ("female", "EMUSENT00005901", "Chiracahua Mts., Cochise Co., Arizona, USA",
                    "CAEE23F8-45BF-401C-8A42-14288CA4CD22", "273-276"),
    "arussatus": ("female", "EMUSENT00006449", "Patagonia Mts., Harshaw Rd., Santa Cruz Co., Arizona, USA, 1580 m",
                  "87C4CF34-5AFA-4EA5-A3C9-C1696A907BE2", "280-283"),
    "elongatus": ("female", "EMUSENT00006433", "Huachuca Mts., 0.8 rd mi SW Reef, Cochise Co., Arizona, USA",
                  "89453D76-3502-409B-855C-FBBBC16C35BD", "286-289"),
    "fossorius": ("female", "EMUSENT00005558", "Huachuca Mts., 0.8 rd mi SW Reef, Cochise Co., Arizona, USA",
                  "9FA60B76-4F3C-4A3A-B567-DD6FB3A37011", "292-295"),
    "igniferus": ("female", "EMUSENT00005110", "Portal, Cochise Co., Arizona, USA",
                  "7FD7D16F-99EA-47F5-BBF0-D101C53EFDA2", "295-299"),
    "luteus": ("male", "EMUSENT00005679", "Portal, Cochise Co., Arizona, USA",
               "660F01AE-8737-4B11-AD18-CF0EF3CC1E38", "299-300"),
    "permagnus": ("male", "EMUSENT00006568", "12 km S Sierra Vista, Ramsey Cyn., Cochise Co., Arizona, USA, 1700 m",
                  "FE217078-0EF8-4D4B-BDDF-932A4DA10D25", "300-302"),
    "scabriculus": ("female", "EMUSENT00005727", "5 mi W Portal, Cochise Co., Arizona, USA, 5400 ft",
                    "29C8C942-D9F6-4465-B886-95FB1AFD6304", "302-305"),
    "symmixtus": ("male", "EMUSENT00005933", "Pinaleño Mts., Ash Cr., nr Pima, Graham Co., Arizona, USA, 1370 m",
                  "691376C1-30CE-4F60-9793-04BE19D19344", "305-307"),
    "tetragonops": ("female", "EMUSENT00006561",
                    "Pinaleño Mts., round the Mtn camps, Graham Co., Arizona, USA, 1370 m",
                    "58818826-2AA3-4BA3-AC00-B8A91E78D824", "307-310"),
    "warneri": ("female", "EMUSENT00006143", "SWRS, 5 mi W Portal, Cochise Co., Arizona, USA, 5400 ft",
                "D84F8E13-53B6-4428-AD3B-1A874CE82E83", "310-313"),
}
# Previously described species treated in the paper: epithet -> (heading, author_raw, pages)
OLD = {
    "arizonensis": ("Cratichneumon arizonensis (Viereck)", "(Viereck)", "276-280"),
    "astutus": ("Cratichneumon astutus Holmgren,", "Holmgren, new combination", "283-286"),
    "flaschkai": ("Cratichneumon flaschkai Heinrich", "Heinrich", "289-292"),
}
GENUS_HEADING = "Diagnosis of Nearctic"
HEADINGS = ([GENUS_HEADING, "KEY TO CRATICHNEUMON FEMALES OF THE"]
            + [h for h, _, _ in OLD.values()]
            + [f"{GENUS} {e} Claridge" for e in NEW] + [f"{GENUS} {e} Claridge &" for e in NEW]
            + ["Cratichneumon female A", "DISCUSSION"])
RUNNING_HEAD = (r"^\d{3}$|WESTERN NORTH AMERICAN NATURAL|\(2024\), VOL\. 84 NO\. 3|^CLARIDGE ET AL\. ♦|"
                r"ICHNEUMON OF ARIZONA SKY ISLANDS")
LEAD = r"^&? ?Helcoski, new species$|^new combination$|^\(?Figs?\. |^urn:lsid|^Cratichneumon Thomson$"
LABELS = ("DIAGNOSIS", "DESCRIPTION, FEMALE", "DESCRIPTION, MALE", "FEMALE", "MALE", "MATERIAL EXAMINED",
          "DISTRIBUTION", "ETYMOLOGY", "COMMENTS", "Color", "Head", "Mesosoma", "Metasoma")
BARE = ("Ichneumon ", "Cratichneumon flaschkai Heinrich, 1973")
GLYPHS = {"Ɋ": "♀", "ɉ": "♂"}
# Compounds whose hyphen fell at a line break and which the paper never prints whole.
COMPOUNDS = {"variablesized": "variable-sized"}

FEMALE_KEY_TITLE = ("Key to Cratichneumon females of the Sky Islands of southeastern Arizona, including two "
                    "unassociated females")
MALE_KEY_TITLE = "Key to Cratichneumon males of the Sky Islands of southeastern Arizona"
FEMALE_KEY_NOTES = "Females of luteus, permagnus and symmixtus are unknown. Figure numbers refer to the paper."
MALE_KEY_NOTES = "Figure numbers refer to the paper."
NEW_SP = "Claridge & Helcoski, new species"
FEMALE_KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Metasoma mostly or entirely black or dark iridescent blue (Figs. 3A, 11G)", 2, None, None),
    (101, "—", "Metasoma mostly or entirely light to dark brownish red (e.g., Figs. 1G, 5F)", 3, None, None),
    (2, "2", "Metasoma dark iridescent blue (Fig. 11G)", None, "C. flaschkai Heinrich", "flaschkai"),
    (201, "—", "Metasoma black (Fig. 3A)", None, "C. arizonensis (Viereck)", "arizonensis"),
    (3, "3", "Mesosoma entirely black (Fig. 1D) or at most with scutellum and propodeum dark brownish red. "
             "Mesonotum smooth with scattered, coarse punctures (Fig. 1D)", None, f"C. antichromus {NEW_SP}",
     "antichromus"),
    (301, "—", "Mesosoma mostly to entirely light red to brownish red (e.g., Figs. 5B, 19B), or if predominantly "
               "black, then scutellum and postscutellum yellowish white (Fig. 15D). Mesonotum smooth to granulate "
               "and moderately to densely punctate (e.g., Figs. 5D, 13D)", 4, None, None),
    (4, "4", "Hind tibia with yellowish-white to yellow banding (e.g., Figs. 9A, 22A) or head predominantly yellow "
             "anteriorly (Fig. 19C)", 5, None, None),
    (401, "—", "Hind tibia either uniformly colored or at most darker apically (e.g., Figs. 5A, 7A) and head "
               "brownish red anteriorly (e.g., Figs. 5C, 13C)", 9, None, None),
    (5, "5", "Propodeal apophyses dentate (Fig. 9E). Clypeus weakly convex (Fig. 9C). Head narrowed ventrally in "
             "anterior view (Fig. 9C)", None, f"C. elongatus {NEW_SP}", "elongatus"),
    (501, "—", "Propodeal apophyses varying from absent to lamellate (Figs. 15E, 19E, 22E). Clypeus flat (Figs. 15C, "
               "19C, 22C). Head parallel-sided in anterior view (Figs. 15C, 19C, 22C)", 6, None, None),
    (6, "6", "Mesosoma usually with extensive black areas (occasionally predominantly brownish red), MS1 entirely "
             "brownish red, and the following areas always yellowish white: dorsal margin of pronotum, subalar "
             "ridge, scutellum, and postscutellum (Fig. 15A). Propodeal apophyses lamellate (Fig. 15E)", None,
     f"C. igniferus {NEW_SP}", "igniferus"),
    (601, "—", "Mesosoma predominantly brownish red, posterior margin of MS1 yellow, or without the above combination "
               "of yellowish-white areas (Figs. 19A, 22A, 24A)", 7, None, None),
    (7, "7", "Hind coxa with scopa (Fig. 26B)", None, "Cratichneumon female A", None),
    (701, "—", "Hind coxa without scopa (Figs. 19H, 22G)", 8, None, None),
    (8, "8", "Anterior of head (Fig. 19C) and posterior margin of MS1 yellow (Fig. 19F). Mesopleuron brownish red "
             "with anteroventral yellow mark (Fig. 19B)", None, f"C. scabriculus {NEW_SP}", "scabriculus"),
    (801, "—", "Anterior of head (Fig. 22C) and posterior margin of MS1 brownish red (Fig. 22F). Mesopleuron entirely "
               "brownish red with posterior margin occasionally black (Fig. 22B)", None, f"C. tetragonops {NEW_SP}",
     "tetragonops"),
    (9, "9", "Metasoma impunctate or nearly so (Fig. 13F). Propodeal apophyses lamellate (Fig. 13E)", None,
     f"C. fossorius {NEW_SP}", "fossorius"),
    (901, "—", "Metasoma with moderate to dense punctation (Figs. 5F, 7F, 24F). Propodeal apophyses absent (Figs. 5E, "
               "7E, 24E)", 10, None, None),
    (10, "10", "Postpetiole smooth and densely punctate or punctate-rugulose (Fig. 24F). Hind coxa with medium-sized "
               "scopa (Fig. 24G)", None, f"C. warneri {NEW_SP}", "warneri"),
    (1001, "—", "Postpetiole granulate with at most a few scattered punctures (Figs. 5F, 7F). Hind coxa with small "
                "scopa (Fig. 7G) or scopa entirely absent (Fig. 5G)", 11, None, None),
    (11, "11", "Hind coxa with scopa (Fig. 7G)", None, "C. astutus Holmgren", "astutus"),
    (1101, "—", "Hind coxa without scopa (Fig. 5G)", 12, None, None),
    (12, "12", "Areola length and width approximately equal. Scutellum punctate-rugulose (Fig. 5D)", None,
     f"C. arussatus {NEW_SP}", "arussatus"),
    (1201, "—", "Areola length approximately 1.8× width. Scutellum sparsely punctate", None, "Cratichneumon female B",
     None),
]
MALE_KEY = [
    (1, "1", "Metasoma mostly or entirely black or dark iridescent blue (Figs. 4A, 12A)", 2, None, None),
    (101, "—", "Metasoma yellow or brownish red with black banding (Figs. 2A, 21E)", 3, None, None),
    (102, "—", "Metasoma mostly or entirely light to dark brownish red without black banding (Figs. 6A, 14A)", 7,
     None, None),
    (2, "2", "Metasoma dark iridescent blue (Fig. 12A). Body length 15.9–18.2 mm", None, "C. flaschkai Heinrich",
     "flaschkai"),
    (201, "—", "Metasoma predominantly black (Fig. 4A). Body length 7.3–8.2 mm", None, "C. arizonensis Viereck",
     "arizonensis"),
    (3, "3", "Flagellum without yellowish-white banding (Figs. 2A, 17A, 25A)", 4, None, None),
    (301, "—", "Flagellum with yellowish-white banding (Figs. 20A, 21A)", 6, None, None),
    (4, "4", "Overall color more extensively yellow (mesopleuron, ventral division of metapleuron and hind coxa "
             "primarily yellow) (Fig. 17B)", None, f"C. luteus {NEW_SP}", "luteus"),
    (401, "—", "Color more extensively black (mesopleuron, ventral division of metapleuron and hind coxa primarily "
               "black), except for mesopleuron occasionally primarily yellow (Figs. 2B, 25B)", 5, None, None),
    (5, "5", "Hind tibia with yellow banding (basal 0.1 dark brown to black, basal 0.1–0.5 yellow, and apical 0.5 dark "
             "brown to black) (Fig. 25A). T2 smooth to weakly granulate and densely punctate (Fig. 25F)", None,
     f"C. warneri {NEW_SP}", "warneri"),
    (501, "—", "Hind tibia without yellow banding (tibia with basal 0.5 yellow and apical 0.5 dark brown to black) "
               "(Fig. 2A). T2 smooth with fine to moderate-sized punctation (Fig. 2F)", None,
     f"C. antichromus {NEW_SP}", "antichromus"),
    (6, "6", "Mesopleuron black and yellow (Fig. 20B). T2 length approximately 1.25× width of posterior margin", None,
     f"C. scabriculus {NEW_SP}", "scabriculus"),
    (601, "—", "Mesopleuron predominantly brownish red with limited black and yellow areas (Fig. 21B). T2 length "
               "approximately 1.0× width of posterior margin", None, f"C. symmixtus {NEW_SP}", "symmixtus"),
    (7, "7", "Mesosoma primarily black or at least with significant black areas (Fig. 14B, 16B)", 8, None, None),
    (701, "—", "Mesosoma mostly to entirely brownish red or light brownish red (Figs. 10B, 18B, 23B)", 9, None, None),
    (8, "8", "Flagellum without banding (Fig. 14A). Head primarily black (Fig. 14C). Mesosoma uniformly black "
             "(Fig. 14B). Metasoma impunctate or nearly so (Fig. 14F)", None, f"C. fossorius {NEW_SP}", "fossorius"),
    (801, "—", "Flagellum with yellowish-white banding (Fig. 16F). Head yellowish white (Fig. 16C). Mesosoma "
               "predominantly black to brownish red with yellowish-white markings (Fig. 16B). Metasoma with at least "
               "fine, shallow punctures on T2 (Fig. 16F)", None, f"C. igniferus {NEW_SP}", "igniferus"),
    (9, "9", "Propodeal apophyses dentate (Figs. 10E, 18E)", 10, None, None),
    (901, "—", "Propodeal apophyses absent (Figs. 6E, 8E, 23E)", 11, None, None),
    (10, "10", "Flagellum without banding (Fig. 10A). Head ventrally tapering in anterior view (Fig. 10C). Clypeus "
               "weakly convex (Fig. 10C)", None, f"C. elongatus {NEW_SP}", "elongatus"),
    (1001, "—", "Flagellum with yellowish-white banding on flagellomeres 11–22 (Fig. 18A). Head parallel-sided in "
                "anterior view (Fig 18C). Clypeus flat (Fig. 18C)", None, f"C. permagnus {NEW_SP}", "permagnus"),
    (11, "11", "Hind tibia with yellow banding (Fig. 23A). Flagellum with complete yellow banding on flagellomeres "
               "13–20 (Fig. 23A)", None, f"C. tetragonops {NEW_SP}", "tetragonops"),
    (1101, "—", "Hind tibia brownish red or at most with apex darkened (Figs. 6A, 8A). Flagellum with banding varying "
                "from entirely absent to incomplete from flagellomeres 14/15–16/19 to complete from 11–17 (Figs. 6A, "
                "8A)", 12, None, None),
    (12, "12", "Flagellum with yellowish-white banding varying from incomplete on flagellomeres 14/15–16/19 to "
               "complete from flagellomeres 11–17 may be complete or incomplete but always present (Fig 6A). "
               "Flagellomeres 7/8–16/18 with small to medium-sized, dark brown tyloids. Mesonotum smooth to weakly "
               "granulate and densely punctate except medioposterior region longitudinally punctate-rugulose "
               "(Fig. 6D)", None, f"C. arussatus {NEW_SP}", "arussatus"),
    (1201, "—", "Flagellum without banding (Fig. 8A). Flagellomeres 4/5–13/15 with small to medium-sized, dark brown "
                "tyloids. Mesonotum smooth with sparse to moderately dense punctation with at most a few punctures "
                "confluent forming longitudinal rugulae medioposteriorly (Fig. 8D)", None, "C. astutus Holmgren",
     "astutus"),
]
KEYS = [(FEMALE_KEY_TITLE, FEMALE_KEY_NOTES, FEMALE_KEY, 12), (MALE_KEY_TITLE, MALE_KEY_NOTES, MALE_KEY, 12)]


def cite(cur, table, record_id, src, role="primary"):
    """One record_sources row per record and source; an original description outranks 'primary'."""
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


@functools.cache
def layout_text():
    return pdf_treatments.pdf_text(PDF, layout=True, columns=COLUMNS)


def fix_text(text):
    for wrong, right in list(GLYPHS.items()) + list(COMPOUNDS.items()):
        text = text.replace(wrong, right)
    text = re.sub(r"^D IAGNOSIS\.", "**DIAGNOSIS.**", text, flags=re.M)   # small caps set apart in one heading
    return re.sub(r"EMUS ?E ?NT ?(\d)", r"EMUSENT\1", text)   # catalog numbers broken across lines


def treatments():
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=LEAD, strict=True, bare=BARE,
                                    caption=r"Fig\. \d+\.", columns=COLUMNS)
    out = {GENUS_HEADING: fix_text(found[GENUS_HEADING])}
    for epithet, (heading, _, _) in OLD.items():
        out[epithet] = fix_text(found[heading])
    for epithet in NEW:
        heading = next(h for h in (f"{GENUS} {epithet} Claridge", f"{GENUS} {epithet} Claridge &") if h in found)
        out[epithet] = fix_text(found[heading])
    return out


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
                        "completed from the PDF in Zotero and Crossref")
    return src


def add_treatment(cur, genus_id, sid, name, author, body, src, pages, apply):
    kind = "species" if sid else "genus"
    if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? AND taxon_name_raw = ?",
                   (src, kind, name)).fetchone():
        return
    print(f"    treatment {len(body)} chars, pp. {pages}")
    if apply:
        cur.execute("""INSERT INTO monograph_treatments
                           (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                            source_id, source_page, raw_ocr, extractor_model)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (kind, genus_id, sid, name, author, body, src, pages,
                     layout_text(), MODEL))


def complete_new(cur, genus_id, ids, src, texts, apply):
    for epithet, (sex, catalog, locality, act, pages) in NEW.items():
        sid, lsid = ids[epithet], f"urn:lsid:zoobank.org:act:{act}"
        old = cur.execute("SELECT type_institution, type_catalog_no, type_locality, zoobank_lsid FROM species "
                          "WHERE id = ?", (sid,)).fetchone()
        new = ("EMUS", catalog, locality, lsid)
        print(f"  {epithet} ({sid})")
        if old != new:
            print(f"    holotype {'♀' if sex == 'female' else '♂'} {catalog}, {locality}; ZooBank act")
            if apply:
                cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                            "zoobank_lsid = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", new + (sid,))
                keys = ("type_institution", "type_catalog_no", "type_locality", "zoobank_lsid")
                _log_change(cur, "species", sid, "update", dict(zip(keys, old)), dict(zip(keys, new)), src,
                            "holotype data from the paper")
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            print("    type data")
            if apply:
                for category, value, detail in (("status", "holotype", None), ("sex", sex, None),
                                                ("locality", ARIZONA, None), ("depository",) + EMUS):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Claridge et al. 2024"))
                    cite(cur, "species_type_data", cur.lastrowid, src)
        add_treatment(cur, genus_id, sid, f"{GENUS} {epithet}", "Claridge & Helcoski, new species", texts[epithet],
                      src, pages, apply)
        if not apply:
            continue
        cite(cur, "species", sid, src, OD_ROLE)
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, COMBINATION_NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)


def complete_old(cur, genus_id, ids, src, texts, apply):
    for epithet, (_, author, pages) in OLD.items():
        if not cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, ids[epithet])).fetchone():
            print(f"  {epithet} ({ids[epithet]})")
        add_treatment(cur, genus_id, ids[epithet], f"{GENUS} {epithet}", author, texts[epithet], src, pages, apply)
        if apply:
            cite(cur, "species", ids[epithet], src)


def add_keys(cur, genus_id, ids, src, apply):
    for title, notes, key, couplets in KEYS:
        if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, title)).fetchone():
            continue
        print(f"  add key '{title}' ({len(key)} leads)")
        if not apply:
            continue
        cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                        scope_region, num_couplets, notes)
                       VALUES (?, ?, 'species', 'genus', ?, 'Sky Islands of southeastern Arizona', ?, ?)""",
                    (src, title, genus_id, couplets, notes))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, taxon, epithet) in enumerate(key):
            cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                     result_couplet, result_taxon_name, result_species_id, sort_order)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                         ids.get(epithet), order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus"] + sorted(NEW) + sorted(OLD), help="print one treatment and exit")
    args = ap.parse_args()

    texts = treatments()
    if args.show:
        print(texts[GENUS_HEADING if args.show == "genus" else args.show])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, e)).fetchone()[0]
               for e in list(NEW) + list(OLD)}
        src = update_source(cur, args.apply)
        complete_new(cur, genus_id, ids, src, texts, args.apply)
        complete_old(cur, genus_id, ids, src, texts, args.apply)
        print("  genus diagnosis")
        add_treatment(cur, genus_id, None, GENUS, "Thomson", texts[GENUS_HEADING], src, "271-272", args.apply)
        add_keys(cur, genus_id, ids, src, args.apply)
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
