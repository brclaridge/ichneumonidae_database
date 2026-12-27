#!/usr/bin/env python3
"""
Import new species from ZooBank into the ichneumonidae database.

For each genus in the database belonging to the specified subfamily (or a
single genus if --genus is given), queries ZooBank's NomenclaturalActs API to
find all registered ICZN species names. Species not yet in the database are
inserted as provisional records sourced to the ZooBank-registered publication.

ZooBank is the official ICZN online registry. Names registered there carry
stable LSIDs and well-structured publication citations — often more reliable
than what can be scraped from Plazi treatment XHTML. This importer complements
import_plazi_species.py: use ZooBank for authoritative nomenclatural data,
Plazi for treatment content/context.

This script is idempotent: running it twice will skip already-imported species.
Only genera already present in the database are queried, so non-ichneumonid
names are automatically excluded (they have no matching genus in the DB).

Usage:
    cd /home/brandon/Projects/ichneumonidae_database
    python3 scripts/import_zoobank_species.py --subfamily campopleginae
    python3 scripts/import_zoobank_species.py --genus Campoplex
    python3 scripts/import_zoobank_species.py --subfamily campopleginae --dry-run

Output: New species rows in ichneumonidae.db with annotations='["zoobank"]'.
Next step: run export_nomenclature.py to regenerate IoNA nomenclature JSONs.
"""

import json
import re
import sqlite3
import sys
import time
import unicodedata
import argparse
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH
ZOOBANK_BASE = "https://zoobank.org"
SLEEP_BETWEEN_REQUESTS = 1.0  # Be polite; ZooBank has no published rate limit


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def fetch_json(url, retries=3, suppress_404=False):
    """Fetch and parse JSON from a URL with retry logic.

    If suppress_404 is True, a 404 response returns [] silently instead of
    logging an error and returning None. Use this for endpoints where 404
    simply means 'no records found' (e.g. ZooBank NomenclaturalActs).
    """
    req = Request(url, headers={
        "User-Agent": "IoNA/1.0 (ichsofna.org; taxonomic research)",
        "Accept": "application/json",
    })
    for attempt in range(retries):
        try:
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except HTTPError as e:
            if e.code == 429:
                wait = 30 * (attempt + 1)
                print(f"    Rate limited, waiting {wait}s...", file=sys.stderr)
                time.sleep(wait)
            elif e.code == 404 and suppress_404:
                return []
            else:
                print(f"    HTTP {e.code}: {url}", file=sys.stderr)
                break
        except (URLError, TimeoutError, OSError) as e:
            print(f"    Network error: {e}", file=sys.stderr)
            if attempt < retries - 1:
                time.sleep(5)
    return None


def fetch_nomenclatural_acts(genus_name):
    """
    Query ZooBank for all nomenclatural acts matching genus_name.
    Returns a list of act dicts, None on network/server error, or [] if the
    genus has no ZooBank registrations (404 — normal for older genera).
    """
    url = f"{ZOOBANK_BASE}/NomenclaturalActs.json/{genus_name}"
    data = fetch_json(url, suppress_404=True)
    time.sleep(SLEEP_BETWEEN_REQUESTS)
    if data is None:
        return None  # real fetch error
    if not isinstance(data, list):
        return []
    return data


def fetch_reference(ref_uuid, cache):
    """
    Fetch publication details for a ZooBank reference UUID.
    Results are cached in `cache` (dict keyed by UUID) to avoid redundant
    fetches when many species share the same publication.
    Returns a reference dict, or None.
    """
    if not ref_uuid:
        return None
    if ref_uuid in cache:
        return cache[ref_uuid]

    url = f"{ZOOBANK_BASE}/References.json/{ref_uuid}"
    data = fetch_json(url)
    time.sleep(SLEEP_BETWEEN_REQUESTS)

    ref = None
    if data and isinstance(data, list) and data[0]:
        candidate = data[0]
        # Detect "No Match" response
        if candidate.get("referenceuuid") and candidate.get("id") != "0":
            ref = candidate

    cache[ref_uuid] = ref  # Cache even None to avoid retrying bad UUIDs
    return ref


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def parse_act_author_year(act):
    """
    Extract (author, year) from a ZooBank nomenclatural act.

    ZooBank provides:
      cleanprotonym: "Campoplex depressus Viereck, 1912"
                  or "Campoplex (Sesioplex) depressus Viereck, 1912"
      namestring:    "depressus"  (bare epithet)

    We locate the epithet in cleanprotonym and parse what follows as author+year.
    Falls back to the `label` field if cleanprotonym parsing fails.

    Returns (author_str_or_None, year_int_or_None).
    """
    namestring = act.get("namestring", "")
    cleanprotonym = act.get("cleanprotonym", "")

    year = None
    author = None

    year_m = re.search(r",?\s*(\d{4})\s*$", cleanprotonym)
    if year_m:
        year = int(year_m.group(1))
        before_year = cleanprotonym[: year_m.start()].strip()

        # Author text lies between the epithet and the year
        ns_pos = before_year.rfind(namestring)
        if ns_pos >= 0:
            after_ns = before_year[ns_pos + len(namestring) :].strip()
            author = after_ns.rstrip(",").strip() or None

    # Fallback: parse from label "epithet Author Year" (no comma)
    if not year:
        label = act.get("label", "")
        year_m2 = re.search(r"\b(\d{4})\b\s*$", label)
        if year_m2:
            year = int(year_m2.group(1))
            before_year = label[: year_m2.start()].strip()
            if before_year.lower().startswith(namestring.lower()):
                author = before_year[len(namestring) :].strip() or None

    return author, year


def detect_original_genus(act, current_genus):
    """
    Determine whether the species was originally described in a different genus.
    ZooBank's cleanprotonym starts with the original genus of description.

    Returns None  — described in the current genus (sp. nov. context)
            "?"   — different original genus; needs manual review (comb. nov.)
    """
    cleanprotonym = act.get("cleanprotonym", "")
    genus_m = re.match(r"^(\w+)", cleanprotonym)
    if genus_m:
        original = genus_m.group(1)
        if original.lower() != current_genus.lower():
            return "?"
    return None


def _extract_year_from_cleanprotonym(cleanprotonym):
    """Parse year from a ZooBank cleanprotonym string (e.g. 'Arotes Foerster, 1869')."""
    m = re.search(r",?\s*(\d{4})\s*$", cleanprotonym or "")
    return int(m.group(1)) if m else None


def _extract_author_from_genus_cleanprotonym(cleanprotonym, genus_name):
    """Extract author surname from a genus-rank cleanprotonym.
    Format: "GenusName [optional (Subgenus)] Author, Year"
    Returns the author string (e.g. "Cameron"), or None.
    """
    if not cleanprotonym:
        return None
    year_m = re.search(r",?\s*\d{4}\s*$", cleanprotonym)
    if not year_m:
        return None
    before_year = cleanprotonym[:year_m.start()].strip()
    # Strip genus name and optional subgenus "(SubgenusName)"
    remainder = re.sub(r"^\w+\s*(?:\(\w+\))?\s*", "", before_year).strip()
    return remainder.rstrip(",").strip() or None


def _normalize_author(author):
    """Lowercase and strip diacritics for fuzzy surname comparison.
    "Förster" and "Forster" will match; "Cameron" and "cameron" will match.
    """
    if not author:
        return ""
    nfkd = unicodedata.normalize("NFKD", author)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def _canonical_uuid_for_act(act):
    """Return the canonical UUID for a ZooBank act, if present."""
    return act.get("tnuuuid") or act.get("protonymuuid")


def _format_genus_act_candidate(act, genus_name):
    """Render a concise one-line summary for an ambiguous genus-level act."""
    return (
        f"lsid={act.get('lsid') or '-'}; "
        f"uuid={_canonical_uuid_for_act(act) or '-'}; "
        f"year={_extract_year_from_cleanprotonym(act.get('cleanprotonym')) or '-'}; "
        f"author={_extract_author_from_genus_cleanprotonym(act.get('cleanprotonym'), genus_name) or '-'}; "
        f"cleanprotonym={act.get('cleanprotonym') or '-'}; "
        f"parent={act.get('parentusageuuid') or '-'}"
    )


def _log_ambiguous_genus_candidates(genus_name, acts):
    """Print the candidate genus acts that prevented safe disambiguation."""
    print(f"    Candidate ZooBank genus acts for '{genus_name}':", file=sys.stderr)
    for act in acts:
        print(f"      - {_format_genus_act_candidate(act, genus_name)}", file=sys.stderr)


def _normalize_protonym_signature(text):
    """Normalize punctuation/spacing differences in ZooBank cleanprotonym text."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _choose_duplicate_genus_act(candidates, genus_name):
    """Resolve obvious duplicate ZooBank genus acts for the same nomenclatural act."""
    if not candidates:
        return None
    signatures = {
        (
            _normalize_protonym_signature(act.get("cleanprotonym")),
            _extract_year_from_cleanprotonym(act.get("cleanprotonym")),
            _normalize_author(_extract_author_from_genus_cleanprotonym(act.get("cleanprotonym"), genus_name)),
        )
        for act in candidates
    }
    if len(signatures) != 1:
        return None

    chosen = sorted(
        candidates,
        key=lambda act: (_canonical_uuid_for_act(act) or "", act.get("lsid") or ""),
    )[0]
    print(
        f"  NOTE: treating {len(candidates)} ZooBank genus acts for '{genus_name}' "
        f"as duplicate records of the same protonym; using {_canonical_uuid_for_act(chosen) or chosen.get('lsid')}",
        file=sys.stderr,
    )
    return chosen


def _build_valid_uuids(acts, canonical_uuid):
    """
    Build the set of valid parent UUIDs for species filtering: the canonical
    genus UUID plus any subgenus UUIDs that are children of it.
    """
    valid_uuids = {canonical_uuid}
    for act in acts:
        if (act.get("rankgroup") in ("Genus", "SubGenus")
                and act.get("parentusageuuid") == canonical_uuid):
            sub_uuid = act.get("tnuuuid") or act.get("protonymuuid")
            if sub_uuid:
                valid_uuids.add(sub_uuid)
    return valid_uuids


def find_valid_parent_uuids(acts, genus_name, db_year, db_author=None):
    """
    From a list of ZooBank nomenclatural acts returned by searching genus_name,
    identify the UUID(s) that belong to our ichneumonid genus (not a homonym).

    Strategy:
    1. Collect all genus-rank acts where namestring matches genus_name.
    2. If exactly one such genus act exists, use it unconditionally.
    3. If multiple exist (homonyms), disambiguate by year then narrow by author.
       If disambiguation fails, return (None, None) so the genus is skipped.
    4. Also collect any subgenus UUIDs that are children of the matched genus.

    Returns (genus_lsid, valid_uuids) on success,
            (None, None) if the genus should be skipped (ambiguous / no match).
    genus_lsid is the full ICZN LSID string (e.g. "urn:lsid:zoobank.org:act:UUID").
    """
    genus_acts = [
        a for a in acts
        if a.get("rankgroup") == "Genus"
        and a.get("namestring", "").lower() == genus_name.lower()
        and a.get("NomenclaturalCode") == "ICZN"
    ]
    deduped_genus_acts = []
    seen_canonical = set()
    for act in genus_acts:
        canonical_uuid = _canonical_uuid_for_act(act)
        dedupe_key = canonical_uuid or act.get("lsid")
        if dedupe_key and dedupe_key in seen_canonical:
            continue
        if dedupe_key:
            seen_canonical.add(dedupe_key)
        deduped_genus_acts.append(act)
    genus_acts = deduped_genus_acts

    if not genus_acts:
        return None, None

    if len(genus_acts) == 1:
        matched_act = genus_acts[0]
    else:
        # Homonym situation — disambiguate by year, then narrow by author
        if not db_year:
            print(f"  WARNING: {len(genus_acts)} ZooBank genus acts for '{genus_name}' "
                  f"and no year in DB — skipping to avoid homonym contamination",
                  file=sys.stderr)
            return None, None

        year_matched = [
            a for a in genus_acts
            if _extract_year_from_cleanprotonym(a.get("cleanprotonym")) == db_year
        ]

        if len(year_matched) == 1 and not db_author:
            matched_act = year_matched[0]

        elif len(year_matched) >= 1 and db_author:
            # Narrow by author (diacritic-insensitive)
            norm_db = _normalize_author(db_author)
            author_year_matched = [
                a for a in year_matched
                if _normalize_author(
                    _extract_author_from_genus_cleanprotonym(
                        a.get("cleanprotonym"), genus_name)
                ) == norm_db
            ]
            if len(author_year_matched) == 1:
                matched_act = author_year_matched[0]
            elif len(author_year_matched) > 1:
                duplicate_match = _choose_duplicate_genus_act(author_year_matched, genus_name)
                if duplicate_match:
                    matched_act = duplicate_match
                elif len(year_matched) == 1:
                    # Author didn't narrow it (format difference) — trust year alone
                    matched_act = year_matched[0]
                else:
                    print(f"  WARNING: cannot disambiguate '{genus_name}' "
                          f"({len(genus_acts)} genus acts, year={db_year}, "
                          f"author={db_author!r}) — skipping",
                          file=sys.stderr)
                    _log_ambiguous_genus_candidates(genus_name, year_matched)
                    return None, None
            elif len(year_matched) == 1:
                # Author didn't narrow it (format difference) — trust year alone
                matched_act = year_matched[0]
            else:
                print(f"  WARNING: cannot disambiguate '{genus_name}' "
                      f"({len(genus_acts)} genus acts, year={db_year}, "
                      f"author={db_author!r}) — skipping",
                      file=sys.stderr)
                _log_ambiguous_genus_candidates(genus_name, year_matched)
                return None, None

        else:  # 0 year matches
            print(f"  WARNING: cannot disambiguate '{genus_name}' "
                  f"({len(genus_acts)} genus acts, year={db_year}, "
                  f"{len(year_matched)} year-matches) — skipping",
                  file=sys.stderr)
            _log_ambiguous_genus_candidates(genus_name, genus_acts)
            return None, None

    canonical_uuid = _canonical_uuid_for_act(matched_act)
    if not canonical_uuid:
        return None, None

    genus_lsid = matched_act.get("lsid") or f"urn:lsid:zoobank.org:act:{canonical_uuid}"
    return genus_lsid, _build_valid_uuids(acts, canonical_uuid)


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def ensure_annotations_column(cur):
    """Add species.annotations if missing. Idempotent."""
    cur.execute("PRAGMA table_info(species)")
    cols = [row[1] for row in cur.fetchall()]
    if "annotations" not in cols:
        print("  Migrating DB: adding species.annotations column...")
        cur.execute("ALTER TABLE species ADD COLUMN annotations TEXT DEFAULT '[]'")
        print("  Done.")


def ensure_zoobank_lsid_columns(cur):
    """Add zoobank_lsid to genera and species if missing. Idempotent."""
    cur.execute("PRAGMA table_info(genera)")
    genera_cols = [row[1] for row in cur.fetchall()]
    if "zoobank_lsid" not in genera_cols:
        print("  Migrating DB: adding genera.zoobank_lsid column...")
        cur.execute("ALTER TABLE genera ADD COLUMN zoobank_lsid TEXT")

    cur.execute("PRAGMA table_info(species)")
    species_cols = [row[1] for row in cur.fetchall()]
    if "zoobank_lsid" not in species_cols:
        print("  Migrating DB: adding species.zoobank_lsid column...")
        cur.execute("ALTER TABLE species ADD COLUMN zoobank_lsid TEXT")


def get_genus_year_author(cur, genus_id):
    """Return (year, author) for the genus from DB; either may be None."""
    cur.execute("SELECT year, author FROM genera WHERE id = ?", (genus_id,))
    row = cur.fetchone()
    return (row[0], row[1]) if row else (None, None)


def get_stored_genus_lsid(cur, genus_id):
    """Return the stored ZooBank LSID for this genus, or None."""
    cur.execute("SELECT zoobank_lsid FROM genera WHERE id = ?", (genus_id,))
    row = cur.fetchone()
    return row[0] if row and row[0] else None


def store_genus_lsid(cur, conn, genus_id, lsid, dry_run=False):
    """Persist the ZooBank LSID for a genus into genera.zoobank_lsid."""
    if dry_run:
        return
    cur.execute("UPDATE genera SET zoobank_lsid = ? WHERE id = ?", (lsid, genus_id))
    conn.commit()


def get_genera_for_subfamily(cur, subfamily_name):
    """
    Return list of (genus_id, genus_name) for all non-subgenus genera in the
    given subfamily. The subfamily join is itself the junk filter: rows that
    are not real genera have no subfamily_id.
    """
    cur.execute("""
        SELECT g.id, g.name
        FROM genera g
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE UPPER(sf.name) = UPPER(?)
          AND g.subgenus IS NULL
        ORDER BY g.name
    """, (subfamily_name,))
    return cur.fetchall()


def find_genus_id(cur, genus_name, subfamily_name):
    """Return the genus id for a non-subgenus entry in the given subfamily."""
    cur.execute("""
        SELECT g.id FROM genera g
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE g.name = ? AND UPPER(sf.name) = UPPER(?) AND g.subgenus IS NULL
    """, (genus_name, subfamily_name))
    row = cur.fetchone()
    return row[0] if row else None


def get_existing_epithets(cur, genus_id):
    """Return the set of all known epithets for a genus (valid + synonyms)."""
    cur.execute("SELECT LOWER(epithet) FROM species WHERE genus_id = ?", (genus_id,))
    valid = {row[0] for row in cur.fetchall()}

    cur.execute("""
        SELECT LOWER(ss.synonym_epithet)
        FROM species_synonyms ss
        JOIN species s ON ss.valid_species_id = s.id
        WHERE s.genus_id = ?
    """, (genus_id,))
    synonyms = {row[0] for row in cur.fetchall()}

    return valid | synonyms


def make_citation_key_from_ref(ref):
    """Generate a citation_key like 'Horstmann1985' from a ZooBank reference."""
    authors = ref.get("authors", [])
    year = ref.get("year", "") or ""

    last_name = "Unknown"
    # authors is a nested list: [[{familyname, givenname, ...}, ...]]
    flat = authors[0] if (authors and isinstance(authors[0], list)) else authors
    if flat and isinstance(flat[0], dict):
        last_name = flat[0].get("familyname", "Unknown")
    last_name = re.sub(r"[^A-Za-z]", "", last_name) or "Unknown"

    return f"{last_name}{year or 'unknown'}"


def find_or_create_source_from_ref(cur, ref, dry_run=False):
    """
    Find or create a source record from a ZooBank References dict.

    Uses the publication LSID (or DOI if present in the citation label) as the
    stable deduplication key, stored in the `doi` column.

    Returns the source id, or None on dry run.
    """
    ref_lsid = ref.get("lsid") or None

    # Check for a real DOI embedded in the citation label
    doi = None
    label = ref.get("label") or ref.get("value") or ""
    doi_m = re.search(r"https?://doi\.org/\S+", label)
    if doi_m:
        doi = doi_m.group(0).rstrip(".,)")

    # Prefer DOI; fall back to ZooBank publication LSID
    stable_id = doi or ref_lsid

    if stable_id:
        cur.execute("SELECT id FROM sources WHERE doi = ?", (stable_id,))
        row = cur.fetchone()
        if row:
            return row[0]

    # Parse structured fields
    year_str = ref.get("year") or ""
    year = int(year_str) if str(year_str).isdigit() else None

    flat_authors = ref.get("authors", [])
    if flat_authors and isinstance(flat_authors[0], list):
        flat_authors = flat_authors[0]
    authors_str = "; ".join(
        f"{a.get('familyname', '')}, {a.get('givenname', '')}".strip(", ")
        for a in flat_authors
        if isinstance(a, dict)
    ) or ref.get("authorlist") or None

    title = ref.get("title") or None
    journal = ref.get("parentreference") or None
    volume = ref.get("volume") or None
    pages = ref.get("pagination") or None
    full_citation = label or None

    citation_key = make_citation_key_from_ref(ref)
    base_key = citation_key

    # Resolve key collisions
    for suffix in range(1, 20):
        cur.execute("SELECT id, doi FROM sources WHERE citation_key = ?", (citation_key,))
        row = cur.fetchone()
        if not row:
            break
        existing_id, existing_doi = row
        if stable_id and existing_doi == stable_id:
            return existing_id
        if not stable_id and existing_doi is None:
            return existing_id
        citation_key = f"{base_key}_{suffix}"

    if dry_run:
        print(f"      [DRY RUN] Would create source: {citation_key}")
        return None

    cur.execute("""
        INSERT INTO sources
            (citation_key, authors, year, title, journal, volume, pages, doi, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        citation_key, authors_str, year, title, journal, volume, pages,
        stable_id,
        f"ZooBank import. Pub LSID: {ref_lsid}. Citation: {(full_citation or '')[:300]}",
    ))
    return cur.lastrowid


# ---------------------------------------------------------------------------
# Core import logic for one genus
# ---------------------------------------------------------------------------

def import_genus(cur, conn, genus_id, genus_name, ref_cache, args, stats):
    """
    Query ZooBank for species in genus_name and import any not already in DB.
    Modifies stats dict in place.
    """
    acts = fetch_nomenclatural_acts(genus_name)
    if acts is None:
        print(f"{genus_name}: fetch error (network/server problem)")
        stats["fetch_failed"] += 1
        return
    if not acts:
        stats["not_registered"] += 1
        return

    # Identify the valid parent UUIDs for THIS ichneumonid genus (not homonyms).
    # If we have a stored genus LSID, skip year-based disambiguation entirely.
    stored_lsid = get_stored_genus_lsid(cur, genus_id)
    if stored_lsid:
        canonical_uuid = stored_lsid.split(":")[-1]
        valid_parent_uuids = _build_valid_uuids(acts, canonical_uuid)
    else:
        db_year, db_author = get_genus_year_author(cur, genus_id)
        genus_lsid, valid_parent_uuids = find_valid_parent_uuids(acts, genus_name, db_year, db_author)
        if valid_parent_uuids is None:
            stats["skipped_homonym"] += 1
            return
        # Store LSID so future runs don't need to re-disambiguate
        if genus_lsid:
            store_genus_lsid(cur, conn, genus_id, genus_lsid, args.dry_run)

    if args.scan_genera_only:
        return

    # Filter to ICZN species-rank acts only; apply parentusageuuid filter; deduplicate
    seen_lsids = set()
    species_acts = []
    for act in acts:
        if act.get("rankgroup") != "Species":
            continue
        if act.get("NomenclaturalCode") != "ICZN":
            continue
        # Homonym filter: only accept species whose parent is our ichneumonid genus
        parent = act.get("parentusageuuid", "")
        if parent and parent not in valid_parent_uuids:
            continue
        # Combination + no-parent guard: if ZooBank reports a different original
        # genus AND no parentusageuuid, we cannot verify the species belongs here.
        # This blocks cross-phylum contamination (e.g. fish species in a
        # homonymous genus leaking in via empty parentusageuuid).
        if not parent:
            original = re.match(r"^(\w+)", act.get("cleanprotonym", ""))
            if original and original.group(1).lower() != genus_name.lower():
                continue
        lsid = act.get("lsid") or act.get("tnuuuid")
        if lsid in seen_lsids:
            continue
        seen_lsids.add(lsid)
        species_acts.append(act)

    if not species_acts:
        return

    existing = get_existing_epithets(cur, genus_id)
    new_acts = [a for a in species_acts if a.get("namestring", "").lower() not in existing]

    if not new_acts:
        return

    print(f"{genus_name}: {len(new_acts)} new — "
          f"{', '.join(a['namestring'] for a in new_acts)}")
    stats["new_epithets_found"] += len(new_acts)

    for act in new_acts:
        epithet = act.get("namestring", "").strip()
        if not epithet:
            continue

        lsid = act.get("lsid") or ""
        ref_uuid = act.get("OriginalReferenceUUID") or ""

        author, year = parse_act_author_year(act)
        original_genus = detect_original_genus(act, genus_name)

        if original_genus == "?":
            print(f"  {epithet}: combination detected — original genus needs review")
            stats["comb_flagged"] += 1

        # Fetch publication details (cached)
        source_id = None
        if ref_uuid:
            ref = fetch_reference(ref_uuid, ref_cache)
            if ref:
                source_id = find_or_create_source_from_ref(cur, ref, args.dry_run)
            else:
                print(f"  {epithet}: reference {ref_uuid[:8]}… not found in ZooBank")

        print(f"  {epithet}: author={author or '?'}, year={year or '?'}, "
              f"lsid={lsid[:40] + '…' if len(lsid) > 40 else lsid or 'none'}")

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
                     status, annotations, source_id, zoobank_lsid)
                VALUES (?, ?, ?, ?, ?, 'valid', '["zoobank"]', ?, ?)
            """, (genus_id, epithet, author, year, original_genus, source_id,
                  lsid or None))
            conn.commit()
            print(f"    INSERTED")
            stats["inserted"] += 1
        except sqlite3.IntegrityError as e:
            conn.rollback()
            print(f"    SKIP (conflict): {e}")
            stats["conflicts"] += 1

    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    global SLEEP_BETWEEN_REQUESTS
    parser = argparse.ArgumentParser(
        description="Import new ZooBank species into the ichneumonidae database",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--subfamily",
        help="Process all genera in this subfamily (e.g. campopleginae)",
    )
    group.add_argument(
        "--genus",
        help="Process a single genus by name (e.g. Campoplex)",
    )
    group.add_argument(
        "--all", action="store_true", dest="all_subfamilies",
        help="Process all subfamilies in the database (entire family)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Report what would be inserted without writing to the database",
    )
    parser.add_argument(
        "--request-delay", type=float, default=SLEEP_BETWEEN_REQUESTS,
        help="Seconds to sleep between ZooBank requests (default: %(default)s)",
    )
    parser.add_argument(
        "--scan-genera-only", action="store_true",
        help="Only test genus-level ZooBank resolution; skip species/reference processing",
    )
    args = parser.parse_args()

    SLEEP_BETWEEN_REQUESTS = max(0.0, args.request_delay)

    conn = connect_db(busy_timeout_ms=60_000)
    cur = conn.cursor()

    # Ensure required columns exist (idempotent migrations)
    ensure_annotations_column(cur)
    ensure_zoobank_lsid_columns(cur)
    if not args.dry_run:
        conn.commit()

    # Build work list: [(genus_id, genus_name), ...]
    if args.genus:
        cur.execute("""
            SELECT id, name FROM genera
            WHERE name = ? AND subgenus IS NULL
              AND subfamily_id IS NOT NULL
        """, (args.genus,))
        rows = cur.fetchall()
        if not rows:
            print(f"ERROR: genus '{args.genus}' not found in database", file=sys.stderr)
            conn.close()
            sys.exit(1)
        if len(rows) > 1:
            print(f"WARNING: {len(rows)} genera named '{args.genus}' found; "
                  f"processing all.", file=sys.stderr)
        work = rows
        scope_label = f"genus {args.genus}"
    elif args.all_subfamilies:
        cur.execute("SELECT name FROM subfamilies ORDER BY name")
        subfamilies = [row[0] for row in cur.fetchall()]
        work = []
        for sf in subfamilies:
            work.extend(get_genera_for_subfamily(cur, sf))
        scope_label = "entire family (all subfamilies)"
    else:
        cur.execute("SELECT id FROM subfamilies WHERE UPPER(name) = UPPER(?)",
                    (args.subfamily,))
        if not cur.fetchone():
            print(f"ERROR: subfamily '{args.subfamily}' not found in database",
                  file=sys.stderr)
            conn.close()
            sys.exit(1)
        work = get_genera_for_subfamily(cur, args.subfamily)
        scope_label = f"subfamily {args.subfamily}"

    print(f"Scope:   {scope_label}")
    print(f"Genera:  {len(work)}")
    print(f"Dry run: {args.dry_run}")
    print()

    stats = {
        "genera_queried": 0,
        "fetch_failed": 0,
        "not_registered": 0,
        "skipped_homonym": 0,
        "new_epithets_found": 0,
        "inserted": 0,
        "comb_flagged": 0,
        "conflicts": 0,
    }
    ref_cache = {}  # UUID -> reference dict (shared across all genera)

    for genus_id, genus_name in work:
        stats["genera_queried"] += 1
        import_genus(cur, conn, genus_id, genus_name, ref_cache, args, stats)

    conn.close()

    print("=" * 50)
    print(f"Summary for {scope_label}:")
    print(f"  Genera queried:          {stats['genera_queried']}")
    print(f"  Not in ZooBank:          {stats['not_registered']}")
    print(f"  Fetch error:             {stats['fetch_failed']}")
    print(f"  Skipped (homonym risk):  {stats['skipped_homonym']}")
    print(f"  New epithets found:      {stats['new_epithets_found']}")
    print(f"  Inserted:                {stats['inserted']}")
    print(f"  Combinations flagged:    {stats['comb_flagged']}")
    print(f"  Conflicts/skipped:       {stats['conflicts']}")
    print(f"  Publication cache hits:  "
          f"{sum(1 for v in ref_cache.values() if v is not None)}")

    if stats["inserted"] > 0 and not args.dry_run:
        print()
        print("Next step: python3 export_nomenclature.py")


if __name__ == "__main__":
    main()
