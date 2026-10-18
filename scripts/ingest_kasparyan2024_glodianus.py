"""
Ingest Kasparyan & Khalaim 2024, new Glodianus and Hylophasma from Mexico (Zootaxa 5437: 571-581).

Read from the PDF in Zotero (item CC9TZHIN).

Nothing from the paper was in. This:
  * adds the source;
  * adds Glodianus rufithorax and Hylophasma aterrima (holotypes female, UNAM,
    Veracruz) with type data and records;
  * resurrects Glodianus graciliventris (Cameron, 1886) from synonymy with
    G. delectus: the synonym row becomes a species again, keeping its
    citations, with its holotype (female, BMNH, Valladolid, Yucatán) and the
    Yucatán record that had been attributed to delectus;
  * adds the state records the paper gives for the Mexican species and cites
    it on them;
  * adds genus and species treatments and the two world keys.

H. luica (China) is not in ichdb, so its key lead is unlinked.

Kept as published: "H. debils" in the Hylophasma key and comparison; luica
credited to "Sheng et al., 2019" in the key and "Wang et al. 2019" in the
text; "anteior".

    python3 scripts/ingest_kasparyan2024_glodianus.py --dry-run
    python3 scripts/ingest_kasparyan2024_glodianus.py --apply
"""

import argparse
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/9T8G9GZE")
PAPER = dict(citation_key="Kasparyan2024_glodianus", authors="Kasparyan, Dmitry R.; Khalaim, Andrey I.", year=2024,
             title="Two new species of Glodianus Cameron and Hylophasma Townes (Hymenoptera: Ichneumonidae: "
                   "Cryptinae) from Mexico",
             journal="Zootaxa", volume="5437(4)", pages="571-581", doi="10.11646/zootaxa.5437.4.9",
             zotero_key="CC9TZHIN")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"
UNAM = ("Mxc_mxc_unam", "Universidad Nacional Autonoma de Mexico, Mexico City, Mexico.")
BMNH = ("Ukd_ldn_nhm", "The Natural History Museum, Department of Entomology, Cromwell Road, London, England, SW7 5BD, "
                       "United Kingdom.")

NEW = {  # (genus, epithet) -> (type locality, records)
    ("Glodianus", "rufithorax"): ("Tejerias, Municipio Teocelo, Veracruz, Mexico", ["Mexico", "Mexico-Veracruz"]),
    ("Hylophasma", "aterrima"): ("Xalapa, USBI, Veracruz, Mexico, 1279 m", ["Mexico", "Mexico-Veracruz"]),
}
GRACILIVENTRIS = dict(author="Cameron", year=1886, original_genus="Christolia", type_institution="BMNH",
                      type_locality="Valladolid, Yucatán, Mexico")
RECORDS = {  # the paper's distribution statements for the Mexican species
    ("Glodianus", "delectus"): ["Mexico", "Mexico-Tamaulipas", "Mexico-Veracruz"],
    ("Glodianus", "graciliventris"): ["Mexico", "Mexico-Yucatan"],
    ("Hylophasma", "altacima"): ["Mexico", "Mexico-Tamaulipas"],
    ("Hylophasma", "cavigena"): ["Mexico", "Mexico-Tamaulipas", "Mexico-Veracruz", "Mexico-Yucatan"],
    ("Hylophasma", "nigriceps"): ["Mexico", "Mexico-Tamaulipas", "Mexico-Nuevo León", "Mexico-Tabasco",
                                  "Mexico-Yucatan"],
    ("Hylophasma", "pulchra"): ["Mexico", "Mexico-Nuevo León"],
}

GENERA = {"Genus Glodianus Cameron, 1902": ("Glodianus", "Cameron, 1902", "572"),
          "Genus Hylophasma Townes, 1970": ("Hylophasma", "Townes, 1970", "576")}
SPECIES = {  # heading -> (genus, epithet, author_raw, pages)
    "1. Glodianus delectus (Cresson, 1874)": ("Glodianus", "delectus", "(Cresson, 1874)", "572"),
    "2. Glodianus graciliventris (Cameron, 1886), sp. resurr.": ("Glodianus", "graciliventris",
                                                                "(Cameron, 1886), sp. resurr.", "572-573"),
    "3. Glodianus rufithorax Kasparyan & Khalaim, sp. nov.": ("Glodianus", "rufithorax",
                                                             "Kasparyan & Khalaim, sp. nov.", "573-575"),
    "1. Hylophasma altacima Kasparyan & Ruíz-Cancino, 2005": ("Hylophasma", "altacima",
                                                             "Kasparyan & Ruíz-Cancino, 2005", "576"),
    "2. Hylophasma aterrima Kasparyan & Khalaim, sp. nov.": ("Hylophasma", "aterrima",
                                                            "Kasparyan & Khalaim, sp. nov.", "577-579"),
    "3. Hylophasma cavigena Kasparyan & Ruíz-Cancino, 2005": ("Hylophasma", "cavigena",
                                                             "Kasparyan & Ruíz-Cancino, 2005", "579"),
    "4. Hylophasma nigriceps Kasparyan & Ruíz-Cancino, 2005": ("Hylophasma", "nigriceps",
                                                              "Kasparyan & Ruíz-Cancino, 2005", "580"),
    "5. Hylophasma pulchra Kasparyan & Ruíz-Cancino, 2005": ("Hylophasma", "pulchra",
                                                            "Kasparyan & Ruíz-Cancino, 2005", "580"),
}
END_MARKERS = ["Key to world species of Glodianus", "Subtribe Goryphina", "Key to world species of Hylophasma"]
HEADINGS = list(GENERA) + list(SPECIES) + END_MARKERS
RUNNING_HEAD = (r"^\d{3} · Zootaxa 5437 \(4\) © 2024 Magnolia Press$|^Kasparyan & Khalaim$|"
                r"^Two new species of Glodianus and Hylophasma$|^Zootaxa 5437 \(4\) © 2024 Magnolia Press · \d{3}$")
LABELS = ("Remarks", "Distribution", "Material examined", "Paratypes", "Paratype", "Description", "Male", "Etymology",
          "Comparison", "References")
BARE = ("Glodianus Cameron 1902:", "Hylophasma Townes 1970:", "Type species:", "Cryptanura delecta",
        "Christolia graciliventris", "Hylophasma altacima Kasparyan", "Hylophasma cavigena Kasparyan",
        "Hylophasma nigriceps Kasparyan", "Hylophasma pulchra Kasparyan")

KEY_NOTES = "Figure numbers refer to the paper."
KEYS = [  # (title, genus, leads: (couplet, label, text, next, taxon, epithet))
    ("Key to world species of Glodianus", "Glodianus", [
        (1, "1", "Mesoscutum black. Hind femur red. Mexico", 2, None, None),
        (101, "-", "Mesosoma completely red. Hind femur black", 3, None, None),
        (2, "2", "Tergite 2 with preapical white transverse band and hind margin darkened. Mesoscutum with a pair of "
                 "large yellow spots laterally", None, "2. G. graciliventris (Cameron), sp. resurr.", "graciliventris"),
        (201, "-", "Tergite 2 with hind margin white. Mesoscutum entirely black", None, "1. G. delectus (Cresson)",
         "delectus"),
        (3, "3", "Metasomal tergites without white markings apically", 4, None, None),
        (301, "-", "Metasomal tergites with hind margins white", 5, None, None),
        (4, "4", "Hind tarsus black, ♂", None,
         "G. dimidiatus (Brullé, 1846) [South America], or G. xanthostomus Cameron, 1911 [Guyana]", None),
        (401, "-", "Hind tarsus black but with white band on tarsomeres 2–4. [Metasomal tergites with hind margins pale "
                   "reddish brown. Lateral lobes of mesoscutum partly strongly transversely striated. Propodeum with "
                   "apophyses broad, moderately projected. Wings strongly iridescent. Ovipositor almost 0.8× as long as "
                   "body.] Peru", None, "G. bombycivorus Cameron, 1902", "bombycivorus"),
        (5, "5", "Metasomal tergites with postmedian whitish yellow mark on each tergite (mark lanceolate of tergite 2 "
                 "and widened medially of following tergites). [Ovipositor slightly longer than half length of "
                 "metasoma.] South America", None, "G. peruvianus Szépligeti, 1916", "peruvianus"),
        (501, "-", "Metasomal tergites without postmedian white marks", 6, None, None),
        (6, "6", "Ovipositor slightly longer than body. [Hind coxa and trochanter posteriorly red, hind trochantellus, "
                 "femur and tibia black.] Guyana", None, "G. pallidiceps Cameron, 1911", "pallidiceps"),
        (601, "-", "Ovipositor shorter than body", 7, None, None),
        (7, "7", "Ovipositor longer than metasoma. South America", None, "G. longicauda (Brullé, 1846)", "longicauda"),
        (701, "-", "Ovipositor about 0.4× as long as metasoma", 8, None, None),
        (8, "8", "Hind leg with basitarsus black in basal 0.7 and white in apical 0.3 (Fig. 11). Fore wing with areolet "
                 "receiving vein 2m-cu at anteior 0.45 (Fig. 11). Venezuela", None,
         "G. areolatus (Taschenberg, 1876)", "areolatus"),
        (801, "-", "Hind legs with basitarsus black in basal 0.2–0.3 and white in apical 0.7–0.8 (Fig. 8). Fore wing "
                   "with areolet receiving vein 2m-cu at posterior 0.35 (Fig. 5). Mexico", None,
         "3. G. rufithorax sp. nov.", "rufithorax"),
    ]),
    ("Key to world species of Hylophasma", "Hylophasma", [
        (1, "1", "Occipital carina ventrally interrupted, its lower end projecting into a small but distinct tooth. "
                 "Hind wing with posterior section of AA (brachiella) present. Head predominantly white with occiput, "
                 "frons and vertex black. Mesoscutum with mark centrally and lateral margins posteriorly white. Antenna "
                 "of both sexes with white ring occupying at least five flagellomeres. The cavigena species-group. "
                 "Mexico", 2, None, None),
        (101, "-", "Occipital carina complete, joining to hypostomal carina ventrally. Hind wing with posterior section "
                   "of AA (brachiella) usually absent. Head black, clypeus sometimes pale. Mesoscutum usually completely "
                   "black, without white spot centrally, sometimes with reddish markings. Antenna of both sexes with "
                   "white ring occupying at most five flagellomeres. The debilis species-group", 3, None, None),
        (2, "2", "Gena ventrally with a deep concavity just behind the lower corner of the mandible", None,
         "3. H. cavigena Kasparyan & Ruíz-Cancino", "cavigena"),
        (201, "-", "Gena ventrally evenly rounded between lower corner of mandible and hypostomal carina, without "
                   "concavity", None, "1. H. altacima Kasparyan & Ruíz-Cancino", "altacima"),
        (3, "3", "Mesosoma predominantly black except for rufous collar, tegulae, small whitish marks in hind corner of "
                 "pronotum and sometimes at apex of scutellum", 4, None, None),
        (301, "-", "Mesosoma predominantly black with metapleuron and propodeum reddish; in H. nigriceps speculum and "
                   "scutellum sometimes white", 5, None, None),
        (4, "4", "Hind wing with posterior section of AA (brachiella) distinct. Abdomen of female fulvoferruginous, "
                 "tergites more or less in basal half brownish. In male tergites dark brown, first five tergites in "
                 "their apical 0.5± brownish fulvous; tergites 6 and 7 entirely dark brown. USA", None,
         "H. debils Townes, 1970", "debilis"),
        (401, "-", "Hind wing without posterior section of AA (brachiella). Abdomen of female blackish with hind margin "
                   "of tergites 2–7 in apical 0.2–0.35 pale brownish (Fig. 12). In male tergites dark brown with rather "
                   "narrow pale rufous apical band widened in middle part anteriorly; tergite 7 pale rufous with "
                   "brownish its basal 0.4 (Fig. 16). Mexico", None, "2. H. aterrima sp. nov.", "aterrima"),
        (5, "5", "Pronotum entirely black. [Mesopleuron black except for reddish lower posterior corner of mesepimeron. "
                 "Antenna black with flagellomeres 7–10 white ventrally and two basal ones reddish dorsally; scape "
                 "reddish. Body black with metapleuron, propodeum completely and hind half metasomal tergites 1–3 "
                 "reddish; legs reddish with fore and mid coxae and trochanters white, and hind tibia and all tarsus "
                 "brownish. Brachiella absent.] China", None, "H. luica Sheng et al., 2019", None),
        (501, "-", "Pronotum partly or entirely white. Mexico", 6, None, None),
        (6, "6", "Pronotum completely white. Mesopleuron pale reddish with speculum white", None,
         "4. H. nigriceps Kasparyan & Ruíz-Cancino", "nigriceps"),
        (601, "-", "Pronotum partly black, with front margin entirely white. Mesopleuron black except for pale "
                   "subtegular ridge and mesepimeron", None, "5. H. pulchra Kasparyan & Ruíz-Cancino", "pulchra"),
    ]),
]


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def genus_id(cur, name):
    return cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (name,)).fetchone()[0]


def species_id(cur, genus, epithet):
    row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                      (genus_id(cur, genus), epithet)).fetchone()
    return row[0] if row else None


@functools.cache
def layout_text():
    return pdf_treatments.pdf_text(PDF, layout=True)


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^\(Figs ", strict=True, bare=BARE,
                                   caption=r"FIGURES? \d+")


def ensure_source(cur, apply):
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
    sf = cur.execute("SELECT subfamily_id FROM genera WHERE id = ?", (genus_id(cur, "Glodianus"),)).fetchone()[0]
    cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'auto')",
                (src, sf))
    return src


def type_data(cur, sid, region, depository, note, src):
    if cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
        return
    for category, value, detail in (("status", "holotype", None), ("sex", "female", None), ("locality", region, None),
                                    ("depository",) + depository):
        cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) VALUES (?, ?, ?, ?, ?)",
                    (sid, category, value, detail, note))
        cite(cur, "species_type_data", cur.lastrowid, src)


def combination(cur, sid, genus, note, src):
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ?",
                       (sid, genus)).fetchone():
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (sid, genus, note))
        cite(cur, "species_combinations", cur.lastrowid, src)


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


def add_new(cur, src, apply):
    for (genus, epithet), (locality, regions) in NEW.items():
        if species_id(cur, genus, epithet):
            continue
        print(f"  add {genus} {epithet} Kasparyan & Khalaim, 2024; holotype ♀ UNAM, {locality}")
        if not apply:
            continue
        cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id, type_institution,
                                            type_locality)
                       VALUES (?, ?, 'Kasparyan & Khalaim', 2024, 'valid', ?, 'UNAM', ?)""",
                    (genus_id(cur, genus), epithet, src, locality))
        sid = cur.lastrowid
        _log_change(cur, "species", sid, "insert", None,
                    {"genus": genus, "epithet": epithet, "author": "Kasparyan & Khalaim", "year": 2024}, src,
                    "sp. nov.")
        cite(cur, "species", sid, src, OD_ROLE)
        type_data(cur, sid, "Mexico-Veracruz", UNAM, "Kasparyan & Khalaim 2024", src)
        combination(cur, sid, genus, COMBINATION_NOTE, src)
        add_records(cur, sid, regions, src, apply)


def resurrect_graciliventris(cur, src, apply):
    if species_id(cur, "Glodianus", "graciliventris"):
        return
    delectus = species_id(cur, "Glodianus", "delectus")
    syn = cur.execute("SELECT id FROM species_synonyms WHERE valid_species_id = ? AND synonym_epithet = "
                      "'graciliventris'", (delectus,)).fetchone()
    print("  resurrect Glodianus graciliventris (Cameron, 1886) from synonymy with G. delectus; holotype ♀ BMNH")
    if not apply:
        return
    gid = genus_id(cur, "Glodianus")
    cur.execute("""INSERT INTO species (genus_id, epithet, author, year, original_genus, status, source_id,
                                        type_institution, type_locality)
                   VALUES (?, 'graciliventris', ?, ?, ?, 'valid', ?, ?, ?)""",
                (gid, GRACILIVENTRIS["author"], GRACILIVENTRIS["year"], GRACILIVENTRIS["original_genus"], src,
                 GRACILIVENTRIS["type_institution"], GRACILIVENTRIS["type_locality"]))
    sid = cur.lastrowid
    _log_change(cur, "species", sid, "insert", None, dict(GRACILIVENTRIS, epithet="graciliventris"), src,
                "sp. resurr. from synonymy with G. delectus")
    if syn:
        # Its citations (Taxapad, the original description) move to the species before the synonym row goes;
        # the delete trigger would drop them otherwise.
        cur.execute("UPDATE record_sources SET table_name = 'species', record_id = ? "
                    "WHERE table_name = 'species_synonyms' AND record_id = ?", (sid, syn[0]))
        cur.execute("DELETE FROM species_synonyms WHERE id = ?", (syn[0],))
        _log_change(cur, "species_synonyms", syn[0], "delete", {"valid_species_id": delectus,
                                                                 "synonym_epithet": "graciliventris"}, None, src,
                    "resurrected as a species")
    cite(cur, "species", sid, src)
    type_data(cur, sid, "Mexico-Yucatan", BMNH, "Kasparyan & Khalaim 2024", src)
    combination(cur, sid, "Glodianus", COMBINATION_NOTE, src)
    combination(cur, sid, "Christolia", "original combination", src)
    _record_taxonomic_change(cur, src, "correction", "species", "Glodianus graciliventris",
                             {"species_id": sid, "action": "resurrected from synonymy",
                              "former_senior": "Glodianus delectus (Cresson, 1874)"}, "sp. resurr.")


def cite_records(cur, src, apply):
    for (genus, epithet), regions in RECORDS.items():
        sid = species_id(cur, genus, epithet)
        if not sid:
            continue
        added = add_records(cur, sid, regions, src, apply)
        if added:
            print(f"  {genus} {epithet}: add {', '.join(added)}")
        if apply:
            cite(cur, "species", sid, src)


def add_treatments(cur, src, apply):
    found = treatments()
    entries = [(genus_id(cur, g), None, g, author, found[h], pp) for h, (g, author, pp) in GENERA.items()]
    for h, (g, e, author, pp) in SPECIES.items():
        entries.append((genus_id(cur, g), species_id(cur, g, e), f"{g} {e}", author, found[h], pp))
    for gid, sid, name, author, body, pp in entries:
        kind = "species" if " " in name else "genus"
        if src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                               "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, p. {pp}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, gid, sid, name, author, body, src, pp, layout_text(), MODEL))


def add_keys(cur, src, apply):
    existing = {t for (t,) in cur.execute("SELECT title FROM identification_keys WHERE source_id = ?", (src,))}
    for title, genus, leads in KEYS:
        if title in existing:
            continue
        print(f"  add key '{title}' ({len(leads)} leads)")
        if not apply:
            continue
        cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                        scope_region, num_couplets, notes)
                       VALUES (?, ?, 'species', 'genus', ?, 'World', ?, ?)""",
                    (src, title, genus_id(cur, genus), len(leads) // 2, KEY_NOTES))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, taxon, epithet) in enumerate(leads):
            cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                     result_couplet, result_taxon_name, result_species_id, sort_order)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                         species_id(cur, genus, epithet) if epithet else None, order))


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
        src = ensure_source(cur, args.apply)
        add_new(cur, src, args.apply)
        resurrect_graciliventris(cur, src, args.apply)
        cite_records(cur, src, args.apply)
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
