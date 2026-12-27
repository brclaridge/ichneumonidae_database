"""Link monograph_figures rows to taxa by scanning their captions.

For each figure, scan the caption text for Genus epithet (subspecies) tokens,
then resolve each candidate against the taxonomy via the existing resolver in
townes_insert.resolve_taxon (which handles genus/species/subspecies synonyms
and autonyms). First successful match wins. Multi-taxon plates still resolve
to their leading taxon, which is usually the headline of the plate.

Idempotent — re-running updates the linked_* columns in place.
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from townes_insert import resolve_taxon

DB_PATH = Path("data/ichneumonidae.db")
SOURCE_CITATION_KEY = "Townes1962"

# Token pairs like "Whymperia tricolor" or "Agrothereutes lophyri ontariensis".
# Genus is Capitalized; epithets are lowercase (possibly with hyphens).
# Stop at the subspecies level if a third lowercase word follows; otherwise two.
BINOMIAL_RE = re.compile(
    r"\b([A-Z][a-z]{2,})\s+([a-z][a-z\-]{2,})(?:\s+([a-z][a-z\-]{2,}))?"
)

# OCR noise and common non-taxon words that appear capitalized mid-caption.
NONTAXON_WORDS = {
    "Figure", "Figures", "Fig", "Figs", "Plate", "Plates", "Pl",
    "Male", "Female", "Unknown", "Front", "Back", "Side", "North", "South",
    "Type", "Types", "Holotype", "Paratype", "Head", "Body", "Wing", "Wings",
    "Genus", "Subgenus", "Species", "Subspecies",
    "Localities", "Locality", "Habitat", "Distribution",
}


def candidate_taxa(caption: str):
    """Yield candidate (kind, 'Genus epithet[ subspecies]') triples from a caption."""
    for m in BINOMIAL_RE.finditer(caption):
        genus, sp, subsp = m.group(1), m.group(2), m.group(3)
        if genus in NONTAXON_WORDS:
            continue
        if subsp:
            yield ("subspecies", f"{genus} {sp} {subsp}")
        yield ("species", f"{genus} {sp}")
    # Also catch bare genus mentions like "genotype of Agrothereutes" — look
    # for lone capitalized words after "genus", "genotype of", "representing",
    # or just as a fallback when no binomial matched.
    for m in re.finditer(r"\b(?:genus|genotype\s+of|representing\s+the\s+genus)\s+([A-Z][a-z]{3,})", caption, re.I):
        name = m.group(1)
        if name not in NONTAXON_WORDS:
            yield ("genus", name)


def resolve_caption(conn, caption: str):
    """Return (gid, sid, ssid) for the first candidate that resolves, else (None,None,None)."""
    if not caption:
        return (None, None, None)
    # Subspecies candidates fire first (longer match), then species, then genus.
    for kind, name in candidate_taxa(caption):
        gid, sid, ssid = resolve_taxon(conn, kind, name)
        # Accept the match if we got at least a genus hit. Species/subspecies is better.
        if ssid or sid or gid:
            return (gid, sid, ssid)
    return (None, None, None)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="Write changes (default: dry-run)")
    ap.add_argument("--only-unlinked", action="store_true",
                    help="Only process rows that currently have no linked_* ids")
    args = ap.parse_args()

    conn = sqlite3.connect(DB_PATH)
    src = conn.execute(
        "SELECT id FROM sources WHERE citation_key = ?", (SOURCE_CITATION_KEY,)
    ).fetchone()
    if not src:
        sys.exit(f"source {SOURCE_CITATION_KEY!r} not found")
    source_id = src[0]

    where = "source_id = ?"
    params = [source_id]
    if args.only_unlinked:
        where += " AND linked_genus_id IS NULL AND linked_species_id IS NULL AND linked_subspecies_id IS NULL"

    rows = conn.execute(
        f"""SELECT id, figure_label, caption FROM monograph_figures
            WHERE {where}""",
        params,
    ).fetchall()

    linked = 0
    genus_only = 0
    unresolved = 0
    for fig_id, label, caption in rows:
        gid, sid, ssid = resolve_caption(conn, caption or "")
        if ssid or sid:
            linked += 1
        elif gid:
            genus_only += 1
        else:
            unresolved += 1
            continue
        if args.apply:
            conn.execute(
                """UPDATE monograph_figures
                   SET linked_genus_id = ?, linked_species_id = ?, linked_subspecies_id = ?
                   WHERE id = ?""",
                (gid, sid, ssid, fig_id),
            )

    if args.apply:
        conn.commit()

    print(f"figures scanned:        {len(rows)}")
    print(f"linked to species/sub:  {linked}")
    print(f"linked to genus only:   {genus_only}")
    print(f"unresolved:             {unresolved}")
    if not args.apply:
        print("(dry-run — pass --apply to write)")
    conn.close()


if __name__ == "__main__":
    main()
