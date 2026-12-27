#!/usr/bin/env python3
"""
Import Taxapad nomenclature data into the database.
"""

import sqlite3
import re
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH


def get_indentation(line):
    """Return the number of leading spaces in a line."""
    return len(line) - len(line.lstrip(' '))


def parse_annotations(text, extract_fossil=True):
    """Extract annotations like [homonym], [infra-subspecies] from text."""
    annotations = re.findall(r'\[([^\]]+)\]', text)
    
    # Extract fossil marker if requested
    fossil = False
    if extract_fossil and '[fossil]' in text:
        fossil = True
    
    clean_text = re.sub(r'\s*\[[^\]]+\]', '', text).strip()
    return clean_text, annotations, fossil


def parse_author_year(author_str):
    """Parse 'Author,Year' into (author, year)."""
    if not author_str:
        return None, None
    match = re.match(r'^(.+?),(\d{4})$', author_str.strip())
    if match:
        return match.group(1).strip(), int(match.group(2))
    return author_str.strip(), None


# An author surname may begin with a lowercase nobiliary particle -- "de Santis",
# "van Achterberg", "dos Santos".  Without this the particle gets swallowed into
# the name and ends up stored as the epithet.
PARTICLE = r"(?:d[aeiou]|del|della|van|von|der|den|du|dos|das|le|la|di|ten|ter|el)"
AUTHOR = r"(?:" + PARTICLE + r"\s+)?[A-Z].*"


def parse_author_citation(text):
    """
    Parse author citation from a name string.
    Returns: (name, author, year, original_genus)
    """
    text = text.strip()

    # Original combination: name (Author,Year) (OriginalGenus).  The author may
    # itself contain commas -- "(Townes, Momoi & Townes,1965)" -- so match it
    # non-greedily up to the ",YYYY)" rather than excluding commas outright.
    match = re.match(r'^(.+?)\s+\((.+?),(\d{4})\)\s+\(([^)]+)\)$', text)
    if match:
        name = match.group(1).strip()
        author = match.group(2).strip()
        year = int(match.group(3))
        original_genus = match.group(4).strip()
        return name, author, year, original_genus

    # Original combination with no original genus given: name (Author,Year)
    match = re.match(r'^(.+?)\s+\((.+?),(\d{4})\)$', text)
    if match:
        return match.group(1).strip(), match.group(2).strip(), int(match.group(3)), ''

    # Simple: name Author,Year
    match = re.match(r'^(.+?)\s+(' + AUTHOR + r'),(\d{4})$', text)
    if match:
        name = match.group(1).strip()
        author = match.group(2).strip()
        year = int(match.group(3))
        return name, author, year, ''

    return text, None, None, ''


EPITHET = re.compile(r'^[a-z][a-z-]+$')


def take_epithet(name, raw_line, stats=None):
    """First token of a species-group line, rejected if it is not an epithet.

    These lines always begin with the epithet.  Taking the LAST token instead
    turned 'uchidai (Townes, Momoi & Townes,1965) (Trichonotus)' into the
    epithet '(Trichonotus)'.  Anything that still does not look like an epithet
    is skipped and counted rather than written to the database.
    """
    token = name.split()[0] if name and name.split() else None
    if token and EPITHET.match(token):
        return token
    if stats is not None:
        stats.setdefault('unparsed', []).append(raw_line.strip())
    return None


def parse_genus_line(text):
    """Parse a genus line which may include subgenus."""
    text = text.strip()

    # Check for subgenus: Genus (Subgenus) Author,Year
    match = re.match(r'^([A-Z][a-z]+)\s+\(([A-Z][a-z]+)\)\s+(' + AUTHOR + r'),(\d{4})$', text)
    if match:
        return match.group(1), match.group(2), match.group(3).strip(), int(match.group(4))

    # Simple genus: Genus Author,Year (author may contain commas, e.g. "Rousse, Villemant & Seyrig")
    match = re.match(r'^([A-Z][a-z]+)\s+(' + AUTHOR + r'),(\d{4})$', text)
    if match:
        return match.group(1), None, match.group(2).strip(), int(match.group(3))

    return text, None, None, None


def is_tribe_or_subfamily(line):
    """Check if line is a tribe or subfamily (ALL CAPS name)."""
    stripped = line.strip()
    if not stripped:
        return False
    # Use permissive regex to handle international characters in author names (e.g., Förster)
    match = re.match(r'^[A-Z]{2,}[A-Z\s]*\s+[^,]+,\d{4}$', stripped)
    return match is not None


def import_nomenclature(filepath, conn):
    """Import nomenclature from a Taxapad export file."""
    cursor = conn.cursor()

    # Get Taxapad source ID
    cursor.execute("SELECT id FROM sources WHERE citation_key = 'taxapad_2016'")
    source_id = cursor.fetchone()[0]

    with open(filepath, 'r', encoding='latin-1') as f:
        lines = f.readlines()

    lines = [line.rstrip('\n\r') for line in lines]

    current_subfamily_id = None
    current_tribe_id = None
    current_genus_id = None
    current_species_id = None
    current_subspecies_id = None

    stats = {
        'subfamilies': 0,
        'tribes': 0,
        'genera': 0,
        'species': 0,
        'subspecies': 0,
        'genus_synonyms': 0,
        'species_synonyms': 0,
        'subspecies_synonyms': 0,
        'fossil': 0
    }

    # Try to set initial subfamily context from filename (e.g., Ichneumoninae_nomenclature.txt).
    # Only look up — never insert — to avoid ghost entries when the filename spelling differs
    # from the canonical name defined inside the file.
    filename = filepath.name if hasattr(filepath, 'name') else str(filepath)
    filename_match = re.match(r'^([A-Za-z]+inae)', filename.split('/')[-1])
    if filename_match:
        subfamily_name = filename_match.group(1).upper()
        cursor.execute("SELECT id FROM subfamilies WHERE name = ?", (subfamily_name,))
        result = cursor.fetchone()
        if result:
            current_subfamily_id = result[0]

    for line in lines:
        if not line.strip():
            continue

        indent = get_indentation(line)
        stripped = line.strip()
        clean_text, annotations, fossil = parse_annotations(stripped)
        annotations_json = json.dumps(annotations) if annotations else None

        # SUBFAMILY or TRIBE (ALL CAPS at indent 0)
        if indent == 0 and is_tribe_or_subfamily(line):
            match = re.match(r'^([A-Z]+)\s+([^,]+),(\d{4})$', clean_text)
            if match:
                taxon_name = match.group(1)
                author = match.group(2)
                year = int(match.group(3))

                # SUBFAMILY (ends with INAE)
                if taxon_name.endswith('INAE'):
                    cursor.execute("""
                        INSERT OR IGNORE INTO subfamilies (name, author, year, source_id)
                        VALUES (?, ?, ?, ?)
                    """, (taxon_name, author, year, source_id))
                    cursor.execute("SELECT id FROM subfamilies WHERE name = ?", (taxon_name,))
                    current_subfamily_id = cursor.fetchone()[0]
                    current_tribe_id = None
                    stats['subfamilies'] += 1

                # TRIBE (ends with INI)
                elif taxon_name.endswith('INI'):
                    cursor.execute("""
                        INSERT OR IGNORE INTO tribes (subfamily_id, name, author, year, source_id)
                        VALUES (?, ?, ?, ?, ?)
                    """, (current_subfamily_id, taxon_name, author, year, source_id))
                    cursor.execute("SELECT id FROM tribes WHERE name = ?", (taxon_name,))
                    current_tribe_id = cursor.fetchone()[0]
                    stats['tribes'] += 1
            continue

        # GENUS (no indent, capitalized, not all caps)
        if indent == 0 and clean_text and clean_text[0].isupper() and not clean_text.split()[0].isupper():
            genus_name, subgenus, author, year = parse_genus_line(clean_text)

            cursor.execute("""
                INSERT OR IGNORE INTO genera (tribe_id, subfamily_id, name, subgenus, author, year, source_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (current_tribe_id, current_subfamily_id, genus_name, subgenus, author, year, source_id))

            cursor.execute("""
                SELECT id FROM genera WHERE name = ? AND (subgenus = ? OR (subgenus IS NULL AND ? IS NULL))
                  AND subfamily_id = ?
            """, (genus_name, subgenus, subgenus, current_subfamily_id))
            result = cursor.fetchone()
            if result:
                current_genus_id = result[0]
                stats['genera'] += 1
            current_species_id = None
            current_subspecies_id = None
            continue

        # GENUS SYNONYM (4 spaces, capitalized)
        if indent == 4 and clean_text and clean_text[0].isupper() and current_genus_id:
            name, author, year, _ = parse_author_citation(clean_text)

            cursor.execute("""
                INSERT OR IGNORE INTO genus_synonyms
                (valid_genus_id, synonym_name, author, year, annotations, source_id)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (current_genus_id, name, author, year, annotations_json, source_id))
            stats['genus_synonyms'] += 1
            continue

        # SPECIES (2 spaces, lowercase)
        if indent == 2 and clean_text and clean_text[0].islower() and current_genus_id:
            name, author, year, original_genus = parse_author_citation(clean_text)
            epithet = take_epithet(name, line, stats)

            if epithet:
                # Check for [fossil] annotation
                fossil = 1 if '[fossil]' in stripped else 0
                
                cursor.execute("""
                    SELECT id, author, year FROM species WHERE genus_id = ? AND epithet = ?
                """, (current_genus_id, epithet))
                existing = cursor.fetchone()
                # Taxapad can list two valid species with one binomen (an
                # unresolved homonymy, e.g. Pimpla rufipes Brullé and (Miller)).
                # INSERT OR IGNORE used to fold the second into the first, along
                # with its synonyms and subspecies. Report it and skip the
                # second name and its block instead.
                if existing and (existing[1], existing[2]) != (author, year):
                    print(f"  HOMONYM: {epithet} {author}, {year} collides with species "
                          f"{existing[0]} ({existing[1]}, {existing[2]}); skipped with its synonyms")
                    stats.setdefault('homonym_collisions', []).append((current_genus_id, epithet, author, year))
                    current_species_id = None
                    current_subspecies_id = None
                    continue

                cursor.execute("""
                    INSERT OR IGNORE INTO species
                    (genus_id, epithet, author, year, original_genus, source_id, fossil)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (current_genus_id, epithet, author, year, original_genus, source_id, fossil))

                cursor.execute("""
                    SELECT id FROM species WHERE genus_id = ? AND epithet = ?
                """, (current_genus_id, epithet))
                result = cursor.fetchone()
                if result:
                    current_species_id = result[0]
                    stats['species'] += 1
                    if fossil:
                        stats['fossil'] += 1
                        cursor.execute("""
                            UPDATE species SET fossil = 1, updated_at = datetime('now')
                            WHERE id = ?
                        """, (current_species_id,))
                current_subspecies_id = None
            continue

        # SUBSPECIES (4 spaces, lowercase)
        if indent == 4 and clean_text and clean_text[0].islower() and current_species_id:
            name, author, year, original_genus = parse_author_citation(clean_text)
            ssp_epithet = take_epithet(name, line, stats)

            if ssp_epithet:
                cursor.execute("""
                    INSERT OR IGNORE INTO subspecies
                    (species_id, epithet, author, year, original_genus, source_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (current_species_id, ssp_epithet, author, year, original_genus, source_id))

                cursor.execute("""
                    SELECT id FROM subspecies WHERE species_id = ? AND epithet = ?
                """, (current_species_id, ssp_epithet))
                result = cursor.fetchone()
                if result:
                    current_subspecies_id = result[0]
                    stats['subspecies'] += 1
            continue

        # SPECIES SYNONYM (6 spaces, lowercase)
        if indent == 6 and clean_text and clean_text[0].islower() and current_species_id:
            name, author, year, original_genus = parse_author_citation(clean_text)
            epithet = take_epithet(name, line, stats)

            if epithet:
                cursor.execute("""
                    INSERT OR IGNORE INTO species_synonyms
                    (valid_species_id, synonym_epithet, author, year, original_genus, annotations, source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (current_species_id, epithet, author, year, original_genus, annotations_json, source_id))
                stats['species_synonyms'] += 1
            continue

        # SUBSPECIES SYNONYM (8 spaces, lowercase)
        if indent == 8 and clean_text and clean_text[0].islower() and current_subspecies_id:
            name, author, year, original_genus = parse_author_citation(clean_text)
            epithet = take_epithet(name, line, stats)

            if epithet:
                cursor.execute("""
                    INSERT OR IGNORE INTO subspecies_synonyms
                    (valid_subspecies_id, synonym_epithet, author, year, original_genus, annotations, source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (current_subspecies_id, epithet, author, year, original_genus, annotations_json, source_id))
                stats['subspecies_synonyms'] += 1
            continue

    conn.commit()
    return stats


def main():
    if len(sys.argv) < 2:
        print("Usage: import_nomenclature.py <nomenclature_file.txt>")
        sys.exit(1)

    filepath = Path(sys.argv[1])
    if not filepath.exists():
        print(f"File not found: {filepath}")
        sys.exit(1)

    conn = connect_db()

    print(f"Importing nomenclature from: {filepath}")
    stats = import_nomenclature(filepath, conn)

    print("\nImport complete!")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    conn.close()


if __name__ == '__main__':
    main()
