#!/usr/bin/env python3
"""
Scrape Pensoft journals (ZooKeys, JHR, DEZ, ZSE) for identification keys
to Ichneumonidae taxa.

Phase 1 — Discovery:  Crawl journal issue pages to find article IDs/titles.
Phase 2 — Download:   Fetch TaxPub XML for ichneumonid articles.
Phase 3 — Extraction: Parse XML to extract dichotomous key couplets.
Phase 4 — Matching:   Link terminal taxa in keys to database species/genera.

Usage:
    python3 scripts/scrape_pensoft_keys.py                           # full run
    python3 scripts/scrape_pensoft_keys.py --journal zookeys         # one journal
    python3 scripts/scrape_pensoft_keys.py --article https://zookeys.pensoft.net/article/163690/
    python3 scripts/scrape_pensoft_keys.py --article 163690          # legacy numeric ID
    python3 scripts/scrape_pensoft_keys.py --skip-discovery --skip-download  # re-extract
    python3 scripts/scrape_pensoft_keys.py --dry-run
"""

import argparse
import json
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH
CACHE_DIR = Path(__file__).parent.parent / "data" / "pensoft_cache"
PROGRESS_FILE = Path(__file__).parent.parent / "data" / ".pensoft_progress.json"

USER_AGENT = "IoNA/1.0 (taxonomic research)"
SLEEP_BETWEEN_REQUESTS = 1.0  # seconds
MAX_RETRIES = 3

# CrossRef API for article discovery
CROSSREF_API_URL = "https://api.crossref.org"
CROSSREF_MAILTO = "iona-taxonomy@example.com"  # polite pool contact

# TaxPub XML namespace
NS = {"tp": "http://www.plazi.org/taxpub"}

# Journals to crawl — ISSNs are used for CrossRef discovery
JOURNALS = {
    "zookeys":       {"host": "zookeys.pensoft.net",               "name": "ZooKeys",                              "issn": "1313-2989"},
    "jhr":           {"host": "jhr.pensoft.net",                   "name": "Journal of Hymenoptera Research",       "issn": "1314-2607"},
    "dez":           {"host": "dez.pensoft.net",                   "name": "Deutsche Entomologische Zeitschrift",   "issn": "1860-1324"},
    "zse":           {"host": "zse.pensoft.net",                   "name": "Zoosystematics and Evolution",          "issn": "1860-0743"},
    "alpento":       {"host": "alpineentomology.pensoft.net",      "name": "Alpine Entomology",                     "issn": "2535-0889"},
    "bdj":           {"host": "bdj.pensoft.net",                   "name": "Biodiversity Data Journal",             "issn": "1314-2836"},
    "afriinvertebr": {"host": "africaninvertebrates.pensoft.net",  "name": "African Invertebrates",                 "issn": "2305-2562"},
    "asp":           {"host": "arthropod-systematics.arphahub.com", "name": "Arthropod Systematics & Phylogeny",     "issn": "1864-8312"},
}

# Extra keywords (beyond subfamily names) that indicate ichneumonid relevance
ICHNEUMONID_KEYWORDS = [
    "ichneumonidae", "ichneumonoidea", "ichneumonid",
    "parasitoid wasp", "parasitoid wasps",
    "braconidae",  # sister family, often co-treated
]

# Country name normalization for distribution parsing
COUNTRY_ALIASES = {
    "USA": "U.S.A.",
    "U.S.A": "U.S.A.",
    "United States": "U.S.A.",
    "United States of America": "U.S.A.",
    "UK": "United Kingdom",
    "U.K.": "United Kingdom",
    "Republic of Korea": "Korea",
    "South Korea": "Korea",
    "P.R. China": "China",
    "PR China": "China",
}


# ---------------------------------------------------------------------------
# Progress tracking for --resume
# ---------------------------------------------------------------------------

def load_progress():
    """Load progress file, returning dict of processed article IDs."""
    if PROGRESS_FILE.exists():
        try:
            return json.loads(PROGRESS_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_progress(progress):
    """Save progress dict to file."""
    PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS_FILE.write_text(json.dumps(progress, indent=2))


# ---------------------------------------------------------------------------
# Ichneumonidae keyword filter
# ---------------------------------------------------------------------------

def load_subfamily_names(cur):
    """Load all subfamily names from the database for keyword matching."""
    cur.execute("SELECT name FROM subfamilies")
    names = {r[0].lower() for r in cur.fetchall()}
    # Also add without the -inae suffix for partial matches
    return names


def get_journal_for_doi(doi):
    """Determine the journal from a DOI like 10.3897/jhr.85.12345."""
    if not doi:
        return None
    match = re.search(r'10\.3897/([a-z]+)\.\d+', doi)
    if match:
        journal_code = match.group(1)
        return journal_code
    return None


def is_ichneumonid_article(title, subfamily_names, subfamily_filter=None):
    """Check if an article title suggests it's about Ichneumonidae.

    If subfamily_filter is set, require that specific subfamily name
    (or "ichneumonidae") in the title instead of matching any subfamily.
    """
    if not title:
        return False
    t = title.lower()

    if subfamily_filter:
        sf = subfamily_filter.lower()
        return sf in t or "ichneumonidae" in t

    for kw in ICHNEUMONID_KEYWORDS:
        if kw in t:
            return True
    # Check subfamily names (e.g. "Cryptinae", "Pimplinae")
    for sf in subfamily_names:
        if sf in t:
            return True
    return False


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _fetch(url, retries=MAX_RETRIES, sleep_sec=SLEEP_BETWEEN_REQUESTS):
    """Fetch a URL and return bytes, or None on failure."""
    req = Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
        try:
            with urlopen(req, timeout=30) as resp:
                return resp.read()
        except HTTPError as e:
            if e.code == 429:
                wait = 60 * (attempt + 1)
                print(f"    Rate limited, waiting {wait}s...", file=sys.stderr)
                time.sleep(wait)
            elif e.code == 404:
                return None
            else:
                print(f"    HTTP {e.code}: {url}", file=sys.stderr)
                if attempt < retries - 1:
                    time.sleep(5)
                else:
                    return None
        except (URLError, TimeoutError) as e:
            print(f"    Error ({type(e).__name__}): {e}", file=sys.stderr)
            if attempt < retries - 1:
                time.sleep(5)
            else:
                return None
    return None


def _fetch_text(url, **kwargs):
    """Fetch a URL and return text, or None on failure."""
    data = _fetch(url, **kwargs)
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def _is_valid_article_xml(xml_data):
    """Return True if fetched bytes look like a parseable article XML payload."""
    if not xml_data:
        return False

    head = xml_data[:512].lstrip()
    if head.lower().startswith(b"<!doctype html") or head.lower().startswith(b"<html"):
        return False

    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError:
        return False

    tag = root.tag.rsplit("}", 1)[-1].lower()
    return tag == "article"



def _xml_doi(xml_data):
    """Return the DOI an article XML payload declares, lowercased."""
    if not xml_data:
        return None
    m = re.search(rb'<article-id[^>]*pub-id-type="doi"[^>]*>([^<]+)</article-id>', xml_data)
    return m.group(1).decode("utf-8", errors="replace").strip().lower() if m else None


def resolve_article_from_doi(doi, sleep_sec=SLEEP_BETWEEN_REQUESTS):
    """Resolve a Pensoft DOI to (journal_key, article_id) by following it.

    The trailing number in a DOI is NOT the article id for older papers:
    10.3897/zookeys.234.3794 lives at /article/3246/, and /article/3794/ is a
    completely different paper (a flea). Guessing the id from the DOI silently
    caches and ingests the wrong article, so always follow the DOI.
    """
    url = f"https://doi.org/{doi}"
    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=45) as resp:
            final = resp.geturl()
            html = resp.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError, OSError) as e:
        print(f"    Could not follow DOI {doi}: {e}")
        return None, None
    time.sleep(sleep_sec)

    host_m = re.search(r'https?://([^/]+)', final)
    journal_key = _HOST_TO_JOURNAL.get(host_m.group(1)) if host_m else None
    if not journal_key:
        journal_key = get_journal_for_doi(doi)

    m = (re.search(r'/article/(\d+)', final)
         or re.search(r'articles\.php\?id=(\d+)', final)
         or re.search(r'pensoft\.net/article/(\d+)/download/xml/', html))
    if not m:
        print(f"    Could not find an article id for {doi} (landed on {final})")
        return journal_key, None
    return journal_key, int(m.group(1))


# ---------------------------------------------------------------------------
# Phase 1 — Discovery (via CrossRef API)
# ---------------------------------------------------------------------------

def _crossref_search(issn, query, rows, offset, sleep_sec):
    """Query CrossRef /journals/{issn}/works and return parsed JSON or None."""
    params = urlencode({
        "query": query,
        "rows": rows,
        "offset": offset,
        "mailto": CROSSREF_MAILTO,
    })
    url = f"{CROSSREF_API_URL}/journals/{issn}/works?{params}"
    text = _fetch_text(url, sleep_sec=sleep_sec)
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        print(f"    Failed to parse CrossRef response", file=sys.stderr)
        return None


def _pensoft_id_from_doi(doi):
    """Extract the Pensoft article ID from a DOI like 10.3897/zookeys.213.3309."""
    if not doi:
        return None
    m = re.search(r'10\.3897/[a-z]+\.\d+\.e?(\d+)', doi, re.I)
    return int(m.group(1)) if m else None


def _format_crossref_authors(author_list):
    """Format CrossRef author dicts into 'Surname, Given; ...' string."""
    parts = []
    for a in (author_list or []):
        family = a.get("family", "")
        given = a.get("given", "")
        if family:
            parts.append(f"{family}, {given}" if given else family)
    return "; ".join(parts) if parts else None


def _build_discovery_queries(subfamily_filter, subfamily_names):
    """Build a list of CrossRef search query strings.

    With --subfamily, we search for that name plus "Ichneumonidae" as a
    fallback.  Without it, we search "Ichneumonidae" (which catches most
    articles) plus each subfamily name individually.
    """
    if subfamily_filter:
        sf = subfamily_filter.strip()
        queries = [f"{sf} Ichneumonidae", sf, "Ichneumonidae"]
        # De-duplicate while preserving order
        seen = set()
        return [q for q in queries if not (q.lower() in seen or seen.add(q.lower()))]

    # Default: broad search
    return ["Ichneumonidae"]


def discover_articles(journal_key, journal_info, cur, subfamily_names,
                      dry_run, sleep_sec, subfamily_filter=None):
    """
    Discover ichneumonid articles via the CrossRef API.

    Searches the journal by ISSN for articles matching Ichneumonidae /
    subfamily keywords.  Metadata (authors, year, volume, pages, DOI) is
    captured directly from CrossRef so we don't need a separate metadata
    fetch later.

    Returns count of new articles found.
    """
    issn = journal_info.get("issn")
    if not issn:
        print(f"  Skipping {journal_key}: no ISSN configured")
        return 0

    queries = _build_discovery_queries(subfamily_filter, subfamily_names)
    found = 0
    seen_pensoft_ids = set()

    print(f"\n  Discovering articles from {journal_info['name']} via CrossRef...")

    for query in queries:
        offset = 0
        page_size = 100

        while True:
            data = _crossref_search(issn, query, page_size, offset, sleep_sec)
            time.sleep(sleep_sec)

            if data is None:
                print(f"    CrossRef request failed at offset {offset}, stopping.")
                break

            msg = data.get("message", {})
            total = msg.get("total-results", 0)
            items = msg.get("items", [])

            if offset == 0:
                print(f"    Query '{query}': {total} results")

            if not items:
                break

            for item in items:
                doi = item.get("DOI", "")
                pensoft_id = _pensoft_id_from_doi(doi)
                if not pensoft_id:
                    continue

                # Skip duplicates across queries within this run
                if pensoft_id in seen_pensoft_ids:
                    continue
                seen_pensoft_ids.add(pensoft_id)

                title = ""
                titles = item.get("title", [])
                if titles:
                    title = titles[0].strip()

                if not title:
                    continue

                # Already in DB?
                cur.execute(
                    "SELECT id FROM pensoft_articles WHERE journal=? AND pensoft_id=?",
                    (journal_key, pensoft_id)
                )
                if cur.fetchone():
                    continue

                # Title-based ichneumonid check — CrossRef relevance scoring
                # already filtered heavily, but verify via title keywords
                has_ich = 1 if is_ichneumonid_article(title, subfamily_names, subfamily_filter) else 0

                # Extract metadata
                authors = _format_crossref_authors(item.get("author"))
                year = None
                date_parts = (item.get("published-print") or item.get("published-online") or {}).get("date-parts")
                if date_parts and date_parts[0]:
                    year = date_parts[0][0]
                volume = item.get("volume")
                pages = item.get("page")

                if not dry_run:
                    cur.execute(
                        "INSERT OR IGNORE INTO pensoft_articles "
                        "(pensoft_id, journal, title, doi, authors, year, volume, pages, has_ichneumonidae) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (pensoft_id, journal_key, title, doi, authors, year, volume, pages, has_ich)
                    )

                if has_ich:
                    tag = "[DRY] " if dry_run else ""
                    print(f"    {tag}[ICH] {pensoft_id}: {title[:80]}")

                found += 1

            offset += len(items)
            if offset >= total:
                break

    return found


# ---------------------------------------------------------------------------
# Source auto-creation from Pensoft article metadata
# ---------------------------------------------------------------------------

def ensure_article_source(cur, article_row_id):
    """
    Ensure a pensoft_articles row has a linked sources record.
    Creates one from article metadata if missing. Returns source_id or None.
    """
    cur.execute(
        "SELECT source_id, pensoft_id, doi, authors, year, title, journal, volume, pages "
        "FROM pensoft_articles WHERE id=?",
        (article_row_id,)
    )
    row = cur.fetchone()
    if not row:
        return None

    source_id, pensoft_id, doi, authors, year, title, journal_key, volume, pages = row

    # Already has a source
    if source_id:
        return source_id

    # Build citation_key early so we can use it for dedup
    citation_key = f"pensoft{pensoft_id}"
    base_key = None
    if authors:
        first_author = authors.split(";")[0].split(",")[0].strip()
        # Remove non-alpha chars for clean key
        first_author = re.sub(r'[^A-Za-z]', '', first_author)
        if first_author:
            base_key = f"{first_author}{year or ''}"
            citation_key = f"{base_key}_pensoft{pensoft_id}"

    # Try dedup by DOI first
    if doi:
        cur.execute("SELECT id FROM sources WHERE doi=?", (doi,))
        existing = cur.fetchone()
        if existing:
            cur.execute(
                "UPDATE pensoft_articles SET source_id=? WHERE id=?",
                (existing[0], article_row_id)
            )
            return existing[0]

    # Try dedup by base citation key (e.g. "Araujo2020" without "_pensoft51361").
    # This catches ZooBank-imported sources that store a LSID instead of a real DOI.
    # Author+year alone names several papers -- Sheng2010 through Sheng2010e are
    # six different works -- so a key match is only taken when the titles agree,
    # and the lettered variants are searched for the one that does. Matching on
    # the bare key once filed the Mastrus paper under Sheng & Sun's Acaenitini
    # paper and wrote the Mastrus DOI onto it.
    if base_key:
        existing = None
        cur.execute(
            "SELECT id, doi, title FROM sources WHERE citation_key=? "
            "OR citation_key GLOB ?", (base_key, base_key + "[a-z]"))
        for cand_id, cand_doi, cand_title in cur.fetchall():
            if _same_title(title, cand_title):
                existing = (cand_id, cand_doi)
                break
        if existing:
            existing_id, existing_doi = existing
            # Update the existing source's DOI if it has a ZooBank LSID instead of a real DOI
            if doi and (not existing_doi or existing_doi.startswith("urn:lsid:")):
                cur.execute("UPDATE sources SET doi=? WHERE id=?", (doi, existing_id))
            cur.execute(
                "UPDATE pensoft_articles SET source_id=? WHERE id=?",
                (existing_id, article_row_id)
            )
            print(f"    Linked pensoft article {pensoft_id} to existing source [{base_key}]")
            return existing_id

    # Resolve journal name
    journal_name = None
    if journal_key and journal_key in JOURNALS:
        journal_name = JOURNALS[journal_key]["name"]

    cur.execute(
        "INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (citation_key, authors, year, title, journal_name, volume, pages, doi)
    )
    new_source_id = cur.lastrowid

    cur.execute(
        "UPDATE pensoft_articles SET source_id=? WHERE id=?",
        (new_source_id, article_row_id)
    )
    print(f"    Created source [{citation_key}] for pensoft article {pensoft_id}")
    return new_source_id


def _same_title(a, b):
    """True when two citations' titles are the same work.

    Taxapad titles carry markdown asterisks, square brackets for translated
    titles and a closing full stop; the XML's do not. Compared on letters and
    digits only, with a high similarity bar because two papers by one author in
    one year often share most of their words ("... of China with description of
    a new species").
    """
    if not a or not b:
        return False
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    return na == nb or SequenceMatcher(None, na, nb).ratio() >= 0.9


def _fill_article_metadata_from_xml(cur, article_row_id, xml_path):
    """Parse XML and fill in missing metadata fields on a pensoft_articles row."""
    if not xml_path.exists():
        return
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError:
        return
    meta = extract_article_metadata(tree.getroot())
    if not meta:
        return

    # Build SET clause for NULL fields only
    updates = []
    params = []
    for col in ("title", "doi", "authors", "year", "volume", "pages"):
        if meta.get(col):
            updates.append(f"{col} = COALESCE({col}, ?)")
            params.append(meta[col])
    if updates:
        params.append(article_row_id)
        cur.execute(
            f"UPDATE pensoft_articles SET {', '.join(updates)} WHERE id=?",
            params
        )


# ---------------------------------------------------------------------------
# Phase 2 — XML Download
# ---------------------------------------------------------------------------

def download_xml(journal_key, cur, dry_run, sleep_sec, progress=None):
    """
    Download TaxPub XML for ichneumonid articles that haven't been cached yet.
    Returns count of downloaded articles.
    """
    cur.execute(
        "SELECT id, pensoft_id, title FROM pensoft_articles "
        "WHERE journal=? AND has_ichneumonidae=1 AND xml_cached=0",
        (journal_key,)
    )
    articles = cur.fetchall()
    if not articles:
        return 0

    host = JOURNALS[journal_key]["host"]
    cache_dir = CACHE_DIR / journal_key
    if not dry_run:
        cache_dir.mkdir(parents=True, exist_ok=True)

    downloaded = 0
    for row_id, pensoft_id, title in articles:
        pid_key = f"dl_{journal_key}_{pensoft_id}"
        if progress is not None and pid_key in progress:
            continue

        url = f"https://{host}/article/{pensoft_id}/download/xml/"
        tag = "[DRY] " if dry_run else ""
        print(f"    {tag}Downloading {pensoft_id}: {(title or '')[:60]}...")

        if dry_run:
            downloaded += 1
            continue

        xml_data = _fetch(url, sleep_sec=sleep_sec)
        time.sleep(sleep_sec)

        if xml_data and _is_valid_article_xml(xml_data):
            out_path = cache_dir / f"{pensoft_id}.xml"
            out_path.write_bytes(xml_data)
            cur.execute(
                "UPDATE pensoft_articles SET xml_cached=1 WHERE id=?",
                (row_id,)
            )
            downloaded += 1
            print(f"      Saved ({len(xml_data)} bytes)")
            # Fill metadata and create source record
            _fill_article_metadata_from_xml(cur, row_id, out_path)
            ensure_article_source(cur, row_id)
        elif xml_data:
            print(f"      Invalid XML payload, skipping cache update")
        else:
            print(f"      FAILED to download")

        if progress is not None:
            progress[pid_key] = time.time()
            save_progress(progress)

    return downloaded


# ---------------------------------------------------------------------------
# Phase 3 — Key Extraction
# ---------------------------------------------------------------------------

def extract_article_metadata(root):
    """Extract metadata from TaxPub XML <front>/<article-meta>."""
    meta = {}

    # Try TaxPub namespace first, then plain
    am = root.find(".//article-meta")
    if am is None:
        am = root.find(".//{http://www.plazi.org/taxpub}article-meta")
    if am is None:
        return meta

    # Title
    tg = am.find(".//article-title")
    if tg is not None:
        meta["title"] = "".join(tg.itertext()).strip()

    # DOI
    for aid in am.findall(".//article-id"):
        if aid.get("pub-id-type") == "doi":
            meta["doi"] = (aid.text or "").strip()

    # Authors
    authors = []
    for contrib in am.findall(".//contrib[@contrib-type='author']"):
        surname = contrib.findtext(".//surname", "").strip()
        given = contrib.findtext(".//given-names", "").strip()
        if surname:
            authors.append(f"{surname}, {given}" if given else surname)
    if authors:
        meta["authors"] = "; ".join(authors)

    # Year
    for date_el in am.findall(".//pub-date"):
        year_el = date_el.find("year")
        if year_el is not None and year_el.text:
            try:
                meta["year"] = int(year_el.text.strip())
            except ValueError:
                pass
            break

    # Volume, pages
    vol = am.findtext(".//volume", "").strip()
    if vol:
        meta["volume"] = vol
    fpage = am.findtext(".//fpage", "").strip()
    lpage = am.findtext(".//lpage", "").strip()
    if fpage:
        meta["pages"] = f"{fpage}-{lpage}" if lpage else fpage

    return meta


def parse_key_title(title_text):
    """
    Parse a key title to extract key_type, scope taxon, and region.

    Examples:
        "Key to Taiwanese species of Alexeter Förster, 1869"
        → key_type='species', scope_taxon='Alexeter', region='Taiwanese'

        "Key to the Western Palearctic genera of Pimplinae"
        → key_type='genera', scope_taxon='Pimplinae', region='Western Palearctic'
    """
    info = {"key_type": None, "scope_taxon": None, "region": None}
    if not title_text:
        return info

    t = title_text.strip()

    # Detect key_type
    t_lower = t.lower()
    if "species" in t_lower or "females" in t_lower or "males" in t_lower:
        info["key_type"] = "species"
    elif "genera" in t_lower or "genus" in t_lower:
        info["key_type"] = "genera"
    elif "subfamil" in t_lower:
        info["key_type"] = "subfamilies"
    elif "tribe" in t_lower:
        info["key_type"] = "tribes"
    else:
        info["key_type"] = "species"  # default

    # Extract scope taxon — look for capitalized genus/subfamily name
    # Pattern: "of <Taxon>" or "of the <Taxon>"
    m = re.search(r'\bof\s+(?:the\s+)?(?:\w+\s+)*?([A-Z][a-z]+(?:inae|ini)?)\b', t)
    if m:
        info["scope_taxon"] = m.group(1)

    # Extract region — common patterns
    region_patterns = [
        r'\b(Taiwanese|Chinese|Japanese|Korean|European|American|African|'
        r'Australian|Neotropical|Palearctic|Nearctic|Oriental|Afrotropical|'
        r'Western Palearctic|Eastern Palearctic|South American|North American|'
        r'Central American|[A-Z][a-z]+ean)\b',
        r'\bfrom\s+([\w\s]+?)(?:\s+(?:species|genera|key))',
    ]
    for pat in region_patterns:
        rm = re.search(pat, t)
        if rm:
            info["region"] = rm.group(1).strip()
            break

    return info


def _cell_text(td):
    """Extract clean text from a table cell element."""
    if td is None:
        return ""
    return re.sub(r'\s+', ' ', " ".join(td.itertext())).strip()


def _extract_figure_refs(td):
    """Extract figure references from a table cell."""
    if td is None:
        return []
    refs = []
    for xref in td.findall(".//xref[@ref-type='fig']"):
        rid = xref.get("rid", "")
        text = "".join(xref.itertext()).strip()
        if rid or text:
            refs.append(rid or text)
    return refs


def _normalize_couplet_token(token):
    """
    Convert a couplet label/reference token to a stable integer.

    Plain numeric labels keep their integer value. Suffixed labels such as
    "34a" or "34’" are mapped to synthetic integers so they remain distinct
    from the base couplet while still round-tripping across lead/result refs.
    """
    if not token:
        return None

    compact = re.sub(r'\s+', '', token.strip())
    m = re.fullmatch(r'(\d+)([a-z]|[\'’]+)?', compact, flags=re.IGNORECASE)
    if not m:
        return None

    base = int(m.group(1))
    suffix = m.group(2)
    if not suffix:
        return base

    if re.fullmatch(r'[a-z]', suffix, flags=re.IGNORECASE):
        suffix_code = ord(suffix.lower()) - ord('a') + 1
    else:
        suffix_code = len(suffix.replace("'", "’"))

    return base * 100 + suffix_code


def _parse_couplet_reference(text):
    """Parse a result-cell couplet reference, including suffixed labels."""
    text = text.strip()
    if not text:
        return None

    compact = re.sub(r'\s+', '', text)
    normalized = _normalize_couplet_token(compact)
    if normalized is not None:
        return normalized

    m = re.search(r'(\d+(?:[a-z]|[\'’]+)?)\s*$', compact, flags=re.IGNORECASE)
    if m:
        token = m.group(1)
        before = compact[:m.start()].rstrip('.')
        if before.lower() in ('', 'goto', 'see'):
            return _normalize_couplet_token(token)

    m = re.search(r'[.…]\s*(\d+(?:[a-z]|[\'’]+)?)\s*$', text, flags=re.IGNORECASE)
    if m:
        return _normalize_couplet_token(m.group(1))

    return None


def _dedupe_lead_labels(couplets):
    """
    Ensure (couplet_number, lead_label) is unique within a parsed key.

    Some keys are not strictly dichotomous and may contain multiple anonymous
    dash leads under the same couplet number. Preserve the first label and add
    numeric suffixes to later duplicates so they remain distinct in storage.
    """
    seen = {}
    for couplet in couplets:
        key = (couplet["couplet_number"], couplet["lead_label"])
        count = seen.get(key, 0)
        if count and couplet["lead_label"] in ("", "–", "-", "—"):
            base_label = couplet["lead_label"] or "lead"
            couplet["lead_label"] = f"{base_label}{count + 1}"
        seen[key] = count + 1


def parse_result_cell(text):
    """
    Parse the result column of a key couplet.
    Returns (result_type, result_couplet, result_taxon_name).
    """
    text = text.strip()
    if not text:
        return "couplet", None, None

    couplet_ref = _parse_couplet_reference(text)
    if couplet_ref is not None:
        return "couplet", couplet_ref, None

    # Otherwise it's a terminal taxon
    # Clean up: remove trailing author/year, figure refs
    taxon = re.sub(r'\s*\(?(Figs?\.\s*\d+.*?)\)?$', '', text, flags=re.IGNORECASE)
    taxon = re.sub(r'\s+$', '', taxon)

    return "taxon", None, taxon


_QUALIFIER_RE = re.compile(
    r'^(?:key\s+to\s+)?(?:the\s+)?'
    r'(females?|males?|\u2640+|\u2642+)'
    r'(?:\s+only)?[.:\s]*$', re.I)


def _canon_qualifier(token):
    """Map a matched sex qualifier onto 'Females' or 'Males'."""
    token = token.lower()
    if token.startswith("f") or "\u2640" in token:
        return "Females"
    if token.startswith("m") or "\u2642" in token:
        return "Males"
    return None


def _preceding_qualifier(tw, parent_map):
    """Return 'Females'/'Males' if a bare sex qualifier precedes a key table.

    Pensoft papers routinely run a female key and a male key back to back under
    one section heading, marking each only with a short paragraph -- "Females."
    or a bare "\u2640\u2640". That marker is the sole thing distinguishing the two
    keys, so without it both inherit the same title and the second is silently
    dropped by UNIQUE(source_id, title).

    Scans backwards over the intervening prose but stops at the previous
    table-wrap or the section title, so a qualifier is never stolen from the
    key above.
    """
    parent = parent_map.get(tw)
    if parent is None:
        return None
    children = list(parent)
    try:
        idx = children.index(tw)
    except ValueError:
        return None

    for prev in reversed(children[:idx]):
        if prev.tag in ("table-wrap", "title", "sec"):
            return None  # hit the previous key or the heading — go no further
        text = " ".join("".join(prev.itertext()).split())
        if not text or len(text) > 30:
            continue  # explanatory note between the marker and the table
        m = _QUALIFIER_RE.match(text)
        if m:
            return _canon_qualifier(m.group(1))
    return None


def extract_keys_from_xml(xml_path):
    """
    Parse a TaxPub XML file and extract identification keys.
    Returns (keys, rid_to_label) where keys is a list of dicts
    {title, key_type, scope_taxon, region, couplets: [...]}
    and rid_to_label maps fig element ids (e.g. "F2") to their
    label text (e.g. "Figures 5-9").
    """
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError as e:
        print(f"    XML parse error: {e}")
        return [], {}

    root = tree.getroot()
    keys = []

    # Build mapping from <fig id="F2"> -> label text "Figures 5-9."
    rid_to_label = {}
    for fig in root.iter("fig"):
        fig_id = fig.get("id", "")
        if not fig_id:
            continue
        label_el = fig.find("label")
        if label_el is not None:
            label_text = "".join(label_el.itertext()).strip().rstrip(".")
            if label_text:
                rid_to_label[fig_id] = label_text

    parent_map = {c: p for p in tree.iter() for c in p}

    # Find key tables: <table-wrap content-type="key">
    for tw in root.iter("table-wrap"):
        content_type = tw.get("content-type", "")
        if content_type != "key":
            continue

        # Get key title from <caption>/<title>, <label>, or ancestor <sec>/<title>
        key_title = ""
        label_el = tw.find("label")
        caption_title = tw.find("caption/title")
        if caption_title is not None:
            key_title = "".join(caption_title.itertext()).strip()
        elif label_el is not None:
            key_title = "".join(label_el.itertext()).strip()

        # Generic titles that don't describe the key's content
        _GENERIC_TITLES = {"table", "taxonomic section", "taxonomy", "systematics",
                           "key", "identification key", "results"}

        # Older ZooKeys XML (2010-11) gives the key no caption: its heading is a
        # loose <title> a sibling or two before the table, inside a treatment
        # section, so the <sec> walk below lands on the enclosing "Descriptions".
        # Take the nearest preceding title in the same parent, but only when it
        # names a key -- any other heading there belongs to the prose above.
        if not key_title or key_title.lower().rstrip('.') in _GENERIC_TITLES:
            parent = parent_map.get(tw)
            if parent is not None:
                siblings = list(parent)
                for prev in reversed(siblings[:siblings.index(tw)]):
                    if prev.tag.rsplit("}", 1)[-1] != "title":
                        continue
                    candidate = "".join(prev.itertext()).strip().rstrip(".")
                    if re.match(r"key\b", candidate, re.I):
                        key_title = candidate
                    break

        # If title is missing or generic, walk ancestor <sec> elements
        # (closest first) for a more descriptive title
        if not key_title or key_title.lower().rstrip('.') in _GENERIC_TITLES:
            node = parent_map.get(tw)
            while node is not None:
                if node.tag == "sec":
                    sec_title = node.find("title")
                    if sec_title is not None:
                        candidate = "".join(sec_title.itertext()).strip()
                        if candidate.lower().rstrip('.') not in _GENERIC_TITLES:
                            key_title = candidate
                            break
                node = parent_map.get(node)

        # Strip BOM and whitespace
        key_title = key_title.lstrip("\ufeff").strip()

        # If still no useful title, use the article title
        if not key_title:
            article_title_el = root.find(".//article-meta//article-title")
            if article_title_el is not None:
                key_title = "".join(article_title_el.itertext()).strip()
                key_title = key_title.lstrip("\ufeff").strip()

        # A paper often runs a female key and a male key back to back under one
        # section heading, the sex given only in a short <p> before each table.
        # Without it both inherit the same title and UNIQUE(source_id, title)
        # silently drops the second key.
        qualifier = _preceding_qualifier(tw, parent_map)
        if qualifier and qualifier.lower() not in key_title.lower():
            key_title = f"{key_title} \u2014 {qualifier}"

        # Parse key title for metadata
        title_info = parse_key_title(key_title)

        # Parse the table rows
        couplets = []
        sort_order = 0
        pending_fig_refs = []
        last_numbered_couplet = None
        for table in tw.iter("table"):
            for tr in table.findall(".//tr"):
                cells = tr.findall("td")
                if len(cells) < 2:
                    continue

                if len(cells) >= 3:
                    # Standard 3-column: couplet_number | character | result
                    label = _cell_text(cells[0])
                    character = _cell_text(cells[1])
                    result_text = _cell_text(cells[2])
                    fig_refs = _extract_figure_refs(cells[1]) + _extract_figure_refs(cells[2])
                elif len(cells) == 2:
                    # 2-column: could be (label+character | result) or (character | result)
                    first = _cell_text(cells[0])
                    second = _cell_text(cells[1])
                    # If first cell starts with a number, split label from character
                    m = re.match(r'^(\d+[a-z]?)\s+(.+)', first)
                    if m:
                        label = m.group(1)
                        character = m.group(2)
                    else:
                        label = first if re.match(r'^\d+|^[–\-]$', first.strip()) else ""
                        character = first if not label else ""
                    result_text = second
                    fig_refs = _extract_figure_refs(cells[0]) + _extract_figure_refs(cells[1])

                # Clean up label
                label = label.strip().rstrip(".")
                result_text = result_text.strip()

                # Some Pensoft keys interleave figure-only rows between the two leads
                # of a couplet. Keep those refs and attach them to the next real lead.
                is_figure_url = bool(re.fullmatch(r'https?://\S+/fig/\d+', character))
                if not label and not result_text and (fig_refs or is_figure_url):
                    pending_fig_refs.extend(fig_refs or [character])
                    continue

                if not label and not character:
                    continue

                # Determine couplet number from label
                couplet_num = None
                couplet_num = _normalize_couplet_token(label)
                if couplet_num is not None:
                    last_numbered_couplet = couplet_num

                # If label is just "–" or "-", it's the second lead of the previous couplet
                if label in ("–", "-", "—"):
                    couplet_num = last_numbered_couplet

                result_type, result_couplet, result_taxon = parse_result_cell(result_text)
                combined_fig_refs = pending_fig_refs + fig_refs
                pending_fig_refs = []

                couplets.append({
                    "couplet_number": couplet_num,
                    "lead_label": label,
                    "character_text": character,
                    "result_type": result_type,
                    "result_couplet": result_couplet,
                    "result_taxon_name": result_taxon,
                    "figure_refs": combined_fig_refs if combined_fig_refs else None,
                    "sort_order": sort_order,
                })
                sort_order += 1

        if couplets:
            _dedupe_lead_labels(couplets)
            keys.append({
                "title": key_title,
                "key_type": title_info["key_type"],
                "scope_taxon": title_info["scope_taxon"],
                "region": title_info["region"],
                "couplets": couplets,
            })

    return keys, rid_to_label


def get_or_create_source_from_doi(cur, doi, meta, dry_run):
    """Create or find a source record for an article by DOI."""
    if not doi:
        return None

    # Check if source with this DOI already exists
    cur.execute("SELECT id FROM sources WHERE doi=?", (doi,))
    row = cur.fetchone()
    if row:
        return row[0]

    if dry_run:
        return -1

    # Build citation key
    first_author = (meta.get("authors") or "Unknown").split(",")[0].split(";")[0].strip()
    year = meta.get("year") or "?"
    citation_key = f"{first_author}_{year}".replace(" ", "_")[:80]

    # Ensure unique
    cur.execute("SELECT id FROM sources WHERE citation_key=?", (citation_key,))
    if cur.fetchone():
        citation_key = f"{citation_key}_{doi.split('/')[-1]}"[:80]

    cur.execute(
        "INSERT OR IGNORE INTO sources (citation_key, authors, year, title, doi) "
        "VALUES (?, ?, ?, ?, ?)",
        (citation_key, meta.get("authors"), meta.get("year"),
         meta.get("title"), doi)
    )
    cur.execute("SELECT id FROM sources WHERE doi=?", (doi,))
    row = cur.fetchone()
    return row[0] if row else None


def resolve_key_scope(cur, scope_taxon, key_type):
    """
    Try to match a key's scope taxon to the database.
    Returns (scope_rank, subfamily_id, tribe_id, genus_id).
    """
    if not scope_taxon:
        return None, None, None, None

    name = scope_taxon.strip()

    # Check if it's a subfamily name (ends in -inae)
    if name.upper().endswith("INAE") or name.endswith("inae"):
        cur.execute("SELECT id FROM subfamilies WHERE UPPER(name)=UPPER(?)", (name,))
        row = cur.fetchone()
        if row:
            return "subfamily", row[0], None, None

    # Check tribes (ends in -ini)
    if name.upper().endswith("INI") or name.endswith("ini"):
        cur.execute("SELECT id FROM tribes WHERE UPPER(name)=UPPER(?)", (name,))
        row = cur.fetchone()
        if row:
            return "tribe", None, row[0], None

    # Check genera
    cur.execute("SELECT id FROM genera WHERE name=?", (name,))
    row = cur.fetchone()
    if row:
        return "genus", None, None, row[0]

    return None, None, None, None


def _ensure_figures_extracted(cur, row_id, pensoft_id, journal_key, xml_path):
    """
    Ensure pensoft_figures are populated for this article with CDN URLs.
    Extracts labels/captions from the XML if not already done, then fetches
    CDN URLs from the article HTML's JSON-LD metadata.
    """
    # Check if figures already exist WITH urls (not just extracted from XML)
    existing_with_url = cur.execute(
        "SELECT COUNT(*) FROM pensoft_figures "
        "WHERE pensoft_article_id=? AND image_url IS NOT NULL AND image_url != ''",
        (row_id,)
    ).fetchone()[0]
    if existing_with_url > 0:
        return  # Already have figures with URLs, nothing to do

    existing_total = cur.execute(
        "SELECT COUNT(*) FROM pensoft_figures WHERE pensoft_article_id=?", (row_id,)
    ).fetchone()[0]

    # Step 1: Extract figure labels/captions from XML if not already done
    if existing_total == 0:
        try:
            tree = ET.parse(xml_path)
        except ET.ParseError:
            return

        root = tree.getroot()

        seen_labels = set()
        xml_captions = []
        fig_count = 0
        for fig in root.iter("fig"):
            label_el = fig.find("label")
            label = "".join(label_el.itertext()).strip() if label_el is not None else None
            caption_el = fig.find("caption")
            caption = None
            if caption_el is not None:
                caption = re.sub(r'\s+', ' ', " ".join(caption_el.itertext())).strip()
            if not label and not caption:
                continue
            norm_label = _normalize_fig_label_for_match(label or "")
            if norm_label in seen_labels:
                continue
            seen_labels.add(norm_label)
            xml_captions.append(caption)

        article_genus_hints = _get_article_genus_hints(cur, row_id, captions=xml_captions)

        for fig in root.iter("fig"):
            label_el = fig.find("label")
            label = "".join(label_el.itertext()).strip() if label_el is not None else None
            caption_el = fig.find("caption")
            caption = None
            if caption_el is not None:
                caption = re.sub(r'\s+', ' ', " ".join(caption_el.itertext())).strip()
            if not label and not caption:
                continue
            norm_label = _normalize_fig_label_for_match(label or "")
            if norm_label not in seen_labels:
                continue
            seen_labels.remove(norm_label)

            linked_species_id, linked_genus_id = _link_figure_caption(
                cur, row_id, caption, article_genus_hints=article_genus_hints
            )

            cur.execute(
                "INSERT INTO pensoft_figures "
                "(pensoft_article_id, figure_label, caption, image_url, "
                " linked_species_id, linked_genus_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (row_id, label, caption, None, linked_species_id, linked_genus_id)
            )
            fig_count += 1

        if fig_count > 0:
            cur.execute("UPDATE pensoft_articles SET has_figures=1 WHERE id=?", (row_id,))
            print(f"      Extracted {fig_count} figure records from XML")
        else:
            return  # No figures in XML

    # Step 2: Fetch CDN URLs from HTML JSON-LD and update the rows
    label_url_map = _fetch_figure_url_map(journal_key, pensoft_id)
    if not label_url_map:
        return

    rows = cur.execute(
        "SELECT id, figure_label FROM pensoft_figures "
        "WHERE pensoft_article_id=? AND (image_url IS NULL OR image_url = '')",
        (row_id,)
    ).fetchall()

    updated = 0
    for fig_id, fig_label in rows:
        norm = _normalize_fig_label_for_match(fig_label or "")
        url = label_url_map.get(norm)
        # Skip broken URLs (e.g. "binary.pensoft.net/fig/" with no numeric ID)
        if url and re.search(r'/fig/\d+', url):
            cur.execute(
                "UPDATE pensoft_figures SET image_url=? WHERE id=?",
                (url, fig_id)
            )
            updated += 1

    if updated:
        print(f"      Resolved {updated}/{len(rows)} figure CDN URLs")


def _normalize_fig_label_for_match(label):
    """Normalize a figure label for matching against pensoft_figures.figure_label.
    Strips trailing period, normalizes dashes, collapses whitespace, lowercases."""
    s = label.strip().rstrip(".")
    s = re.sub(r'[–—]', '-', s)
    s = re.sub(r'\s+', ' ', s).strip().lower()
    return s


FIGURE_EPITHET_EXCLUSIONS = {
    'the', 'and', 'for', 'with', 'from', 'type', 'view',
    'lateral', 'dorsal', 'ventral', 'anterior', 'posterior',
    'habitus', 'head', 'wing', 'body', 'female', 'male',
    'holotype', 'paratype', 'specimen', 'species'
}

FULL_TAXON_RE = re.compile(r'\b([A-Z][a-z]+)\s+([a-z]{3,})\b')
ABBREV_TAXON_RE = re.compile(r'\b([A-Z])\.\s*([a-z]{3,})\b')
GENUS_ONLY_RE = re.compile(r'\b([A-Z][a-z]{2,})\b')


def _get_article_genus_hints(cur, article_row_id, captions=None):
    """Collect conservative genus candidates for one article."""
    hints = set()

    if captions:
        for caption in captions:
            if not caption:
                continue
            for g_name, ep in FULL_TAXON_RE.findall(caption):
                if ep.lower() in FIGURE_EPITHET_EXCLUSIONS:
                    continue
                cur.execute("SELECT id FROM genera WHERE name=?", (g_name,))
                if cur.fetchone():
                    hints.add(g_name)

    cur.execute("""
        SELECT DISTINCT genus_name
        FROM pensoft_treatments
        WHERE pensoft_article_id=? AND genus_name IS NOT NULL AND genus_name != ''
    """, (article_row_id,))
    for (g_name,) in cur.fetchall():
        cur.execute("SELECT id FROM genera WHERE name=?", (g_name,))
        if cur.fetchone():
            hints.add(g_name)

    cur.execute("""
        SELECT DISTINCT g.name
        FROM pensoft_figures pf
        LEFT JOIN species s ON pf.linked_species_id = s.id
        LEFT JOIN genera g ON COALESCE(pf.linked_genus_id, s.genus_id) = g.id
        WHERE pf.pensoft_article_id=? AND g.name IS NOT NULL
    """, (article_row_id,))
    for (g_name,) in cur.fetchall():
        if g_name:
            hints.add(g_name)

    return sorted(hints)


def _link_figure_caption(cur, article_row_id, caption, article_genus_hints=None):
    """Link a figure caption to a species or genus conservatively.

    A caption that opens with a species is about that species, even when a
    second one shares the plate. One that opens with a character and cites
    several species as examples ("Shape of the antennal carina. a narrow
    (D. blanda) b ... (D. bicoloripes)") is a comparative plate, not a picture
    of the first species named: it links to their shared genus, or to nothing
    when they span genera.
    """
    if not caption:
        return None, None

    def valid_species(g_name, ep):
        cur.execute(
            "SELECT s.id, s.genus_id FROM species s JOIN genera g ON s.genus_id = g.id "
            "WHERE g.name=? AND s.epithet=? AND s.status='valid'",
            (g_name, ep)
        )
        return cur.fetchone()

    found = {}           # species_id -> genus_id
    leading = None       # (position, species_id) of the earliest species named
    first_genus = None   # first full-name genus that exists, for the fallback

    def note(m, sp_row):
        nonlocal leading
        found.setdefault(sp_row[0], sp_row[1])
        if leading is None or m.start() < leading[0]:
            leading = (m.start(), sp_row[0])

    for m in FULL_TAXON_RE.finditer(caption):
        g_name, ep = m.group(1), m.group(2).lower()
        if ep in FIGURE_EPITHET_EXCLUSIONS:
            continue
        sp_row = valid_species(g_name, ep)
        if sp_row:
            note(m, sp_row)
            continue
        if first_genus is None:
            cur.execute("SELECT id FROM genera WHERE name=?", (g_name,))
            g_row = cur.fetchone()
            if g_row:
                first_genus = g_row[0]

    genus_hints = article_genus_hints
    if genus_hints is None:
        genus_hints = _get_article_genus_hints(cur, article_row_id)

    for m in ABBREV_TAXON_RE.finditer(caption):
        initial, ep = m.group(1), m.group(2).lower()
        if ep in FIGURE_EPITHET_EXCLUSIONS:
            continue
        candidates = [g for g in genus_hints if g.startswith(initial)]
        if len(candidates) != 1:
            continue
        sp_row = valid_species(candidates[0], ep)
        if sp_row:
            note(m, sp_row)

    if len(found) == 1:
        return next(iter(found)), None
    # Only figure numbers or punctuation before the first species: it leads.
    if found and not re.sub(r'[\d\s.,:;()–—-]', '', caption[:leading[0]]):
        return leading[1], None
    if found:
        genera = set(found.values())
        return (None, genera.pop()) if len(genera) == 1 else (None, None)

    if first_genus is not None:
        return None, first_genus

    for g_name in GENUS_ONLY_RE.findall(caption):
        cur.execute("SELECT id FROM genera WHERE name=?", (g_name,))
        g_row = cur.fetchone()
        if g_row:
            return None, g_row[0]

    return None, None


def _resolve_figure_rids(cur, article_row_id, rid_to_label):
    """
    Build a mapping from fig element rid (e.g. "F2") to image_url
    by joining through the XML label (e.g. "Figures 5-9") and the
    pensoft_figures table.
    Returns dict {rid: url} for rids that resolve to a URL.
    """
    if not rid_to_label:
        return {}

    # Load figure labels and URLs from DB for this article
    rows = cur.execute(
        "SELECT figure_label, image_url FROM pensoft_figures "
        "WHERE pensoft_article_id=? AND image_url IS NOT NULL AND image_url != ''",
        (article_row_id,)
    ).fetchall()

    # Build normalized label -> URL mapping
    label_to_url = {}
    for fig_label, image_url in rows:
        if fig_label and image_url:
            norm = _normalize_fig_label_for_match(fig_label)
            label_to_url[norm] = image_url

    # Map rid -> label -> URL
    rid_to_url = {}
    for rid, label in rid_to_label.items():
        norm_label = _normalize_fig_label_for_match(label)
        url = label_to_url.get(norm_label)
        if url:
            rid_to_url[rid] = url

    return rid_to_url


def _resolve_refs_list(fig_refs, rid_to_url):
    """
    Given a list of figure ref rids (e.g. ["F2", "F7"]) and a rid->url mapping,
    return a list with rids replaced by URLs where possible.
    Deduplicates consecutive identical URLs.
    """
    if not fig_refs:
        return None
    resolved = []
    for ref in fig_refs:
        url = rid_to_url.get(ref)
        resolved.append(url if url else ref)
    # Deduplicate consecutive identical values
    deduped = [resolved[0]] if resolved else []
    for v in resolved[1:]:
        if v != deduped[-1]:
            deduped.append(v)
    return deduped if deduped else None


def _extract_keys_for_article(journal_key, cur, dry_run, row_id, pensoft_id):
    """
    Extract keys from a single article's cached XML.
    Returns (keys_found, couplets_found).
    """
    cache_dir = CACHE_DIR / journal_key
    xml_path = cache_dir / f"{pensoft_id}.xml"
    if not xml_path.exists():
        if not dry_run:
            cur.execute("UPDATE pensoft_articles SET xml_cached=0 WHERE id=?", (row_id,))
        return 0, 0

    article_title = cur.execute(
        "SELECT title FROM pensoft_articles WHERE id=?", (row_id,)
    ).fetchone()[0]

    print(f"    Parsing {pensoft_id}: {(article_title or '')[:60]}...")

    # Extract article metadata from XML
    try:
        tree = ET.parse(xml_path)
        meta = extract_article_metadata(tree.getroot())
    except ET.ParseError:
        print(f"      XML parse error, skipping.")
        if not dry_run:
            cur.execute("UPDATE pensoft_articles SET xml_cached=0 WHERE id=?", (row_id,))
        return 0, 0

    keys, rid_to_label = extract_keys_from_xml(xml_path)
    if not keys:
        print(f"      No keys found.")
        if not dry_run:
            cur.execute("UPDATE pensoft_articles SET has_keys=-1 WHERE id=?", (row_id,))
        return 0, 0

    # Ensure figures are extracted for this article (needed for URL resolution)
    if not dry_run:
        _ensure_figures_extracted(cur, row_id, pensoft_id, journal_key, xml_path)

    # Build rid -> image_url mapping via rid_to_label + pensoft_figures
    rid_to_url = _resolve_figure_rids(cur, row_id, rid_to_label)

    # Update article metadata in DB
    doi = meta.get("doi")
    if not dry_run and meta:
        cur.execute(
            "UPDATE pensoft_articles SET doi=?, authors=?, year=?, volume=?, pages=? "
            "WHERE id=?",
            (doi, meta.get("authors"), meta.get("year"),
             meta.get("volume"), meta.get("pages"), row_id)
        )

    # Get or create source
    source_id = get_or_create_source_from_doi(cur, doi, meta, dry_run)

    total_keys = 0
    total_couplets = 0

    for key_data in keys:
        tag = "[DRY] " if dry_run else ""
        print(f"      {tag}Key: {key_data['title'][:70]} "
              f"({len(key_data['couplets'])} leads)")

        # Resolve scope
        scope_rank, sf_id, tribe_id, genus_id = resolve_key_scope(
            cur, key_data["scope_taxon"], key_data["key_type"]
        )

        num_couplets = len(set(
            c["couplet_number"] for c in key_data["couplets"]
            if c["couplet_number"] is not None
        ))

        if not dry_run:
            # Insert key
            cur.execute(
                "INSERT OR IGNORE INTO identification_keys "
                "(source_id, pensoft_article_id, title, key_type, "
                " scope_rank, scope_subfamily_id, scope_tribe_id, scope_genus_id, "
                " scope_region, num_couplets) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source_id, row_id, key_data["title"], key_data["key_type"],
                 scope_rank, sf_id, tribe_id, genus_id,
                 key_data["region"], num_couplets)
            )
            # cur.lastrowid is NOT reset when INSERT OR IGNORE ignores a row —
            # it keeps the previous statement's rowid (often a key_couplets id),
            # which then blows up the couplet FK. Always look the row up.
            cur.execute(
                "SELECT id FROM identification_keys WHERE source_id IS ? AND title=?",
                (source_id, key_data["title"])
            )
            row = cur.fetchone()
            if not row:
                print(f"        WARNING: could not resolve key id for "
                      f"{key_data['title'][:50]!r}, skipping couplets.")
                continue
            key_id = row[0]

            # Delete existing couplets for this key to avoid duplicates
            cur.execute("DELETE FROM key_couplets WHERE key_id = ?", (key_id,))

            # Insert couplets with resolved figure URLs
            for c in key_data["couplets"]:
                resolved_refs = _resolve_refs_list(c["figure_refs"], rid_to_url)
                couplet_num = c["couplet_number"] if c["couplet_number"] is not None else 0
                cur.execute(
                    "INSERT INTO key_couplets "
                    "(key_id, couplet_number, lead_label, character_text, "
                    " result_type, result_couplet, result_taxon_name, "
                    " figure_refs, sort_order) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (key_id, couplet_num, c["lead_label"],
                     c["character_text"], c["result_type"],
                     c["result_couplet"], c["result_taxon_name"],
                     json.dumps(resolved_refs) if resolved_refs else None,
                     c["sort_order"])
                )

        total_keys += 1
        total_couplets += len(key_data["couplets"])

    # Mark article as processed
    if not dry_run:
        cur.execute("UPDATE pensoft_articles SET has_keys=1 WHERE id=?", (row_id,))

    return total_keys, total_couplets


def extract_and_store_keys(journal_key, cur, dry_run, progress=None):
    """
    Phase 3: Parse cached XML files and store extracted keys.
    Returns (keys_found, couplets_found).
    """
    cur.execute(
        "SELECT id, pensoft_id FROM pensoft_articles "
        "WHERE journal=? AND has_ichneumonidae=1 AND xml_cached=1 AND has_keys=0",
        (journal_key,)
    )
    articles = cur.fetchall()
    if not articles:
        return 0, 0

    total_keys = 0
    total_couplets = 0

    for row_id, pensoft_id in articles:
        pid_key = f"ext_{journal_key}_{pensoft_id}"
        if progress is not None and pid_key in progress:
            continue

        keys, couplets = _extract_keys_for_article(
            journal_key, cur, dry_run, row_id, pensoft_id
        )
        total_keys += keys
        total_couplets += couplets

        if progress is not None:
            progress[pid_key] = time.time()
            save_progress(progress)

    return total_keys, total_couplets


# ---------------------------------------------------------------------------
# Phase 4 — Taxon Matching
# ---------------------------------------------------------------------------

def match_taxa(cur, dry_run):
    """
    For couplets with result_type='taxon' and no linked ID,
    attempt to match the verbatim taxon name to genera/species in the DB.
    Returns (matched, unmatched).
    """
    cur.execute(
        "SELECT id, result_taxon_name FROM key_couplets "
        "WHERE result_type='taxon' "
        "  AND result_taxon_name IS NOT NULL "
        "  AND result_species_id IS NULL "
        "  AND result_genus_id IS NULL"
    )
    couplets = cur.fetchall()
    if not couplets:
        return 0, 0

    matched = 0
    unmatched = 0

    # Build a lookup of key_id -> list of candidate genus names for expanding
    # abbreviated genus initials (e.g. "N." -> "Netelia")
    key_scope_genera = {}  # key_id -> [genus_name, ...]

    cur.execute("""
        SELECT k.id, g.name FROM identification_keys k
        JOIN genera g ON k.scope_genus_id = g.id
        WHERE k.scope_genus_id IS NOT NULL
    """)
    for kid, gname in cur.fetchall():
        key_scope_genera[kid] = [gname]

    # Infer genera from key title or article treatments for keys without scope_genus_id
    cur.execute("""
        SELECT k.id, k.title, k.pensoft_article_id
        FROM identification_keys k
        WHERE k.scope_genus_id IS NULL
    """)
    for key_id, title, article_id in cur.fetchall():
        if key_id in key_scope_genera:
            continue
        candidates = []
        if title:
            title_clean = title.strip('\ufeff').strip()
            # Extract all capitalized genus-like words from title
            for word in re.findall(r'\b([A-Z][a-z]{2,})\b', title_clean):
                # Check if it's a known subgenus -> get parent genus
                cur.execute(
                    "SELECT name FROM genera WHERE subgenus=? LIMIT 1", (word,))
                row = cur.fetchone()
                if row and row[0] not in candidates:
                    candidates.append(row[0])
                else:
                    cur.execute(
                        "SELECT name FROM genera WHERE name=? AND subgenus IS NULL LIMIT 1",
                        (word,))
                    row = cur.fetchone()
                    if row and row[0] not in candidates:
                        candidates.append(row[0])
        # Fallback: infer from the article's treatments
        if not candidates and article_id:
            cur.execute("""
                SELECT DISTINCT genus_name FROM pensoft_treatments
                WHERE pensoft_article_id = ? AND genus_name IS NOT NULL
            """, (article_id,))
            for row in cur.fetchall():
                if row[0] not in candidates:
                    candidates.append(row[0])
        if candidates:
            key_scope_genera[key_id] = candidates

    for couplet_id, taxon_name in couplets:
        name = taxon_name.strip()
        # Drop a leading species number: "2. S. brykella Roman", "16 . S. tripartita"
        name = re.sub(r'^\d+\s*\.\s*', '', name)
        # Remove "sp. nov.", "sp. n.", "spec. nov.", "comb. nov." suffixes
        name = re.sub(r',?\s+(?:sp\.?\s*n(?:ov)?\.?|spec\.\s*nov\.?|comb\.\s*n(?:ov)?\.?)\s*$',
                       '', name, flags=re.IGNORECASE).strip()
        # Remove author/year citations  e.g. "Kaur & Jonathan, 1979"
        name = re.sub(r',?\s+[A-Z][\w&\s,éü]*,?\s*\d{4}\s*$', '', name).strip()
        # Remove trailing punctuation
        name = name.rstrip(".,;:")
        # Strip parenthetical subgenus: "N. (Paro.) guptai" -> "N. guptai"
        name = re.sub(r'\s*\([^)]*\)\s*', ' ', name).strip()

        parts = name.split()
        if not parts:
            unmatched += 1
            continue

        genus_name = parts[0]
        species_id = None
        genus_id = None

        # Expand abbreviated genus (e.g. "N.") from key scope genera
        genus_candidates = [genus_name]
        if len(genus_name) <= 3 and genus_name.endswith('.'):
            cur.execute("SELECT key_id FROM key_couplets WHERE id=?", (couplet_id,))
            key_row = cur.fetchone()
            if key_row and key_row[0] in key_scope_genera:
                genus_candidates = [
                    g for g in key_scope_genera[key_row[0]]
                    if g[0] == genus_name[0]
                ] or [genus_name]

        if len(parts) >= 2:
            epithet = parts[1].lower()
            # Try each candidate genus for species match
            for g_cand in genus_candidates:
                cur.execute(
                    "SELECT s.id FROM species s "
                    "JOIN genera g ON s.genus_id = g.id "
                    "WHERE g.name=? AND s.epithet=? AND s.status='valid'",
                    (g_cand, epithet)
                )
                row = cur.fetchone()
                if row:
                    species_id = row[0]
                    genus_name = g_cand
                    break

        if not species_id:
            # Try each candidate for genus match
            for g_cand in genus_candidates:
                cur.execute(
                    "SELECT id FROM genera WHERE name=? AND subgenus IS NULL",
                    (g_cand,)
                )
                row = cur.fetchone()
                if row:
                    genus_id = row[0]
                    break

        if species_id or genus_id:
            if not dry_run:
                cur.execute(
                    "UPDATE key_couplets SET result_species_id=?, result_genus_id=? "
                    "WHERE id=?",
                    (species_id, genus_id, couplet_id)
                )
            matched += 1
        else:
            unmatched += 1

    return matched, unmatched


# ---------------------------------------------------------------------------
# Single article mode
# ---------------------------------------------------------------------------

# Reverse lookup: hostname -> journal key
_HOST_TO_JOURNAL = {info["host"]: key for key, info in JOURNALS.items()}


def parse_article_arg(arg):
    """Parse an --article argument which may be a URL or numeric ID.

    Returns (journal_key_or_None, article_id).
    If a URL is given, journal_key is resolved from the hostname.
    If a bare numeric ID is given, journal_key is None (will probe all journals).
    """
    arg = arg.strip().rstrip("/")
    # Try as URL: https://zookeys.pensoft.net/article/163690/
    m = re.match(r'https?://([^/]+)/article/(\d+)', arg)
    if m:
        host = m.group(1)
        aid = int(m.group(2))
        journal_key = _HOST_TO_JOURNAL.get(host)
        if not journal_key:
            print(f"  WARNING: Unknown Pensoft host '{host}', will probe all journals")
        return journal_key, aid
    # Try as bare numeric ID
    try:
        return None, int(arg)
    except ValueError:
        raise ValueError(f"Cannot parse article argument: {arg!r}  (expected URL or numeric ID)")


def process_single_article(article_id, cur, conn, subfamily_names, dry_run, sleep_sec,
                           journal_hint=None, expected_doi=None):
    """Download and process a single article by Pensoft ID.

    If journal_hint is provided (from URL parsing), fetches directly from that
    journal without probing all journals.

    expected_doi, when given, is checked against the DOI the downloaded XML
    declares and the article is refused on a mismatch. Article ids and DOIs
    live in different number spaces, so without this an id typo or a guessed
    id quietly ingests some other journal's paper as an ichneumonid one.
    """
    found_journal = None
    xml_data = None

    if journal_hint and journal_hint in JOURNALS:
        # Journal known from URL — fetch directly
        host = JOURNALS[journal_hint]["host"]
        url = f"https://{host}/article/{article_id}/download/xml/"
        print(f"  Fetching from {JOURNALS[journal_hint]['name']}...")
        xml_data = _fetch(url, sleep_sec=sleep_sec)
        if xml_data:
            found_journal = journal_hint
        else:
            print(f"  Article {article_id} not found at {JOURNALS[journal_hint]['name']}.")
            return False
    else:
        # No journal hint — probe each journal
        for journal_key, journal_info in JOURNALS.items():
            host = journal_info["host"]
            url = f"https://{host}/article/{article_id}/download/xml/"
            print(f"  Trying {journal_info['name']}...")
            xml_data = _fetch(url, sleep_sec=sleep_sec)
            time.sleep(sleep_sec)

            if xml_data:
                print(f"  Found article at {journal_info['name']}")
                doi_match = re.search(r'<article-id[^>]*pub-id-type="doi"[^>]*>([^<]+)</article-id>',
                                      xml_data.decode('utf-8', errors='replace'))
                if doi_match:
                    found_journal = get_journal_for_doi(doi_match.group(1))
                    print(f"  DOI: {doi_match.group(1)} -> Journal: {found_journal}")
                    break
                else:
                    found_journal = journal_key
                    break

        if not xml_data:
            print(f"  Article {article_id} not found at any journal.")
            return False

    if not _is_valid_article_xml(xml_data):
        print(f"  Article {article_id}: response is not article XML "
              f"(the journal served an error page). Skipping.")
        return False

    got_doi = _xml_doi(xml_data)
    if expected_doi and got_doi and got_doi != expected_doi.lower():
        print(f"  REFUSING article {article_id}: expected DOI {expected_doi}, "
              f"but that id serves {got_doi}.")
        return False

    if not found_journal or found_journal not in JOURNALS:
        print(f"  WARNING: Could not determine journal for article {article_id}")
        found_journal = list(JOURNALS.keys())[0]  # Fallback to first journal

    # Ensure article record exists
    if not dry_run:
        cur.execute(
            "INSERT OR IGNORE INTO pensoft_articles "
            "(pensoft_id, journal, has_ichneumonidae, xml_cached) "
            "VALUES (?, ?, 1, 1)",
            (article_id, found_journal)
        )

        # Save XML
    cache_dir = CACHE_DIR / found_journal
    cache_dir.mkdir(parents=True, exist_ok=True)
    xml_path = cache_dir / f"{article_id}.xml"
    xml_path.write_bytes(xml_data)

    # Get the row ID
    if not dry_run:
        cur.execute(
            "SELECT id FROM pensoft_articles WHERE journal=? AND pensoft_id=?",
            (found_journal, article_id)
        )
        row = cur.fetchone()
        if row:
            art_id = row[0]
            # Clean up old extracted data before re-processing
            cur.execute(
                "DELETE FROM key_couplets WHERE key_id IN "
                "(SELECT id FROM identification_keys WHERE pensoft_article_id=?)",
                (art_id,)
            )
            cur.execute(
                "DELETE FROM identification_keys WHERE pensoft_article_id=?",
                (art_id,)
            )
            cur.execute(
                "DELETE FROM pensoft_figures WHERE pensoft_article_id=?",
                (art_id,)
            )
            cur.execute(
                "DELETE FROM pensoft_treatments WHERE pensoft_article_id=?",
                (art_id,)
            )
            cur.execute(
                "UPDATE pensoft_articles SET xml_cached=1, has_ichneumonidae=1, "
                "has_keys=0, has_figures=0, has_treatments=0 "
                "WHERE id=?", (art_id,)
            )
            # Fill metadata from XML and create source record
            _fill_article_metadata_from_xml(cur, art_id, xml_path)
            ensure_article_source(cur, art_id)
        conn.commit()

    # Parse and extract — only this article, not the whole journal
    xml_path = CACHE_DIR / found_journal / f"{article_id}.xml"
    if not dry_run:
        cur.execute(
            "SELECT id FROM pensoft_articles WHERE journal=? AND pensoft_id=?",
            (found_journal, article_id)
        )
        art_row = cur.fetchone()
        if art_row:
            keys_found, couplets_found = _extract_keys_for_article(
                found_journal, cur, dry_run, art_row[0], article_id
            )
        else:
            keys_found, couplets_found = 0, 0
        matched, unmatched = match_taxa(cur, dry_run)
        conn.commit()
        print(f"\n  Results: {keys_found} keys, {couplets_found} leads")
        print(f"  Taxon matching: {matched} matched, {unmatched} unmatched")
    else:
        # Parse XML directly for dry run
        try:
            tree = ET.parse(xml_path if xml_path.exists() else None)
        except Exception:
            import io
            tree = ET.parse(io.BytesIO(xml_data))

        meta = extract_article_metadata(tree.getroot())
        print(f"  Title: {meta.get('title', '?')}")
        print(f"  DOI: {meta.get('doi', '?')}")
        print(f"  Authors: {meta.get('authors', '?')}")

        keys, _ = extract_keys_from_xml(xml_path if xml_path.exists() else None)
        if not keys:
            # Try to reparse from xml_data if xml_path doesn't exist
            keys, _ = extract_keys_from_xml(xml_path)

        for k in keys:
            print(f"  [DRY] Key: {k['title'][:70]} ({len(k['couplets'])} leads)")
            for c in k["couplets"][:5]:
                result = (f"→ {c['result_couplet']}" if c["result_type"] == "couplet"
                          else f"= {c['result_taxon_name']}")
                print(f"    {c['lead_label']:>3} {c['character_text'][:50]:50} {result}")
            if len(k["couplets"]) > 5:
                print(f"    ... and {len(k['couplets']) - 5} more leads")

    return True


# ---------------------------------------------------------------------------
# Phase 5 — Figure Extraction
# ---------------------------------------------------------------------------

def _normalize_fig_label(label):
    """Normalize a figure label for matching: lowercase, strip punctuation, normalize dashes."""
    s = label.strip().rstrip(".")
    s = re.sub(r'[–—]', '-', s)
    s = re.sub(r'\s+', ' ', s).strip().lower()
    return s


def _fetch_figure_url_map(journal_key, pensoft_id):
    """
    Fetch figure label -> numeric CDN URL mapping from article HTML JSON-LD.
    Pensoft XML only has filenames (e.g. 'article-98222__-g001.jpg') in <graphic>
    elements, but the CDN requires numeric IDs (e.g. binary.pensoft.net/fig/815336).
    The HTML page's JSON-LD associatedMedia has the correct URLs with descriptions
    containing the figure labels.
    Returns dict mapping normalized label to CDN URL, or {} on failure.
    """
    host = JOURNALS.get(journal_key, {}).get("host")
    if not host:
        return {}
    html = _fetch_text(f"https://{host}/article/{pensoft_id}/")
    if not html:
        return {}
    result = {}
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict) and "associatedMedia" in data:
            for media in data["associatedMedia"]:
                content_url = media.get("contentUrl", "")
                desc = media.get("description", "")
                if "binary.pensoft.net/fig/" not in content_url:
                    continue
                clean_url = re.sub(r'/oo/file\.\w+$', '', content_url)
                # Extract figure label from description
                label_match = re.match(r'"?\s*(Figures?\s+[\d\s,–—-]+)', desc)
                if label_match:
                    label_key = _normalize_fig_label(label_match.group(1))
                    result[label_key] = clean_url
    return result


def extract_figures(journal_key, cur, dry_run, progress=None):
    """
    Parse cached XML files and extract figure images and captions.
    Image URLs are resolved from the article HTML's JSON-LD metadata,
    since the XML only contains filenames that don't work as CDN URLs.
    Returns count of figures found.
    """
    cur.execute(
        "SELECT id, pensoft_id, title FROM pensoft_articles "
        "WHERE journal=? AND has_ichneumonidae=1 AND xml_cached=1 AND has_figures=0",
        (journal_key,)
    )
    articles = cur.fetchall()
    if not articles:
        return 0

    cache_dir = CACHE_DIR / journal_key
    total_figures = 0

    for row_id, pensoft_id, article_title in articles:
        pid_key = f"fig_{journal_key}_{pensoft_id}"
        if progress is not None and pid_key in progress:
            continue

        xml_path = cache_dir / f"{pensoft_id}.xml"
        if not xml_path.exists():
            continue

        try:
            tree = ET.parse(xml_path)
        except ET.ParseError:
            continue

        root = tree.getroot()

        # Collect unique figures from XML (deduplicate by label)
        seen_labels = set()
        xml_figures = []
        for fig in root.iter("fig"):
            label_el = fig.find("label")
            label = "".join(label_el.itertext()).strip() if label_el is not None else None

            caption_el = fig.find("caption")
            caption = None
            if caption_el is not None:
                caption = re.sub(r'\s+', ' ', " ".join(caption_el.itertext())).strip()

            if not label and not caption:
                continue

            # Deduplicate: XML often has two <graphic> elements per figure
            dedup_key = (label or "", (caption or "")[:60])
            if dedup_key in seen_labels:
                continue
            seen_labels.add(dedup_key)
            xml_figures.append((label, caption))

        if not xml_figures:
            if not dry_run:
                cur.execute("UPDATE pensoft_articles SET has_figures=-1 WHERE id=?", (row_id,))
            continue

        article_genus_hints = _get_article_genus_hints(
            cur, row_id, captions=[caption for _, caption in xml_figures]
        )

        # Fetch label->URL mapping from the HTML page's JSON-LD
        label_url_map = _fetch_figure_url_map(journal_key, pensoft_id)

        fig_count = 0
        for label, caption in xml_figures:
            # Match by normalized figure label
            image_url = label_url_map.get(_normalize_fig_label(label or ""))

            linked_species_id, linked_genus_id = _link_figure_caption(
                cur, row_id, caption, article_genus_hints=article_genus_hints
            )

            tag = "[DRY] " if dry_run else ""
            if not dry_run:
                cur.execute(
                    "INSERT INTO pensoft_figures "
                    "(pensoft_article_id, figure_label, caption, image_url, "
                    " linked_species_id, linked_genus_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (row_id, label, caption, image_url,
                     linked_species_id, linked_genus_id)
                )
            fig_count += 1

        if fig_count > 0:
            print(f"    {tag}{pensoft_id}: {fig_count} figures")
            if not dry_run:
                cur.execute("UPDATE pensoft_articles SET has_figures=1 WHERE id=?", (row_id,))
        else:
            if not dry_run:
                cur.execute("UPDATE pensoft_articles SET has_figures=-1 WHERE id=?", (row_id,))

        total_figures += fig_count

        if progress is not None:
            progress[pid_key] = time.time()
            save_progress(progress)

    return total_figures


# ---------------------------------------------------------------------------
# Phase 6 — Treatment Extraction
# ---------------------------------------------------------------------------

_SKIP_TAGS = frozenset({
    "title", "fig", "table-wrap", "supplementary-material",
})


def _section_text(treatment_el, sec_types):
    """Extract text from a treatment section by sec-type attribute."""
    TP_NS = "{http://www.plazi.org/taxpub}"
    # Try TaxPub namespace first, then plain
    for tag in (f"{TP_NS}treatment-sec", "treatment-sec", "sec"):
        for sec in treatment_el.iter(tag):
            st = (sec.get("sec-type") or "").lower()
            if st in sec_types:
                # Collect text from children, skipping title/fig/table elements
                parts = []
                for child in sec:
                    tag_local = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                    if tag_local in _SKIP_TAGS:
                        continue
                    parts.append("".join(child.itertext()))
                # Fallback: if no non-skipped children produced text, use
                # direct text of <sec> only (not itertext which descends into figs)
                text = " ".join(parts) if parts else (sec.text or "")
                text = re.sub(r'\s+', ' ', text).strip()
                # Strip common title prefixes that appear as bare text
                text = re.sub(
                    r'^(Distribution(\s+and\s+biology)?|Material\s+examined'
                    r'|Type\s+material|Diagnosis|Etymology|Remarks|Comments'
                    r'|Description|Comparisons)\s*[.:]\s*',
                    '', text, flags=re.IGNORECASE
                ).strip()
                # Remove residual DOIs, UUIDs, and URLs that leaked through
                text = re.sub(
                    r'\s*10\.\d{4,}/\S+', '', text)  # DOIs
                text = re.sub(
                    r'\s*[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-'
                    r'[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}', '', text)  # UUIDs
                text = re.sub(
                    r'\s*https?://\S+', '', text)  # URLs
                text = text.strip()
                return text if text else None
    return None


def _classify_treatment(treatment_el):
    """Determine treatment type from the nomenclature section."""
    nom = treatment_el.find(".//tp:nomenclature", NS)
    if nom is None:
        nom = treatment_el.find(".//nomenclature")

    # Look for "sp. nov.", "sp. n.", "comb. nov.", etc.
    if nom is not None:
        nom_text = "".join(nom.itertext()).lower()
        if "sp. nov" in nom_text or "sp. n." in nom_text or "spec. nov" in nom_text:
            return "new_species"
        if "comb. nov" in nom_text or "comb. n." in nom_text:
            return "new_combination"
    return "redescription"


def extract_treatments(journal_key, cur, dry_run, progress=None):
    """
    Parse cached XML files and extract taxonomic treatments.
    Returns count of treatments found.
    """
    cur.execute(
        "SELECT pa.id, pa.pensoft_id, pa.title, s.authors, s.year "
        "FROM pensoft_articles pa "
        "LEFT JOIN sources s ON pa.source_id = s.id "
        "WHERE pa.journal=? AND pa.has_ichneumonidae=1 AND pa.xml_cached=1 AND pa.has_treatments=0",
        (journal_key,)
    )
    articles = cur.fetchall()
    if not articles:
        return 0

    cache_dir = CACHE_DIR / journal_key
    total_treatments = 0

    for row_id, pensoft_id, article_title, paper_authors, paper_year in articles:
        pid_key = f"trt_{journal_key}_{pensoft_id}"
        if progress is not None and pid_key in progress:
            continue

        xml_path = cache_dir / f"{pensoft_id}.xml"
        if not xml_path.exists():
            continue

        try:
            tree = ET.parse(xml_path)
        except ET.ParseError:
            continue

        root = tree.getroot()
        treat_count = 0

        # Find taxon treatments (TaxPub namespace)
        treatments = list(root.iter("{http://www.plazi.org/taxpub}taxon-treatment"))
        if not treatments:
            # Try without namespace
            treatments = list(root.iter("taxon-treatment"))

        for treatment in treatments:
            # Extract name parts from nomenclature section only
            genus_name = None
            species_epithet = None
            author = None
            year_val = None

            # Find the nomenclature section first
            nom = treatment.find(".//{http://www.plazi.org/taxpub}nomenclature")
            if nom is None:
                nom = treatment.find(".//nomenclature")

            # Extract taxon name parts from the FIRST taxon-name element only
            # (not from nomenclature-citation-list which contains synonyms/type species)
            search_el = nom if nom is not None else treatment
            ns = "{http://www.plazi.org/taxpub}"
            main_tn = search_el.find(f"{ns}taxon-name")
            if main_tn is None:
                main_tn = search_el.find("taxon-name")
            if main_tn is not None:
                for tnp in main_tn.iter(f"{ns}taxon-name-part"):
                    part_type = tnp.get("taxon-name-part-type", "")
                    text = (tnp.text or "").strip()
                    if part_type == "genus" and not genus_name:
                        genus_name = text
                    elif part_type == "species" and not species_epithet:
                        species_epithet = text
                # Fallback: try without namespace
                if not genus_name:
                    for tnp in main_tn.iter("taxon-name-part"):
                        part_type = tnp.get("taxon-name-part-type", "")
                        text = (tnp.text or "").strip()
                        if part_type == "genus" and not genus_name:
                            genus_name = text
                        elif part_type == "species" and not species_epithet:
                            species_epithet = text

            if not genus_name:
                continue
            if nom is not None:
                # Try taxon-authority element first
                auth_el = nom.find(".//{http://www.plazi.org/taxpub}taxon-authority")
                if auth_el is None:
                    auth_el = nom.find(".//taxon-authority")
                if auth_el is not None:
                    auth_text = "".join(auth_el.itertext()).strip()
                    auth_match = re.search(r'([A-Z][\w\s&,éü]+?),?\s*(\d{4})', auth_text)
                    if auth_match:
                        author = auth_match.group(1).strip()
                        try:
                            year_val = int(auth_match.group(2))
                        except ValueError:
                            pass
                    elif auth_text:
                        author = auth_text

                # If we have an author but no year, try the first citation
                if author and not year_val:
                    cit_list = nom.find(
                        ".//{http://www.plazi.org/taxpub}nomenclature-citation-list")
                    if cit_list is None:
                        cit_list = nom.find(".//nomenclature-citation-list")
                    if cit_list is not None:
                        cit_text = "".join(cit_list.itertext())
                        yr_match = re.search(r',?\s*(\d{4})\s*:', cit_text)
                        if yr_match:
                            try:
                                year_val = int(yr_match.group(1))
                            except ValueError:
                                pass

                # Fallback: parse from full nom text with UUIDs/URLs stripped
                if not author:
                    nom_text = "".join(nom.itertext())
                    # Strip UUIDs and URLs that pollute the text
                    nom_text = re.sub(
                        r'[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-'
                        r'[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}', '', nom_text)
                    nom_text = re.sub(r'https?://\S+', '', nom_text)
                    auth_match = re.search(r'([A-Z][\w\s&,éü]+?),?\s*(\d{4})', nom_text)
                    if auth_match:
                        author = auth_match.group(1).strip()
                        try:
                            year_val = int(auth_match.group(2))
                        except ValueError:
                            pass

            treatment_type = _classify_treatment(treatment)

            # For new species/subspecies with no authority, use paper authors
            if not author and treatment_type in ("new_species", "new_subspecies"):
                if paper_authors:
                    author = paper_authors
                if paper_year and not year_val:
                    year_val = paper_year

            # Extract section content
            diagnosis = _section_text(treatment, {
                "diagnosis", "differential diagnosis", "comparative diagnosis",
                "generic diagnosis", "complete diagnosis", "summary diagnosis",
                "differential diagnoses"})
            type_locality = _section_text(treatment, {
                "type locality", "type-locality", "type material"})
            material = _section_text(treatment, {
                "material", "materials", "material examined", "materials examined",
                "type material", "type-material"})
            biology = _section_text(treatment, {
                "biology", "natural history", "ecology",
                "host", "hosts", "host records"})
            distribution = _section_text(treatment, {
                "distribution", "distributions", "distribution and biology"})
            etymology = _section_text(treatment, {"etymology"})
            remarks = _section_text(treatment, {
                "remarks", "comments", "comparisons"})

            # Try to link to existing DB records
            linked_species_id = None
            linked_genus_id = None
            if genus_name and species_epithet:
                cur.execute(
                    "SELECT s.id FROM species s JOIN genera g ON s.genus_id = g.id "
                    "WHERE g.name=? AND s.epithet=? AND s.status='valid'",
                    (genus_name, species_epithet)
                )
                sp_row = cur.fetchone()
                if sp_row:
                    linked_species_id = sp_row[0]

            if not linked_species_id and genus_name:
                cur.execute("SELECT id FROM genera WHERE name=?", (genus_name,))
                g_row = cur.fetchone()
                if g_row:
                    linked_genus_id = g_row[0]

            tag = "[DRY] " if dry_run else ""
            sp_label = f"{genus_name} {species_epithet}" if species_epithet else genus_name
            print(f"      {tag}Treatment: {sp_label} [{treatment_type}]")

            if not dry_run:
                try:
                    cur.execute(
                        "INSERT OR IGNORE INTO pensoft_treatments "
                        "(pensoft_article_id, treatment_type, genus_name, species_epithet, "
                        " author, year, linked_species_id, linked_genus_id, "
                        " diagnosis, type_locality, material_examined, biology_text, "
                        " distribution_text, etymology, remarks) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (row_id, treatment_type, genus_name, species_epithet,
                         author, year_val, linked_species_id, linked_genus_id,
                         diagnosis, type_locality, material, biology, distribution,
                         etymology, remarks)
                    )
                except sqlite3.IntegrityError:
                    pass

            treat_count += 1

        if treat_count > 0:
            if not dry_run:
                cur.execute("UPDATE pensoft_articles SET has_treatments=1 WHERE id=?", (row_id,))
        else:
            if not dry_run:
                cur.execute("UPDATE pensoft_articles SET has_treatments=-1 WHERE id=?", (row_id,))

        total_treatments += treat_count

        if progress is not None:
            progress[pid_key] = time.time()
            save_progress(progress)

    return total_treatments


# ---------------------------------------------------------------------------
# Phase 7 — Treatment Import
# ---------------------------------------------------------------------------

def _parse_distribution_text(cur, dist_text):
    """
    Parse distribution text into a list of region IDs.
    Handles patterns like "USA (California, Colorado)" and country aliases.
    """
    if not dist_text:
        return []

    region_ids = []
    seen = set()

    def _lookup_region(name):
        """Look up a region name, trying aliases."""
        name = name.strip().rstrip('.')
        if not name or len(name) < 2:
            return None
        # Normalize via alias map
        normalized = COUNTRY_ALIASES.get(name, name)
        cur.execute("SELECT id FROM regions WHERE name = ?", (normalized,))
        row = cur.fetchone()
        return row[0] if row else None

    def _add_region(region_id):
        if region_id and region_id not in seen:
            seen.add(region_id)
            region_ids.append(region_id)

    # Strip "Distribution." / "Distribution:" prefix
    text = re.sub(r'^Distribution\s*[.:]\s*', '', dist_text, flags=re.IGNORECASE).strip()

    # Pattern: "Country (State1, State2, State3)"
    paren_pat = re.compile(r'([A-Z][\w.\s\'-]+?)\s*\(([^)]+)\)')
    last_end = 0
    for m in paren_pat.finditer(text):
        # Process any text before this match (between parenthetical groups)
        before = text[last_end:m.start()].strip().strip(',;').strip()
        if before:
            for part in re.split(r'[;,]', before):
                part = part.strip().rstrip('.')
                if part and len(part) >= 2:
                    if not any(w in part.lower() for w in ['type', 'holotype', 'known from', 'new record']):
                        rid = _lookup_region(part)
                        _add_region(rid)

        country_raw = m.group(1).strip().rstrip(',;').strip()
        subdivisions = m.group(2)

        # Normalize country
        country_name = COUNTRY_ALIASES.get(country_raw, country_raw)

        # Try each subdivision as "Country-Subdivision"
        for sub in re.split(r'[;,]', subdivisions):
            sub = sub.strip().rstrip('.')
            if not sub or len(sub) < 2:
                continue
            compound = f"{country_name}-{sub}"
            rid = _lookup_region(compound)
            if rid:
                _add_region(rid)
            else:
                # Try country alone as fallback
                rid = _lookup_region(country_name)
                _add_region(rid)

        last_end = m.end()

    # Process remaining text after last parenthetical match
    remainder = text[last_end:].strip().strip(',;').strip()
    if remainder:
        for part in re.split(r'[;,]', remainder):
            part = part.strip().rstrip('.')
            if not part or len(part) < 2:
                continue
            if any(w in part.lower() for w in ['type', 'holotype', 'known from', 'new record']):
                continue
            rid = _lookup_region(part)
            _add_region(rid)

    return region_ids


def _add_distributions(cur, species_id, source_id, dist_text, dry_run):
    """Parse distribution text and insert distribution records. Returns count added."""
    region_ids = _parse_distribution_text(cur, dist_text)
    added = 0
    for rid in region_ids:
        tag = "[DRY] " if dry_run else ""
        if dry_run:
            cur.execute("SELECT name FROM regions WHERE id=?", (rid,))
            rname = cur.fetchone()
            print(f"      {tag}Distribution: {rname[0] if rname else rid}")
            added += 1
        else:
            cur.execute(
                "INSERT OR IGNORE INTO distributions (species_id, region_id, source_id) "
                "VALUES (?, ?, ?)",
                (species_id, rid, source_id)
            )
            if cur.rowcount > 0:
                added += 1
    return added


def import_treatments(cur, dry_run):
    """
    Import unlinked treatments as new species records.
    For new_species treatments not yet in DB: create species (auto-stub genus if needed).
    Parse distribution text into structured records.
    Also adds distributions from redescription treatments for existing species.
    Returns (species_imported, distributions_imported, hosts_imported).
    """
    # Fallback: ensure all articles have source_id before we start
    if not dry_run:
        cur.execute(
            "SELECT DISTINCT pa.id FROM pensoft_articles pa "
            "JOIN pensoft_treatments pt ON pt.pensoft_article_id = pa.id "
            "WHERE pa.source_id IS NULL"
        )
        for (art_id,) in cur.fetchall():
            ensure_article_source(cur, art_id)

    cur.execute("""
        SELECT pt.id, pt.pensoft_article_id, pt.genus_name, pt.species_epithet,
               pt.author, pt.year, pt.treatment_type, pt.distribution_text,
               pt.biology_text, pt.material_examined,
               pa.source_id
        FROM pensoft_treatments pt
        JOIN pensoft_articles pa ON pt.pensoft_article_id = pa.id
        WHERE pt.treatment_type = 'new_species'
          AND pt.linked_species_id IS NULL
          AND pt.species_epithet IS NOT NULL
    """)
    treatments = cur.fetchall()

    species_imported = 0
    distributions_imported = 0
    hosts_imported = 0

    for (treat_id, article_id, genus_name, epithet, author, year,
         treat_type, dist_text, bio_text, material_text, source_id) in treatments:

        if not source_id:
            print(f"    WARNING: No source for article {article_id}, skipping {genus_name} {epithet}")
            continue

        # Get or stub genus
        cur.execute("SELECT id FROM genera WHERE name = ?", (genus_name,))
        genus = cur.fetchone()
        if not genus:
            if dry_run:
                print(f"    [DRY] Would stub genus: {genus_name}")
                continue
            cur.execute(
                "INSERT OR IGNORE INTO genera (name, status, source_id) VALUES (?, 'stub', ?)",
                (genus_name, source_id)
            )
            cur.execute("SELECT id FROM genera WHERE name = ?", (genus_name,))
            genus = cur.fetchone()
            if not genus:
                continue
            print(f"    Stubbed genus: {genus_name}")

        genus_id = genus[0]

        # Check if species already exists — link treatment even if we don't import
        cur.execute(
            "SELECT id FROM species WHERE genus_id = ? AND epithet = ? AND status = 'valid'",
            (genus_id, epithet)
        )
        existing = cur.fetchone()
        if existing:
            if not dry_run:
                cur.execute(
                    "UPDATE pensoft_treatments SET linked_species_id = ? WHERE id = ? AND linked_species_id IS NULL",
                    (existing[0], treat_id)
                )
            continue

        tag = "[DRY] " if dry_run else ""
        print(f"    {tag}Importing: {genus_name} {epithet} {author or ''}, {year or ''}")

        if not dry_run:
            cur.execute(
                "INSERT INTO species (genus_id, epithet, author, year, source_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (genus_id, epithet, author, year, source_id)
            )
            species_id = cur.lastrowid

            # Update treatment link
            cur.execute(
                "UPDATE pensoft_treatments SET linked_species_id = ? WHERE id = ?",
                (species_id, treat_id)
            )

            # Add to record_sources
            cur.execute(
                "INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) "
                "VALUES ('species', ?, ?, 'primary')",
                (species_id, source_id)
            )

            species_imported += 1

        # Parse distributions for new species
        if dist_text:
            sp_id = species_id if not dry_run else None
            added = _add_distributions(cur, sp_id, source_id, dist_text, dry_run)
            distributions_imported += added

    # --- Second pass: distributions from redescription treatments ---
    print("    --- Redescription distributions ---")
    cur.execute("""
        SELECT pt.id, pt.linked_species_id, pt.distribution_text, pa.source_id
        FROM pensoft_treatments pt
        JOIN pensoft_articles pa ON pt.pensoft_article_id = pa.id
        WHERE pt.linked_species_id IS NOT NULL
          AND pt.distribution_text IS NOT NULL
          AND pt.distribution_text != ''
          AND pt.treatment_type != 'new_species'
    """)
    redesc_treatments = cur.fetchall()
    for treat_id, species_id, dist_text, source_id in redesc_treatments:
        if not source_id:
            continue
        added = _add_distributions(cur, species_id, source_id, dist_text, dry_run)
        if added > 0:
            distributions_imported += added
            if not dry_run:
                cur.execute("SELECT g.name, s.epithet FROM species s JOIN genera g ON s.genus_id=g.id WHERE s.id=?", (species_id,))
                sp = cur.fetchone()
                if sp:
                    print(f"    Added {added} distribution(s) for {sp[0]} {sp[1]} (redescription)")

    return species_imported, distributions_imported, hosts_imported


def relink_pensoft_records(cur, dry_run):
    """
    Re-link unlinked figures and treatments to species/genera now in the DB.

    Figures and treatments are linked at scrape time by matching taxon names
    in captions/fields. If the species didn't exist yet, they stay NULL.
    This function retries the matching for all unlinked records.

    Returns (figures_linked, treatments_linked).
    """
    figures_linked = 0
    treatments_linked = 0
    tag = "[DRY] " if dry_run else ""

    # --- Re-link figures ---
    cur.execute("""
        SELECT pf.id, pf.pensoft_article_id, pf.caption
        FROM pensoft_figures pf
        WHERE pf.linked_species_id IS NULL
          AND pf.linked_genus_id IS NULL
          AND pf.caption IS NOT NULL
          AND pf.caption != ''
    """)
    unlinked_figs = cur.fetchall()

    genus_hints_by_article = {}

    for fig_id, article_row_id, caption in unlinked_figs:
        if article_row_id not in genus_hints_by_article:
            genus_hints_by_article[article_row_id] = _get_article_genus_hints(cur, article_row_id)
        linked_species_id, linked_genus_id = _link_figure_caption(
            cur, article_row_id, caption,
            article_genus_hints=genus_hints_by_article[article_row_id]
        )
        if linked_species_id:
            cur.execute(
                "SELECT g.name, s.epithet FROM species s JOIN genera g ON s.genus_id = g.id WHERE s.id=?",
                (linked_species_id,)
            )
            sp_row = cur.fetchone()
            if sp_row:
                print(f"    {tag}Figure {fig_id}: linked to {sp_row[0]} {sp_row[1]} (species)")
            if not dry_run:
                cur.execute(
                    "UPDATE pensoft_figures SET linked_species_id = ? WHERE id = ?",
                    (linked_species_id, fig_id)
                )
            figures_linked += 1
            continue
        if linked_genus_id:
            cur.execute("SELECT name FROM genera WHERE id=?", (linked_genus_id,))
            g_row = cur.fetchone()
            if g_row:
                print(f"    {tag}Figure {fig_id}: linked to {g_row[0]} (genus)")
            if not dry_run:
                cur.execute(
                    "UPDATE pensoft_figures SET linked_genus_id = ? WHERE id = ?",
                    (linked_genus_id, fig_id)
                )
            figures_linked += 1

    # --- Re-link treatments ---
    cur.execute("""
        SELECT pt.id, pt.genus_name, pt.species_epithet
        FROM pensoft_treatments pt
        WHERE pt.linked_species_id IS NULL
          AND pt.species_epithet IS NOT NULL
          AND pt.genus_name IS NOT NULL
    """)
    unlinked_treats = cur.fetchall()

    for treat_id, genus_name, epithet in unlinked_treats:
        cur.execute(
            "SELECT s.id FROM species s JOIN genera g ON s.genus_id = g.id "
            "WHERE g.name=? AND s.epithet=? AND s.status='valid'",
            (genus_name, epithet)
        )
        sp_row = cur.fetchone()
        if sp_row:
            print(f"    {tag}Treatment {treat_id}: linked to {genus_name} {epithet}")
            if not dry_run:
                cur.execute(
                    "UPDATE pensoft_treatments SET linked_species_id = ? WHERE id = ?",
                    (sp_row[0], treat_id)
                )
            treatments_linked += 1
        elif not dry_run:
            # Try genus-only link
            cur.execute("SELECT id FROM genera WHERE name=?", (genus_name,))
            g_row = cur.fetchone()
            if g_row:
                cur.execute(
                    "UPDATE pensoft_treatments SET linked_genus_id = ? WHERE id = ? AND linked_genus_id IS NULL",
                    (g_row[0], treat_id)
                )

    return figures_linked, treatments_linked


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Scrape Pensoft journals for ichneumonid identification keys",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--journal", choices=list(JOURNALS.keys()),
                        help="Limit to one journal")
    parser.add_argument("--article", type=str, dest="article",
                        help="Process article by URL or Pensoft ID (comma-separated for multiple). "
                             "e.g. https://zookeys.pensoft.net/article/163690/ or 163690")
    parser.add_argument("--article-id", type=str, dest="article_id_legacy",
                        help=argparse.SUPPRESS)  # backwards compat
    parser.add_argument("--doi", type=str,
                        help="Process article(s) by DOI (comma-separated). The DOI is "
                             "followed to find the real article id and the downloaded "
                             "XML is verified against it — prefer this over --article.")
    parser.add_argument("--skip-discovery", action="store_true",
                        help="Skip Phase 1 (article discovery)")
    parser.add_argument("--skip-download", action="store_true",
                        help="Skip Phase 2 (XML download)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would happen without writing to the DB")
    parser.add_argument("--subfamily", type=str, default="",
                        help="Only match articles mentioning this subfamily (e.g. Cryptinae)")
    parser.add_argument("--resume", action="store_true",
                        help="Resume from last run, skipping already-processed articles")
    parser.add_argument("--figures", action="store_true",
                        help="Run Phase 5: extract figures from cached XML")
    parser.add_argument("--treatments", action="store_true",
                        help="Run Phase 6: extract treatments from cached XML")
    parser.add_argument("--import-treatments", action="store_true",
                        help="Run Phase 7: import treatment species into DB")
    parser.add_argument("--relink", action="store_true",
                        help="Run Phase 8: re-link unlinked figures/treatments to species now in DB")
    parser.add_argument("--all", action="store_true",
                        help="Run all phases including figures, treatments, import, and relink")
    parser.add_argument("--sleep", type=float, default=SLEEP_BETWEEN_REQUESTS,
                        help=f"Seconds between requests (default: {SLEEP_BETWEEN_REQUESTS})")
    args = parser.parse_args()

    # --all enables all extraction phases
    if args.all:
        args.figures = True
        args.treatments = True
        args.import_treatments = True
        args.relink = True

    conn = connect_db()
    cur = conn.cursor()

    # Migrate: add etymology and remarks columns if missing
    existing_cols = {r[1] for r in cur.execute("PRAGMA table_info(pensoft_treatments)")}
    for col in ("etymology", "remarks"):
        if col not in existing_cols:
            cur.execute(f"ALTER TABLE pensoft_treatments ADD COLUMN {col} TEXT")
            print(f"  Migration: added '{col}' column to pensoft_treatments")
    conn.commit()

    # Load subfamily names for filtering
    subfamily_names = load_subfamily_names(cur)

    journals = {args.journal: JOURNALS[args.journal]} if args.journal else JOURNALS

    subfamily_filter = args.subfamily.strip() if args.subfamily else None
    progress = load_progress() if args.resume else None

    print(f"Pensoft Key Scraper")
    print(f"Journals: {', '.join(journals.keys())}")
    if subfamily_filter:
        print(f"Subfamily filter: {subfamily_filter}")
    if args.resume:
        print(f"Resume:   enabled ({len(progress)} articles already processed)")
    print(f"Dry run:  {args.dry_run}")
    print()

    # DOI mode — resolve each DOI to its real article id, then verify on download
    if args.doi:
        dois = [d.strip().lower() for d in args.doi.split(",") if d.strip()]
        print(f"Processing {len(dois)} DOI(s)")
        for doi in dois:
            jk, aid = resolve_article_from_doi(doi, sleep_sec=args.sleep)
            if not aid:
                print(f"  WARNING: could not resolve {doi}")
                continue
            print(f"  {doi} -> {JOURNALS.get(jk, {}).get('name', jk)} article {aid}")
            process_single_article(aid, cur, conn, subfamily_names,
                                   args.dry_run, args.sleep,
                                   journal_hint=jk, expected_doi=doi)
        if not args.dry_run:
            conn.commit()
        if not (args.figures or args.treatments or args.import_treatments):
            conn.close()
            return

    # Single article mode — accept --article (URL or ID) or legacy --article-id
    single_article_mode = False
    article_arg = args.article or args.article_id_legacy
    if article_arg:
        single_article_mode = True
        parts = [p.strip() for p in article_arg.split(',') if p.strip()]
        parsed = [parse_article_arg(p) for p in parts]
        print(f"Processing article(s): {', '.join(str(aid) for _, aid in parsed)}")
        for journal_hint, aid in parsed:
            if journal_hint:
                print(f"  Journal: {JOURNALS[journal_hint]['name']} (from URL)")
            found = process_single_article(aid, cur, conn, subfamily_names,
                                           args.dry_run, args.sleep,
                                           journal_hint=journal_hint)
            if not found:
                print(f"  WARNING: Article {aid} not found")
        if not args.dry_run:
            conn.commit()
        # If no extra phases requested, exit early
        if not (args.figures or args.treatments or args.import_treatments):
            conn.close()
            return

    # Phases 1-4 are handled by process_single_article in single-article mode
    total_keys = 0
    total_couplets = 0
    matched = 0
    unmatched = 0

    if not single_article_mode:
        # Phase 1 — Discovery
        if not args.skip_discovery:
            print("=" * 50)
            print("Phase 1 — Article Discovery")
            total_found = 0
            for jk, ji in journals.items():
                found = discover_articles(jk, ji, cur, subfamily_names,
                                          args.dry_run, args.sleep, subfamily_filter)
                total_found += found
            if not args.dry_run:
                conn.commit()
            print(f"\n  Total new articles found: {total_found}")

            # Show ichneumonid article counts
            for jk in journals:
                cur.execute(
                    "SELECT COUNT(*) FROM pensoft_articles "
                    "WHERE journal=? AND has_ichneumonidae=1", (jk,)
                )
                count = cur.fetchone()[0]
                print(f"  {jk}: {count} ichneumonid articles in DB")

        # Phase 2 — XML Download
        if not args.skip_download:
            print()
            print("=" * 50)
            print("Phase 2 — XML Download")
            total_downloaded = 0
            for jk in journals:
                downloaded = download_xml(jk, cur, args.dry_run, args.sleep, progress)
                total_downloaded += downloaded
            if not args.dry_run:
                conn.commit()
            print(f"\n  Total XMLs downloaded: {total_downloaded}")

        # Phase 3 — Key Extraction
        print()
        print("=" * 50)
        print("Phase 3 — Key Extraction")
        for jk in journals:
            keys, couplets = extract_and_store_keys(jk, cur, args.dry_run, progress)
            total_keys += keys
            total_couplets += couplets
        if not args.dry_run:
            conn.commit()
        print(f"\n  Keys extracted: {total_keys}")
        print(f"  Couplet leads: {total_couplets}")

        # Phase 4 — Taxon Matching
        print()
        print("=" * 50)
        print("Phase 4 — Taxon Matching")
        matched, unmatched = match_taxa(cur, args.dry_run)
    if not args.dry_run:
        conn.commit()
    print(f"  Matched: {matched}")
    print(f"  Unmatched: {unmatched}")

    # Phase 5 — Figure Extraction
    total_figures = 0
    if args.figures:
        print()
        print("=" * 50)
        print("Phase 5 — Figure Extraction")
        for jk in journals:
            figures = extract_figures(jk, cur, args.dry_run, progress)
            total_figures += figures
        if not args.dry_run:
            conn.commit()
        print(f"\n  Figures extracted: {total_figures}")

    # Phase 6 — Treatment Extraction
    total_treatments = 0
    if args.treatments:
        print()
        print("=" * 50)
        print("Phase 6 — Treatment Extraction")
        for jk in journals:
            treatments = extract_treatments(jk, cur, args.dry_run, progress)
            total_treatments += treatments
        if not args.dry_run:
            conn.commit()
        print(f"\n  Treatments extracted: {total_treatments}")

    # Phase 7 — Treatment Import
    sp_imported = dist_imported = host_imported = 0
    if args.import_treatments:
        print()
        print("=" * 50)
        print("Phase 7 — Treatment Import")
        sp_imported, dist_imported, host_imported = import_treatments(cur, args.dry_run)
        if not args.dry_run:
            conn.commit()
        print(f"\n  Species imported: {sp_imported}")
        print(f"  Distributions imported: {dist_imported}")
        print(f"  Hosts imported: {host_imported}")

    # Phase 8 — Re-link unlinked figures and treatments
    figs_relinked = treats_relinked = 0
    if args.relink:
        print()
        print("=" * 50)
        print("Phase 8 — Re-link Figures & Treatments")
        figs_relinked, treats_relinked = relink_pensoft_records(cur, args.dry_run)
        if not args.dry_run:
            conn.commit()
        print(f"\n  Figures re-linked: {figs_relinked}")
        print(f"  Treatments re-linked: {treats_relinked}")

    conn.close()

    # Summary
    print()
    print("=" * 50)
    print("Summary:")
    print(f"  Keys:     {total_keys}")
    print(f"  Couplets: {total_couplets}")
    print(f"  Matched:  {matched}")
    print(f"  Unmatched: {unmatched}")
    if args.figures:
        print(f"  Figures:  {total_figures}")
    if args.treatments:
        print(f"  Treatments: {total_treatments}")
    if args.import_treatments:
        print(f"  Species imported: {sp_imported}")
        print(f"  Distributions imported: {dist_imported}")
    if args.relink:
        print(f"  Figures re-linked: {figs_relinked}")
        print(f"  Treatments re-linked: {treats_relinked}")


if __name__ == "__main__":
    main()
