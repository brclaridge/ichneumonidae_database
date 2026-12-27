#!/usr/bin/env python3
"""
Ingest Darwin Core occurrence records from Biodiversity Data Journal treatments.

BDJ is shaped differently from the revisionary journals. A ZooKeys revision
gives you a key and a paragraph of prose that has to be parsed; a BDJ checklist
gives you almost no keys but hundreds of treatments whose Materials sections are
marked up field by field:

    <named-content content-type="dwc:country">Ukraine</named-content>
    <named-content content-type="dwc:stateProvince">Kiyv Region</named-content>

So nothing here guesses. Taxon names come from <tp:taxon-name-part> rather than
a regex over the heading, and localities come from the dwc: fields rather than
from reading a Distribution sentence. That makes BDJ the most trustworthy
distribution source we have — and the reason it deserves its own ingester
instead of being pushed through the prose parser.

The Distribution section of a BDJ treatment is still prose and is left to
scripts/import_pensoft_distributions.py.

Usage:
    python3 scripts/ingest_bdj_occurrences.py --doi 10.3897/bdj.3.e4832 --dry-run
    python3 scripts/ingest_bdj_occurrences.py --all --dry-run
    python3 scripts/ingest_bdj_occurrences.py --doi 10.3897/bdj.3.e4832 --apply
"""

import argparse
import importlib.util
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db

_spec = importlib.util.spec_from_file_location(
    "ipd", str(Path(__file__).parent / "import_pensoft_distributions.py"))
_ipd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ipd)

TP = "{http://www.plazi.org/taxpub}"
CACHE = Path(__file__).parent.parent / "data" / "pensoft_cache" / "bdj"

# dwc fields we read; anything else in the record is left alone
DWC_PLACE = ["dwc:country", "dwc:stateProvince", "dwc:county",
             "dwc:municipality", "dwc:locality"]


def clean_place(value):
    """Strip the decoration a dwc place field can carry.

    BDJ authors annotate the region with its official code and sometimes append
    an alternative name: "Piedmont [PIE]", "Trentino-Alto Adige [TAA], South
    Tyrol". The resolver never sees these because the ingester hands it the raw
    dwc value, so without this every Italian record falls back to country level.
    """
    if not value:
        return value
    value = re.sub(r"\[[^\]]*\]", " ", value)      # [PIE]
    value = re.sub(r"\((?!.*\))[^)]*$", " ", value)  # unclosed trailing "("
    value = value.split(",")[0]                     # keep the primary name
    return re.sub(r"\s+", " ", value).strip(" .;:")


def text(el):
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def dwc_fields(node):
    """Collect dwc:* named-content values under a node."""
    out = {}
    for nc in node.iter("named-content"):
        ct = nc.get("content-type") or ""
        if ct.startswith("dwc:"):
            out.setdefault(ct, text(nc))
    return out


def treatment_name(treatment):
    """(genus, species, subspecies) from the structured nomenclature block."""
    nom = treatment.find(TP + "nomenclature")
    if nom is None:
        return None, None, None
    tn = nom.find(TP + "taxon-name")
    if tn is None:
        return None, None, None
    parts = {}
    for p in tn.iter(TP + "taxon-name-part"):
        kind = p.get("taxon-name-part-type")
        if kind and kind not in parts:
            parts[kind] = text(p)
    return parts.get("genus"), parts.get("species"), parts.get("subspecies")


def occurrences(treatment):
    """Yield the dwc field dict for each material record in a treatment."""
    for sec in treatment.iter(TP + "treatment-sec"):
        if (sec.get("sec-type") or "").lower() != "materials":
            continue
        items = sec.findall(".//list-item")
        if items:
            for item in items:
                fields = dwc_fields(item)
                if fields:
                    yield fields
        else:
            fields = dwc_fields(sec)
            if fields:
                yield fields


def resolve_species(cur, genus, species):
    if not genus or not species:
        return None
    cur.execute("""
        SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id
        WHERE g.name = ? AND s.epithet = ? AND s.status = 'valid'
    """, (genus, species))
    row = cur.fetchone()
    if row:
        return row[0]
    # The species may have moved genus since the paper was published. Look for
    # the epithet inside the same subfamily as the cited genus: "Glypta
    # cylindrator" is now Diblastomorpha cylindrator, both Banchinae, while the
    # Casinaria and Temelucha of the same epithet are other subfamilies
    # entirely. Without that constraint the epithet is ambiguous and we would
    # rather resolve nothing than pick one.
    cur.execute("""
        SELECT DISTINCT sf.id FROM genera g
        JOIN subfamilies sf ON sf.id = g.subfamily_id
        WHERE g.name = ?
    """, (genus,))
    subfams = [r[0] for r in cur.fetchall()]
    if len(subfams) == 1:
        cur.execute("""
            SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id
            WHERE s.epithet = ? AND g.subfamily_id = ? AND s.status = 'valid'
        """, (species, subfams[0]))
        rows = cur.fetchall()
        if len(rows) == 1:
            return rows[0][0]
    return None


def article_rows(cur, doi=None, do_all=False):
    if doi:
        cur.execute("SELECT id, pensoft_id, source_id, title FROM pensoft_articles "
                    "WHERE journal='bdj' AND LOWER(doi)=?", (doi.lower(),))
    elif do_all:
        cur.execute("SELECT id, pensoft_id, source_id, title FROM pensoft_articles "
                    "WHERE journal='bdj'")
    else:
        return []
    return cur.fetchall()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doi", help="Single BDJ DOI (must already be ingested)")
    ap.add_argument("--all", action="store_true", help="Every cached BDJ article")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    conn = connect_db()
    cur = conn.cursor()
    resolver = _ipd.Resolver(cur)

    arts = article_rows(cur, args.doi, args.all)
    if not arts:
        print("No matching BDJ article in pensoft_articles — ingest it first with\n"
              "  python3 scripts/scrape_pensoft_keys.py --doi <doi>")
        return

    stats = Counter()
    unresolved_taxa = Counter()
    unresolved_places = Counter()
    inserted = 0

    for art_id, pensoft_id, source_id, title in arts:
        xml_path = CACHE / f"{pensoft_id}.xml"
        if not xml_path.exists():
            print(f"  no cached XML for {pensoft_id}")
            continue
        root = ET.parse(xml_path).getroot()
        print(f"\n{title[:78]}")

        for treatment in root.iter(TP + "taxon-treatment"):
            genus, species, subspecies = treatment_name(treatment)
            recs = list(occurrences(treatment))
            if not recs:
                stats["treatments with no material records"] += 1
                continue
            stats["treatments with material records"] += 1

            sp_id = resolve_species(cur, genus, species)
            if not sp_id:
                stats["taxon not resolved"] += 1
                unresolved_taxa[f"{genus} {species}"] += 1
                continue

            for fields in recs:
                stats["occurrence records read"] += 1
                country = fields.get("dwc:country")
                if not country:
                    stats["record with no country"] += 1
                    continue
                # Normalise "USA"/"South Korea"/the odd published typo the same
                # way the prose importer does — _region() alone does not.
                country = clean_place(country)
                country = _ipd.COUNTRY_ALIASES.get(country, country)
                province = clean_place(fields.get("dwc:stateProvince")
                                       or fields.get("dwc:county")
                                       or fields.get("dwc:municipality"))

                # Ask for the province explicitly. Resolver.resolve() appends
                # the country id as well, so taking its first id would quietly
                # file a province-level record at country level and report it
                # as a success.
                rid, level = None, None
                if province:
                    rid = resolver._region(f"{country}-{province}")
                    if rid:
                        level = "province"
                    else:
                        unresolved_places[f"{country}-{province}"] += 1
                if not rid:
                    rid = resolver._region(country) or resolver._bare_region(country)
                    level = "country" if rid else None
                if not rid:
                    stats["place not resolved at all"] += 1
                    unresolved_places[country] += 1
                    continue
                stats[f"matched at {level} level"] += 1

                cur.execute("SELECT 1 FROM distributions WHERE species_id=? AND region_id=?",
                            (sp_id, rid))
                if cur.fetchone():
                    stats["region already recorded"] += 1
                    continue
                stats["new region record"] += 1
                stats[f"new record at {level} level"] += 1
                inserted += 1
                region_name = cur.execute(
                    "SELECT name FROM regions WHERE id=?", (rid,)).fetchone()[0]
                if args.verbose or args.apply:
                    locality = fields.get("dwc:locality", "")
                    print(f"    + {genus} {species}: {region_name}"
                          f"{'  [' + locality[:40] + ']' if locality else ''}")
                if args.apply:
                    cur.execute(
                        "INSERT OR IGNORE INTO distributions "
                        "(species_id, region_id, source_id, notes) "
                        "VALUES (?, ?, ?, 'BDJ occurrence')",
                        (sp_id, rid, source_id))

    if args.apply:
        conn.commit()

    print("\n" + "-" * 60)
    for k in sorted(stats):
        print(f"  {k:36} {stats[k]}")
    print(f"\n{'Inserted' if args.apply else 'Would insert'} {inserted} distribution records.")

    if unresolved_taxa:
        print(f"\ntaxa not matched in our database ({len(unresolved_taxa)}):")
        for name, n in unresolved_taxa.most_common(15):
            print(f"  {n:>3}  {name}")
    if unresolved_places:
        print(f"\nprovinces missing from `regions`, so these records were filed at "
              f"country level ({len(unresolved_places)} distinct):")
        for name, n in unresolved_places.most_common(15):
            print(f"  {n:>3}  {name}")
    conn.close()


if __name__ == "__main__":
    main()
