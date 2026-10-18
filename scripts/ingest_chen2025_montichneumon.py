"""
Ingest Chen, Kikuchi & Shiao 2025, Montichneumon gen. nov. from Taiwan (Eur. J. Taxon. 1007: 1-23).

Read from the PDF in Zotero (item M53WKTI9); the paper is CC BY 4.0.

The genus, its one species M. immortalibestia and three Taiwan records were
already in, but cited to Chen 2025's Alexeter revision in ZooKeys (source
Chen2025); they are re-cited to this paper. The species gets its holotype
(female, NMNS ENT 8951-22, Mt Danan, Miaoli County), ZooBank acts, and genus
and species treatments; the genus gets its type species. The key to
Palaearctic and Oriental genera of the Amblyteles genus-group goes in;
Serratichneumon Riedel & Sheng, 2023 is not in the database, so its lead is
left unlinked.

EJT is not a Pensoft journal, but Plazi deposited Figs 1-6 on Zenodo. They go
into pensoft_figures, so IoNA shows them like the Pensoft figures, under an
article row for this paper (journal 'ejt'), flagged as processed so the
Pensoft scrapers never pick it up.

The Bionomics plants (Luzula, Pinus, Chamaecyparis) describe the habitat and
stay in the treatment text; they are not hosts.

    python3 scripts/ingest_chen2025_montichneumon.py --dry-run
    python3 scripts/ingest_chen2025_montichneumon.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/XBPRL2EC")
PAPER = dict(citation_key="Chen2025_montichneumon", authors="Chen, Hsuan-Pu; Kikuchi, Namiki; Shiao, Shiuh-Feng",
             year=2025, title="Montichneumon, a new genus of Ichneumoninae (Hymenoptera, Ichneumonidae) from the high "
                              "mountains of Taiwan",
             journal="European Journal of Taxonomy", volume="1007", pages="1-23", doi="10.5852/ejt.2025.1007.2997",
             zotero_key="M53WKTI9")
MISCITED = "Chen2025"   # the Alexeter revision, ZooKeys 1250
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
COMBINATION_NOTE = "current combination"

GENUS, EPITHET = "Montichneumon", "immortalibestia"
GENUS_LSID = "urn:lsid:zoobank.org:act:C6E9DABA-07A7-4AE1-B593-CE264E2679F6"
SPECIES_LSID = "urn:lsid:zoobank.org:act:7FD7584D-9E45-4017-B3BE-A23555A8EDB6"
TYPE = dict(type_institution="NMNS", type_catalog_no="NMNS ENT 8951-22",
            type_locality="Sian campground of Mt Danan, Shei-Pa National Park, Tai'an Township, Miaoli County, "
                          "Taiwan, 3090 m")
DEPOSITORY = ("Cna_tcg_nmns", "National Museum of Natural Science, Taichung, Taiwan.")
REGIONS = ["China-Taiwan", "Taiwan-Miaoli County", "Taiwan-Nantou County", "Taiwan-Taichung City"]

HEADINGS = ["Genus Montichneumon Chen & Kikuchi gen. nov.",
            "Key to Palearctic and Oriental genera of the Amblyteles genus-group related to Montichneumon",
            "Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov.", "Discussion"]
RUNNING_HEAD = (r"^CHEN H\.-P\. et al\., New genus of Ichneumoninae from Taiwan$|^European Journal of Taxonomy 1007|"
                r"^\d{1,2}$|^OD = diameter of lateral ocelli\.$")
LABELS = ("Type species", "Diagnosis", "Etymology", "Description", "Head", "Mesosoma", "Legs", "Wings", "Metasoma",
          "Coloration", "Distribution", "Bionomics", "Remarks", "Type material", "Holotype", "Paratypes", "Female",
          "Male")
SKIP = [(r"^Bristle-shaped,$", r"^Table 2 \(continued\)\.")]   # Table 2, as loose cells
TREATMENTS = {
    "Genus Montichneumon Chen & Kikuchi gen. nov.": ("genus", "Chen & Kikuchi gen. nov.", "5-10"),
    "Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov.": ("species", "Chen & Kikuchi gen. et sp. nov.",
                                                                       "10-18"),
}

ZENODO = "https://zenodo.org/records/{}/files/figure.png"
FIGURES = [  # (record, label, caption, linked to the species?)
    (16883270, "Fig. 1", "Maximum-likelihood phylogenetic tree of Ichneumoninae Latreille, 1802 based on the "
                         "concatenated 28S+COI dataset. The red color indicates the newly described taxa.", False),
    (16883274, "Fig. 2", "Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov., holotype. ♀ (NMNS ENT "
                         "8951-22). A. Habitus in lateral view. B. Habitus in dorsal view. Photographed by HPC.", True),
    (16883276, "Fig. 3", "Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov. A–G. Holotype, ♀ (NMNS ENT "
                         "8951-22). H. Paratype, ♀ (NMNS ENT 8951-23). A. Mesosoma in lateral view. B. Head in "
                         "anterior view. C. Head in dorsal view. D. Head in lateral view. E. Mesoscutum and scutellum "
                         "in dorsal view. F. Propodeum in dorsal view. G. First to third metasomal tergites. "
                         "H. Scutellum in lateral view. Photographed by HPC.", True),
    (16883278, "Fig. 4", "Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov. A, D. Paratype, ♀ (NMNS ENT "
                         "8951-23). B–C. Holotype, ♀ (NMNS ENT 8951-22). A. Wings. B. Mandibles. C. Metasomal "
                         "sternites in dried specimen. D. Dissected metasomal sternites. Photographed by HPC.", True),
    (16883280, "Fig. 5", "Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov., paratype, ♂ (NCHU SP0079). "
                         "A. Flagellum, the black arrow indicates the tyloid, and “F plus number” refer to the "
                         "flagellomere segments. B. Head in dorsal view. C. Mesosoma in dorsal view. D. First to third "
                         "metasomal tergites. E. Abdominal sternum 9. F. Penisvalva (dorsal on the left side). G. Inner "
                         "side of right gonostyle (dorsal on the left side). Photographed by HPC.", True),
    (16883282, "Fig. 6", "Habitats of Montichneumon immortalibestia Chen & Kikuchi gen. et sp. nov. A. Habitat of the "
                         "holotype, ♀ (NMNS ENT 8951-22) in the Sian campground of Mt Danan (24°21′40.3″ N, "
                         "121°9′48.59″ E). B. Habitat of the paratype, ♀ (NMNS ENT 8951-23) on Xishishan forest road "
                         "(24°19′1.89″ N, 121°3′36.28″ E). C. Ditto. Photographed by T.-H. Lee (A–B) and Y.-M. Hsu "
                         "(C).", True),
]

KEY_TITLE = ("Key to Palearctic and Oriental genera of the Amblyteles genus-group related to Montichneumon "
             "Chen & Kikuchi gen. nov.")
KEY_NOTES = "Modified from Tereshkin (2011) and Sheng et al. (2023)."
KEY = [  # (couplet, label, text, next couplet, taxon, genus)
    (1, "1", "Propodeum with strong, upcurved apophysis at apex of area dentipara",
     None, "Amblyteles Wesmeal, 1845", "Amblyteles"),
    (101, "–", "Propodeum toothless or with small or broad tooth at apex of area dentipara", 2, None, None),
    (2, "2", "Postpetiolus distinctly striate or longitudinally rugose", 3, None, None),
    (201, "–", "Postpetiolus not distinctly striated, smooth, sparsely punctate, or weakly rugose", 7, None, None),
    (3, "3", "Gastrocoeli distinct and deeply impressed, with interspace strongly arcuate; thyridia absent; anterior "
             "sternites of metasoma completely or strongly sclerotized; abdominal sternum 9 of male (hypopygium) "
             "without median process at apex", None, "Ctenichneumon Thomson, 1894", "Ctenichneumon"),
    (301, "–", "Gastrocoeli variable from shallowly to deeply impressed, with interspace not arcuate; thyridia "
               "present, at least vestigial; anterior sternites of metasoma variable; abdominal sternum 9 of male with "
               "median process at apex", 4, None, None),
    (4, "4", "Mandibles of females normal or enlarged medially, with teeth blunt, flattened, or shortened; abdominal "
             "sternum 9 (hypopygium) of male with median process at apex long", 5, None, None),
    (401, "–", "Mandibles of females normal, gradually narrowed apically with upper tooth longer than lower tooth; "
               "abdominal sternum 9 with median process at apex normal", 6, None, None),
    (5, "5", "S6 (hypopygium) of female with bunch of hard setae apically; propodeum in lateral profile with dorsal "
             "surface shorter than posterior surface; area superomedia wider than long or square",
     None, "Eutanyacra Cameron, 1903", "Eutanyacra"),
    (501, "–", "S6 of female without bunch of hard setae apically; propodeum in lateral profile with dorsal surface "
               "longer than posterior surface; area superomedia always longer than wide",
     None, "Spilichneumon Thomson, 1894", "Spilichneumon"),
    (6, "6", "Metasoma strongly elongate and narrowed posteriorly in female, but parallel-sided in male; scutellum "
             "highly elevated above postscutellum; T2–T3 longer than width; sides of T4–T7 strongly bending downward "
             "ventrally; T7 long, with dorsal profile convex in lateral view",
     None, "Limerodops Heinrich, 1949", "Limerodops"),
    (601, "–", "Metasoma wide, T3–T6 not elongate; scutellum slighly elevated above postscutellum; T7 normal",
     None, "Diphyus Kriechbaumer, 1890", "Diphyus"),
    (7, "7", "Gastrocoeli large and deep; S4 of female separated by median unsclerotized area with longitudinal fold "
             "(except Serratichneumon)", 8, None, None),
    (701, "–", "Gastrocoeli not distinctly deep; S4 of female completely sclerotized", 10, None, None),
    (8, "8", "Propodeum of female without distinct carinae; scutellum slightly elevated above postscutellum; S4 "
             "sclerotized; flagellum of male without tyloids, strongly serrate",
     None, "Serratichneumon Riedel & Sheng, 2023", None),
    (801, "–", "Propodeum of female with distinct carinae; scutellum highly elevated above postscutellum; S4 largely "
               "unsclerotized; flagellum of male with or without tyloids, not serrate", 9, None, None),
    (9, "9", "Occipital carina joining hypostomal carina above base of mandible; thyridium narrower than interval "
             "between them; propodeum with tubercle in area basalis, area superomedia square or narrowed apically; "
             "flagellum of male with tyloids; abdominal sternum 9 of male without knoll-shaped swelling",
     None, "Hepiopelmus Wesmael, 1845", "Hepiopelmus"),
    (901, "–", "Occipital carina joining hypostomal carina at base of mandible; thyridium wider than interval between "
               "them; propodeum with area basalis lacking tubercle, area superomedia hexagonal; flagellum of male "
               "without tyloids; abdominal sternum 9 of male with knoll-shaped swelling",
     None, "Tricholabus Thomson, 1894", "Tricholabus"),
    (10, "10", "Second segment of maxillary palp not enlarged; T1 with postpetiole coriaceous or weakly rugose",
     None, "Achaius Cameron, 1903", "Achaius"),
    (1001, "–", "Second segment of maxillary palp enlarged; T1 with postpetiole smooth and sparsely punctate; T2 "
                "minutely or coarsely punctate between gastrocoeli", 11, None, None),
    (11, "11", "Propodeum with area dentipara having carina transforming to broad tooth-like projection apically, area "
               "superomedia wider than long, with anterior transverse carina present laterally; mandibles short, with "
               "upper tooth longer than flattened, rounded lower tooth; T2 coarsely punctate between gastrocoeli",
     None, "Achaiusoides Tereshkin, 2011", "Achaiusoides"),
    (1101, "–", "Propodeum with area dentipara having small tooth apically, area superomedia longer than wide, with "
                "anterior transvers carina absent laterally; mandibles long and evenly narrowed apically, with upper "
                "tooth longer than lower tooth; T2 minutely punctate between gastrocoeli",
     None, "Montichneumon Chen & Kikuchi gen. nov.", "Montichneumon"),
]


def cite(cur, table, record_id, src, role="primary"):
    """One record_sources row per record and source; an original description outranks 'primary'."""
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def treatments():
    return pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^urn:lsid|^Figs? ", strict=True,
                                   caption=r"Fig\. \d+\.", skip=SKIP)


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


def recite(cur, genus_id, species_id, src, apply):
    """Move the genus, species and their records off the Alexeter paper."""
    wrong = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (MISCITED,)).fetchone()[0]
    for table, record_id in (("genera", genus_id), ("species", species_id)):
        if cur.execute(f"SELECT source_id FROM {table} WHERE id = ?", (record_id,)).fetchone()[0] == wrong:
            print(f"  re-cite {table} {record_id} from {MISCITED} to {PAPER['citation_key']}")
            if apply:
                cur.execute(f"UPDATE {table} SET source_id = ? WHERE id = ?", (src, record_id))
                _log_change(cur, table, record_id, "update", {"source_id": wrong}, {"source_id": src}, src,
                            "miscited to the Alexeter revision")
    dists = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND source_id = ?",
                        (species_id, wrong)).fetchall()
    if dists:
        print(f"  re-cite {len(dists)} distributions from {MISCITED}")
    if apply:
        for (dist_id,) in dists:
            cur.execute("UPDATE distributions SET source_id = ? WHERE id = ?", (src, dist_id))
            _log_change(cur, "distributions", dist_id, "update", {"source_id": wrong}, {"source_id": src}, src,
                        "miscited to the Alexeter revision")
        for table, record_id in [("genera", genus_id), ("species", species_id)] + [("distributions", d) for (d,) in
                                                                                  dists]:
            cur.execute("UPDATE record_sources SET source_id = ? WHERE table_name = ? AND record_id = ? "
                        "AND source_id = ?", (src, table, record_id, wrong))


def complete(cur, genus_id, species_id, src, apply):
    g = cur.execute("SELECT type_species_id, zoobank_lsid FROM genera WHERE id = ?", (genus_id,)).fetchone()
    if g != (species_id, GENUS_LSID):
        print(f"  genus: type species {EPITHET}, ZooBank act")
        if apply:
            cur.execute("UPDATE genera SET type_species_id = ?, zoobank_lsid = ?, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?", (species_id, GENUS_LSID, genus_id))
            _log_change(cur, "genera", genus_id, "update", {"type_species_id": g[0]},
                        {"type_species_id": species_id}, src, "type species by original designation")
    s = cur.execute("SELECT type_catalog_no FROM species WHERE id = ?", (species_id,)).fetchone()[0]
    if s != TYPE["type_catalog_no"]:
        print(f"  {EPITHET}: holotype ♀ {TYPE['type_catalog_no']}, {TYPE['type_locality']}")
        if apply:
            cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                        "zoobank_lsid = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (TYPE["type_institution"], TYPE["type_catalog_no"], TYPE["type_locality"], SPECIES_LSID,
                         species_id))
            _log_change(cur, "species", species_id, "update", None, dict(TYPE, zoobank_lsid=SPECIES_LSID), src,
                        "holotype data from the paper")
    if not apply:
        return
    cite(cur, "species", species_id, src, OD_ROLE)
    cite(cur, "genera", genus_id, src, OD_ROLE)
    if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (species_id,)).fetchone():
        for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                        ("locality", "Taiwan-Miaoli County", None), ("depository",) + DEPOSITORY):
            cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (species_id, category, value, detail, "Chen et al. 2025"))
            cite(cur, "species_type_data", cur.lastrowid, src)
    if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (species_id,)).fetchone():
        cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                    "VALUES (?, ?, '', ?)", (species_id, GENUS, COMBINATION_NOTE))
        cite(cur, "species_combinations", cur.lastrowid, src)
    for name in REGIONS:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
        if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                           (species_id, rid)).fetchone():
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                        (species_id, rid, src))
            cite(cur, "distributions", cur.lastrowid, src)


def add_treatments(cur, genus_id, species_id, src, apply):
    found = treatments()
    for heading, (kind, author, pages) in TREATMENTS.items():
        name = GENUS if kind == "genus" else f"{GENUS} {EPITHET}"
        if src and cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                               "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  add {kind} treatment for {name} ({len(found[heading])} chars, pp. {pages})")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, species_id if kind == "species" else None, name, author, found[heading],
                         src, pages, pdf_treatments.pdf_text(PDF, layout=True), MODEL))


def add_figures(cur, genus_id, species_id, src, apply):
    row = cur.execute("SELECT id FROM pensoft_articles WHERE doi = ?", (PAPER["doi"],)).fetchone()
    article = row[0] if row else None
    if not article:
        print("  add article row (journal 'ejt') for the figures")
        if apply:
            cur.execute("""INSERT INTO pensoft_articles (pensoft_id, journal, doi, title, authors, year, volume, pages,
                                                         has_ichneumonidae, has_keys, xml_cached, source_id,
                                                         has_treatments, has_figures)
                           VALUES (2997, 'ejt', ?, ?, ?, 2025, ?, ?, 1, 1, 1, ?, 1, 1)""",
                        (PAPER["doi"], PAPER["title"], PAPER["authors"], PAPER["volume"], PAPER["pages"], src))
            article = cur.lastrowid
    for record, label, caption, on_species in FIGURES:
        url = ZENODO.format(record)
        if article and cur.execute("SELECT 1 FROM pensoft_figures WHERE pensoft_article_id = ? AND image_url = ?",
                                   (article, url)).fetchone():
            continue
        print(f"  add figure {label} -> {'species' if on_species else 'genus'}: {url}")
        if apply:
            cur.execute("""INSERT INTO pensoft_figures (pensoft_article_id, figure_label, caption, image_url,
                                                        linked_species_id, linked_genus_id)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (article, label, caption, url, species_id if on_species else None, genus_id))


def add_key(cur, subfamily_id, tribe_id, src, apply):
    if src and cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?",
                           (src, KEY_TITLE)).fetchone():
        return
    print(f"  add key to the Amblyteles genus-group ({len(KEY)} leads)")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_subfamily_id,
                                                    scope_tribe_id, scope_region, num_couplets, notes)
                   VALUES (?, ?, 'genera', 'subfamily', ?, ?, 'Palaearctic and Oriental', ?, ?)""",
                (src, KEY_TITLE, subfamily_id, tribe_id, len(KEY) // 2, KEY_NOTES))
    key_id = cur.lastrowid
    for order, (number, label, text, nxt, taxon, genus) in enumerate(KEY):
        gid = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (genus,)).fetchone() \
            if genus else None
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_genus_id, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                     gid[0] if gid else None, order))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus", "species"], help="print one extracted treatment and exit")
    args = ap.parse_args()

    if args.show:
        found = treatments()
        print(next(found[h] for h, (kind, _, _) in TREATMENTS.items() if kind == args.show))
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id, subfamily_id, tribe_id = cur.execute("SELECT id, subfamily_id, tribe_id FROM genera WHERE name = ? "
                                                       "AND subgenus IS NULL", (GENUS,)).fetchone()
        species_id = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                 (genus_id, EPITHET)).fetchone()[0]
        src = ensure_source(cur, subfamily_id, args.apply)
        recite(cur, genus_id, species_id, src, args.apply)
        complete(cur, genus_id, species_id, src, args.apply)
        add_treatments(cur, genus_id, species_id, src, args.apply)
        add_figures(cur, genus_id, species_id, src, args.apply)
        add_key(cur, subfamily_id, tribe_id, src, args.apply)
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
