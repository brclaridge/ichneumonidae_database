"""
Delete the non-ichneumonid taxa the Pensoft scraper brought in.

Four pensoft_articles rows carry the right pensoft_id and title (all
ichneumonid papers) but another paper's DOI, so the scraper stored that
other paper's content: treatments, figures, keys and new species.

  article 32  Ateleutina (Bordera 2012)      -> Paectes moths (Pogue 2013)
  article 42  Hybrizon (van Achterberg 2013) -> Polistes wasps (Nguyen 2014)
  article 58  Cryptopimpla (Takasuka 2011)   -> Aphelinus (Hopper 2012)
  article 72  Triclistus (Sheng 2013)        -> Geocharidius beetles (Sokolov 2014)

All their treatments and figures go, as do the keys and the sources created
for the four wrong papers. The articles get the DOI of their linked source
and are marked uncached so a re-scrape fetches the right paper.

Also deleted: Angustopila huoyani (a land snail, on the Apechthis paper) and
the two rows under a genus named "C." (garbled duplicates of Cryptopimpla
hantami and C. hoerikwagga, authors "593D" and "FD70A"). Two real keys
(Clistopyga, Chlorocryptus) had their "C. x" leads linked to that genus;
they are relinked to the key's genus and species first.

    python3 scripts/delete_scraped_non_ichneumonids.py --dry-run
    python3 scripts/delete_scraped_non_ichneumonids.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

GENERA = ("Geocharidius", "Paectes", "Aphelinus", "Polistes", "Angustopila", "C.")
ARTICLES = (32, 42, 58, 72)
WRONG_SOURCES = (693, 695, 696, 782)   # Pogue 2013, Nguyen 2014, Hopper 2012, Sokolov 2014


def ids(cur, sql, params=()):
    return [r[0] for r in cur.execute(sql, params).fetchall()]


def marks(n):
    return ",".join("?" * n)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        genera = ids(cur, f"SELECT id FROM genera WHERE name IN ({marks(len(GENERA))}) AND status = 'stub'", GENERA)
        species = ids(cur, f"SELECT id FROM species WHERE genus_id IN ({marks(len(genera))})", genera)
        keys = ids(cur, f"SELECT id FROM identification_keys WHERE source_id IN ({marks(len(WRONG_SOURCES))})",
                   WRONG_SOURCES)
        sp = marks(len(species))
        for table, col in (("species_type_data", "species_id"), ("host_records", "parasitoid_species_id"),
                           ("species_synonyms", "valid_species_id"), ("subspecies", "species_id"),
                           ("monograph_treatments", "linked_species_id")):
            if species and cur.execute(f"SELECT 1 FROM {table} WHERE {col} IN ({sp})", species).fetchone():
                raise SystemExit(f"{table} has rows for these species")
        stray = ids(cur, f"SELECT DISTINCT key_id FROM key_couplets WHERE result_species_id IN ({sp})", species)
        if set(stray) - set(keys):
            raise SystemExit(f"keys outside the wrong sources point at these species: {set(stray) - set(keys)}")

        # Real keys (Clistopyga, Chlorocryptus) whose abbreviated "C. x" leads were linked to the genus "C.".
        for cid, name, scope in cur.execute(
                f"SELECT c.id, c.result_taxon_name, k.scope_genus_id FROM key_couplets c "
                f"JOIN identification_keys k ON k.id = c.key_id WHERE c.result_genus_id IN ({marks(len(genera))}) "
                f"AND c.key_id NOT IN ({marks(len(keys))})", [*genera, *keys]).fetchall():
            epithet = name.split()[1].strip(".,")
            sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (scope, epithet)).fetchone()
            print(f"  relink key lead {name!r} to genus {scope}, species {sid[0] if sid else None}")
            cur.execute("UPDATE key_couplets SET result_genus_id = ?, result_species_id = COALESCE(result_species_id, ?) "
                        "WHERE id = ?", (scope, sid[0] if sid else None, cid))

        plan = [
            ("key_couplets", f"key_id IN ({marks(len(keys))})", keys),
            ("identification_keys", f"id IN ({marks(len(keys))})", keys),
            ("pensoft_treatments", f"pensoft_article_id IN ({marks(len(ARTICLES))}) OR linked_species_id IN ({sp}) "
                                   f"OR linked_genus_id IN ({marks(len(genera))})", [*ARTICLES, *species, *genera]),
            ("pensoft_figures", f"pensoft_article_id IN ({marks(len(ARTICLES))}) OR linked_species_id IN ({sp}) "
                                f"OR linked_genus_id IN ({marks(len(genera))})", [*ARTICLES, *species, *genera]),
            ("distributions", f"species_id IN ({sp})", species),
            ("species_combinations", f"species_id IN ({sp})", species),
            ("species", f"id IN ({sp})", species),
            ("genera", f"id IN ({marks(len(genera))})", genera),
        ]
        for table, where, params in plan:
            if not params:
                continue
            n = cur.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]
            if not n:
                continue
            print(f"  delete {n} {table}")
            if table in ("species", "genera"):
                for rid, name in cur.execute(f"SELECT id, {'epithet' if table == 'species' else 'name'} "
                                             f"FROM {table} WHERE {where}", params).fetchall():
                    _log_change(cur, table, rid, "delete", {"name": name}, None, None,
                                "non-ichneumonid brought in by the Pensoft scraper")
            cur.execute(f"DELETE FROM {table} WHERE {where}", params)

        for src in WRONG_SOURCES:
            row = cur.execute("SELECT citation_key, title, doi FROM sources WHERE id = ?", (src,)).fetchone()
            if not row:
                continue
            if cur.execute("SELECT 1 FROM record_sources WHERE source_id = ?", (src,)).fetchone() or \
                    cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ?", (src,)).fetchone():
                raise SystemExit(f"source {src} still in use")
            print(f"  delete source {src} {row[0]}")
            cur.execute("DELETE FROM sources WHERE id = ?", (src,))
            _log_change(cur, "sources", src, "delete", dict(zip(("citation_key", "title", "doi"), row)), None,
                        None, "non-ichneumonid paper scraped under the wrong Pensoft article")

        for art in ARTICLES:
            doi, src_doi, cached = cur.execute(
                "SELECT a.doi, s.doi, a.xml_cached FROM pensoft_articles a JOIN sources s ON s.id = a.source_id "
                "WHERE a.id = ?", (art,)).fetchone()
            if doi == src_doi and not cached:
                continue
            print(f"  article {art}: doi {doi} -> {src_doi}, uncached")
            cur.execute("UPDATE pensoft_articles SET doi = ?, xml_cached = 0, has_treatments = 0, has_figures = 0, "
                        "has_keys = 0 WHERE id = ?", (src_doi, art))

        if args.apply:   # everything above runs in one transaction; a dry run rolls it back
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
