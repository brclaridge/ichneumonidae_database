#!/usr/bin/env python3
"""
One-shot repair script: fix ISO-8859-1 encoding corruption in the database.

The original import opened latin-1 source files as UTF-8 with errors='replace',
replacing every accented character with U+FFFD (◆). This script re-reads the
source files with the correct encoding and patches the 3,621 corrupted author
strings in the database.

Usage:
    python3 scripts/fix_encoding.py [--dry-run]
"""
import argparse
import re
import sqlite3
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR.parent))

from import_nomenclature import (
    get_indentation, parse_annotations, parse_author_citation, parse_genus_line,
    is_tribe_or_subfamily,
)
from db import connect as connect_db, DB_PATH
DATA_DIR = SCRIPTS_DIR.parent / "data_taxapad"
REPLACEMENT_CHAR = '\ufffd'


# ---------------------------------------------------------------------------
# Lookup dict helpers
# ---------------------------------------------------------------------------

def _add(lut, key, author):
    """Add key→author to lut; set to None sentinel on conflict."""
    if key in lut:
        if lut[key] != author:
            lut[key] = None   # ambiguous: same key, different authors
    else:
        lut[key] = author


def build_lookups(filepath):
    """
    Parse *filepath* with latin-1 encoding and return a dict of dicts mapping
    taxonomy-path keys to correct author strings.

    Tables/keys:
      subfamilies     : (name, year)
      tribes          : (name, year)
      genera          : (name, subgenus_or_None, year)
      genus_synonyms  : (genus_name, synonym_name, year)
      species         : (genus_name, epithet, year)
      subspecies      : (genus_name, sp_epithet, ssp_epithet, year)
      species_synonyms: (genus_name, sp_epithet, syn_epithet, year)
    """
    luts = {
        'subfamilies': {},
        'tribes': {},
        'genera': {},
        'genus_synonyms': {},
        'species': {},
        'subspecies': {},
        'species_synonyms': {},
    }

    with open(filepath, 'r', encoding='latin-1') as f:
        lines = f.readlines()
    lines = [line.rstrip('\n\r') for line in lines]

    cur_genus = None      # genus name string
    cur_subgenus = None   # subgenus string or None
    cur_sp = None         # species epithet string or None

    for line in lines:
        if not line.strip():
            continue
        indent = get_indentation(line)
        stripped = line.strip()
        clean_text, _ = parse_annotations(stripped)

        # ── SUBFAMILY / TRIBE (indent 0, ALL CAPS) ──────────────────────────
        if indent == 0 and is_tribe_or_subfamily(line):
            m = re.match(r'^([A-Z]+)\s+([^,]+),(\d{4})$', clean_text)
            if m:
                name = m.group(1)
                author = m.group(2).strip()
                year = int(m.group(3))
                table = 'subfamilies' if name.endswith('INAE') else 'tribes'
                _add(luts[table], (name, year), author)
            continue

        # ── GENUS (indent 0, Title Case) ────────────────────────────────────
        if indent == 0 and clean_text and clean_text[0].isupper() and not clean_text.split()[0].isupper():
            gn, sg, author, year = parse_genus_line(clean_text)
            if author is not None:
                _add(luts['genera'], (gn, sg, year), author)
            cur_genus = gn
            cur_subgenus = sg
            cur_sp = None
            continue

        # ── GENUS SYNONYM (indent 4, capitalized) ───────────────────────────
        if indent == 4 and clean_text and clean_text[0].isupper() and cur_genus:
            name, author, year, _ = parse_author_citation(clean_text)
            if author is not None:
                _add(luts['genus_synonyms'], (cur_genus, name, year), author)
            continue

        # ── SPECIES (indent 2, lowercase) ───────────────────────────────────
        if indent == 2 and clean_text and clean_text[0].islower() and cur_genus:
            name, author, year, _ = parse_author_citation(clean_text)
            epithet = name.split()[-1] if name else None
            if epithet and author is not None:
                _add(luts['species'], (cur_genus, epithet, year), author)
            cur_sp = epithet
            continue

        # ── SUBSPECIES (indent 4, lowercase, after a species) ───────────────
        if indent == 4 and clean_text and clean_text[0].islower() and cur_sp:
            name, author, year, _ = parse_author_citation(clean_text)
            parts = name.split()
            ssp = parts[-1] if parts else None
            if ssp and author is not None and cur_genus:
                _add(luts['subspecies'], (cur_genus, cur_sp, ssp, year), author)
            continue

        # ── SPECIES SYNONYM (indent 6, lowercase) ───────────────────────────
        if indent == 6 and clean_text and clean_text[0].islower() and cur_sp:
            name, author, year, _ = parse_author_citation(clean_text)
            epithet = name.split()[-1] if name else None
            if epithet and author is not None and cur_genus:
                _add(luts['species_synonyms'], (cur_genus, cur_sp, epithet, year), author)
            continue

    return luts


def merge_lookups(all_luts):
    """Merge a list of per-file lookup dicts into one combined dict."""
    merged = {
        'subfamilies': {},
        'tribes': {},
        'genera': {},
        'genus_synonyms': {},
        'species': {},
        'subspecies': {},
        'species_synonyms': {},
    }
    for luts in all_luts:
        for table, d in luts.items():
            for key, author in d.items():
                _add(merged[table], key, author)
    return merged


# ---------------------------------------------------------------------------
# DB repair logic
# ---------------------------------------------------------------------------

def fix_table(cur, table, luts, dry_run):
    """
    Fix corrupted author strings in *table*.  Returns (fixed, unmatched, ambiguous).
    """
    fixed = 0
    unmatched = []
    ambiguous = []

    if table == 'subfamilies':
        rows = cur.execute(
            "SELECT id, name, year FROM subfamilies WHERE author LIKE ?",
            (f'%{REPLACEMENT_CHAR}%',)
        ).fetchall()
        lut = luts['subfamilies']
        for row_id, name, year in rows:
            key = (name, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"subfamilies.id={row_id} name={name} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"subfamilies.id={row_id} name={name} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE subfamilies SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    elif table == 'tribes':
        rows = cur.execute(
            "SELECT id, name, year FROM tribes WHERE author LIKE ?",
            (f'%{REPLACEMENT_CHAR}%',)
        ).fetchall()
        lut = luts['tribes']
        for row_id, name, year in rows:
            key = (name, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"tribes.id={row_id} name={name} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"tribes.id={row_id} name={name} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE tribes SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    elif table == 'genera':
        rows = cur.execute(
            "SELECT id, name, subgenus, year FROM genera WHERE author LIKE ?",
            (f'%{REPLACEMENT_CHAR}%',)
        ).fetchall()
        lut = luts['genera']
        for row_id, name, subgenus, year in rows:
            key = (name, subgenus, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"genera.id={row_id} name={name} subgenus={subgenus} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"genera.id={row_id} name={name} subgenus={subgenus} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE genera SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    elif table == 'genus_synonyms':
        rows = cur.execute("""
            SELECT gs.id, g.name, gs.synonym_name, gs.year
            FROM genus_synonyms gs
            JOIN genera g ON gs.valid_genus_id = g.id
            WHERE gs.author LIKE ?
        """, (f'%{REPLACEMENT_CHAR}%',)).fetchall()
        lut = luts['genus_synonyms']
        for row_id, genus_name, syn_name, year in rows:
            key = (genus_name, syn_name, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"genus_synonyms.id={row_id} genus={genus_name} syn={syn_name} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"genus_synonyms.id={row_id} genus={genus_name} syn={syn_name} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE genus_synonyms SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    elif table == 'species':
        rows = cur.execute("""
            SELECT s.id, g.name, s.epithet, s.year
            FROM species s
            JOIN genera g ON s.genus_id = g.id
            WHERE s.author LIKE ?
        """, (f'%{REPLACEMENT_CHAR}%',)).fetchall()
        lut = luts['species']
        for row_id, genus_name, epithet, year in rows:
            key = (genus_name, epithet, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"species.id={row_id} genus={genus_name} epithet={epithet} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"species.id={row_id} genus={genus_name} epithet={epithet} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE species SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    elif table == 'subspecies':
        rows = cur.execute("""
            SELECT ss.id, g.name, sp.epithet, ss.epithet, ss.year
            FROM subspecies ss
            JOIN species sp ON ss.species_id = sp.id
            JOIN genera g ON sp.genus_id = g.id
            WHERE ss.author LIKE ?
        """, (f'%{REPLACEMENT_CHAR}%',)).fetchall()
        lut = luts['subspecies']
        for row_id, genus_name, sp_epithet, ssp_epithet, year in rows:
            key = (genus_name, sp_epithet, ssp_epithet, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"subspecies.id={row_id} genus={genus_name} sp={sp_epithet} ssp={ssp_epithet} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"subspecies.id={row_id} genus={genus_name} sp={sp_epithet} ssp={ssp_epithet} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE subspecies SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    elif table == 'species_synonyms':
        rows = cur.execute("""
            SELECT ss.id, g.name, sp.epithet, ss.synonym_epithet, ss.year
            FROM species_synonyms ss
            JOIN species sp ON ss.valid_species_id = sp.id
            JOIN genera g ON sp.genus_id = g.id
            WHERE ss.author LIKE ?
        """, (f'%{REPLACEMENT_CHAR}%',)).fetchall()
        lut = luts['species_synonyms']
        for row_id, genus_name, sp_epithet, syn_epithet, year in rows:
            key = (genus_name, sp_epithet, syn_epithet, year)
            author = lut.get(key, 'MISSING')
            if author is None:
                ambiguous.append(f"species_synonyms.id={row_id} genus={genus_name} sp={sp_epithet} syn={syn_epithet} year={year}")
            elif author == 'MISSING':
                unmatched.append(f"species_synonyms.id={row_id} genus={genus_name} sp={sp_epithet} syn={syn_epithet} year={year}")
            else:
                if not dry_run:
                    cur.execute("UPDATE species_synonyms SET author=? WHERE id=?", (author, row_id))
                fixed += 1

    return fixed, unmatched, ambiguous


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dry-run', action='store_true',
                        help='Show what would be fixed without writing to the database')
    args = parser.parse_args()

    # ── 1. Find all nomenclature source files ──────────────────────────────
    source_files = sorted(DATA_DIR.glob('*_nomenclature.txt'))
    if not source_files:
        print(f"ERROR: No *_nomenclature.txt files found in {DATA_DIR}", file=sys.stderr)
        sys.exit(1)
    print(f"Reading {len(source_files)} source file(s) with latin-1 encoding…")

    # ── 2. Build combined lookup dicts ─────────────────────────────────────
    all_luts = []
    for fp in source_files:
        luts = build_lookups(fp)
        all_luts.append(luts)

    merged = merge_lookups(all_luts)

    # Print lookup sizes
    for table, d in merged.items():
        total = len(d)
        valid = sum(1 for v in d.values() if v is not None)
        ambig = total - valid
        print(f"  {table}: {valid} entries ({ambig} ambiguous keys skipped)")

    # ── 3. Repair each table ───────────────────────────────────────────────
    conn = connect_db()
    cur = conn.cursor()

    TABLES = ['subfamilies', 'tribes', 'genera', 'genus_synonyms',
              'species', 'subspecies', 'species_synonyms']

    print()
    if args.dry_run:
        print("[DRY RUN — no changes will be written]\n")

    total_fixed = 0
    all_unmatched = []
    all_ambiguous = []

    for table in TABLES:
        fixed, unmatched, ambiguous = fix_table(cur, table, merged, args.dry_run)
        total_fixed += fixed
        all_unmatched.extend(unmatched)
        all_ambiguous.extend(ambiguous)
        verb = "would fix" if args.dry_run else "fixed"
        print(f"  {table}: {verb} {fixed}"
              + (f", {len(unmatched)} unmatched" if unmatched else "")
              + (f", {len(ambiguous)} ambiguous" if ambiguous else ""))

    if not args.dry_run:
        conn.commit()

    conn.close()

    print()
    verb = "Would fix" if args.dry_run else "Fixed"
    print(f"{verb} {total_fixed} corrupted rows total.")

    if all_unmatched:
        print(f"\n{len(all_unmatched)} unmatched rows (key not found in source files):")
        for row in all_unmatched[:40]:
            print(f"  {row}")
        if len(all_unmatched) > 40:
            print(f"  … and {len(all_unmatched) - 40} more")

    if all_ambiguous:
        print(f"\n{len(all_ambiguous)} ambiguous rows (same key, conflicting authors — manual review needed):")
        for row in all_ambiguous[:20]:
            print(f"  {row}")

    if not args.dry_run and total_fixed:
        print("\nNext step: python3 export_nomenclature.py")


if __name__ == '__main__':
    main()
