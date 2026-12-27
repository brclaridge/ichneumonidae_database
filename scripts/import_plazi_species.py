#!/usr/bin/env python3
"""
Import new species from Plazi/GBIF cache into the ichneumonidae database.

For each genus in the Plazi cache that belongs to the specified subfamily,
identifies species epithets not yet in the database (as valid species or
synonyms) and inserts them as provisional records sourced to the Plazi
TreatmentBank treatment.

Author/year are parsed from the TreatmentBank XHTML for each treatment UUID.
Publication citations are stored as source records. All imported records are
annotated with ["plazi"] for identification and manual review.

This script is idempotent: running it twice will skip already-imported species.

If the `annotations` column is missing from the species table (it's in the
schema definition but may not yet be in the live DB), it is added automatically.

Usage:
    cd /home/brandon/Projects/ichneumonidae_database
    python3 scripts/import_plazi_species.py --subfamily campopleginae
    python3 scripts/import_plazi_species.py --subfamily campopleginae --dry-run
    python3 scripts/import_plazi_species.py --subfamily campopleginae --no-fetch

Output: New species rows in ichneumonidae.db with annotations='["plazi"]'.
Next step: run export_nomenclature.py to regenerate IoNA nomenclature JSONs.
"""

import json
import re
import sqlite3
import sys
import time
import argparse
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH
DEFAULT_PLAZI_DIR = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data/plazi")
TREATMENT_BASE = "https://tb.plazi.org/GgServer/xhtml/"
SLEEP_BETWEEN_REQUESTS = 0.5  # seconds


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def fetch_url(url, retries=3):
    """Fetch text from a URL with basic retry logic."""
    req = Request(url, headers={"User-Agent": "IoNA/1.0 (ichsofna.org; taxonomic research)"})
    for attempt in range(retries):
        try:
            with urlopen(req, timeout=20) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except HTTPError as e:
            if e.code == 429:
                wait = 30 * (attempt + 1)
                print(f"    Rate limited, waiting {wait}s...", file=sys.stderr)
                time.sleep(wait)
            else:
                print(f"    HTTP {e.code}: {url}", file=sys.stderr)
                break
        except URLError as e:
            print(f"    Network error: {e}", file=sys.stderr)
            if attempt < retries - 1:
                time.sleep(5)
    return None


# ---------------------------------------------------------------------------
# Treatment XHTML parsing
# ---------------------------------------------------------------------------

def parse_treatment(uuid):
    """
    Fetch a TreatmentBank XHTML page and extract:
      author         - species author string (e.g. "Galsworthy & Shaw")
      year           - description year (int)
      original_genus - None if sp. nov. (described in current genus),
                       '?' if parenthetical author (comb. nov. — needs review)
      pub_citation   - full bibliographic citation string
      pub_doi        - DOI of the source article (non-Zenodo preferred)

    Returns a dict with any subset of the above keys that could be parsed.
    Returns {} on fetch failure.
    """
    html = fetch_url(f"{TREATMENT_BASE}{uuid}")
    time.sleep(SLEEP_BETWEEN_REQUESTS)
    if not html:
        return {}

    result = {}

    # --- Species title ---
    # Format: <h1 class="species-title">Genus epithet Author, Year</h1>
    # Combination: <h1 class="species-title">Genus epithet (Author, Year)</h1>
    title_m = re.search(r'class="species-title">\s*([^<]+?)\s*</h1>', html)
    if title_m:
        title_text = title_m.group(1)
        title_text = title_text.replace("&amp;", "&").replace("&nbsp;", " ")
        title_text = re.sub(r"&#?\w+;", "", title_text).strip()

        # Find year at the end: "..., 2023" or "..., 2023)"
        year_m = re.search(r",\s*(\d{4})\s*\)?\s*$", title_text)
        if year_m:
            result["year"] = int(year_m.group(1))
            before_year = title_text[:year_m.start()].strip()

            # Parenthesis signals a combination (originally described elsewhere)
            is_comb = "(" in before_year
            before_clean = before_year.replace("(", "").strip()

            # Split: [Genus, epithet, Author...]
            parts = before_clean.split(None, 2)
            if len(parts) >= 3:
                result["author"] = parts[2].strip()
            result["original_genus"] = "?" if is_comb else None

    # --- Publication citation ---
    # The summaryLink anchor holds the full bibliographic citation
    pub_m = re.search(r'id="summaryLink"[^>]*>([^<]+)</a>', html)
    if pub_m:
        pub = pub_m.group(1).replace("&amp;", "&").replace("\xa0", " ")
        pub = re.sub(r"&#?\w+;", "", pub)
        pub = re.sub(r"\s+", " ", pub).strip()
        result["pub_citation"] = pub

    # --- DOI ---
    # Prefer journal DOI over Zenodo archive DOI
    all_dois = [m.group(1) for m in re.finditer(r'href="(https?://doi\.org/[^"]+)"', html)]
    doi = next((d for d in all_dois if "zenodo" not in d), all_dois[0] if all_dois else None)
    if doi:
        result["pub_doi"] = doi

    return result


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def ensure_annotations_column(cur):
    """
    Add the annotations column to the species table if it isn't there yet.
    (The column is in schema.sql but was not added to the live DB.)
    Idempotent.
    """
    cur.execute("PRAGMA table_info(species)")
    cols = [row[1] for row in cur.fetchall()]
    if "annotations" not in cols:
        print("  Migrating DB: adding species.annotations column...")
        cur.execute("ALTER TABLE species ADD COLUMN annotations TEXT DEFAULT '[]'")
        print("  Done.")


def find_genus_id(cur, genus_name, subfamily_name):
    """Return the genus id for a non-subgenus entry, or None if not found."""
    cur.execute("""
        SELECT g.id FROM genera g
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE g.name = ? AND UPPER(sf.name) = UPPER(?) AND g.subgenus IS NULL
    """, (genus_name, subfamily_name))
    row = cur.fetchone()
    return row[0] if row else None


def get_existing_epithets(cur, genus_id):
    """Return the set of all known epithets for a genus (valid + synonyms)."""
    cur.execute("SELECT epithet FROM species WHERE genus_id = ?", (genus_id,))
    valid = {row[0].lower() for row in cur.fetchall()}

    cur.execute("""
        SELECT ss.synonym_epithet
        FROM species_synonyms ss
        JOIN species s ON ss.valid_species_id = s.id
        WHERE s.genus_id = ?
    """, (genus_id,))
    synonyms = {row[0].lower() for row in cur.fetchall()}

    return valid | synonyms


def make_citation_key(pub_citation, year):
    """
    Generate a stable citation_key like 'Galsworthy2023' from a full
    bibliographic citation string.
    """
    if not pub_citation:
        return f"plazi_{year or 'unknown'}"

    # The citation starts with the first author's last name before the first comma
    first_chunk = pub_citation.split(",")[0].strip()
    last_name = first_chunk.split()[-1] if first_chunk else "Unknown"
    last_name = re.sub(r"[^A-Za-z]", "", last_name) or "Unknown"
    return f"{last_name}{year or 'unknown'}"


def find_or_create_source(cur, pub_citation, pub_doi, dry_run=False):
    """
    Find an existing source record matching pub_doi or pub_citation,
    or create a new one. Returns the source id, or None on dry run.
    """
    # Match by DOI first (most reliable)
    if pub_doi:
        cur.execute("SELECT id FROM sources WHERE doi = ?", (pub_doi,))
        row = cur.fetchone()
        if row:
            return row[0]

    # Parse authors and year out of the citation string
    # Format: "LastName, FirstName, ..., YEAR, Title, Journal Vol, pp. X-Y"
    year = None
    authors_str = pub_citation or ""
    year_m = re.search(r",\s*(\d{4}),", pub_citation or "")
    if year_m:
        year = int(year_m.group(1))
        authors_str = pub_citation[:year_m.start()].strip()

    citation_key = make_citation_key(pub_citation, year)

    # Resolve key collisions: if key exists with a different DOI, add suffix
    base_key = citation_key
    for suffix in range(1, 20):
        cur.execute("SELECT id, doi FROM sources WHERE citation_key = ?", (citation_key,))
        row = cur.fetchone()
        if not row:
            break  # Key is free
        existing_id, existing_doi = row
        if pub_doi and existing_doi == pub_doi:
            return existing_id  # Same publication
        if not pub_doi and existing_doi is None:
            return existing_id  # Best match we can do without a DOI
        citation_key = f"{base_key}_{suffix}"

    if dry_run:
        print(f"      [DRY RUN] Would create source: {citation_key}")
        return None

    cur.execute("""
        INSERT INTO sources (citation_key, authors, year, doi, notes)
        VALUES (?, ?, ?, ?, ?)
    """, (
        citation_key,
        authors_str or None,
        year,
        pub_doi,
        f"Plazi TreatmentBank import. Citation: {(pub_citation or '')[:300]}",
    ))
    return cur.lastrowid


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Import new Plazi species into the ichneumonidae database",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--subfamily", default="campopleginae",
        help="Subfamily to process (default: campopleginae)",
    )
    parser.add_argument(
        "--plazi-dir", type=Path, default=DEFAULT_PLAZI_DIR,
        help=f"Path to Plazi cache root directory (default: {DEFAULT_PLAZI_DIR})",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Report what would be inserted without writing to the database",
    )
    parser.add_argument(
        "--no-fetch", action="store_true",
        help="Skip TreatmentBank fetches; insert records with unknown author/year",
    )
    args = parser.parse_args()

    subfamily_dir = args.plazi_dir / args.subfamily.lower()
    if not subfamily_dir.exists():
        print(f"ERROR: Plazi cache directory not found: {subfamily_dir}", file=sys.stderr)
        sys.exit(1)

    conn = connect_db()
    cur = conn.cursor()

    # Verify the subfamily exists in the database
    cur.execute("SELECT id FROM subfamilies WHERE UPPER(name) = UPPER(?)", (args.subfamily,))
    if not cur.fetchone():
        print(f"ERROR: Subfamily '{args.subfamily}' not found in database", file=sys.stderr)
        conn.close()
        sys.exit(1)

    # Ensure annotations column exists (idempotent migration)
    ensure_annotations_column(cur)
    if not args.dry_run:
        conn.commit()

    cache_files = sorted(subfamily_dir.glob("*.json"))
    print(f"Subfamily:   {args.subfamily}")
    print(f"Plazi cache: {subfamily_dir}  ({len(cache_files)} genus files)")
    print(f"Dry run:     {args.dry_run}")
    print(f"Fetch XHTML: {not args.no_fetch}")
    print()

    stats = {
        "genera_checked": 0,
        "genera_not_in_db": 0,
        "new_epithets_found": 0,
        "inserted": 0,
        "fetch_failed": 0,
        "comb_flagged": 0,
        "conflicts": 0,
    }

    for cache_file in cache_files:
        with open(cache_file, encoding="utf-8") as f:
            cache = json.load(f)

        genus_name = cache.get("genus") or cache_file.stem.capitalize()
        plazi_species = cache.get("species", {})
        if not plazi_species:
            continue

        stats["genera_checked"] += 1

        genus_id = find_genus_id(cur, genus_name, args.subfamily)
        if genus_id is None:
            print(f"{genus_name}: not in database — skipping")
            stats["genera_not_in_db"] += 1
            continue

        existing = get_existing_epithets(cur, genus_id)
        new_epithets = sorted(ep for ep in plazi_species if ep.lower() not in existing)

        if not new_epithets:
            continue

        print(f"{genus_name}: {len(new_epithets)} new — {', '.join(new_epithets)}")
        stats["new_epithets_found"] += len(new_epithets)

        for epithet in new_epithets:
            sp_cache = plazi_species[epithet]
            treatment_uuids = sp_cache.get("treatmentUUIDs", [])
            primary_uuid = treatment_uuids[0] if treatment_uuids else None

            author = None
            year = None
            original_genus = None
            source_id = None
            notes = f"plazi:{primary_uuid}" if primary_uuid else "plazi:no_uuid"

            if primary_uuid and not args.no_fetch:
                print(f"  {epithet}: fetching {primary_uuid[:8]}…")
                parsed = parse_treatment(primary_uuid)

                if not parsed:
                    print(f"    WARNING: fetch/parse failed — inserting with unknown author/year")
                    stats["fetch_failed"] += 1
                else:
                    author = parsed.get("author")
                    year = parsed.get("year")
                    original_genus = parsed.get("original_genus")

                    if original_genus == "?":
                        print(f"    NOTE: parenthetical author detected — "
                              f"likely comb. nov., original genus needs review")
                        stats["comb_flagged"] += 1

                    pub_citation = parsed.get("pub_citation")
                    pub_doi = parsed.get("pub_doi")
                    if pub_citation or pub_doi:
                        source_id = find_or_create_source(
                            cur, pub_citation, pub_doi, args.dry_run
                        )

                    print(f"    author={author or '?'}, year={year or '?'}, "
                          f"doi={parsed.get('pub_doi') or 'none'}")
            else:
                print(f"  {epithet}: {'no treatment UUID' if not primary_uuid else 'skipping fetch'}"
                      f" — inserting with unknown author/year")

            if args.dry_run:
                label = f"{genus_name} {epithet}"
                if author:
                    label += f" {author}"
                if year:
                    label += f", {year}"
                if original_genus == "?":
                    label += " [COMB — needs review]"
                print(f"    [DRY RUN] Would insert: {label}")
                stats["inserted"] += 1
                continue

            try:
                cur.execute("""
                    INSERT INTO species
                        (genus_id, epithet, author, year, original_genus,
                         status, annotations, source_id, notes)
                    VALUES (?, ?, ?, ?, ?, 'valid', '["plazi"]', ?, ?)
                """, (genus_id, epithet, author, year, original_genus, source_id, notes))
                conn.commit()
                print(f"    INSERTED")
                stats["inserted"] += 1
            except sqlite3.IntegrityError as e:
                conn.rollback()
                print(f"    SKIP (conflict): {e}")
                stats["conflicts"] += 1

        print()

    conn.close()

    print("=" * 50)
    print(f"Summary for {args.subfamily}:")
    print(f"  Genera checked:          {stats['genera_checked']}")
    print(f"  Genera not in DB:        {stats['genera_not_in_db']}")
    print(f"  New epithets found:      {stats['new_epithets_found']}")
    print(f"  Inserted:                {stats['inserted']}")
    print(f"  Treatment fetch failed:  {stats['fetch_failed']}")
    print(f"  Combinations flagged:    {stats['comb_flagged']}")
    print(f"  Conflicts/skipped:       {stats['conflicts']}")

    if stats["inserted"] > 0 and not args.dry_run:
        print()
        print("Next step: python3 export_nomenclature.py")


if __name__ == "__main__":
    main()
