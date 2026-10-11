#!/usr/bin/env python3
"""
Import distribution records from Pensoft treatments — precision first.

`scrape_pensoft_keys._parse_distribution_text` is loose: it keys off any
"Word (stuff)" shape, so it reads a range out of running prose. A treatment
saying a moth is "restricted to the eastern Caribbean" came back with Galapagos
Islands attached. Distribution rows are the kind of thing nobody re-checks once
they are in, so this importer refuses anything it cannot read structurally:

  * the treatment must already be linked to a species row in our database
  * the text must be a place list, not prose — a verb like "ranges",
    "collected" or "widespread" disqualifies the whole treatment
  * every place name must resolve against `regions`; unresolved names are
    reported, never guessed at or created

Citation noise inside the parentheses ("[type locality]", "(Konishi, 1996a)",
"new record:", "Fig. 2") is stripped before matching, so
"Japan (Honshu [type locality], Shikoku, Kyushu (Konishi 1996a))" yields all
three islands rather than only the first.

Usage:
    python3 scripts/import_pensoft_distributions.py --dry-run
    python3 scripts/import_pensoft_distributions.py --dry-run --verbose
    python3 scripts/import_pensoft_distributions.py --apply
"""

import argparse
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db

# A verb or hedge means the sentence is describing a range, not listing it.
PROSE_MARKERS = re.compile(
    r'\b(is|are|was|were|has been|have been|ranges?|widespread|restricted|'
    r'known only|collected|specimens?|occurs?|distributed|recorded from|'
    r'appears|seems|probably|possibly|likely|endemic|throughout|as far|'
    r'most abundant|caught|reared|found in|apparently|recorded|according)\b', re.I)

# Noise that rides along inside the parentheses next to a real place name.
NOISE = [
    re.compile(r'\[[^\]]*\]'),                       # [type locality]
    # "(Konishi, 1996a)", "(Sheng and Sun 2002)", "(Shimizu 2019)"
    re.compile(r'\((?:[A-Z][\w.\-\'’]+|and|&|et\s+al\.?|,)\s*(?:[A-Z][\w.\-\'’]+|and|&|et\s+al\.?|,|\s)*\d{4}[a-z]?\)'),
    re.compile(r'\b[A-Z][\w.\-\'’]+\s+(?:and|&)\s+[A-Z][\w.\-\'’]+\s+\d{4}[a-z]?\b'),
    re.compile(r'\b[A-Z][\w.\-\'’]+\s+\d{4}[a-z]?\b'),
    re.compile(r'\bnew\s+(?:country\s+and\s+provincial\s+)?record[s]?\b\s*:?', re.I),
    re.compile(r'\bfor\s+genus\b', re.I),
    re.compile(r'\bFigs?\.?\s*\d+[A-Za-z]?\b', re.I),
    re.compile(r'\bpresent\s+study\b', re.I),
    re.compile(r'\btype\s+locality\b', re.I),
]

COUNTRY_ALIASES = {
    "USA": "U.S.A.", "U.S.A": "U.S.A.", "United States": "U.S.A.",
    "United States of America": "U.S.A.", "US": "U.S.A.",
    "UK": "United Kingdom", "U.K.": "United Kingdom",
    "Republic of Korea": "Korea", "South Korea": "Korea",
    "P.R. China": "China", "PR China": "China", "Peoples Republic of China": "China",
    "Central Mexico": "Mexico", "Northeast Mexico": "Mexico",
    # Typo in the published dwc:country field of BDJ 10.3897/bdj.3.e5057.
    # Unambiguous, and the alternative is dropping real Italian records.
    "Itay": "Italy",
    # Spellings in 10.3897/asp.83.e151385 (Stenarella revision)
    "Philippines": "Philippines (country)",
    "Republic of the Congo": "Congo",
    "Democratic Republic of the Congo": "Democratic Republic of Congo",
}


def strip_noise(text):
    for pat in NOISE:
        text = pat.sub(" ", text)
    return re.sub(r'\s+', ' ', text).strip(" ,;:.")


def split_top_level(text, seps=",;"):
    """Split on separators that are not inside brackets."""
    parts, depth, buf = [], 0, ""
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch in seps and depth == 0:
            parts.append(buf); buf = ""
        else:
            buf += ch
    parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def drop_empty_parens(text):
    """Remove bracket groups left empty once their contents were noise."""
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r'[(\[]\s*[)\]]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def split_country_subs(chunk):
    """'Japan (Hokkaido, Honshu)' -> ('Japan', ['Hokkaido', 'Honshu']).

    A country can carry more than one bracket group once citations have been
    stripped, so collect every group rather than assuming a single trailing one.
    """
    chunk = chunk.strip().strip("*").strip()
    groups = []
    depth, buf, head = 0, "", ""
    for ch in chunk:
        if ch in "([":
            depth += 1
            if depth == 1:
                continue
        elif ch in ")]":
            depth -= 1
            if depth == 0:
                groups.append(buf); buf = ""
                continue
        if depth > 0:
            buf += ch
        else:
            head += ch
    if buf.strip():
        groups.append(buf)

    country = head.strip().strip(",;:.*").strip()
    subs = []
    for grp in groups:
        for s in split_top_level(grp):
            s = s.strip().strip(",;:.*").strip()
            if s:
                subs.append(s)
    return country, subs


# Italian faunal papers cite regions by the codes of the Checklist of the
# Italian Fauna: "Asserted distribution in Italy: PIE (Pagliano 2009); EMR
# (Zangheri 1969)". "North Italy" / "South Italy" are macro-regions with no
# equivalent row and are deliberately not mapped.
ITALY_REGION_CODES = {
    "PIE": "Piedmont", "VDA": "Aosta Valley", "LOM": "Lombardy",
    "TAA": "Trentino-Alto Adige", "VEN": "Veneto",
    "FVG": "Friuli-Venezia Giulia", "LIG": "Liguria",
    "EMR": "Emilia-Romagna", "TOS": "Tuscany", "UMB": "Umbria",
    "MAR": "Marche", "LAZ": "Latium", "ABR": "Abruzzo", "MOL": "Molise",
    "CAM": "Campania", "PUG": "Apulia", "BAS": "Basilicata",
    "CAL": "Calabria", "SIC": "Sicily", "SAR": "Sardinia",
}

# Papers cite Korean provinces by their two-letter code.
KOREA_PROVINCE_CODES = {
    "GB": "Gyeongsangbuk-do", "GN": "Gyeongsangnam-do",
    "JB": "Jeollabuk-do",     "JN": "Jeollanam-do",
    "CB": "Chungcheongbuk-do", "CN": "Chungcheongnam-do",
    "GG": "Gyeonggi-do",      "GW": "Gangwon-do",
    "JJ": "Jeju-do",          "SU": "Seoul",
    "IC": "Incheon",          "BS": "Busan",
    "DG": "Daegu",            "DJ": "Daejeon",
    "GJ": "Gwangju",          "US": "Ulsan",
}

# Transliteration variants that differ by more than an accent, so folding
# cannot reach them. Keyed on the folded subdivision name.
SUBDIVISION_ALIASES = {
    "kiyv region": "Kyiv region",
    "akerhus": "Akershus",          # misspelt in 10.3897/bdj.2.e1047
    "kiev region": "Kyiv region",
    "ivano-frankisk region": "Ivano-Frankivsk region",
    "primorskii krai": "Primor'ye Kray",
    "primorsky terr.": "Primor'ye Kray",
    "promorskii krai": "Primor'ye Kray",
    "liaoninh": "Liaoning",         # misspelt in 10.3897/asp.83.e151385
}

# Administrative suffixes a place name is printed with or without. They are
# grouped, and a suffix is only ever swapped for another in its own group: an
# oblast and a region are the same kind of thing, but "Kyiv region" and "Kyiv
# city" are different places and must not match each other.
SUFFIX_GROUPS = [
    ["Oblast", "Kray", "Krai", "Province", "Prefecture", "Pref.", "Region",
     "Territory", "Terr.", "State", "County", "-do"],
    ["City", "Municipality"],
    ["Republic", "Respublika"],
    ["Island", "I.", "Is."],
]
ADMIN_SUFFIXES = [s for group in SUFFIX_GROUPS for s in group]


def fold(text):
    """Lowercase and strip accents, so Kôchi, Kōchi and Kochi all match."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    stripped = re.sub(r"[\u2019'`]", "'", stripped)
    # en/em dash and non-breaking hyphen all print as "-" in place names
    stripped = re.sub(r"[\u2010-\u2015\u2212]", "-", stripped)
    # A compound name is printed both ways: "Nord-Trøndelag" and
    # "Nord Trøndelag" are one county, so treat space and hyphen alike.
    stripped = re.sub(r"[\s-]+", " ", stripped)
    return stripped.lower().strip()


class Resolver:
    def __init__(self, cur):
        self.cur = cur
        self.unmatched = Counter()
        # name -> id, folded; plus a bare-subdivision index for names printed
        # without their country ("Heilongjiang", "Kagoshima")
        self.by_name = {}
        self.bare = {}
        cur.execute("SELECT id, name, parent_region_id FROM regions")
        rows = cur.fetchall()
        for rid, name, _parent in rows:
            self.by_name.setdefault(fold(name), rid)
        # Index subdivisions by their bare name for places printed without a
        # country. The table holds same-place duplicates ("Japan-Kagoshima
        # Pref." and "Japan-Kagoshima Prefecture"), so only a clash between
        # different *countries* counts as ambiguous.
        owner = {}
        for rid, name, parent in rows:
            if "-" not in name:
                continue
            tail = name.split("-", 1)[1]
            for variant in self._suffix_forms(tail):
                key = fold(variant)
                if key in owner and owner[key] != parent:
                    self.bare[key] = None
                else:
                    owner.setdefault(key, parent)
                    self.bare.setdefault(key, rid)

    @staticmethod
    def _suffix_forms(name):
        """The name with the suffixes it could equivalently be printed with.

        Only suffixes from the same group are offered, so a region never
        resolves to a city of the same name.
        """
        name = name.strip()
        forms = {name}
        for group in SUFFIX_GROUPS:
            pattern = r"\s+(?:%s)\s*$" % "|".join(re.escape(s) for s in group)
            m = re.search(pattern, name, flags=re.I)
            if not m:
                continue
            bare = name[:m.start()].strip()
            if not bare:
                continue
            forms.add(bare)
            for suf in group:
                forms.add(f"{bare} {suf}")
            break
        else:
            # No suffix present: the bare name may be stored with any of them,
            # but a bare name is ambiguous between a region and a city, so only
            # offer the first (area) group.
            for suf in SUFFIX_GROUPS[0]:
                forms.add(f"{name} {suf}")
        return {f for f in forms if f}

    def _region(self, name):
        """Resolve a full region name, tolerating suffix and accent variation."""
        for candidate in self._suffix_forms(name):
            rid = self.by_name.get(fold(candidate))
            if rid:
                return rid
        # "Country-Sub" where only the subdivision spelling differs
        if "-" in name:
            country, sub = name.split("-", 1)
            alias = SUBDIVISION_ALIASES.get(fold(sub))
            if alias:
                sub = alias
            for variant in self._suffix_forms(sub):
                rid = self.by_name.get(fold(f"{country}-{variant}"))
                if rid:
                    return rid
        return None

    def _bare_region(self, name):
        """Resolve a subdivision printed without its country, if unambiguous."""
        for candidate in self._suffix_forms(name):
            rid = self.bare.get(fold(candidate))
            if rid:
                return rid
        return None

    def resolve(self, country, subs):
        """Return (region_ids, unresolved_names) for one country chunk."""
        country = COUNTRY_ALIASES.get(country, country)
        ids, bad = [], []

        if not subs:
            rid = self._region(country) or self._bare_region(country)
            if rid:
                return [rid], []
            self.unmatched[country] += 1
            return [], [country]

        for sub in subs:
            # Drop a subdivision that is only a leftover fragment
            if len(sub) < 2 or re.fullmatch(r'[\d\s.,;:]+', sub):
                continue
            if country == "Korea" and sub.upper() in KOREA_PROVINCE_CODES:
                sub = KOREA_PROVINCE_CODES[sub.upper()]
            elif country == "Italy" and sub.upper() in ITALY_REGION_CODES:
                sub = ITALY_REGION_CODES[sub.upper()]
            rid = self._region(f"{country}-{sub}")
            if rid:
                ids.append(rid)
            else:
                bad.append(f"{country}-{sub}")
                self.unmatched[f"{country}-{sub}"] += 1
        # The country itself still counts as a record when it resolves
        crid = self._region(country)
        if crid:
            ids.append(crid)
        elif not ids:
            bad.append(country)
            self.unmatched[country] += 1
        return ids, bad


def parse(text, resolver):
    """Return (region_ids, unresolved, reject_reason)."""
    t = " ".join((text or "").replace("\u200b", " ").replace("\ufeff", " ").split())
    t = re.sub(r'^Distribution\s*[.:]\s*', '', t, flags=re.I).strip()
    # "Afrotropical. Known records from Angola, ..." -- the realm sentence and
    # the lead-in are not places.
    t = re.sub(r'^(?:[A-Z][a-z]+(?:\s+(?:and|&)\s+[A-Z][a-z]+)?\.\s*)?'
               r'Known\s+records?\s+from\s*:?\s*', '', t)
    # New-record markers printed flush against the name: "BruneiNR",
    # "DenmarkNR-G", "KazakhstanNR-G-I".
    t = re.sub(r'(?<=[a-z])NR(?:-[A-Z])*\b', '', t)
    if not t:
        return [], [], "empty"
    if PROSE_MARKERS.search(t):
        return [], [], "prose"

    # Strip citation noise from the whole string before any splitting —
    # doing it per-fragment leaves unbalanced brackets that wreck the
    # depth tracking in split_top_level.
    t = drop_empty_parens(strip_noise(t))
    # "Switzerland and United Kingdom" is a list, not a place
    t = re.sub(r'\s+and\s+', ', ', t)

    ids, bad = [], []
    # Semicolons separate country groups; commas separate items inside one.
    for group in split_top_level(t, seps=";"):
        # "Ukraine: Ivano-Frankivsk Region, Kiyv and Transcarpathian Regions"
        # — a colon scopes everything after it to the country before it, so the
        # comma-separated tail must not be read as a list of countries.
        head, sep, tail = group.partition(":")
        if sep and tail.strip():
            # "Palaearctic (…). Asserted distribution in Italy: PIE (…)" — the
            # country is named at the end of a sentence, not as a bare head.
            phrase = re.search(
                r'\b(?:distribution|records?|known|reported|present)\s+'
                r'(?:in|from)\s+([A-Z][\w\u00c0-\u024f\' .-]*?)\s*$', head)
            country, subs = split_country_subs(phrase.group(1) if phrase else head)
            if country:
                for piece in split_top_level(tail):
                    piece_country, piece_subs = split_country_subs(piece)
                    if piece_country:
                        subs.append(piece_country)
                    subs.extend(piece_subs)
                got, miss = resolver.resolve(country, subs)
                ids += got
                bad += miss
                continue
        for chunk in split_top_level(group):
            country, subs = split_country_subs(chunk)
            if not country:
                continue
            got, miss = resolver.resolve(country, subs)
            ids += got
            bad += miss
    # De-duplicate, keep order
    seen, uniq = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i); uniq.append(i)
    return uniq, bad, None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--verbose", action="store_true",
                    help="Print every accepted treatment and its regions")
    args = ap.parse_args()

    conn = connect_db()
    cur = conn.cursor()
    res = Resolver(cur)

    cur.execute("""
        SELECT t.id, t.genus_name, t.species_epithet, t.linked_species_id,
               t.distribution_text, pa.source_id
        FROM pensoft_treatments t
        JOIN pensoft_articles pa ON pa.id = t.pensoft_article_id
        WHERE t.distribution_text IS NOT NULL AND TRIM(t.distribution_text) <> ''
          AND t.linked_species_id IS NOT NULL
    """)
    rows = cur.fetchall()

    stats = Counter()
    inserted = 0
    partial = []
    for tid, gen, epi, sp_id, text, source_id in rows:
        ids, bad, reason = parse(text, res)
        if reason:
            stats[f"rejected: {reason}"] += 1
            continue
        if not ids:
            stats["rejected: nothing resolved"] += 1
            continue
        if bad:
            partial.append((f"{gen} {epi}", bad))
        stats["accepted"] += 1
        for rid in ids:
            cur.execute(
                "SELECT 1 FROM distributions WHERE species_id=? AND region_id=?",
                (sp_id, rid))
            if cur.fetchone():
                stats["region already recorded"] += 1
                continue
            stats["new region record"] += 1
            inserted += 1
            if args.apply:
                cur.execute(
                    "INSERT OR IGNORE INTO distributions (species_id, region_id, source_id, notes) "
                    "VALUES (?, ?, ?, 'Pensoft treatment')",
                    (sp_id, rid, source_id))
        if args.verbose:
            names = [cur.execute("SELECT name FROM regions WHERE id=?", (r,)).fetchone()[0]
                     for r in ids]
            print(f"  {gen} {epi}: {', '.join(names)}")

    if args.apply:
        conn.commit()

    print(f"\n{len(rows)} treatments with distribution text on a linked species")
    for k in sorted(stats):
        print(f"  {k:26} {stats[k]}")
    print(f"\n{'Inserted' if args.apply else 'Would insert'} {inserted} distribution records.")

    if partial:
        print(f"\n{len(partial)} accepted treatments had some place names we could not resolve:")
        for name, bad in partial[:15]:
            print(f"  {name}: {', '.join(bad[:6])}")

    if res.unmatched:
        print(f"\nTop unresolved place names ({len(res.unmatched)} distinct) — "
              f"these are real records we are dropping, not errors:")
        for name, n in res.unmatched.most_common(25):
            print(f"  {n:>3}  {name}")

    conn.close()


if __name__ == "__main__":
    main()
