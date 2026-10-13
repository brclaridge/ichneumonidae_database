"""
Add species described after Taxapad 2016 that the Germany checklist cites.

The Ichneumonidae of Germany checklist (Riedel et al. 2021, BDJ 9: e64267)
lists 45 names our database could not resolve. About half are post-2016
taxonomic decisions on names we do hold; the other 22 are species described
in 2016-2020, after the Taxapad catalogue we were built from. This adds those
species only: other species the same papers describe are left until they can
be checked against the papers themselves.

Each paper is entered as a source from the checklist's own reference list,
and each species cites it as its original description (record_sources role
'original_description', which the export reads). Attribution to a paper is by
the checklist's author + year where only one such paper is cited; the Rhorus
and Ichneumoninae lists were confirmed against the papers' abstracts. Nothing
here is guessed from a genus name alone.

Afterwards, re-run ingest_checklist_xlsx.py --apply to add their German records.

    python3 scripts/add_post2016_species.py --dry-run
    python3 scripts/add_post2016_species.py --apply
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from db import connect
from reclassify import _log_change

CHECKLIST_DOI = "10.3897/bdj.9.e64267"
OD_ROLE = "original_description"

PAPERS = [
    dict(key="Riedel2017_campoletis", authors="Riedel, Matthias", year=2017,
         title="Die westpaläarktischen Arten der Gattung Campoletis Förster (Hymenoptera, Ichneumonidae, Campopleginae)",
         journal="Spixiana", volume="40", pages="95-137", doi=None,
         species=[("Campoletis", e) for e in ("flagellator", "hinzi", "nigritrochantellus", "pectalis",
                                               "rubidatae", "rufifasciatae", "variator")]),
    dict(key="Riedel2018_casinaria", authors="Riedel, Matthias", year=2018,
         title="Revision of the Western Palaearctic species of the genus Casinaria Holmgren "
               "(Hymenoptera, Ichneumonidae, Campopleginae)",
         journal="Linzer Biologische Beiträge", volume="50(1)", pages="723-763", doi=None,
         species=[("Casinaria", "paramorionella"), ("Casinaria", "tegulata")]),
    dict(key="Riedel2018_mesochorus", authors="Riedel, Matthias", year=2018,
         title="Contribution to the Palaearctic species of Mesochorus Gravenhorst (Hymenoptera, Ichneumonidae, "
               "Mesochorinae): 1. The M. fulvus-group",
         journal="Linzer Biologische Beiträge", volume="50(1)", pages="687-716", doi=None,
         species=[("Mesochorus", "fulvoides")]),
    dict(key="Riedel2020_ichneumoninae", authors="Riedel, Matthias", year=2020,
         title="Contribution to the taxonomy of the West Palaearctic Ichneumoninae (Hymenoptera: Ichneumonidae)",
         journal="Mitteilungen der Münchner Entomologischen Gesellschaft", volume="110", pages=None, doi=None,
         notes="Pages differ between sources: 1-11 in the Germany checklist, 107-117 on Wikispecies.",
         # Also describes Platylabus rufoniger and Rictichneumon persicus (not German,
         # not checked against the paper), left out.
         species=[("Homotherus", "coxistriatus"), ("Rubicundiella", "walli")]),
    dict(key="Kasparyan2017_rhorus", authors="Kasparyan, Dmitry R.", year=2017,
         title="Review of the Western Palaearctic ichneumon-flies of the genus Rhorus Förster, 1869 (Hymenoptera, "
               "Ichneumonidae: Ctenopelmatinae). Part IV. The species with the reddish metasoma and black face "
               "(Addendum)",
         journal="Entomological Review", volume="97", pages="116-131", doi="10.1134/S0013873817010122",
         # The paper describes seven; auberti, hinzi, idari and montanus are not in the
         # checklist and could not be checked against the paper, so they are left out.
         species=[("Rhorus", e) for e in ("amauronemati", "blennocampae", "dineurae")]),
    dict(key="Kasparyan2019_rhorus", authors="Kasparyan, Dmitry R.", year=2019,
         title="Review of the Western Palaearctic Ichneumon-flies of the genus Rhorus Förster, 1869 (Hymenoptera, "
               "Ichneumonidae: Ctenopelmatinae). Part V. The species with yellow face and reddish metasoma",
         journal="Entomological Review", volume="99(5)", pages="660-704", doi="10.1134/S0013873819050105",
         species=[("Rhorus", "carinifer"), ("Rhorus", "emarginatus")]),
    dict(key="Schwarz2016_gelis", authors="Schwarz, Martin", year=2016,
         title="Die Schlupfwespengattung Gelis (Hymenoptera, Ichneumonidae, Cryptinae) mit macropteren Weibchen "
               "in der Westpaläarktis",
         journal="Linzer Biologische Beiträge", volume="48(2)", pages="1677-1752", doi=None,
         species=[("Gelis", "imitatus"), ("Gelis", "rufibasalis")]),
    dict(key="Schwarz2018_cryptinae", authors="Schwarz, Martin", year=2018,
         title="Revisionen und Neubeschreibungen von Cryptinae (Hymenoptera, Ichneumonidae) 2",
         journal="Entomofauna", volume="39(1)", pages="121-185", doi=None,
         species=[("Orthizema", "gracilicornutum"), ("Theroscopus", "praeacutus"), ("Theroscopus", "ripa")]),
]


def author_of(authors):
    return authors.split(",")[0]


def main():
    conn = connect()
    cur = conn.cursor()
    checklist = cur.execute("SELECT source_id FROM pensoft_articles WHERE lower(doi) = ?",
                            (CHECKLIST_DOI,)).fetchone()[0]
    added = 0
    for p in PAPERS:
        row = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (p["key"],)).fetchone()
        if row:
            src = row[0]
        else:
            print(f"source {p['key']}: {p['title'][:70]}")
            src = None
            if ARGS.apply:
                note = "Original descriptions of post-2016 species; reference as cited by the Germany checklist " \
                       f"({CHECKLIST_DOI})." + (" " + p["notes"] if p.get("notes") else "")
                cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, notes)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (p["key"], p["authors"], p["year"], p["title"], p["journal"], p["volume"], p["pages"],
                             p["doi"], note))
                src = cur.lastrowid
                _log_change(cur, "sources", src, "insert", None, {"citation_key": p["key"]}, checklist,
                            "post-2016 original descriptions")
        for genus, epithet in p["species"]:
            g = cur.execute("SELECT id, subfamily_id FROM genera WHERE name = ? AND subgenus IS NULL", (genus,)).fetchone()
            if not g:
                raise SystemExit(f"genus {genus} not in the database")
            if cur.execute("SELECT 1 FROM species WHERE genus_id = ? AND epithet = ?", (g[0], epithet)).fetchone():
                continue
            author = author_of(p["authors"])
            print(f"  + {genus} {epithet} {author}, {p['year']}")
            added += 1
            if ARGS.apply:
                cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id)
                               VALUES (?, ?, ?, ?, 'valid', ?)""", (g[0], epithet, author, p["year"], src))
                sid = cur.lastrowid
                _log_change(cur, "species", sid, "insert", None,
                            {"genus_id": g[0], "epithet": epithet, "author": author, "year": p["year"]},
                            src, "sp. nov. after Taxapad 2016; cited by the Germany checklist")
                cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                            "VALUES ('species', ?, ?, ?)", (sid, src, OD_ROLE))
                cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                            "VALUES (?, ?, 'auto')", (src, g[1]))
    if ARGS.apply:
        conn.commit()
    print(f"\n{'Added' if ARGS.apply else 'Would add'} {added} species.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gx = ap.add_mutually_exclusive_group(required=True)
    gx.add_argument("--dry-run", action="store_true")
    gx.add_argument("--apply", action="store_true")
    ARGS = ap.parse_args()
    main()
