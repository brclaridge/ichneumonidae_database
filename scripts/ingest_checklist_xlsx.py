#!/usr/bin/env python3
"""
Ingest a national species checklist published as a spreadsheet supplement.

Some BDJ checklists put the whole list in "Suppl. material 1" and leave the
article body with a summary table and a note pointing at the file. The Germany
checklist (Riedel et al. 2021, 10.3897/BDJ.9.e64267) is the case in point: 3,644
species, none of them in the XML as treatments, so the treatment-based
importers find nothing. This reads the spreadsheet instead.

Every row becomes one country-level distribution record, cited to the article's
source. Nothing is created: a name that does not resolve to a species already in
the database is reported, never added.

Name resolution, in order, each step only when the one before found nothing:
  1. the binomial as printed
  2. a historical combination (species_combinations) with that genus + epithet
  3. a junior synonym (species_synonyms) whose original genus is the cited one
  4. the epithet within the cited genus's subfamily, when exactly one species
     carries it (the genus-moved case ingest_bdj_occurrences.py also allows)
Each candidate must also agree on authorship. A printed binomial can be a live
name for a different species (Tricyphus apicalis Kriechbaumer is not
Heinrich's), so a match whose author surname disagrees is reported as a
collision and not inserted.

Usage:
    python3 scripts/ingest_checklist_xlsx.py --doi 10.3897/BDJ.9.e64267 \\
        --xlsx data/pensoft_cache/bdj/suppl/64267_s001.xlsx --country Germany --dry-run
"""

import argparse
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def read_xlsx(path):
    """Rows of the first worksheet, as lists. Standard library only: an .xlsx
    is zipped XML, and openpyxl is not installed here."""
    z = zipfile.ZipFile(path)
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            strings.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    sheet = sorted(n for n in z.namelist()
                   if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[0]
    rows = []
    for r in ET.fromstring(z.read(sheet)).iter("{%s}row" % NS["m"]):
        cells = {}
        for c in r.findall("m:c", NS):
            col = 0
            for ch in re.match(r"[A-Z]+", c.get("r")).group(0):
                col = col * 26 + ord(ch) - 64
            v = c.find("m:v", NS)
            if c.get("t") == "s" and v is not None:
                val = strings[int(v.text)]
            elif c.get("t") == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
            else:
                val = v.text if v is not None else None
            cells[col - 1] = val
        rows.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
    return rows


def surnames(author):
    """Author string -> set of folded surnames. '(Gravenhorst, 1829)',
    'Kasparyan & Khalaim' and 'Müller,1776' all reduce to bare names."""
    if not author:
        return set()
    s = unicodedata.normalize("NFKD", author)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[()\[\]]|\d{4}|\bet al\b\.?", " ", s)
    parts = re.split(r"\s*(?:,|&|\band\b|\bet\b)\s*", s)
    out = set()
    for p in parts:
        p = re.sub(r"\b[a-z]\.\s*", "", p).strip(" .")
        p = re.sub(r"[^a-z' -]", "", p).strip()
        if len(p) > 1:
            out.add(p)
    return out


def same_author(a, b):
    """True when two author strings plausibly name the same author(s): compared
    by containment, so 'Townes and Townes' matches 'Townes & Townes,1960' and
    'Mueller' is not needed to equal 'Müller'. An empty side cannot disagree."""
    sa, sb = surnames(a), surnames(b)
    if not sa or not sb:
        return True
    fold = lambda s: s.replace("ue", "u").replace("oe", "o").replace("ae", "a")
    for x in sa:
        for y in sb:
            if fold(x) in fold(y) or fold(y) in fold(x):
                return True
            # A slip in the spreadsheet ("Johannson" for Johansson,
            # "Haralsdeide" for Haraldseide). Long names only: short ones
            # like Kim/Kiss are different people a letter apart.
            if min(len(x), len(y)) >= 6 and SequenceMatcher(None, x, y).ratio() >= 0.85:
                return True
    return False


def resolve(cur, genus, epithet, author):
    """(species_id, how) or (None, reason)."""
    cur.execute("""SELECT s.id, s.author FROM species s JOIN genera g ON g.id=s.genus_id
                   WHERE g.name=? AND s.epithet=?""", (genus, epithet))
    rows = cur.fetchall()
    if rows:
        ok = [sid for sid, a in rows if same_author(author, a)]
        if len(ok) == 1:
            return ok[0], "as printed"
        if len(ok) > 1:
            # Duplicate species rows (same name, author and year, imported
            # twice) are one species: take the original, the lowest id.
            cur.execute("SELECT DISTINCT author, year FROM species WHERE id IN (%s)"
                        % ",".join("?" * len(ok)), ok)
            if len(cur.fetchall()) == 1:
                return min(ok), "as printed (duplicate rows)"
            return None, "ambiguous"
        return None, "author collision"

    cur.execute("""SELECT DISTINCT s.id, s.author FROM species_combinations c
                   JOIN species s ON s.id=c.species_id
                   WHERE c.genus_name=? AND s.epithet=?""", (genus, epithet))
    ok = [sid for sid, a in cur.fetchall() if same_author(author, a)]
    if len(ok) == 1:
        return ok[0], "combination"

    cur.execute("""SELECT DISTINCT valid_species_id, author FROM species_synonyms
                   WHERE synonym_epithet=? AND original_genus=?""", (epithet, genus))
    ok = sorted({sid for sid, a in cur.fetchall() if same_author(author, a)})
    if len(ok) == 1:
        return ok[0], "synonym"

    cur.execute("""SELECT DISTINCT subfamily_id FROM genera WHERE name=?
                   AND subfamily_id IS NOT NULL""", (genus,))
    subs = [r[0] for r in cur.fetchall()]
    if len(subs) == 1:
        cur.execute("""SELECT s.id, s.author FROM species s JOIN genera g ON g.id=s.genus_id
                       WHERE s.epithet=? AND g.subfamily_id=?""", (epithet, subs[0]))
        ok = [sid for sid, a in cur.fetchall() if same_author(author, a)]
        if len(ok) == 1:
            return ok[0], "epithet in subfamily"
    return None, "not found"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doi", required=True, help="The article, already ingested")
    ap.add_argument("--xlsx", required=True, help="The checklist spreadsheet")
    ap.add_argument("--country", required=True, help="Region name, e.g. Germany")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    conn = connect_db()
    cur = conn.cursor()
    row = cur.execute("SELECT source_id FROM pensoft_articles WHERE lower(doi)=lower(?)",
                      (args.doi,)).fetchone()
    if not row or not row[0]:
        sys.exit(f"{args.doi} is not ingested, or has no source; run "
                 "scrape_pensoft_keys.py --doi first")
    source_id = row[0]
    region = cur.execute("SELECT id FROM regions WHERE name=?", (args.country,)).fetchone()
    if not region:
        sys.exit(f"no region named {args.country!r}")
    region_id = region[0]

    rows = read_xlsx(args.xlsx)
    head = [str(h or "").strip().lower() for h in rows[0]]
    gi, si, ai = head.index("genus"), head.index("species"), head.index("authoryear")

    stats, misses = Counter(), {}
    inserted = 0
    for r in rows[1:]:
        genus = (r[gi] or "").strip() if gi < len(r) else ""
        binomial = (r[si] or "").strip() if si < len(r) else ""
        author = (r[ai] or "").strip() if ai < len(r) else ""
        if not genus or not binomial:
            continue
        parts = binomial.split()
        # "Genus (Subgenus) epithet" -> epithet is the last word
        epithet = parts[-1] if len(parts) >= 2 else ""
        stats["rows"] += 1
        sp_id, how = resolve(cur, genus, epithet, author)
        if not sp_id:
            stats[f"unresolved: {how}"] += 1
            misses.setdefault(how, []).append(f"{binomial} {author}")
            continue
        stats[f"resolved: {how}"] += 1
        if cur.execute("SELECT 1 FROM distributions WHERE species_id=? AND region_id=?",
                       (sp_id, region_id)).fetchone():
            stats["already recorded"] += 1
            continue
        stats["new record"] += 1
        inserted += 1
        if args.verbose:
            print(f"  + {binomial}  [{how}]")
        if args.apply:
            cur.execute("INSERT OR IGNORE INTO distributions "
                        "(species_id, region_id, source_id, notes) "
                        "VALUES (?, ?, ?, 'checklist supplement')",
                        (sp_id, region_id, source_id))

    if args.apply:
        conn.commit()
    for k in sorted(stats):
        print(f"  {k:32} {stats[k]}")
    print(f"\n{'Inserted' if args.apply else 'Would insert'} {inserted} records "
          f"({args.country}).")
    for how, names in misses.items():
        print(f"\n{how} ({len(names)}):")
        for n in names[:25]:
            print(f"    {n}")
        if len(names) > 25:
            print(f"    ... and {len(names) - 25} more")
    conn.close()


if __name__ == "__main__":
    main()
