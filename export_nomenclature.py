#!/usr/bin/env python3
"""Export all subfamily data (nomenclature, distributions, hosts) to the IoNA website."""

import json
import re
import sqlite3
from collections import OrderedDict, defaultdict
from pathlib import Path

from db import connect as connect_db

_NOMENCLATURAL_ACT_RE = re.compile(
    r',?\s+(?:sp\.?\s*n(?:ov)?\.?|spec\.\s*nov\.?|gen\.\s*n(?:ov)?\.?'
    r'|comb\.\s*n(?:ov)?\.?|stat\.\s*n(?:ov)?\.?|subsp\.\s*n(?:ov)?\.?'
    r'|nom\.\s*n(?:ov)?\.?)',
    re.IGNORECASE,
)


def _strip_nomenclatural_acts(text):
    """Remove nomenclatural act annotations (sp. nov., comb. nov., etc.) from text."""
    if not text:
        return text
    result = _NOMENCLATURAL_ACT_RE.sub('', text)
    # Normalize whitespace that may result from removal
    result = re.sub(r'  +', ' ', result).strip()
    return result


DB_PATH = Path(__file__).parent / "data" / "ichneumonidae.db"
BASE_OUT_DIR = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data")
NOMENCLATURE_DIR = BASE_OUT_DIR / "nomenclature"
DISTRIBUTION_DIR = BASE_OUT_DIR / "distribution"
HOSTS_DIR = BASE_OUT_DIR / "hosts"


def _format_author_year(author, year):
    """Format 'Author,Year' string, omitting year if None.

    Handles semicolon-delimited full names from Pensoft imports:
    'Bordera, Santiago; Santos, Bernardo F.' → 'Bordera & Santos'
    """
    if not author:
        return None
    # Detect semicolon-delimited full-name format (Pensoft imports)
    if ";" in author:
        parts = [a.strip() for a in author.split(";") if a.strip()]
        surnames = [a.split(",")[0].strip() for a in parts]
        if len(surnames) > 2:
            author = f"{surnames[0]} et al."
        elif len(surnames) == 2:
            author = f"{surnames[0]} & {surnames[1]}"
        else:
            author = surnames[0] if surnames else author
    if year:
        return f"{author},{year}"
    return author


def _format_citation(authors, year):
    """Build a short citation string like 'Santos 2024' or 'Yu et al. 2016'."""
    if not authors:
        return None
    # Authors are semicolon-delimited: "Surname, Given; Surname, Given"
    author_list = [a.strip() for a in authors.split(";") if a.strip()]
    # Extract surname (part before first comma) from each author
    surnames = []
    for a in author_list:
        surname = a.split(",")[0].strip()
        surnames.append(surname)
    if len(surnames) == 0:
        return None
    if len(surnames) > 2:
        cite = f"{surnames[0]} et al."
    elif len(surnames) == 2:
        cite = f"{surnames[0]} & {surnames[1]}"
    else:
        cite = surnames[0]
    if year:
        cite += f" {year}"
    return cite


PRIMARY_ROLE = "taxapad_primary"

# How to walk from a fact table back to the subfamily that owns it.
_REF_JOINS = {
    "distributions": """
        JOIN distributions d ON d.id = rs.record_id
        JOIN species s ON d.species_id = s.id
    """,
    "host_records": """
        JOIN host_records hr ON hr.id = rs.record_id
        JOIN species s ON hr.parasitoid_species_id = s.id
    """,
}


def _primary_refs(cur, table_name, subfamily_name):
    """Map record_id -> list of primary-literature refs for one subfamily.

    The Taxapad catalogue rolls thousands of papers up into a single
    'Yu et al. 2016' attribution.  `record_sources` rows with role
    'taxapad_primary' hold the papers each fact actually rests on, so this
    pulls them in one query per table rather than one per record.

    Each ref is {"citationKey", "citation", "year"}, oldest first — the
    earliest ref is the first published record of that fact.
    """
    join = _REF_JOINS.get(table_name)
    if join is None:
        return {}
    cur.execute(f"""
        SELECT rs.record_id, src.citation_key, src.authors, src.year, src.doi
        FROM record_sources rs
        JOIN sources src ON rs.source_id = src.id
        {join}
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE rs.table_name = ?
          AND rs.role = ?
          AND UPPER(sf.name) = UPPER(?)
        ORDER BY rs.record_id, src.year, src.citation_key
    """, (table_name, PRIMARY_ROLE, subfamily_name))

    refs = defaultdict(list)
    for record_id, cite_key, authors, year, doi in cur.fetchall():
        refs[record_id].append({
            "citationKey": cite_key,
            "citation": _format_citation(authors, year) or cite_key,
            "year": year,
            "doi": doi,
        })
    return refs


def _primary_refs_counts(cur, table_name, subfamily_name):
    """(source_id, record_count) for each paper cited by one subfamily's records."""
    join = _REF_JOINS.get(table_name)
    if join is None:
        return []
    cur.execute(f"""
        SELECT rs.source_id, COUNT(DISTINCT rs.record_id)
        FROM record_sources rs
        {join}
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE rs.table_name = ?
          AND rs.role = ?
          AND UPPER(sf.name) = UPPER(?)
        GROUP BY rs.source_id
    """, (table_name, PRIMARY_ROLE, subfamily_name))
    return cur.fetchall()


def _ref_keys(refs, catalog_key):
    """Citation keys for one fact, oldest first, resolvable against sources.json.

    Primary literature leads.  A record Taxapad never gave papers for falls
    back to the catalogue key itself, so a missing entry means "no source
    recorded" rather than "source not exported".
    """
    if refs:
        return [r["citationKey"] for r in refs]
    return [catalog_key] if catalog_key else []


COMBINATION_ROLE = "taxapad_combination"
TYPE_ROLE = "taxapad_type"
# Combinations and type data entered from a paper directly (not via Taxapad)
# are cited with role 'primary'; both feed the same popup lines.
DIRECT_ROLE = "primary"
# Order the popup reads them in: what the type is, then whose and where.
TYPE_CATEGORY_ORDER = ["status", "sex", "designation", "locality",
                       "depository", "condition", "horizon"]
OD_ROLE = "taxapad_original_description"
LIT_ROLE = "taxapad_literature"
# An original description entered from the paper itself, not via Taxapad
# (e.g. a replacement name published after the 2016 catalogue).
DIRECT_OD_ROLE = "original_description"

# How to walk from each name table back to the subfamily that owns it, for the
# treatment links written by scripts/taxapad_link_literature.py.
_TREATMENT_JOINS = {
    "species": """
        JOIN species s ON s.id = rs.record_id
        JOIN genera g ON s.genus_id = g.id
    """,
    "species_synonyms": """
        JOIN species_synonyms y ON y.id = rs.record_id
        JOIN species s ON s.id = y.valid_species_id
        JOIN genera g ON s.genus_id = g.id
    """,
    "subspecies": """
        JOIN subspecies b ON b.id = rs.record_id
        JOIN species s ON s.id = b.species_id
        JOIN genera g ON s.genus_id = g.id
    """,
    "genera": """
        JOIN genera g ON g.id = rs.record_id
    """,
    "genus_synonyms": """
        JOIN genus_synonyms y ON y.id = rs.record_id
        JOIN genera g ON g.id = y.valid_genus_id
    """,
}


def _treatments(cur, subfamily_name):
    """{table_name: {record_id: [entry, ...]}} — what each paper did to a name.

    Taxapad records the act as well as the paper: original description,
    revision, description in a key, catalogue.  Until these were linked, a
    species' only taxonomy citation was the catalogue asserting it exists.

    One query per name table rather than one per name — a single subfamily's
    species carry tens of thousands of these.  The original description leads
    each list, the rest follow oldest first.
    """
    out = {}
    for table, join in _TREATMENT_JOINS.items():
        cur.execute(f"""
            SELECT rs.record_id, rs.role, rs.notes,
                   src.citation_key, src.authors, src.year, src.doi
            FROM record_sources rs
            JOIN sources src ON src.id = rs.source_id
            {join}
            JOIN subfamilies sf ON g.subfamily_id = sf.id
            WHERE rs.table_name = ?
              AND rs.role IN (?, ?, ?)
              AND UPPER(sf.name) = UPPER(?)
            ORDER BY rs.record_id, (rs.role NOT IN (?, ?)), src.year, src.citation_key
        """, (table, OD_ROLE, DIRECT_OD_ROLE, LIT_ROLE, subfamily_name, OD_ROLE, DIRECT_OD_ROLE))
        by_record = defaultdict(list)
        for rec_id, role, notes, key, authors, year, doi in cur.fetchall():
            by_record[rec_id].append({
                "citationKey": key,
                "citation": _format_citation(authors, year) or key,
                "year": year,
                "doi": doi,
                "treatment": notes or None,
                "isOriginal": role in (OD_ROLE, DIRECT_OD_ROLE),
            })
        out[table] = by_record
    return out


def _combinations(cur, subfamily_name):
    """{species_id: [placement, ...]} — which genus each source placed a name in.

    `original_genus` records only where a name was erected.  These are the
    placements published since, so the combination history reads as a cited
    sequence: *Megarhyssa nortoni* was described in `Rhyssa`, moved to
    `Megarhyssa (Thalessa)` by Provancher in 1873, and to `Megarhyssa` by Dalla
    Torre in 1902.

    Oldest first, by the earliest paper making each placement.
    """
    cur.execute("""
        SELECT c.species_id, c.id, c.genus_name, c.subgenus_name,
               src.citation_key, src.authors, src.year
        FROM species_combinations c
        JOIN species s ON s.id = c.species_id
        JOIN genera g ON g.id = s.genus_id
        JOIN subfamilies sf ON sf.id = g.subfamily_id
        LEFT JOIN record_sources rs
               ON rs.table_name = 'species_combinations'
              AND rs.record_id = c.id
              AND rs.role IN (?, ?)
        LEFT JOIN sources src ON src.id = rs.source_id
        WHERE UPPER(sf.name) = UPPER(?)
        ORDER BY c.species_id, src.year, src.citation_key
    """, (COMBINATION_ROLE, DIRECT_ROLE, subfamily_name))

    rows = defaultdict(dict)
    for sp_id, c_id, genus, subgenus, key, authors, year in cur.fetchall():
        entry = rows[sp_id].setdefault(c_id, {
            "genus": genus,
            "refs": [],
            "_year": None,
            "_citation": None,
        })
        if subgenus:
            entry["subgenus"] = subgenus
        if key and key not in entry["refs"]:
            entry["refs"].append(key)
            if entry["_year"] is None:
                entry["_year"] = year
                entry["_citation"] = _format_citation(authors, year)

    out = {}
    for sp_id, by_id in rows.items():
        placements = sorted(by_id.values(),
                            key=lambda e: (e["_year"] is None, e["_year"] or 0,
                                           e["genus"], e.get("subgenus", "")))
        ordered = []
        for entry in placements:
            # Short form of the earliest paper, so a combination line reads
            # without a lookup into sources.json.
            citation = entry.pop("_citation", None)
            entry.pop("_year", None)
            item = OrderedDict(genus=entry["genus"])
            if entry.get("subgenus"):
                item["subgenus"] = entry["subgenus"]
            if citation:
                item["citation"] = citation
            item["refs"] = entry["refs"]
            ordered.append(item)
        out[sp_id] = ordered
    return out


def _type_data(cur, subfamily_name):
    """{species_id: {category: [fact, ...]}} — primary type data, each cited.

    Grouped by category rather than flattened so the popup can lay out "female
    lectotype, Sweden, Lund, designated by Townes et al. 1965" without having
    to sort the parts itself.
    """
    cur.execute("""
        SELECT t.species_id, t.id, t.category, t.value, t.detail,
               src.citation_key, src.authors, src.year
        FROM species_type_data t
        JOIN species s ON s.id = t.species_id
        JOIN genera g ON g.id = s.genus_id
        JOIN subfamilies sf ON sf.id = g.subfamily_id
        LEFT JOIN record_sources rs
               ON rs.table_name = 'species_type_data'
              AND rs.record_id = t.id
              AND rs.role IN (?, ?)
        LEFT JOIN sources src ON src.id = rs.source_id
        WHERE UPPER(sf.name) = UPPER(?)
        ORDER BY t.species_id, t.category, src.year, src.citation_key
    """, (TYPE_ROLE, DIRECT_ROLE, subfamily_name))

    rows = defaultdict(dict)
    for sp_id, t_id, category, value, detail, key, authors, year in cur.fetchall():
        entry = rows[sp_id].setdefault(t_id, OrderedDict(
            category=category, value=value))
        if detail and "detail" not in entry:
            entry["detail"] = detail
        if key:
            refs = entry.setdefault("refs", [])
            if key not in refs:
                refs.append(key)
                if "citation" not in entry:
                    citation = _format_citation(authors, year)
                    if citation:
                        entry["citation"] = citation

    out = {}
    for sp_id, by_id in rows.items():
        grouped = defaultdict(list)
        for entry in by_id.values():
            category = entry.pop("category")
            grouped[category].append(entry)
        out[sp_id] = OrderedDict(
            (c, grouped[c]) for c in TYPE_CATEGORY_ORDER if c in grouped)
    return out


def _original_description(entries):
    """The original-description citation for one name, when Taxapad has one.

    Keys only, as everywhere else here — the reference text lives once in
    `{subfamily}_sources.json`.  A handful of names carry two competing claims;
    the list is ordered oldest first, so this keeps the earlier.
    """
    for entry in entries or ():
        if entry.get("isOriginal"):
            od = {"citationKey": entry["citationKey"], "citation": entry["citation"]}
            if entry.get("doi"):
                od["doi"] = entry["doi"]
            return od
    return None


def _get_species_bibliography(cur, species_id, has_record_sources,
                              treatment_entries=None):
    """Build bibliography entries for a species from record_sources + source_id fallback."""
    sources_by_id = {}

    if has_record_sources:
        # Get sources from record_sources for all related tables
        cur.execute("""
            SELECT DISTINCT src.id, src.citation_key, src.authors, src.year, src.doi,
                   rs.table_name
            FROM record_sources rs
            JOIN sources src ON rs.source_id = src.id
            WHERE (rs.table_name = 'species' AND rs.record_id = ?)
               OR (rs.table_name = 'distributions' AND rs.record_id IN
                   (SELECT id FROM distributions WHERE species_id = ?))
               OR (rs.table_name = 'host_records' AND rs.record_id IN
                   (SELECT id FROM host_records WHERE parasitoid_species_id = ?))
               OR (rs.table_name = 'species_synonyms' AND rs.record_id IN
                   (SELECT id FROM species_synonyms WHERE valid_species_id = ?))
        """, (species_id, species_id, species_id, species_id))
        for src_id, citation_key, authors, year, doi, table_name in cur.fetchall():
            if src_id not in sources_by_id:
                sources_by_id[src_id] = {
                    "citationKey": citation_key,
                    "citation": _format_citation(authors, year),
                    "doi": doi,
                    "data_types": set(),
                }
            dtype_map = {
                "species": "taxonomy",
                "distributions": "distribution",
                "host_records": "hosts",
                "species_synonyms": "synonymy",
            }
            sources_by_id[src_id]["data_types"].add(dtype_map.get(table_name, table_name))

    # Fallback: also check direct source_id FKs
    cur.execute("""
        SELECT DISTINCT src.id, src.citation_key, src.authors, src.year, src.doi, 'taxonomy' as dtype
        FROM species s
        JOIN sources src ON s.source_id = src.id
        WHERE s.id = ?
        UNION
        SELECT DISTINCT src.id, src.citation_key, src.authors, src.year, src.doi, 'distribution'
        FROM distributions d
        JOIN sources src ON d.source_id = src.id
        WHERE d.species_id = ?
        UNION
        SELECT DISTINCT src.id, src.citation_key, src.authors, src.year, src.doi, 'hosts'
        FROM host_records hr
        JOIN sources src ON hr.source_id = src.id
        WHERE hr.parasitoid_species_id = ?
        UNION
        SELECT DISTINCT src.id, src.citation_key, src.authors, src.year, src.doi, 'synonymy'
        FROM species_synonyms ss
        JOIN sources src ON ss.source_id = src.id
        WHERE ss.valid_species_id = ?
    """, (species_id, species_id, species_id, species_id))
    for src_id, citation_key, authors, year, doi, dtype in cur.fetchall():
        if src_id not in sources_by_id:
            sources_by_id[src_id] = {
                "citationKey": citation_key,
                "citation": _format_citation(authors, year),
                "doi": doi,
                "data_types": set(),
            }
        sources_by_id[src_id]["data_types"].add(dtype)

    # Keys plus data types only.  With the Taxapad primary literature linked
    # in, a well-collected species cites hundreds of papers; repeating the
    # author/year/DOI text here tripled the nomenclature files.  The text
    # lives once in `{subfamily}_sources.json`, keyed by `citationKey`.
    # What each paper actually did to this species, where Taxapad says so.
    # `data_types` only says a paper is cited somewhere under taxonomy; this
    # separates the original description from a passing catalogue entry.
    acts = defaultdict(set)
    for entry in treatment_entries or ():
        if entry.get("treatment"):
            acts[entry["citationKey"]].add(entry["treatment"])

    bib = []
    for entry in sources_by_id.values():
        if not entry.get("citationKey"):
            continue
        item = {
            "citationKey": entry["citationKey"],
            "citation": entry["citation"],
            "data_types": sorted(entry["data_types"]),
        }
        if entry["citationKey"] in acts:
            item["treatments"] = sorted(acts[entry["citationKey"]])
        bib.append(item)
    bib.sort(key=lambda x: (x["citation"] or "", x["citationKey"]))
    for item in bib:
        if item["citation"] is None:
            del item["citation"]
    return bib


def export_nomenclature(cur, subfamily_name, out_dir, has_annotations=True,
                        has_record_sources=False, bibliography_dir=None):
    """Export nomenclature JSON for a single subfamily."""
    cur.execute(
        "SELECT name, author, year FROM subfamilies WHERE UPPER(name) = UPPER(?)",
        (subfamily_name,)
    )
    subfam_row = cur.fetchone()
    if not subfam_row:
        return None
    subfam_author = _format_author_year(subfam_row[1], subfam_row[2])

    # Who described what, and who moved it where, fetched once per subfamily.
    treatments = _treatments(cur, subfamily_name)
    combinations = _combinations(cur, subfamily_name)
    type_data = _type_data(cur, subfamily_name)

    # For each name+subgenus combo pick the genus ID that has species attached
    # (re-imports created empty duplicate rows due to UNIQUE not enforcing NULLs).
    cur.execute("""
        SELECT g.id, g.name, g.subgenus, g.author, g.year, t.name as tribe_name
        FROM genera g
        LEFT JOIN tribes t ON g.tribe_id = t.id
        WHERE g.subfamily_id = (SELECT id FROM subfamilies WHERE UPPER(name) = UPPER(?))
        AND g.id = (
            SELECT g2.id FROM genera g2
            LEFT JOIN species sp ON sp.genus_id = g2.id AND sp.status = 'valid'
            WHERE g2.name = g.name
              AND (g2.subgenus IS g.subgenus)
              AND g2.subfamily_id = g.subfamily_id
            GROUP BY g2.id
            ORDER BY COUNT(sp.id) DESC, g2.id ASC
            LIMIT 1
        )
        ORDER BY g.name
    """, (subfamily_name,))
    genera_rows = cur.fetchall()

    genera = OrderedDict()
    bibliography = {}
    for g_id, g_name, g_subgenus, g_author, g_year, tribe_name in genera_rows:
        g_author_str = _format_author_year(g_author, g_year)

        # Genus synonyms
        cur.execute("""
            SELECT id, synonym_name, author, year, annotations
            FROM genus_synonyms WHERE valid_genus_id = ? ORDER BY synonym_name
        """, (g_id,))
        genus_syns = []
        for syn_id, syn_name, syn_author, syn_year, syn_annot in cur.fetchall():
            syn = {"name": syn_name, "author": _format_author_year(syn_author, syn_year)}
            syn["annotations"] = json.loads(syn_annot) if syn_annot else []
            syn_od = _original_description(treatments["genus_synonyms"].get(syn_id))
            if syn_od:
                syn["originalDescription"] = syn_od
            genus_syns.append(syn)

        # Species (join sources for DOI / pub LSID)
        annot_col = "s.annotations" if has_annotations else "NULL"
        cur.execute(f"""
            SELECT s.id, s.epithet, s.author, s.year, s.original_genus,
                   {annot_col}, s.notes, src.doi, s.zoobank_lsid
            FROM species s
            LEFT JOIN sources src ON s.source_id = src.id
            WHERE s.genus_id = ? AND s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)
            ORDER BY s.epithet
        """, (g_id,))
        species_rows = cur.fetchall()

        # A genus known only from fossils is left out entirely, not written as
        # an empty genus (those got genus pages and sidebar rows on the site).
        # A genus with no valid species at all is still exported.
        if not species_rows:
            cur.execute("""
                SELECT COUNT(*) FROM species s JOIN genera g2 ON g2.id = s.genus_id
                WHERE g2.name = ? AND g2.subgenus IS ? AND g2.subfamily_id =
                      (SELECT subfamily_id FROM genera WHERE id = ?)
                  AND s.status = 'valid' AND s.fossil = 1
            """, (g_name, g_subgenus, g_id))
            if cur.fetchone()[0]:
                continue

        species_dict = OrderedDict()
        for s_id, s_epithet, s_author, s_year, s_orig_genus, s_annot, s_notes, s_doi, s_zoobank_lsid in species_rows:
            s_author_str = _format_author_year(s_author, s_year)

            # Species synonyms (with citation)
            cur.execute("""
                SELECT ss.id, ss.synonym_epithet, ss.author, ss.year, ss.original_genus,
                       ss.annotations, src.authors as src_authors, src.year as src_year, src.doi
                FROM species_synonyms ss
                LEFT JOIN sources src ON ss.source_id = src.id
                WHERE ss.valid_species_id = ? ORDER BY ss.synonym_epithet
            """, (s_id,))
            sp_syns = []
            for syn_id, syn_ep, syn_a, syn_y, syn_og, syn_ann, src_auth, src_yr, src_doi in cur.fetchall():
                sp_syn = {"epithet": syn_ep, "author": _format_author_year(syn_a, syn_y)}
                if syn_og:
                    sp_syn["originalGenus"] = syn_og
                sp_syn["annotations"] = json.loads(syn_ann) if syn_ann else []
                cite = _format_citation(src_auth, src_yr)
                if cite:
                    sp_syn["citation"] = cite
                if src_doi:
                    sp_syn["doi"] = src_doi
                # The paper that erected the synonym, which is a different act
                # from the paper that later sank it into the accepted species.
                syn_od = _original_description(treatments["species_synonyms"].get(syn_id))
                if syn_od:
                    sp_syn["originalDescription"] = syn_od
                sp_syns.append(sp_syn)

            # Subspecies
            cur.execute("""
                SELECT id, epithet, author, year, original_genus
                FROM subspecies WHERE species_id = ? AND status = 'valid'
                ORDER BY epithet
            """, (s_id,))
            subspp_dict = OrderedDict()
            for ss_id, ss_ep, ss_a, ss_y, ss_og in cur.fetchall():
                ss_author_str = _format_author_year(ss_a, ss_y)
                cur.execute("""
                    SELECT synonym_epithet, author, year, original_genus, annotations
                    FROM subspecies_synonyms WHERE valid_subspecies_id = ? ORDER BY synonym_epithet
                """, (ss_id,))
                ss_syns = []
                for ssyn_ep, ssyn_a, ssyn_y, ssyn_og, ssyn_ann in cur.fetchall():
                    ss_syn = {"epithet": ssyn_ep, "author": _format_author_year(ssyn_a, ssyn_y)}
                    if ssyn_og:
                        ss_syn["originalGenus"] = ssyn_og
                    ss_syn["annotations"] = json.loads(ssyn_ann) if ssyn_ann else []
                    ss_syns.append(ss_syn)
                subspp_dict[ss_ep] = {
                    "epithet": ss_ep,
                    "author": ss_author_str,
                    "originalGenus": ss_og,
                    "annotations": [],
                    "synonyms": ss_syns
                }
                ss_od = _original_description(treatments["subspecies"].get(ss_id))
                if ss_od:
                    subspp_dict[ss_ep]["originalDescription"] = ss_od

            # Build a clickable source URL from DOI or ZooBank pub LSID
            source_url = None
            if s_doi:
                if s_doi.startswith("https://doi.org/") or s_doi.startswith("http://doi.org/"):
                    source_url = s_doi
                elif s_doi.startswith("urn:lsid:zoobank.org:pub:"):
                    uuid = s_doi.split(":")[-1]
                    source_url = f"https://zoobank.org/References/{uuid}"

            # Extract ZooBank act UUID from dedicated column (or legacy notes field)
            zoobank_act_uuid = None
            if s_zoobank_lsid:
                zoobank_act_uuid = s_zoobank_lsid.split(":")[-1]
            elif s_notes and s_notes.startswith("zoobank:urn:lsid:zoobank.org:act:"):
                zoobank_act_uuid = s_notes.split(":")[-1]

            sp_entry = {
                "epithet": s_epithet,
                "author": s_author_str,
                "originalGenus": s_orig_genus,
                "annotations": json.loads(s_annot) if s_annot else [],
                "synonyms": sp_syns,
                "subspecies": subspp_dict,
            }
            if source_url:
                sp_entry["sourceUrl"] = source_url
            if zoobank_act_uuid:
                sp_entry["zoobankActUuid"] = zoobank_act_uuid

            sp_treatments = treatments["species"].get(s_id)
            sp_od = _original_description(sp_treatments)
            if sp_od:
                sp_entry["originalDescription"] = sp_od

            sp_combinations = combinations.get(s_id)
            if sp_combinations:
                sp_entry["combinations"] = sp_combinations

            sp_types = type_data.get(s_id)
            if sp_types:
                sp_entry["typeData"] = sp_types

            # Bibliography lives in its own file — with the Taxapad primary
            # literature linked in, a single species can cite 300+ papers and
            # inline arrays made this file four times heavier for data the
            # catalogue and nomenclature views never read.
            bib = _get_species_bibliography(cur, s_id, has_record_sources,
                                            sp_treatments)
            if bib:
                sp_entry["referenceCount"] = len(bib)
                bibliography[f"{g_name} {s_epithet}"] = bib

            species_dict[s_epithet] = sp_entry

        g_key = f"{g_name} ({g_subgenus})" if g_subgenus else g_name
        genera[g_key] = {
            "name": g_name,
            "subgenus": g_subgenus,
            "author": g_author_str,
            "tribe": tribe_name,
            "annotations": [],
            "synonyms": genus_syns,
            "species": species_dict
        }
        g_od = _original_description(treatments["genera"].get(g_id))
        if g_od:
            genera[g_key]["originalDescription"] = g_od

        # Type species: genera.type_species_id (set by hand) wins over
        # type_designations (Taxapad and typeof imports). Looked up across
        # every row with this name, since duplicates of a genus row exist and
        # the designation may hang off one that has no species.
        cur.execute("""
            SELECT sg.name, s.epithet, s.author, s.year, td.designation_type, td.notes, s.original_genus
            FROM genera g2
            LEFT JOIN type_designations td ON td.genus_id = g2.id
            JOIN species s ON s.id = coalesce(g2.type_species_id, td.type_species_id)
            JOIN genera sg ON sg.id = s.genus_id
            WHERE g2.name = ? AND g2.subgenus IS ?
              AND g2.subfamily_id = (SELECT subfamily_id FROM genera WHERE id = ?)
            ORDER BY (g2.type_species_id IS NULL), g2.id
            LIMIT 1
        """, (g_name, g_subgenus, g_id))
        ts = cur.fetchone()
        if ts:
            ts_genus, ts_ep, ts_a, ts_y, ts_fix, ts_notes, ts_og = ts
            entry = {"genus": ts_genus, "epithet": ts_ep, "author": _format_author_year(ts_a, ts_y)}
            if ts_og and ts_og != ts_genus:
                entry["originalGenus"] = ts_og
            if ts_fix:
                entry["fixation"] = ts_fix
            m = re.search(r"nominal species (.+)$", ts_notes or "")
            if m:
                entry["nominal"] = m.group(1)
            genera[g_key]["typeSpecies"] = entry

    output = {
        "subfamily": subfam_row[0],
        "subfamilyAuthor": subfam_author,
        "genera": genera
    }

    out_file = out_dir / f"{subfamily_name.lower()}_nomenclature.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    if bibliography_dir is not None and bibliography:
        bib_file = (Path(bibliography_dir) /
                    f"{subfamily_name.lower()}_bibliography.json")
        with open(bib_file, "w", encoding="utf-8") as f:
            # No indent: purely machine-read, and pretty-printing doubles a
            # file that already runs to several megabytes per subfamily.
            json.dump({"subfamily": subfam_row[0],
                       "species": {k: bibliography[k] for k in sorted(bibliography)}},
                      f, ensure_ascii=False, separators=(",", ":"))

    genus_count = len(genera)
    species_count = sum(len(g["species"]) for g in genera.values())
    return {"genera": genus_count, "species": species_count,
            "bibliographies": len(bibliography)}


def export_distributions(cur, subfamily_name, out_dir):
    """Export distribution JSON for a single subfamily, with citations."""
    refs_by_record = _primary_refs(cur, "distributions", subfamily_name)
    cur.execute("""
        SELECT g.name, s.epithet, s.author, s.year, s.original_genus, r.name as region,
               src.citation_key as src_key, d.id
        FROM distributions d
        JOIN species s ON d.species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies subfam ON g.subfamily_id = subfam.id
        JOIN regions r ON d.region_id = r.id
        LEFT JOIN sources src ON d.source_id = src.id
        WHERE UPPER(subfam.name) = UPPER(?)
          AND s.status = 'valid'
          AND (s.fossil IS NULL OR s.fossil = 0)
        ORDER BY g.name, r.name, s.epithet
    """, (subfamily_name,))
    rows = cur.fetchall()

    by_genus = defaultdict(lambda: defaultdict(list))
    for (g_name, s_ep, s_author, s_year, s_orig, region,
         src_key, dist_id) in rows:
        author_year = _format_author_year(s_author, s_year) or ""
        if s_orig:
            sp_str = f"{g_name} {s_ep} ({author_year}) ({s_orig})"
        else:
            sp_str = f"{g_name} {s_ep} {author_year}"
        entry = {"species": sp_str,
                 "refs": _ref_keys(refs_by_record.get(dist_id), src_key)}
        by_genus[g_name][region].append(entry)

    output = OrderedDict()
    for g_name in sorted(by_genus):
        regions = by_genus[g_name]
        state_diversity = []
        for region in sorted(regions):
            entries = regions[region]
            # Deduplicate by species string
            seen = {}
            for e in entries:
                sp = e["species"]
                if sp not in seen:
                    seen[sp] = e
            deduped = sorted(seen.values(), key=lambda x: x["species"])
            state_diversity.append({
                "name": region,
                "density": len(deduped),
                "species": [e["species"] for e in deduped],
                "citations": {e["species"]: e["refs"]
                              for e in deduped if e["refs"]},
            })
        output[g_name] = {
            "genus": g_name,
            "stateDiversity": state_diversity
        }

    out_file = out_dir / f"{subfamily_name.lower()}_distribution.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    region_count = sum(len(g["stateDiversity"]) for g in output.values())
    return {"genera": len(output), "regions": region_count, "records": len(rows)}


def export_hosts(cur, subfamily_name, out_dir):
    """Export host records JSON for a single subfamily, with citations."""
    refs_by_record = _primary_refs(cur, "host_records", subfamily_name)
    cur.execute("""
        SELECT g.name, s.epithet, s.author, s.year,
               ht.family, ht.genus, ht.species, ht.subspecies, ht.plant_host,
               src.authors as src_authors, src.year as src_year,
               src.citation_key as src_key, hr.id
        FROM host_records hr
        JOIN species s ON hr.parasitoid_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies subfam ON g.subfamily_id = subfam.id
        JOIN host_taxa ht ON hr.host_id = ht.id
        LEFT JOIN sources src ON hr.source_id = src.id
        WHERE UPPER(subfam.name) = UPPER(?)
          AND s.status = 'valid'
          AND (s.fossil IS NULL OR s.fossil = 0)
        ORDER BY g.name, s.epithet, ht.family, ht.genus, ht.species
    """, (subfamily_name,))
    rows = cur.fetchall()

    by_species = defaultdict(lambda: {"author": "", "year": None, "hosts": []})
    for r in rows:
        key = f"{r[0]} {r[1]}"
        by_species[key]["author"] = r[2]
        by_species[key]["year"] = r[3]
        host = {"family": r[4]}
        if r[5]:
            host["genus"] = r[5]
        if r[6]:
            host["species"] = r[6]
        if r[7]:
            host["subspecies"] = r[7]
        if r[8]:
            host["plant_host"] = r[8]
        prim = refs_by_record.get(r[12])
        refs = _ref_keys(prim, r[11])
        if refs:
            host["refs"] = refs
        # Short form of the leading reference, so a host list reads without
        # a sources.json lookup; the catalogue stands in only when Taxapad
        # gave no primary literature.
        cite = prim[0]["citation"] if prim else _format_citation(r[9], r[10])
        if cite:
            host["citation"] = cite
        if prim and len(prim) > 1:
            host["refCount"] = len(prim)
        by_species[key]["hosts"].append(host)

    output = {
        "subfamily": subfamily_name,
        "species_count": len(by_species),
        "total_host_records": len(rows),
        "species": {sp: by_species[sp] for sp in sorted(by_species)}
    }

    out_file = out_dir / f"{subfamily_name.lower()}_hosts.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    return {"species": len(by_species), "records": len(rows)}


# Fields the site's post-export scripts write into data/figures/*.json and the
# DB never holds: resolve_pensoft_figure_urls.py (url, for figures the scrape
# left url-less), mirror_pensoft_figures.py (file, thumb, width, height) and
# classify_figure_species.py (species, scope, sex, habitus, year). Without
# them published-figures.js shows nothing, so a re-export must keep them.
_FIGURE_SITE_FIELDS = ("url", "file", "thumb", "width", "height",
                       "species", "scope", "sex", "habitus", "year")


def _figure_identity(sp_key, fig):
    return (sp_key, fig.get("sourceKey") or fig.get("source"),
            fig.get("label"), fig.get("caption"))


def _carry_over_figure_fields(out_file, output, db_source_keys=frozenset()):
    """Copy the site-side fields from the existing file onto matching figures.

    A figure matches on species, source, label and caption. One whose caption
    or label changed in the DB starts bare and needs the pipeline re-run.
    A url already set from the DB always wins over the carried one.

    Figures added to the JSON by hand (the Psyche, PLOS and SciELO papers, which
    have no pensoft_articles row) are kept whole: any old figure whose sourceKey
    is not one the DB exports figures for. Without this a re-export silently
    dropped them (50 Porter Psyche figures, 2026-11-30).
    """
    if not out_file.exists():
        return
    try:
        with open(out_file, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, json.JSONDecodeError):
        return
    previous = {}
    for sp_key, entry in old.items():
        for fig in (entry or {}).get("figures", []):
            previous.setdefault(_figure_identity(sp_key, fig), fig)
    for sp_key, entry in output.items():
        for fig in entry["figures"]:
            prev = previous.get(_figure_identity(sp_key, fig))
            if not prev:
                continue
            for field in _FIGURE_SITE_FIELDS:
                if field in prev and field not in fig:
                    fig[field] = prev[field]
    for sp_key, entry in old.items():
        for fig in (entry or {}).get("figures", []):
            key = fig.get("sourceKey")
            if key and key not in db_source_keys:
                output.setdefault(sp_key, {"figures": []})["figures"].append(fig)
    for sp_key in sorted(output):
        output[sp_key] = output.pop(sp_key)


def export_figures(cur, subfamily_name, out_dir):
    """Export Pensoft figures JSON for a single subfamily."""
    cur.execute("""
        SELECT g.name, s.epithet, pf.figure_label, pf.caption, pf.image_url,
               pa.authors, pa.year, src.citation_key
        FROM pensoft_figures pf
        JOIN pensoft_articles pa ON pf.pensoft_article_id = pa.id
        LEFT JOIN sources src ON pa.source_id = src.id
        LEFT JOIN species s ON pf.linked_species_id = s.id
        LEFT JOIN genera g ON COALESCE(s.genus_id, pf.linked_genus_id) = g.id
        JOIN subfamilies subfam ON g.subfamily_id = subfam.id
        WHERE UPPER(subfam.name) = UPPER(?)
          AND (s.id IS NULL OR (s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)))
        ORDER BY g.name, s.epithet
    """, (subfamily_name,))
    rows = cur.fetchall()

    if not rows:
        return None

    by_species = defaultdict(list)
    for g_name, epithet, label, caption, url, authors, year, citation_key in rows:
        sp_key = f"{g_name} {epithet}" if epithet else g_name
        fig = {}
        if label:
            fig["label"] = label
        if caption:
            fig["caption"] = _strip_nomenclatural_acts(caption)
        if url:
            # Resolve relative filenames to full Pensoft CDN URLs
            if url and not url.startswith("http"):
                url = f"https://binary.pensoft.net/fig/{url}"
            fig["url"] = url
        cite = _format_citation(authors, year)
        if cite:
            fig["source"] = cite
        if citation_key:
            fig["sourceKey"] = citation_key
        by_species[sp_key].append(fig)

    output = {sp: {"figures": figs} for sp, figs in sorted(by_species.items())}

    out_file = out_dir / f"{subfamily_name.lower()}_figures.json"
    db_source_keys = {k for (k,) in cur.execute(
        "SELECT DISTINCT src.citation_key FROM pensoft_articles pa JOIN sources src ON src.id = pa.source_id")}
    _carry_over_figure_fields(out_file, output, db_source_keys)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    return {"species": len(output), "figures": len(rows)}


def export_keys(cur, subfamily_name, out_dir):
    """Export identification keys JSON for a single subfamily."""
    cur.execute("""
        SELECT k.id, k.title, k.key_type, k.scope_region, k.num_couplets,
               src.authors, src.year, src.doi, src.citation_key
        FROM identification_keys k
        LEFT JOIN sources src ON k.source_id = src.id
        LEFT JOIN subfamilies sf ON k.scope_subfamily_id = sf.id
        LEFT JOIN tribes t ON k.scope_tribe_id = t.id
        LEFT JOIN genera g ON k.scope_genus_id = g.id
        LEFT JOIN subfamilies sf2 ON g.subfamily_id = sf2.id
        LEFT JOIN subfamilies sf3 ON t.subfamily_id = sf3.id
        -- Resolve subfamily via pensoft_article → species → genus → subfamily
        LEFT JOIN pensoft_articles pa ON k.pensoft_article_id = pa.id
        LEFT JOIN sources pa_src ON pa.source_id = pa_src.id
        LEFT JOIN species sp_link ON sp_link.source_id = pa_src.id
        LEFT JOIN genera g_link ON sp_link.genus_id = g_link.id
        LEFT JOIN subfamilies sf4 ON g_link.subfamily_id = sf4.id
        WHERE UPPER(COALESCE(sf.name, sf2.name, sf3.name, sf4.name, '')) = UPPER(?)
          -- key_type 'excluded' (reason in notes): not a usable ichneumonid key,
          -- e.g. a braconid key in a mixed paper or a two-lead insertion into
          -- another author's key. The paper->species route above would
          -- otherwise still file it under a subfamily.
          AND COALESCE(k.key_type, '') != 'excluded'
        GROUP BY k.id
        ORDER BY k.title
    """, (subfamily_name,))
    keys_rows = cur.fetchall()

    if not keys_rows:
        return None

    keys = []
    for key_id, title, key_type, region, num_couplets, authors, year, doi, citation_key in keys_rows:
        # Resolve scope genus: try scope_genus_id, then article's species
        scope_genus = None
        cur.execute("SELECT scope_genus_id, pensoft_article_id, "
                    "scope_subfamily_id, scope_tribe_id "
                    "FROM identification_keys WHERE id=?", (key_id,))
        k_row = cur.fetchone()
        row_has_broader_scope = bool(k_row and (k_row[2] or k_row[3]))
        if k_row and k_row[0]:
            cur.execute("SELECT name FROM genera WHERE id=?", (k_row[0],))
            g = cur.fetchone()
            if g:
                scope_genus = g[0]
        # Only infer a genus for keys that have no broader scope of their own.
        # Several distinct papers share one `sources` row, so this route can
        # otherwise pull a genus out of a different article and mislabel a
        # subfamily-wide key with it.
        if (not scope_genus and k_row and k_row[1]
                and not row_has_broader_scope):
            # Reached through the article's `sources` row, which several
            # articles can share — so only trust it when this source belongs
            # to exactly one article, otherwise it names a sibling paper's
            # genus.
            cur.execute("""
                SELECT DISTINCT g.name FROM species s
                JOIN genera g ON s.genus_id = g.id
                JOIN sources src ON s.source_id = src.id
                JOIN pensoft_articles pa ON pa.source_id = src.id
                WHERE pa.id = ?
                  AND (SELECT COUNT(*) FROM pensoft_articles pa2
                       WHERE pa2.source_id = pa.source_id) = 1
            """, (k_row[1],))
            genera = [r[0] for r in cur.fetchall()]
            if len(genera) == 1:
                scope_genus = genera[0]

        # Get couplets
        cur.execute("""
            SELECT couplet_number, lead_label, character_text, result_type,
                   result_couplet, result_taxon_name,
                   result_species_id, result_genus_id, figure_refs
            FROM key_couplets WHERE key_id = ?
            ORDER BY sort_order, couplet_number, lead_label
        """, (key_id,))

        couplets = []
        for (cn, label, char_text, res_type, res_couplet,
             res_taxon, res_sp_id, res_g_id, fig_refs) in cur.fetchall():
            couplet = {
                "number": cn,
                "label": label,
                "text": _strip_nomenclatural_acts(char_text),
                "resultType": res_type,
            }
            if res_type == "couplet" and res_couplet is not None:
                couplet["nextCouplet"] = res_couplet
            if res_type == "taxon" and res_taxon:
                couplet["taxonName"] = _strip_nomenclatural_acts(res_taxon)
            if res_sp_id:
                # Resolve to full name and genus
                cur.execute(
                    "SELECT g.name, s.epithet FROM species s "
                    "JOIN genera g ON s.genus_id = g.id WHERE s.id=?",
                    (res_sp_id,))
                sp = cur.fetchone()
                if sp:
                    couplet["resolvedSpecies"] = f"{sp[0]} {sp[1]}"
                    if not res_g_id:
                        couplet["resolvedGenus"] = sp[0]
            if res_g_id:
                cur.execute("SELECT name FROM genera WHERE id=?", (res_g_id,))
                gr = cur.fetchone()
                if gr:
                    couplet["resolvedGenus"] = gr[0]
            if fig_refs:
                try:
                    couplet["figureRefs"] = json.loads(fig_refs)
                except (json.JSONDecodeError, TypeError):
                    pass
            couplets.append(couplet)

        clean_title = (title or "").lstrip("\ufeff").strip()
        # Name the genus in titles that don't already carry one — either by
        # filling it into a generic "Key to species", so we don't end up with
        # "Key to Megarhyssa species — Key to species — Females", or by
        # prefixing a bare qualifier like "Females".
        if scope_genus and clean_title and scope_genus not in clean_title:
            generic = re.match(
                r'^(identification\s+)?key\s+to\s+(the\s+)?species\b', clean_title, re.I)
            if generic:
                clean_title = (f"Key to {scope_genus} species"
                               + clean_title[generic.end():])
            else:
                clean_title = f"Key to {scope_genus} species — {clean_title}"
        elif not scope_genus and clean_title and row_has_broader_scope:
            # A subfamily- or tribe-wide key headed just "Key to species"
            # (the paper's own heading) reads as a key to every species.
            # Name its taxon, and its region when the row records one.
            generic = re.match(
                r'^(identification\s+)?key\s+to\s+(the\s+)?species\b', clean_title, re.I)
            if generic:
                if k_row[3]:
                    cur.execute("SELECT name FROM tribes WHERE id=?", (k_row[3],))
                else:
                    cur.execute("SELECT name FROM subfamilies WHERE id=?", (k_row[2],))
                t = cur.fetchone()
                taxon = t[0].strip().capitalize() if t and t[0] else None
                if taxon or region:
                    where = f"{region} " if region else ""
                    clean_title = (f"Key to {where}species"
                                   + (f" of {taxon}" if taxon else "")
                                   + clean_title[generic.end():])

        key_entry = {
            "title": clean_title,
            "keyType": key_type,
            "couplets": couplets,
        }
        if scope_genus:
            key_entry["scopeGenus"] = scope_genus
        if region:
            key_entry["region"] = region
        cite = _format_citation(authors, year)
        if cite:
            key_entry["source"] = cite
        if citation_key:
            key_entry["sourceKey"] = citation_key
        if doi:
            if doi.startswith("urn:lsid:zoobank.org:pub:"):
                key_entry["sourceUrl"] = f"https://zoobank.org/References/{doi.split(':')[-1]}"
            elif doi.startswith("10."):
                key_entry["sourceUrl"] = f"https://doi.org/{doi}"
            else:
                key_entry["doi"] = doi
        keys.append(key_entry)

    out_file = out_dir / f"{subfamily_name.lower()}_keys.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({"subfamily": subfamily_name, "keys": keys}, f,
                  ensure_ascii=False, indent=2)

    total_couplets = sum(len(k["couplets"]) for k in keys)
    return {"keys": len(keys), "couplets": total_couplets}


def export_treatments(cur, subfamily_name, out_dir):
    """Export Pensoft treatment data JSON for a single subfamily."""
    cur.execute("""
        SELECT pt.genus_name, pt.species_epithet, pt.author, pt.year,
               pt.treatment_type, pt.diagnosis, pt.type_locality,
               pt.material_examined, pt.biology_text, pt.distribution_text,
               pt.linked_species_id, pt.linked_genus_id,
               pa.authors AS article_authors, pa.year AS article_year,
               src.doi, src.citation_key AS src_citation_key, pa.pensoft_id, pa.journal
        FROM pensoft_treatments pt
        JOIN pensoft_articles pa ON pt.pensoft_article_id = pa.id
        LEFT JOIN sources src ON pa.source_id = src.id
        LEFT JOIN species s ON pt.linked_species_id = s.id
        LEFT JOIN genera g ON COALESCE(s.genus_id, pt.linked_genus_id) = g.id
        LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE UPPER(sf.name) = UPPER(?)
          AND (s.id IS NULL OR (s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)))
        ORDER BY pt.genus_name, pt.species_epithet
    """, (subfamily_name,))
    rows = cur.fetchall()

    if not rows:
        return None

    treatments = []
    for (genus_name, epithet, author, year, treat_type, diagnosis,
         type_locality, material, biology, distribution,
         linked_sp_id, linked_g_id,
         article_authors, article_year, doi, src_citation_key, pensoft_id, journal_key) in rows:

        entry = {
            "genus": genus_name,
            "epithet": epithet,
            "author": f"{author}, {year}" if author and year else (author or None),
            "treatmentType": treat_type,
        }
        if diagnosis:
            entry["diagnosis"] = _strip_nomenclatural_acts(diagnosis)
        if type_locality:
            entry["typeLocality"] = _strip_nomenclatural_acts(type_locality)
        if distribution:
            entry["distribution"] = _strip_nomenclatural_acts(
                distribution.lstrip("Distribution.").lstrip("Distribution:").strip()
            )
        if biology:
            entry["biology"] = _strip_nomenclatural_acts(biology)
        if material:
            entry["materialExamined"] = _strip_nomenclatural_acts(material)

        cite = _format_citation(article_authors, article_year)
        if cite:
            entry["source"] = cite
        if src_citation_key:
            entry["sourceKey"] = src_citation_key
        if doi and doi.startswith("10."):
            entry["sourceUrl"] = f"https://doi.org/{doi}"
        if pensoft_id and journal_key:
            _PENSOFT_HOSTS = {
                "zookeys": "zookeys.pensoft.net", "jhr": "jhr.pensoft.net",
                "dez": "dez.pensoft.net", "zse": "zse.pensoft.net",
                "afriinvertebr": "africaninvertebrates.pensoft.net",
                "asp": "asp.pensoft.net",
            }
            host = _PENSOFT_HOSTS.get(journal_key, f"{journal_key}.pensoft.net")
            entry["pensoftArticleUrl"] = f"https://{host}/article/{pensoft_id}/"

        treatments.append(entry)

    out_file = out_dir / f"{subfamily_name.lower()}_treatments.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({"subfamily": subfamily_name, "treatments": treatments}, f,
                  ensure_ascii=False, indent=2)

    return {"treatments": len(treatments)}


def export_monograph_treatments(cur, subfamily_name, out_dir):
    """Export verbatim cleaned-up text from older monographs (e.g.,
    Townes & Townes 1962). Output: per-subfamily JSON keyed by taxon name
    so the IoNA pages can render the full prose body.
    """
    has_figure_refs = has_column(cur, "monograph_treatments", "figure_refs")
    refs_select = ", mt.figure_refs" if has_figure_refs else ""
    cur.execute(f"""
        SELECT mt.taxon_kind, mt.taxon_name_raw, mt.author_raw, mt.body_md,
               mt.source_page,
               g.name, s.epithet, ss.epithet,
               src.citation_key, src.authors, src.year, src.doi{refs_select}
        FROM monograph_treatments mt
        LEFT JOIN genera g ON mt.linked_genus_id = g.id
        LEFT JOIN species s ON mt.linked_species_id = s.id
        LEFT JOIN subspecies ss ON mt.linked_subspecies_id = ss.id
        LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id
        LEFT JOIN sources src ON mt.source_id = src.id
        WHERE UPPER(sf.name) = UPPER(?)
          AND (s.id IS NULL OR (s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)))
        ORDER BY mt.taxon_kind, g.name, s.epithet, ss.epithet
    """, (subfamily_name,))
    rows = cur.fetchall()
    if not rows:
        return None

    by_taxon = {}
    for row in rows:
        (taxon_kind, name_raw, author_raw, body_md, source_page,
         genus_name, species_epithet, subspecies_epithet,
         src_key, src_authors, src_year, doi) = row[:12]
        figure_refs_raw = row[12] if has_figure_refs and len(row) > 12 else None
        if taxon_kind == "genus" and genus_name:
            key = genus_name
        elif taxon_kind == "species" and genus_name and species_epithet:
            key = f"{genus_name} {species_epithet}"
        elif taxon_kind == "subspecies" and genus_name and species_epithet and subspecies_epithet:
            # The current trinomial, as for species: a work may print the
            # taxon as a binomial (Porter 1977's Agonocryptus discoidaloides).
            key = f"{genus_name} {species_epithet} {subspecies_epithet}"
        else:
            key = name_raw
        entry = {
            "taxon_kind": taxon_kind,
            "name": name_raw,
            "author": author_raw,
            "body_md": body_md,
            "source": _format_citation(src_authors, src_year) or src_key,
            "sourceKey": src_key,
        }
        # A work printed under an older combination or a synonym (Porter's
        # Cryptanura vallis, now C. ectypa): the card says "as <printed>".
        if taxon_kind in ("species", "subspecies") and key != name_raw and species_epithet:
            entry["printedName"] = name_raw
        if doi and doi.startswith("10."):
            entry["sourceUrl"] = f"https://doi.org/{doi}"
        if source_page:
            entry["sourcePage"] = source_page
        if figure_refs_raw:
            try:
                refs = json.loads(figure_refs_raw)
                if refs:
                    entry["figureRefs"] = refs
            except (json.JSONDecodeError, TypeError):
                pass
        by_taxon.setdefault(key, []).append(entry)

    # The IoNA file is shared with site-side builders (build_gauld_1988_treatments.py,
    # build_cresson_treatments.py, build_monograph_treatments.py) whose treatments
    # never enter this DB. Overwriting the file wiped them: Townes 1962 and Heinrich
    # 1977 in September, Gauld 1988 and Cresson on 2026-10-19. So entries written
    # here carry "origin": "ichdb" and only those are replaced. A source a builder
    # already supplies to the file belongs to that builder: the DB's Townes 1962
    # rows are an April trial on Agrothereutes that the pipeline superseded.
    for entries in by_taxon.values():
        for e in entries:
            e["origin"] = "ichdb"
    out_file = out_dir / f"{subfamily_name.lower()}_monograph_treatments.json"
    doc = {"subfamily": subfamily_name}
    existing = {}
    if out_file.exists():
        with open(out_file, encoding="utf-8") as f:
            doc = json.load(f)
        for key, entries in doc.get("treatments", {}).items():
            existing[key] = [entries] if isinstance(entries, dict) else entries
    built = {e.get("sourceKey") for v in existing.values() for e in v if e.get("origin") != "ichdb"}
    merged = {}
    kept = 0
    for key in set(by_taxon) | set(existing):
        ours = [e for e in by_taxon.get(key, []) if e["sourceKey"] not in built]
        # Put ours back where the last export's entries sat, so the builders
        # (which append their own) and this export agree on the order.
        out, placed = [], False
        for e in existing.get(key, []):
            if e.get("origin") != "ichdb":
                out.append(e)
                kept += 1
            elif not placed:
                out.extend(ours)
                placed = True
        if not placed:
            out.extend(ours)
        if out:
            merged[key] = out
    by_taxon = merged
    doc["treatments"] = dict(sorted(by_taxon.items()))
    # Same header and serialisation as build_monograph_treatments.merge_with_existing,
    # so its --check does not see a file this export touched as stale.
    sources = {e.get("sourceKey") for v in by_taxon.values() for e in v if e.get("sourceKey")}
    if len(sources) > 1:
        doc.pop("source", None)
        doc.pop("sourceKey", None)
        doc["sources"] = sorted(sources)
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return {"treatments": len(rows), "taxa": len(by_taxon), "kept": kept}


def export_monograph_figures(cur, subfamily_name, out_dir):
    """Export monograph figures JSON for a single subfamily.

    Output shape: {"subfamily": X, "figures": {<figure_number>: {...}}}
    Keyed by figure_number so the IoNA frontend can O(1) look up by the
    `figureRefs` values in monograph treatments. Figures not linked to any
    taxon in this subfamily are still included if any treatment in the
    subfamily references them.
    """
    # Pull all figures referenced by any monograph_treatment in this subfamily
    # (via figure_refs JSON array), plus any figures directly caption-linked
    # to a taxon in this subfamily. Union both sets.
    cur.execute("""
        WITH sf_treatments AS (
            SELECT mt.id, mt.source_id, mt.figure_refs
            FROM monograph_treatments mt
            LEFT JOIN genera g ON mt.linked_genus_id = g.id
            LEFT JOIN species s ON mt.linked_species_id = s.id
            LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id
            WHERE UPPER(sf.name) = UPPER(?)
              AND (s.id IS NULL OR (s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)))
        )
        SELECT DISTINCT mf.id, mf.figure_label, mf.figure_number, mf.caption,
               mf.page_num, mf.image_path,
               src.citation_key, src.authors, src.year
        FROM monograph_figures mf
        JOIN sources src ON mf.source_id = src.id
        WHERE mf.source_id IN (SELECT DISTINCT source_id FROM sf_treatments)
        ORDER BY mf.figure_number, mf.page_num
    """, (subfamily_name,))
    rows = cur.fetchall()
    if not rows:
        return None

    figures = {}
    for (fig_id, label, number, caption, page_num, image_path,
         src_key, authors, year) in rows:
        if number is None:
            continue
        entry = {
            "label": label,
            "number": number,
            "imagePath": image_path,
        }
        if caption:
            entry["caption"] = caption
        if page_num:
            entry["page"] = page_num
        cite = _format_citation(authors, year)
        if cite:
            entry["source"] = cite
        if src_key:
            entry["sourceKey"] = src_key
        # Multiple figures can share the same number across different monographs;
        # key by "{number}" but allow list values if collision occurs.
        key = str(number)
        existing = figures.get(key)
        if existing is None:
            figures[key] = entry
        elif isinstance(existing, list):
            existing.append(entry)
        else:
            figures[key] = [existing, entry]

    out_file = out_dir / f"{subfamily_name.lower()}_monograph_figures.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({"subfamily": subfamily_name, "figures": figures}, f,
                  ensure_ascii=False, indent=2)
    return {"figures": len(rows), "numbers": len(figures)}


def export_sources(cur, subfamily_name, out_dir):
    """Export sources JSON for a single subfamily from source_subfamilies."""
    # Every paper any of this subfamily's records points at, by either route:
    # the direct source_id FKs and the record_sources layer (which is where the
    # Taxapad primary literature lives).  This file is the resolution table for
    # every citation key emitted in the subfamily's other exports, so a path
    # missing here shows up as an unresolvable key on the site.
    scoped = """
        SELECT s.id FROM species s
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE UPPER(sf.name) = UPPER(?)
    """
    cur.execute(f"""
        SELECT DISTINCT src.id, src.citation_key, src.authors, src.year,
               src.title, src.journal, src.volume, src.pages, src.doi
        FROM sources src
        WHERE src.id IN (
                SELECT ss.source_id FROM source_subfamilies ss
                JOIN subfamilies sf ON ss.subfamily_id = sf.id
                WHERE UPPER(sf.name) = UPPER(?)
            )
           OR src.id IN (SELECT sp.source_id FROM species sp
                         WHERE sp.id IN ({scoped}))
           OR src.id IN (SELECT d.source_id FROM distributions d
                         WHERE d.species_id IN ({scoped}))
           OR src.id IN (SELECT hr.source_id FROM host_records hr
                         WHERE hr.parasitoid_species_id IN ({scoped}))
           OR src.id IN (SELECT sy.source_id FROM species_synonyms sy
                         WHERE sy.valid_species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         WHERE rs.table_name = 'species'
                           AND rs.record_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN distributions d ON rs.record_id = d.id
                         WHERE rs.table_name = 'distributions'
                           AND d.species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN host_records hr ON rs.record_id = hr.id
                         WHERE rs.table_name = 'host_records'
                           AND hr.parasitoid_species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN species_synonyms sy ON rs.record_id = sy.id
                         WHERE rs.table_name = 'species_synonyms'
                           AND sy.valid_species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN subspecies b ON rs.record_id = b.id
                         WHERE rs.table_name = 'subspecies'
                           AND b.species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN species_combinations sc ON rs.record_id = sc.id
                         WHERE rs.table_name = 'species_combinations'
                           AND sc.species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN species_type_data td ON rs.record_id = td.id
                         WHERE rs.table_name = 'species_type_data'
                           AND td.species_id IN ({scoped}))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN genera g2 ON rs.record_id = g2.id
                         JOIN subfamilies sf2 ON g2.subfamily_id = sf2.id
                         WHERE rs.table_name = 'genera'
                           AND UPPER(sf2.name) = UPPER(?))
           OR src.id IN (SELECT rs.source_id FROM record_sources rs
                         JOIN genus_synonyms gy ON rs.record_id = gy.id
                         JOIN genera g3 ON gy.valid_genus_id = g3.id
                         JOIN subfamilies sf3 ON g3.subfamily_id = sf3.id
                         WHERE rs.table_name = 'genus_synonyms'
                           AND UPPER(sf3.name) = UPPER(?))
    """, (subfamily_name,) * 14)
    rows = cur.fetchall()

    if not rows:
        return None

    # Build data type lookup: source_id -> set of data types
    dtype_map = {}
    # species
    cur.execute("""
        SELECT DISTINCT s.source_id, 'taxonomy'
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE s.source_id IS NOT NULL
          AND UPPER(sf.name) = UPPER(?)
          AND s.status = 'valid'
          AND (s.fossil IS NULL OR s.fossil = 0)
    """, (subfamily_name,))
    for src_id, dtype in cur.fetchall():
        dtype_map.setdefault(src_id, set()).add(dtype)

    # distributions
    cur.execute("""
        SELECT DISTINCT d.source_id, 'distribution'
        FROM distributions d
        JOIN species s ON d.species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE d.source_id IS NOT NULL
          AND UPPER(sf.name) = UPPER(?)
          AND s.status = 'valid'
          AND (s.fossil IS NULL OR s.fossil = 0)
    """, (subfamily_name,))
    for src_id, dtype in cur.fetchall():
        dtype_map.setdefault(src_id, set()).add(dtype)

    # host records
    cur.execute("""
        SELECT DISTINCT hr.source_id, 'hosts'
        FROM host_records hr
        JOIN species s ON hr.parasitoid_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE hr.source_id IS NOT NULL
          AND UPPER(sf.name) = UPPER(?)
          AND s.status = 'valid'
          AND (s.fossil IS NULL OR s.fossil = 0)
    """, (subfamily_name,))
    for src_id, dtype in cur.fetchall():
        dtype_map.setdefault(src_id, set()).add(dtype)

    # identification keys
    cur.execute("""
        SELECT DISTINCT k.source_id, 'keys'
        FROM identification_keys k
        LEFT JOIN subfamilies sf ON k.scope_subfamily_id = sf.id
        LEFT JOIN genera g ON k.scope_genus_id = g.id
        LEFT JOIN subfamilies sf2 ON g.subfamily_id = sf2.id
        WHERE k.source_id IS NOT NULL
          AND UPPER(COALESCE(sf.name, sf2.name, '')) = UPPER(?)
    """, (subfamily_name,))
    for src_id, dtype in cur.fetchall():
        dtype_map.setdefault(src_id, set()).add(dtype)

    # Data types and per-source record counts from the record_sources layer.
    counts = defaultdict(lambda: defaultdict(int))
    for table_name, dtype in (("distributions", "distribution"),
                              ("host_records", "hosts")):
        for src_id, n in _primary_refs_counts(cur, table_name, subfamily_name):
            dtype_map.setdefault(src_id, set()).add(dtype)
            counts[src_id][dtype] = n

    sources = []
    for src_id, cite_key, authors, year, title, journal, volume, pages, doi in rows:
        entry = {"citationKey": cite_key}
        if authors:
            entry["authors"] = authors
        if year:
            entry["year"] = year
        if title:
            entry["title"] = title
        if journal:
            entry["journal"] = journal
        if volume:
            entry["volume"] = volume
        if pages:
            entry["pages"] = pages
        if doi:
            entry["doi"] = doi
        dtypes = dtype_map.get(src_id)
        if dtypes:
            entry["dataTypes"] = sorted(dtypes)
        if counts.get(src_id):
            entry["recordCounts"] = dict(counts[src_id])
        sources.append(entry)

    # Sort by first author surname, then year
    def sort_key(s):
        authors = s.get("authors", "")
        first_surname = authors.split(",")[0].strip() if authors else ""
        return (first_surname.lower(), s.get("year") or 0)

    sources.sort(key=sort_key)

    output = {
        "subfamily": subfamily_name,
        "sources": sources,
    }

    out_file = out_dir / f"{subfamily_name.lower()}_sources.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    return {"sources": len(sources)}


def has_column(cur, table, column):
    cur.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cur.fetchall())


def has_table(cur, table):
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    return cur.fetchone() is not None


def run_export(db_path=None, base_out_dir=None):
    """Run full export. Returns a summary dict. Used by both CLI and admin app."""
    db = db_path or DB_PATH
    out_base = Path(base_out_dir) if base_out_dir else BASE_OUT_DIR
    nom_dir = out_base / "nomenclature"
    dist_dir = out_base / "distribution"
    hosts_dir = out_base / "hosts"
    figures_dir = out_base / "figures"
    # data/keys/ holds the hand-authored key CSVs; pensoft-key.js fetches the
    # scraped keys from data/scraped_keys/, so that is where they belong.
    keys_dir = out_base / "scraped_keys"
    treatments_dir = out_base / "treatments"
    monograph_dir = out_base / "monograph_treatments"
    monograph_figures_dir = out_base / "monograph_figures"
    sources_dir = out_base / "sources"
    bibliography_dir = out_base / "bibliography"
    for d in (nom_dir, dist_dir, hosts_dir, figures_dir, keys_dir, treatments_dir,
              monograph_dir, monograph_figures_dir, sources_dir, bibliography_dir):
        d.mkdir(parents=True, exist_ok=True)

    conn = connect_db(db_path=db)
    cur = conn.cursor()

    annot_ready = has_column(cur, "species", "annotations")
    if not annot_ready:
        print("NOTE: species.annotations column not found — "
              "exporting with empty annotations.\n")

    rs_ready = has_table(cur, "record_sources")
    fig_ready = has_table(cur, "pensoft_figures")
    ss_ready = has_table(cur, "source_subfamilies")
    mono_ready = has_table(cur, "monograph_treatments")
    mono_fig_ready = has_table(cur, "monograph_figures")

    cur.execute("SELECT name FROM subfamilies ORDER BY name")
    subfamilies = [row[0] for row in cur.fetchall()]

    results = []
    for subfam in subfamilies:
        print(f"{subfam}")
        nom = export_nomenclature(cur, subfam, nom_dir, has_annotations=annot_ready,
                                  has_record_sources=rs_ready,
                                  bibliography_dir=bibliography_dir)
        if nom is None:
            print(f"  SKIP: not found in DB")
            continue
        dist = export_distributions(cur, subfam, dist_dir)
        hosts = export_hosts(cur, subfam, hosts_dir)
        print(f"  nomenclature: {nom['genera']} genera, {nom['species']} species")
        if nom.get("bibliographies"):
            print(f"  bibliography: {nom['bibliographies']} species reference lists")
        print(f"  distributions: {dist['records']} records across {dist['regions']} regions")
        print(f"  hosts: {hosts['records']} host records for {hosts['species']} species")

        result_entry = {
            "subfamily": subfam,
            "nomenclature": nom,
            "distributions": dist,
            "hosts": hosts,
        }

        if fig_ready:
            figs = export_figures(cur, subfam, figures_dir)
            if figs:
                print(f"  figures: {figs['figures']} figures for {figs['species']} species")
                result_entry["figures"] = figs

        keys_result = export_keys(cur, subfam, keys_dir)
        if keys_result:
            print(f"  keys: {keys_result['keys']} keys, {keys_result['couplets']} couplets")
            result_entry["keys"] = keys_result

        treat_result = export_treatments(cur, subfam, treatments_dir)
        if treat_result:
            print(f"  treatments: {treat_result['treatments']} treatments")
            result_entry["treatments"] = treat_result

        mono_result = export_monograph_treatments(cur, subfam, monograph_dir) if mono_ready else None
        if mono_result:
            print(f"  monograph treatments: {mono_result['treatments']} records across {mono_result['taxa']} taxa"
                  f" ({mono_result['kept']} kept from site-side builders)")
            result_entry["monograph_treatments"] = mono_result

        mono_figs_result = export_monograph_figures(cur, subfam, monograph_figures_dir) if mono_fig_ready else None
        if mono_figs_result:
            print(f"  monograph figures: {mono_figs_result['figures']} figures, {mono_figs_result['numbers']} distinct numbers")
            result_entry["monograph_figures"] = mono_figs_result

        if ss_ready:
            sources_result = export_sources(cur, subfam, sources_dir)
            if sources_result:
                print(f"  sources: {sources_result['sources']} references")
                result_entry["sources"] = sources_result

        results.append(result_entry)

    conn.close()
    return {
        "subfamilies": len(results),
        "output_dir": str(out_base),
        "details": results,
    }


def main():
    print(f"Exporting all data to {BASE_OUT_DIR}/\n")
    summary = run_export()
    total_genera = sum(r["nomenclature"]["genera"] for r in summary["details"])
    total_species = sum(r["nomenclature"]["species"] for r in summary["details"])
    total_dist = sum(r["distributions"]["records"] for r in summary["details"])
    total_hosts = sum(r["hosts"]["records"] for r in summary["details"])
    total_figs = sum(r.get("figures", {}).get("figures", 0) for r in summary["details"])
    total_keys = sum(r.get("keys", {}).get("keys", 0) for r in summary["details"])
    total_treats = sum(r.get("treatments", {}).get("treatments", 0) for r in summary["details"])
    total_sources = sum(r.get("sources", {}).get("sources", 0) for r in summary["details"])
    print(f"\nDone. {summary['subfamilies']} subfamilies exported.")
    print(f"  {total_genera} genera, {total_species} species")
    print(f"  {total_dist} distribution records, {total_hosts} host records")
    if total_figs:
        print(f"  {total_figs} figure records")
    if total_keys:
        print(f"  {total_keys} identification keys")
    if total_treats:
        print(f"  {total_treats} treatments")
    if total_sources:
        print(f"  {total_sources} source references")


if __name__ == "__main__":
    main()
