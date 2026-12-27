#!/usr/bin/env python3
"""
Scrape GBIF for occurrence images and publication-sourced distributions.

Phase 1 (default): checks whether a species has GBIF images ("gbif" annotation)
and whether a holotype image is available ("holotype_img" annotation).

Phase 2 (--import-distributions): for each species, fetches occurrence records
originating from published datasets (those with a DOI) and imports them as
properly sourced distribution records in the database.  Also tallies occurrence
months to populate species.phenology (12-slot JSON array, no extra API calls).

Phase 3 (--import-type-data): for each species, queries GBIF holotype records
and populates species.type_institution, type_catalog_no, and type_locality.

Usage:
    cd /home/brandon/Projects/ichneumonidae_database

    # Phase 1 only (image scrape — existing behaviour)
    python3 scripts/gbif_scrapper.py
    python3 scripts/gbif_scrapper.py --subfamily ichneumoninae
    python3 scripts/gbif_scrapper.py --resume --dry-run

    # Phase 2 only (distributions + phenology)
    python3 scripts/gbif_scrapper.py --import-distributions --skip-images

    # Phase 3 only (type specimen data)
    python3 scripts/gbif_scrapper.py --import-type-data --skip-images

    # All phases
    python3 scripts/gbif_scrapper.py --import-distributions --import-type-data --subfamily ichneumoninae
"""

import argparse
import json
import re
import sqlite3
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH
PROGRESS_FILE = Path(__file__).parent.parent / "data" / ".gbif_progress.json"
RESUME_MAX_AGE_DAYS = 2

GBIF_OCCURRENCE_URL = "https://api.gbif.org/v1/occurrence/search"
GBIF_SPECIES_MATCH_URL = "https://api.gbif.org/v1/species/match"
GBIF_DATASET_URL = "https://api.gbif.org/v1/dataset"

FAMILY_KEY = 3512   # Ichneumonidae in GBIF
SLEEP_BETWEEN_REQUESTS = 0.3   # seconds — GBIF allows ~3 req/s for anonymous
MAX_RETRIES = 3

COUNTRY_ALIASES = {
    "United States": "U.S.A.", "United States of America": "U.S.A.",
    "USA": "U.S.A.", "US": "U.S.A.", "U.S.": "U.S.A.",
    "UK": "United Kingdom", "Great Britain": "United Kingdom",
    "Russian Federation": "Russia",
    "South Korea": "Korea South", "North Korea": "Korea North",
    "Czechia": "Czech Republic",
    "Ivory Coast": "Cote d'Ivoire",
}

USER_AGENT = "IoNA/1.0 (ichneumonidaeofna.org; taxonomic research)"
INDENT = "           "

# DOI prefixes that belong to data repositories or institutional collection
# portals rather than peer-reviewed journals.  Datasets with these prefixes
# are skipped even though they carry a DOI.
# Add new prefixes here as non-paper sources are encountered in the wild.
NON_PAPER_DOI_PREFIXES = (
    "10.15468/",   # GBIF-assigned — iNaturalist, museum registrations, etc.
    "10.5519/",    # NHM London Data Portal
    "10.5886/",    # Royal Ontario Museum
)


# ---------------------------------------------------------------------------
# Progress tracking (for --resume with time-based window)
# ---------------------------------------------------------------------------

def load_progress():
    """Load per-species timestamps from the progress file."""
    if PROGRESS_FILE.exists():
        try:
            data = json.loads(PROGRESS_FILE.read_text())
            return {"p1": data.get("p1", {}), "p2": data.get("p2", {}), "pt": data.get("pt", {})}
        except (json.JSONDecodeError, OSError):
            pass
    return {"p1": {}, "p2": {}, "pt": {}}


def save_progress(progress):
    """Write progress timestamps to disk."""
    PROGRESS_FILE.write_text(json.dumps(progress))


def recently_processed(progress_phase, species_id):
    """Return True if species was processed within RESUME_MAX_AGE_DAYS."""
    ts = progress_phase.get(str(species_id))
    if ts is None:
        return False
    return (time.time() - ts) < RESUME_MAX_AGE_DAYS * 86400


# ---------------------------------------------------------------------------
# Low-level HTTP helper
# ---------------------------------------------------------------------------

def _get_json(url, retries=MAX_RETRIES):
    """Fetch a URL and return parsed JSON, or None on failure."""
    req = Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
        try:
            with urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            if e.code == 429:
                wait = 60 * (attempt + 1)
                print(f"    Rate limited, waiting {wait}s…", file=sys.stderr)
                time.sleep(wait)
            else:
                print(f"    HTTP {e.code}: {url}", file=sys.stderr)
                return None
        except (URLError, OSError, json.JSONDecodeError) as e:  # OSError: read timeouts, resets
            print(f"    Error ({type(e).__name__}): {e}", file=sys.stderr)
            if attempt < retries - 1:
                time.sleep(5)
    return None


# ---------------------------------------------------------------------------
# Phase 1 — image scrape
# ---------------------------------------------------------------------------

# Domains whose image URLs are consistently unreachable from browsers
# (Cloudflare-blocked, require auth, etc.) — causes a misleading GBIF badge.
_BLOCKED_IMAGE_DOMAINS = {
    "mediaphoto.mnhn.fr",  # HTTP 530 Cloudflare block
}


# The site's own copies of media from blocked domains, keyed by GBIF occurrence
# key (see JS/nomenclature.js). A mirrored record counts as image-backed, and
# its typeStatus stands in for GBIF's, which drops the one MNHN puts on the
# original-combination identification.
GBIF_MEDIA_MIRROR = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data/gbif_media_mirror.json")
_mirror_cache = None


def _gbif_media_mirror():
    global _mirror_cache
    if _mirror_cache is None:
        try:
            _mirror_cache = json.loads(GBIF_MEDIA_MIRROR.read_text()).get("occurrences", {})
        except (OSError, ValueError):
            _mirror_cache = {}
    return _mirror_cache


def _has_usable_still_image(rec):
    """Return True if a GBIF occurrence result has a usable still image URL."""
    if str(rec.get("key")) in _gbif_media_mirror():
        return True
    for media in rec.get("media", []):
        media_type = (media.get("type") or "").strip().lower()
        identifier = (media.get("identifier") or "").strip()
        if media_type == "stillimage" and identifier:
            domain = urlparse(identifier).netloc.lower()
            if domain not in _BLOCKED_IMAGE_DOMAINS:
                return True
    return False


# GBIF's typeStatus is a vocabulary concept, matched case-sensitively by the
# search API ("Type", "Holotype"; "TYPE" returns nothing). These are the ones
# that name the specimen a species was described from. Paratypes, allotypes,
# "NotAType" (over a thousand Ichneumonidae records carry it), iconotypes and
# hypotypes do not.
NAME_BEARING_TYPE_STATUSES = ("Holotype", "Lectotype", "Syntype", "Cotype", "Neotype", "Type")
_NAME_BEARING_LOWER = {t.lower() for t in NAME_BEARING_TYPE_STATUSES}

# The card's "extra" type records: ones GBIF files under a homonym, so its name
# search never returns them (read by JS/nomenclature.js too).
GBIF_EXTRA_TYPES = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data/gbif_extra_types.json")
_extra_types_cache = None


def _gbif_extra_types():
    global _extra_types_cache
    if _extra_types_cache is None:
        try:
            _extra_types_cache = json.loads(GBIF_EXTRA_TYPES.read_text()).get("species", {})
        except (OSError, ValueError):
            _extra_types_cache = {}
    return _extra_types_cache


# Types in the Paris museum whose status GBIF drops, with the photos of them its
# image cache serves (site scripts/build_mnhn_types.py; the card reads it too).
GBIF_MNHN_TYPES = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data/gbif_mnhn_types.json")
_mnhn_types_cache = None


def _gbif_mnhn_types():
    global _mnhn_types_cache
    if _mnhn_types_cache is None:
        try:
            _mnhn_types_cache = json.loads(GBIF_MNHN_TYPES.read_text()).get("species", {})
        except (OSError, ValueError):
            _mnhn_types_cache = {}
    return _mnhn_types_cache


def _has_own_mnhn_type(scientific_name):
    verdicts = _gbif_type_verdicts()
    return any(e["kind"] == "own" and (verdicts.get(str(e["key"])) or {}).get("verdict") != "reject"
               for e in _gbif_mnhn_types().get(scientific_name, ()))


def _record_type_status(rec):
    ts = rec.get("typeStatus") or _gbif_media_mirror().get(str(rec.get("key")), {}).get("typeStatus") or ""
    if isinstance(ts, list):
        ts = ts[0] if ts else ""
    return str(ts).strip().lower()


def _epithet_stem(epithet):
    """Drop a Latin gender ending, so polytropus, polytropa and polytropum match."""
    e = (epithet or "").lower()
    for end in ("us", "um", "is", "er", "a", "e"):
        if len(e) > len(end) + 3 and e.endswith(end):
            return e[: -len(end)]
    return e


def _author_surname_key(author):
    """Same rule as authorSurnameKey in JS/nomenclature.js."""
    import unicodedata
    a = unicodedata.normalize("NFD", str(author or ""))
    a = "".join(ch for ch in a if unicodedata.category(ch) != "Mn").replace("(", " ").replace(")", " ")
    m = re.search(r"[A-Za-z][A-Za-z'-]+", a)
    return m.group(0).lower() if m else ""


GBIF_TYPE_VERDICTS = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data/gbif_type_verdicts.json")
TYPE_REVIEW_FILE = Path(__file__).parent.parent / "data" / "gbif_type_review.json"
_verdicts_cache = None


def _gbif_type_verdicts():
    """Brandon's accept/reject rulings, keyed by occurrence key (str)."""
    global _verdicts_cache
    if _verdicts_cache is None:
        try:
            _verdicts_cache = json.loads(GBIF_TYPE_VERDICTS.read_text()).get("occurrences", {})
        except (OSError, ValueError):
            _verdicts_cache = {}
    return _verdicts_cache


def load_type_review():
    try:
        return json.loads(TYPE_REVIEW_FILE.read_text()).get("records", {})
    except (OSError, ValueError):
        return {}


def save_type_review(records):
    TYPE_REVIEW_FILE.write_text(json.dumps({
        "_comment": "GBIF type images the scraper would not decide on. author_mismatch: filed "
                    "under the species' own epithet, but GBIF's authorship is none of ichdb's. "
                    "unlisted_name: GBIF folds it under the species, but the name it was "
                    "described under is not a recorded synonym. subspecies: the type of a "
                    "subspecies, not of the species. Rule on one by adding its key "
                    "to the site's data/gbif_type_verdicts.json. A species' entries are "
                    "rewritten each time an image run checks it.",
        "records": dict(sorted(records.items(), key=lambda kv: (kv[1]["species"], kv[0]))),
    }, indent=2, ensure_ascii=False) + "\n")


_TYPE_OF_RE = re.compile(r"^\s*([A-Za-z]+)\s+of\s+([A-Z][a-z]+\s+[a-z-]+.*?)\s*$")


def _drop_subgenus(name):
    """"Xorides (Xorides) boharti" -> "Xorides boharti". Same as dropSubgenus in
    JS/nomenclature.js. Read as it stands, the subgenus passes for the epithet
    and the epithet for a subspecies."""
    return re.sub(r"^(\s*\S+)\s+\([A-Z][a-z]+\)\s+(?=[a-z])", r"\1 ", name or "")


def _verbatim_name_author(occ_key, sleep_sec):
    """(name, authorship, status) from the publisher's own record.

    Luomus (and others) write typeStatus as "Paratype of Diadromus fennicus
    Hellén, 1951", which GBIF reduces to "Type". That string names the real
    status and the name the type belongs to, so it beats the record's current
    identification. status is "" when the record has no such string.
    """
    v = _get_json(f"https://api.gbif.org/v1/occurrence/{occ_key}/verbatim")
    time.sleep(sleep_sec)
    if not v:
        return "", "", ""
    m = _TYPE_OF_RE.match(str(v.get("http://rs.tdwg.org/dwc/terms/typeStatus") or ""))
    if m:
        tokens = m.group(2).split()
        skip = 3 if len(tokens) > 2 and tokens[2][:1].islower() else 2
        return m.group(2), " ".join(tokens[skip:]), m.group(1)
    name = str(v.get("http://rs.tdwg.org/dwc/terms/scientificName") or "")
    auth = (v.get("http://rs.tdwg.org/dwc/terms/scientificNameAuthorship")
            or " ".join(_drop_subgenus(name).split()[2:]))
    # A bare status still counts: NRM's "paratype" reaches GBIF's search as "Type".
    word = re.match(r"\s*([A-Za-z]+)", str(v.get("http://rs.tdwg.org/dwc/terms/typeStatus") or ""))
    return name, str(auth or ""), word.group(1) if word else ""


def fetch_gbif_type_image(scientific_name, sleep_sec, own_author=None, synonyms=(), review=None,
                          subspecies=()):
    """
    True when GBIF has an image of this species' own name-bearing type, as the
    species card shows it with a HOLOTYPE badge. Returns None if GBIF could not
    be reached.

    A type record with a usable image counts when it is in gbif_extra_types or
    the media mirror, or accepted in gbif_type_verdicts, or when it is filed
    under this epithet (any gender ending) and its authorship is ours or
    unstated. A recorded synonym's or subspecies' type (name and author match)
    shows on the card, labelled, but earns no badge. Anything else goes to `review` (occurrence key ->
    entry) and counts for nothing until ruled on. Same rules as
    classifyGBIFType in JS/nomenclature.js.

    This asks GBIF for type records directly. Looking for them among the first
    few hundred image records missed every type of a species with many
    iNaturalist photos.
    """
    if _gbif_extra_types().get(scientific_name):
        return True
    found_mnhn = _has_own_mnhn_type(scientific_name)  # GBIF is still asked, for the review list
    verdicts = _gbif_type_verdicts()
    epithet = scientific_name.split()[-1]
    own_key = _author_surname_key(own_author)
    known_keys = {k for k in [own_key] + [_author_surname_key(a) for _, a in synonyms] if k}
    syn_by_stem = {}
    for syn_ep, syn_auth in synonyms:
        syn_by_stem.setdefault(_epithet_stem(syn_ep), set()).add(_author_surname_key(syn_auth))
    ssp_by_stem = {}
    for ssp_ep, ssp_auth in subspecies:
        ssp_by_stem.setdefault(_epithet_stem(ssp_ep), set()).add(_author_surname_key(ssp_auth))

    params = [("scientificName", scientific_name), ("familyKey", FAMILY_KEY),
              ("mediaType", "StillImage"), ("limit", 100)]
    params += [("typeStatus", t) for t in NAME_BEARING_TYPE_STATUSES]
    data = _get_json(GBIF_OCCURRENCE_URL + "?" + urlencode(params))
    time.sleep(sleep_sec)
    if data is None:
        return None
    found = found_mnhn
    for rec in data.get("results", []):
        if _record_type_status(rec) not in _NAME_BEARING_LOWER or not _has_usable_still_image(rec):
            continue
        key = str(rec["key"])
        verdict = (verdicts.get(key) or {}).get("verdict")
        if verdict == "reject":
            continue
        if verdict == "accept" or key in _gbif_media_mirror():
            found = True
            continue
        name, auth, status = _verbatim_name_author(key, sleep_sec)
        if status and status.lower() not in _NAME_BEARING_LOWER:
            continue  # a paratype or allotype GBIF filed as "Type"
        tokens = _drop_subgenus(name or rec.get("scientificName")).split()
        rec_epithet = tokens[1] if len(tokens) > 1 else ""
        auth_key = _author_surname_key(auth)
        # A trinomial other than the nominotypical one is a subspecies' type.
        rec_subsp = tokens[2] if len(tokens) > 2 and tokens[2][:1].islower() else ""
        if rec_subsp and rec_subsp.rstrip(".") not in ("var", "subsp", "ssp", "f") \
                and _epithet_stem(rec_subsp) != _epithet_stem(rec_epithet or epithet):
            ssp_authors = (ssp_by_stem.get(_epithet_stem(rec_subsp))
                           if _epithet_stem(rec_epithet) == _epithet_stem(epithet) else None)
            if ssp_authors is not None and (not auth_key or auth_key in ssp_authors or "" in ssp_authors):
                continue  # a recorded subspecies' type: shown on the card, no badge
            reason = "subspecies"
        elif not rec_epithet or _epithet_stem(rec_epithet) == _epithet_stem(epithet):
            if not auth_key or not known_keys or auth_key in known_keys:
                found = True
                continue
            reason = "author_mismatch"
        else:
            syn_authors = syn_by_stem.get(_epithet_stem(rec_epithet))
            if syn_authors is not None and (not auth_key or auth_key in syn_authors or "" in syn_authors):
                continue  # a recorded synonym's type: shown on the card, no badge
            reason = "unlisted_name"
        if review is not None:
            review[key] = {
                "species": scientific_name,
                "ichdbAuthor": own_author or "",
                "reason": reason,
                "typeStatus": rec.get("typeStatus") or "",
                "gbifName": (name or rec.get("scientificName") or "").strip(),
                "gbifAuthorship": auth,
                "institution": rec.get("institutionCode") or "",
                "catalogNumber": rec.get("catalogNumber") or "",
                "url": f"https://www.gbif.org/occurrence/{key}",
            }
    return found


def fetch_gbif_image_status(scientific_name, sleep_sec, scan_limit=200,
                            own_author=None, synonyms=(), review=None, subspecies=()):
    """
    Query GBIF StillImage occurrences and return:
      (gbif_count, has_usable_image, has_holotype_image)

    GBIF's count can include records that do not expose a usable media URL in
    `media.identifier`. We scan paged results and only treat a species as
    image-backed if at least one such URL exists. The type image is a separate
    query (fetch_gbif_type_image).
    """
    page_size = 100
    offset = 0
    gbif_count = None
    has_usable_image = False

    while offset < scan_limit:
        params = {
            "scientificName": scientific_name,
            "familyKey": FAMILY_KEY,
            "mediaType": "StillImage",
            "limit": page_size,
            "offset": offset,
        }

        data = _get_json(GBIF_OCCURRENCE_URL + "?" + urlencode(params))
        time.sleep(sleep_sec)
        if data is None:
            return None, None, None

        if gbif_count is None:
            gbif_count = data.get("count", 0)
            if gbif_count == 0:
                break

        results = data.get("results", [])
        if not results:
            break

        if any(_has_usable_still_image(rec) for rec in results):
            has_usable_image = True
            break

        offset += len(results)

        # No need to scan past the reported total.
        if offset >= gbif_count:
            break

    if not gbif_count and not _gbif_extra_types().get(scientific_name) \
            and not _has_own_mnhn_type(scientific_name):
        return 0, False, False
    has_holotype_image = fetch_gbif_type_image(scientific_name, sleep_sec, own_author, synonyms, review,
                                               subspecies)
    if has_holotype_image is None:
        return None, None, None
    if has_holotype_image:
        has_usable_image = True
    return gbif_count or 0, has_usable_image, has_holotype_image


def fetch_gbif_image_count(scientific_name, sleep_sec):
    """Backward-compatible wrapper for total GBIF StillImage count."""
    count, _, _ = fetch_gbif_image_status(scientific_name, sleep_sec)
    return count


def fetch_gbif_holotype_image_count(scientific_name, sleep_sec):
    """Backward-compatible wrapper for total GBIF holotype StillImage count."""
    count, _, has_holotype = fetch_gbif_image_status(scientific_name, sleep_sec)
    return count if has_holotype else 0


def fetch_holotype_data(scientific_name, sleep_sec, scan_limit=200):
    """
    Query GBIF occurrences and extract type specimen metadata from the first
    holotype record that has useful data.

    Type-specimen detection is done client-side (case-insensitive) because
    GBIF's typeStatus query parameter is case-sensitive and data providers use
    inconsistent casing and terminology (e.g. "Holotype", "HOLOTYPE", "Type").
    We accept any typeStatus that is not empty and not a paratype designation.

    Returns a dict with keys type_institution, type_catalog_no, type_locality,
    or None if no type record is found.
    """
    _PARATYPE_STATUSES = {"paratype", "allparatype", "paraneotype", "paralectotype"}

    page_size = 100
    offset = 0

    while offset < scan_limit:
        params = urlencode({
            "scientificName": scientific_name,
            "familyKey": FAMILY_KEY,
            "limit": page_size,
            "offset": offset,
        })
        data = _get_json(GBIF_OCCURRENCE_URL + "?" + params)
        time.sleep(sleep_sec)
        if not data:
            return None

        total = data.get("count", 0)
        if total == 0:
            return None

        results = data.get("results", [])
        if not results:
            break

        for rec in results:
            type_status = (rec.get("typeStatus") or "").strip().lower()
            if not type_status or type_status in _PARATYPE_STATUSES:
                continue

            institution = rec.get("institutionCode") or rec.get("ownerInstitutionCode")
            catalog = None
            coll = rec.get("collectionCode")
            cat_no = rec.get("catalogNumber")
            if coll and cat_no:
                catalog = f"{coll} {cat_no}"
            elif cat_no:
                catalog = cat_no

            locality = (rec.get("verbatimLocality") or rec.get("locality") or "").strip()
            if locality:
                country = (rec.get("country") or "").strip()
                state = (rec.get("stateProvince") or "").strip()
                extras = [p for p in [state, country] if p and p not in locality]
                if extras:
                    locality = locality + ", " + ", ".join(extras)

            if institution or catalog or locality:
                return {
                    "type_institution": institution or None,
                    "type_catalog_no": catalog or None,
                    "type_locality": locality or None,
                }

        offset += len(results)
        if offset >= total:
            break

    return None


def update_annotation_flags(cur, species_id, annotations_json, updates, dry_run):
    """
    Set/clear multiple boolean annotation flags in one DB write.
    updates: dict {annotation_key: bool}
    Returns dict {annotation_key: changed}
    """
    try:
        annotations = list(json.loads(annotations_json))
    except (json.JSONDecodeError, TypeError):
        annotations = []

    result = {}
    for key, has_flag in updates.items():
        had_flag = key in annotations
        if has_flag and not had_flag:
            annotations.append(key)
            result[key] = True
        elif not has_flag and had_flag:
            annotations.remove(key)
            result[key] = True
        else:
            result[key] = False

    if any(result.values()) and not dry_run:
        cur.execute(
            "UPDATE species SET annotations = ? WHERE id = ?",
            (json.dumps(annotations), species_id),
        )
    return result


# ---------------------------------------------------------------------------
# Phase 2 — publication distribution import
# ---------------------------------------------------------------------------

def fetch_taxon_key(sci_name, sleep_sec):
    """
    Look up the GBIF backbone taxon key for a species name.
    Returns integer usageKey, or None if not matched at species rank.
    """
    params = "?" + urlencode({
        "name": sci_name,
        "kingdom": "Animalia",
        "class": "Insecta",
    })
    data = _get_json(GBIF_SPECIES_MATCH_URL + params)
    time.sleep(sleep_sec)
    if data is None:
        return None
    if data.get("matchType") == "NONE":
        return None
    if data.get("rank") != "SPECIES":
        return None
    return data.get("usageKey")


def fetch_occurrences(taxon_key, sleep_sec, max_records=3000):
    """
    Fetch occurrences for a taxon key, paginating until all records are
    retrieved or max_records is reached.

    Returns (results, month_counts) where:
      results      -- list of dicts {datasetKey, country, stateProvince} for
                      distribution import (only records with country + datasetKey)
      month_counts -- list of int months (1-12) from all occurrences, for phenology
    """
    PAGE_SIZE = 300  # GBIF hard max per request
    results = []
    month_counts = []
    offset = 0
    while True:
        params = "?" + urlencode({"taxonKey": taxon_key, "limit": PAGE_SIZE, "offset": offset})
        data = _get_json(GBIF_OCCURRENCE_URL + params)
        time.sleep(sleep_sec)
        if data is None:
            break
        for rec in data.get("results", []):
            # Always track month for phenology
            m = rec.get("month")
            if m and 1 <= m <= 12:
                month_counts.append(m)

            # Distribution import requires datasetKey + country
            dk = rec.get("datasetKey")
            country = rec.get("country") or rec.get("countryCode")
            if not dk or not country:
                continue
            results.append({
                "datasetKey": dk,
                "country": country,
                "stateProvince": rec.get("stateProvince") or "",
            })
        if data.get("endOfRecords", True) or len(results) >= max_records:
            break
        offset += PAGE_SIZE
    return results, month_counts


def fetch_dataset_meta(dataset_key, cache, sleep_sec):
    """
    Fetch GBIF dataset metadata. Returns metadata dict if the dataset has a
    DOI (= published data paper), None otherwise. Results cached in `cache`.
    """
    if dataset_key in cache:
        return cache[dataset_key]

    data = _get_json(f"{GBIF_DATASET_URL}/{dataset_key}")
    time.sleep(sleep_sec)

    doi = (data or {}).get("doi", "").strip() if data else ""
    # Exclude DOIs from data repositories and institutional collection portals.
    # These are not peer-reviewed articles even though they have DOIs.
    # Add prefixes here as new non-paper sources are encountered.
    if not doi or doi.startswith(NON_PAPER_DOI_PREFIXES):
        cache[dataset_key] = None
        return None

    # Build citation key (≤ 80 chars)
    citation_key = f"gbif_{doi.replace('/', '_').replace('.', '_')}"[:80]

    # Parse year from pubDate (YYYY-MM-DD or YYYY)
    year = None
    pub_date = data.get("pubDate", "")
    if pub_date and len(pub_date) >= 4:
        try:
            year = int(pub_date[:4])
        except ValueError:
            pass

    # Notes: prefer bibliographicCitation.text, fall back to description snippet
    bib = data.get("bibliographicCitation") or {}
    notes = bib.get("text") or (data.get("description") or "")[:200] or None

    meta = {
        "doi": doi,
        "title": data.get("title") or doi,
        "year": year,
        "citation_key": citation_key,
        "notes": notes,
    }
    cache[dataset_key] = meta
    return meta


def get_or_create_source(cur, meta, dry_run):
    """
    INSERT OR IGNORE a source for a paper dataset. Returns source_id.
    Returns -1 as a sentinel in dry-run when the source doesn't exist yet.
    """
    ck = meta["citation_key"]
    if not dry_run:
        cur.execute(
            "INSERT OR IGNORE INTO sources (citation_key, title, year, doi, notes) "
            "VALUES (?, ?, ?, ?, ?)",
            (ck, meta["title"], meta["year"], meta["doi"], meta["notes"]),
        )
        cur.execute("SELECT id FROM sources WHERE citation_key = ?", (ck,))
        row = cur.fetchone()
        return row[0] if row else None
    else:
        cur.execute("SELECT id FROM sources WHERE citation_key = ?", (ck,))
        row = cur.fetchone()
        return row[0] if row else -1  # -1 = would be created


def get_or_create_region(cur, country_raw, state_raw, dry_run):
    """
    Resolve country via COUNTRY_ALIASES, build region name, ensure it exists.
    Returns (region_id, is_new). region_id is -1 in dry-run for new regions.
    """
    canonical_country = COUNTRY_ALIASES.get(country_raw, country_raw)
    state = (state_raw or "").strip()
    region_name = f"{canonical_country}-{state}" if state else canonical_country
    rtype = "subdivision" if state else "country"

    cur.execute("SELECT id FROM regions WHERE name = ?", (region_name,))
    row = cur.fetchone()
    if row:
        return row[0], False

    if dry_run:
        return -1, True

    cur.execute(
        "INSERT INTO regions (name, region_type) VALUES (?, ?)",
        (region_name, rtype),
    )
    region_id = cur.lastrowid

    if state:
        # Ensure parent country region exists
        cur.execute("SELECT id FROM regions WHERE name = ?", (canonical_country,))
        parent = cur.fetchone()
        if parent:
            parent_id = parent[0]
        else:
            cur.execute(
                "INSERT INTO regions (name, region_type) VALUES (?, 'country')",
                (canonical_country,),
            )
            parent_id = cur.lastrowid
        cur.execute(
            "UPDATE regions SET parent_region_id = ? WHERE id = ?",
            (parent_id, region_id),
        )

    return region_id, True


def species_has_gbif_distributions(cur, species_id):
    """Return True if species already has any distribution from a gbif_* source."""
    cur.execute("""
        SELECT 1 FROM distributions d
        JOIN sources src ON d.source_id = src.id
        WHERE d.species_id = ? AND src.citation_key LIKE 'gbif_%'
        LIMIT 1
    """, (species_id,))
    return cur.fetchone() is not None



def import_species_distributions(cur, species_id, occurrences, dataset_cache,
                                 dry_run, sleep_sec):
    """
    Group occurrences by dataset, fetch metadata for each new dataset, and
    import distributions from paper datasets.

    Returns dict: datasets_paper, datasets_skip, dist_added, dist_existed.
    """
    stats = {"datasets_paper": 0, "datasets_skip": 0, "dist_added": 0, "dist_existed": 0}

    # Group occurrences by dataset
    by_dataset = {}
    for occ in occurrences:
        by_dataset.setdefault(occ["datasetKey"], []).append(occ)

    n_occ = len(occurrences)
    n_ds = len(by_dataset)
    print(f"{INDENT}{n_occ} occurrence{'s' if n_occ != 1 else ''}, "
          f"{n_ds} dataset{'s' if n_ds != 1 else ''}")

    for dk, occ_list in by_dataset.items():
        meta = fetch_dataset_meta(dk, dataset_cache, sleep_sec)

        if meta is None:
            short_key = dk[:20] + "…" if len(dk) > 20 else dk
            print(f"{INDENT}[SKIP ] dataset {short_key} (no DOI)")
            stats["datasets_skip"] += 1
            continue

        stats["datasets_paper"] += 1
        source_id = get_or_create_source(cur, meta, dry_run)
        print(f"{INDENT}[PAPER] \"{meta['title']}\" ({meta['doi']})")

        # Deduplicate regions within this dataset's occurrences
        seen_regions = set()
        for occ in occ_list:
            country = occ.get("country", "")
            state = occ.get("stateProvince", "")
            if not country:
                continue
            region_key = (country, state)
            if region_key in seen_regions:
                continue
            seen_regions.add(region_key)

            region_id, is_new_region = get_or_create_region(cur, country, state, dry_run)

            canonical = COUNTRY_ALIASES.get(country, country)
            state_stripped = state.strip()
            region_display = f"{canonical}-{state_stripped}" if state_stripped else canonical

            # Check if distribution already exists
            if not dry_run:
                cur.execute(
                    "INSERT OR IGNORE INTO distributions (species_id, region_id, source_id) "
                    "VALUES (?, ?, ?)",
                    (species_id, region_id, source_id),
                )
                added = cur.rowcount > 0
            else:
                # In dry-run, check if it would already exist (when ids are real)
                if source_id != -1 and region_id != -1:
                    cur.execute(
                        "SELECT 1 FROM distributions "
                        "WHERE species_id=? AND region_id=? AND source_id=?",
                        (species_id, region_id, source_id),
                    )
                    added = cur.fetchone() is None
                else:
                    added = True  # would be new

            if added:
                print(f"{INDENT}  + {region_display} (new)")
                stats["dist_added"] += 1
            else:
                stats["dist_existed"] += 1

    return stats


# ---------------------------------------------------------------------------
# DB helper — species list
# ---------------------------------------------------------------------------

def get_species(cur, subfamily=None):
    """Return (id, genus_name, epithet, annotations_json) for all valid species."""
    if subfamily:
        cur.execute("""
            SELECT s.id, g.name, s.epithet, COALESCE(s.annotations, '[]')
            FROM species s
            JOIN genera g ON s.genus_id = g.id
            JOIN subfamilies sf ON g.subfamily_id = sf.id
            WHERE s.status = 'valid'
              AND UPPER(sf.name) = UPPER(?)
            ORDER BY g.name, s.epithet
        """, (subfamily,))
    else:
        cur.execute("""
            SELECT s.id, g.name, s.epithet, COALESCE(s.annotations, '[]')
            FROM species s
            JOIN genera g ON s.genus_id = g.id
            WHERE s.status = 'valid'
            ORDER BY g.name, s.epithet
        """)
    return cur.fetchall()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Scrub GBIF for images and/or publication-sourced distributions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--subfamily", help="Limit to one subfamily (e.g. ichneumoninae)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would change without writing to the database")
    parser.add_argument("--resume", action="store_true",
                        help="Phase 1: skip species already annotated 'gbif'. "
                             "Phase 2: skip species that already have any gbif_* distribution.")
    parser.add_argument("--sleep", type=float, default=SLEEP_BETWEEN_REQUESTS, metavar="SEC",
                        help=f"Seconds between GBIF requests (default: {SLEEP_BETWEEN_REQUESTS})")
    parser.add_argument("--max-occurrences", type=int, default=3000, metavar="N",
                        help="Max occurrences to fetch per species across all pages (default: 3000)")
    parser.add_argument("--types-only", action="store_true",
                        help="Phase 1: re-check only the type image (holotype_img and the "
                             "review list), not the general image scan. Resumes on its own track.")
    parser.add_argument("--skip-images", action="store_true",
                        help="Disable Phase 1 image scrub")
    parser.add_argument("--import-distributions", action="store_true",
                        help="Enable Phase 2: import distributions from published GBIF datasets "
                             "(also tallies occurrence months for phenology)")
    parser.add_argument("--import-type-data", action="store_true",
                        help="Enable Phase 3: fetch GBIF holotype records and populate "
                             "species.type_institution, type_catalog_no, type_locality")
    args = parser.parse_args()

    if args.skip_images and not args.import_distributions and not args.import_type_data:
        parser.error("--skip-images without --import-distributions or --import-type-data would do nothing")

    conn = connect_db()
    cur = conn.cursor()

    rows = get_species(cur, args.subfamily)

    # Each name's author and its synonyms, to tell its own type from a
    # synonym's, a homonym's, or one that needs Brandon's ruling.
    species_author = {}
    cur.execute("SELECT id, author FROM species")
    for sid, author in cur.fetchall():
        species_author[sid] = author
    species_synonyms = {}
    cur.execute("SELECT valid_species_id, synonym_epithet, author FROM species_synonyms")
    for sid, syn_ep, author in cur.fetchall():
        species_synonyms.setdefault(sid, []).append((syn_ep, author))
    species_subspecies = {}
    cur.execute("SELECT species_id, epithet, author FROM subspecies WHERE status = 'valid'")
    for sid, ssp_ep, author in cur.fetchall():
        species_subspecies.setdefault(sid, []).append((ssp_ep, author))
    type_review = load_type_review()
    total = len(rows)
    scope = args.subfamily or "all subfamilies"

    print(f"GBIF scrapper — {scope}")
    print(f"Species to process:      {total}")
    print(f"Phase 1 (images):        {'skip' if args.skip_images else 'enabled'}")
    print(f"Phase 2 (distributions): {'enabled' if args.import_distributions else 'skip'}")
    print(f"Phase 3 (type data):     {'enabled' if args.import_type_data else 'skip'}")
    print(f"Dry run: {args.dry_run}")
    print(f"Resume:  {args.resume}")
    print(f"Sleep between requests:  {args.sleep}s")
    print()

    p1 = {
        "checked": 0, "skipped_resume": 0,
        "has_images": 0, "no_images": 0,
        "added_gbif": 0, "removed_gbif": 0,
        "has_holotype_img": 0,
        "added_holotype_img": 0, "removed_holotype_img": 0,
        "fetch_failed": 0,
    }
    p2 = {
        "with_taxon_key": 0, "no_taxon_key": 0, "skipped_resume": 0,
        "paper_datasets": 0, "dist_added": 0, "dist_existed": 0,
        "phenology_stored": 0,
    }
    p3 = {
        "checked": 0, "type_found": 0, "type_not_found": 0,
        "institution_stored": 0, "locality_stored": 0,
    }

    dataset_cache = {}  # dataset_key → meta dict or None
    progress = load_progress()
    if not args.resume:
        progress["pt" if args.types_only else "p1"] = {}
        if args.import_distributions:
            progress["p2"] = {}
    p1_track = "pt" if args.types_only else "p1"

    def _annot_tag(label, has_flag, was_changed, dry_run):
        """Build a human-readable tag for one annotation flag change."""
        if was_changed:
            verb = "ADDED" if has_flag else "REMOVED"
            action = f"{verb} {label}"
            return f"[DRY RUN] would {action.lower()}" if dry_run else action
        return f"{label} (no change)" if has_flag else None

    for i, (sp_id, genus, epithet, annot_json) in enumerate(rows, 1):
        sci_name = f"{genus} {epithet}"

        # ----------------------------------------------------------------
        # Phase 1 — image scrape
        # ----------------------------------------------------------------
        if not args.skip_images:
            # Check resume: skip if already annotated
            p1_skipped = False
            if args.resume and recently_processed(progress[p1_track], sp_id):
                p1["skipped_resume"] += 1
                p1_skipped = True

            if p1_skipped:
                if args.import_distributions:
                    print(f"[{i:>5}/{total}] {sci_name} [P1 skipped]")
                else:
                    continue  # nothing more to do for this species
            else:
                print(f"[{i:>5}/{total}] {sci_name}", end=" … ", flush=True)
                sp_review = {}
                if args.types_only:
                    has_holotype_img = fetch_gbif_type_image(
                        sci_name, args.sleep, species_author.get(sp_id),
                        species_synonyms.get(sp_id, ()), sp_review,
                        species_subspecies.get(sp_id, ()))
                    count = None if has_holotype_img is None else "-"
                    has_gbif = '"gbif"' in (annot_json or "") or bool(has_holotype_img)
                else:
                    count, has_gbif, has_holotype_img = fetch_gbif_image_status(
                        sci_name, args.sleep, own_author=species_author.get(sp_id),
                        synonyms=species_synonyms.get(sp_id, ()), review=sp_review,
                        subspecies=species_subspecies.get(sp_id, ()))
                if count is not None:
                    for k in [k for k, v in type_review.items() if v["species"] == sci_name]:
                        del type_review[k]
                    type_review.update(sp_review)
                    p1["review"] = p1.get("review", 0) + len(sp_review)

                if count is None:
                    print("FETCH FAILED")
                    p1["fetch_failed"] += 1
                    if not args.import_distributions:
                        continue
                else:
                    p1["checked"] += 1
                    p1["has_images" if has_gbif else "no_images"] += 1
                    if has_holotype_img:
                        p1["has_holotype_img"] += 1

                    changed = update_annotation_flags(
                        cur, sp_id, annot_json,
                        {"gbif": has_gbif, "holotype_img": has_holotype_img},
                        args.dry_run,
                    )

                    if changed["gbif"]:
                        p1["added_gbif" if has_gbif else "removed_gbif"] += 1
                    if changed["holotype_img"]:
                        p1["added_holotype_img" if has_holotype_img else "removed_holotype_img"] += 1

                    # Build output tag
                    gbif_tag = _annot_tag("gbif", has_gbif, changed["gbif"], args.dry_run) or "no images"
                    ht_tag = _annot_tag("holotype_img", has_holotype_img, changed["holotype_img"], args.dry_run)

                    suffix = f" | {ht_tag}" if ht_tag else ""
                    if sp_review:
                        suffix += f" | {len(sp_review)} for review"
                    if args.types_only:
                        print(f"type check — {ht_tag or 'no type image'}" + (f" | {len(sp_review)} for review" if sp_review else ""))
                    else:
                        print(f"{count:>6} image{'s' if count != 1 else ''} — {gbif_tag}{suffix}")
                    if not args.dry_run:
                        progress[p1_track][str(sp_id)] = time.time()
                        progress["pt"][str(sp_id)] = time.time()  # a full run checks the type too

        else:
            # --skip-images: print header line for Phase 2 output
            print(f"[{i:>5}/{total}] {sci_name}")

        # ----------------------------------------------------------------
        # Phase 2 — distribution import + phenology
        # ----------------------------------------------------------------
        if args.import_distributions:
            p2_already_done = args.resume and recently_processed(progress["p2"], sp_id)
            if p2_already_done:
                p2["skipped_resume"] += 1
                print(f"{INDENT}[P2 skipped — already processed]")
            else:
                taxon_key = fetch_taxon_key(sci_name, args.sleep)
                if taxon_key is None:
                    print(f"{INDENT}no taxon key (not in GBIF backbone)")
                    p2["no_taxon_key"] += 1
                else:
                    print(f"{INDENT}taxon key: {taxon_key}")
                    p2["with_taxon_key"] += 1
                    occurrences, month_counts = fetch_occurrences(
                        taxon_key, args.sleep, args.max_occurrences)
                    sp_stats = import_species_distributions(
                        cur, sp_id, occurrences, dataset_cache,
                        args.dry_run, args.sleep,
                    )
                    p2["paper_datasets"] += sp_stats["datasets_paper"]
                    p2["dist_added"] += sp_stats["dist_added"]
                    p2["dist_existed"] += sp_stats["dist_existed"]

                    # Phenology: tally months from all occurrences
                    if month_counts:
                        slots = [0] * 12
                        for m in month_counts:
                            slots[m - 1] += 1
                        phenology_json = json.dumps(slots)
                        if not args.dry_run:
                            cur.execute(
                                "UPDATE species SET phenology=? WHERE id=?",
                                (phenology_json, sp_id),
                            )
                        print(f"{INDENT}phenology: {len(month_counts)} dated records across 12 months")
                        p2["phenology_stored"] += 1

                # Record progress for Phase 2 resume
                if not args.dry_run:
                    progress["p2"][str(sp_id)] = time.time()

        # ----------------------------------------------------------------
        # Phase 3 — type specimen data
        # ----------------------------------------------------------------
        if args.import_type_data:
            p3["checked"] += 1
            type_data = fetch_holotype_data(sci_name, args.sleep)
            if type_data:
                p3["type_found"] += 1
                if type_data.get("type_institution"):
                    p3["institution_stored"] += 1
                if type_data.get("type_locality"):
                    p3["locality_stored"] += 1
                if not args.dry_run:
                    cur.execute(
                        "UPDATE species SET type_institution=?, type_catalog_no=?, type_locality=? "
                        "WHERE id=?",
                        (type_data["type_institution"], type_data["type_catalog_no"],
                         type_data["type_locality"], sp_id),
                    )
                inst = type_data.get("type_institution") or "?"
                cat = type_data.get("type_catalog_no") or "?"
                loc = type_data.get("type_locality") or "?"
                tag = "[DRY] " if args.dry_run else ""
                print(f"{INDENT}{tag}[TYPE] {inst} {cat} | {loc[:60]}")
            else:
                p3["type_not_found"] += 1
                print(f"{INDENT}[TYPE] no holotype record found")

        # Periodic commit every 50 species
        if not args.dry_run and (i % 50 == 0):
            conn.commit()
            save_progress(progress)
            save_type_review(type_review)

    if not args.dry_run:
        conn.commit()
        save_progress(progress)
        save_type_review(type_review)
    conn.close()

    # ----------------------------------------------------------------
    # Summary
    # ----------------------------------------------------------------
    print()
    print("=" * 60)
    print(f"Summary ({scope}):")

    if not args.skip_images:
        print()
        print("Phase 1 — Image scrape:")
        print(f"  Species checked:              {p1['checked']}")
        if args.resume:
            print(f"  Skipped (already gbif):       {p1['skipped_resume']}")
        print(f"  With GBIF images:             {p1['has_images']}")
        print(f"  Without GBIF images:          {p1['no_images']}")
        print(f"  With holotype image:          {p1['has_holotype_img']}")
        print(f"  Type images for review:       {p1.get('review', 0)}  (data/gbif_type_review.json)")
        print(f"  'gbif' annotation added:      {p1['added_gbif']}")
        print(f"  'gbif' annotation removed:    {p1['removed_gbif']}")
        print(f"  'holotype_img' added:         {p1['added_holotype_img']}")
        print(f"  'holotype_img' removed:       {p1['removed_holotype_img']}")
        print(f"  Fetch failures:               {p1['fetch_failed']}")

    if args.import_distributions:
        print()
        print("Phase 2 — Publication distributions + phenology:")
        print(f"  Species with taxon key:    {p2['with_taxon_key']}")
        print(f"  Species not in backbone:   {p2['no_taxon_key']}")
        if args.resume:
            print(f"  Skipped (already done):    {p2['skipped_resume']}")
        print(f"  Paper datasets found:      {p2['paper_datasets']}")
        print(f"  Distributions added:       {p2['dist_added']}")
        print(f"  Already existed (skipped): {p2['dist_existed']}")
        print(f"  Phenology records stored:  {p2['phenology_stored']}")

    if args.import_type_data:
        print()
        print("Phase 3 — Type specimen data:")
        print(f"  Species checked:           {p3['checked']}")
        print(f"  Holotype record found:     {p3['type_found']}")
        print(f"  No holotype record:        {p3['type_not_found']}")
        print(f"  Institution stored:        {p3['institution_stored']}")
        print(f"  Locality stored:           {p3['locality_stored']}")

    if not args.dry_run and (p1["added_gbif"] or p1["removed_gbif"]
                             or p1["added_holotype_img"] or p1["removed_holotype_img"]
                             or p2["dist_added"] or p2["phenology_stored"]
                             or p3["type_found"]):
        print()
        print("Next step: python3 export_nomenclature.py")


if __name__ == "__main__":
    main()
