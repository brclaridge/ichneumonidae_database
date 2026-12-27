"""Insert cleaned Townes 1962 treatments (output of townes_extract) into the
monograph_treatments table.

Pipeline:
    townes_chunker  -> data/townes_chunks.json
    townes_extract  -> per-chunk JSON list of {taxon_kind,name,author,body_md}
    townes_insert   -> reads those JSONs and inserts/links them

Resolution order (see resolve_taxon):
    1. Direct match against genera / species / subspecies.
    2. Synonym-aware match via genus_synonyms / species_synonyms /
       subspecies_synonyms, disambiguated by original_genus when the monograph
       gives us the genus.
    3. Autonym handling: subspecies whose epithet equals its species epithet
       (e.g. "Agrothereutes lophyri lophyri") resolves to the species when no
       explicit subspecies row exists — IoNA renders this under the species.

Unmatched names are still recorded with linked_*_id NULL. To retroactively
re-resolve NULL-linked rows after adding new synonyms / subspecies / taxa:

    python3 scripts/townes_insert.py --reresolve           # dry run
    python3 scripts/townes_insert.py --reresolve --apply   # commit
"""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path("data/ichneumonidae.db")
CITATION_KEY = "townes_townes_1962_p3"
SOURCE_DEFAULTS = {
    "citation_key": CITATION_KEY,
    "authors": "Townes, H. & Townes, M.",
    "year": 1962,
    "title": "Ichneumon-Flies of America North of Mexico: 3. Subfamily Gelinae, Tribe Mesostenini",
    "journal": "United States National Museum Bulletin",
    "volume": "216, Part 3",
    "notes": "OCR transcribed and cleaned by LLM (gemma4:31b via CHPC)",
}


def ensure_source(conn):
    row = conn.execute(
        "SELECT id FROM sources WHERE citation_key = ?", (CITATION_KEY,)
    ).fetchone()
    if row:
        return row[0]
    cur = conn.execute(
        """INSERT INTO sources (citation_key, authors, year, title, journal, volume, notes)
           VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :notes)""",
        SOURCE_DEFAULTS,
    )
    return cur.lastrowid


def _resolve_genus(conn, name):
    """Return genera.id for `name`, consulting genus_synonyms as a fallback."""
    row = conn.execute("SELECT id FROM genera WHERE name = ?", (name,)).fetchone()
    if row:
        return row[0]
    row = conn.execute(
        "SELECT valid_genus_id FROM genus_synonyms WHERE synonym_name = ?",
        (name,),
    ).fetchone()
    return row[0] if row else None


def _resolve_species(conn, genus_name, epithet):
    """Return (genus_id, species_id) using direct match, then synonym fallbacks.

    Disambiguation order:
      1. Direct genus + epithet.
      2. Genus resolved via synonym → retry direct species match under the
         valid genus.
      3. species_synonyms.synonym_epithet + original_genus = monograph genus.
      4. species_synonyms.synonym_epithet alone — only accept if exactly one
         row matches (otherwise ambiguous; return genus-only).
    """
    # 1. Direct.
    row = conn.execute(
        """SELECT g.id, s.id FROM species s
           JOIN genera g ON g.id = s.genus_id
           WHERE g.name = ? AND s.epithet = ?""",
        (genus_name, epithet),
    ).fetchone()
    if row:
        return (row[0], row[1])

    # 2. Genus synonym -> retry under the valid genus.
    valid_gid = _resolve_genus(conn, genus_name)
    if valid_gid:
        row = conn.execute(
            """SELECT g.id, s.id FROM species s
               JOIN genera g ON g.id = s.genus_id
               WHERE g.id = ? AND s.epithet = ?""",
            (valid_gid, epithet),
        ).fetchone()
        if row:
            return (row[0], row[1])

    # 3. Species synonym with matching original_genus.
    row = conn.execute(
        """SELECT s.genus_id, ss.valid_species_id FROM species_synonyms ss
           JOIN species s ON s.id = ss.valid_species_id
           WHERE ss.synonym_epithet = ? AND ss.original_genus = ?""",
        (epithet, genus_name),
    ).fetchone()
    if row:
        return (row[0], row[1])

    # 4. Species synonym by epithet alone (accept only if unambiguous).
    rows = conn.execute(
        """SELECT s.genus_id, ss.valid_species_id FROM species_synonyms ss
           JOIN species s ON s.id = ss.valid_species_id
           WHERE ss.synonym_epithet = ?""",
        (epithet,),
    ).fetchall()
    if len(rows) == 1:
        return (rows[0][0], rows[0][1])

    # Fallback: whatever genus we could resolve, no species link.
    return (valid_gid, None)


def _resolve_subspecies(conn, genus_name, species_epithet, subsp_epithet):
    """Return (genus_id, species_id, subspecies_id) with synonym + autonym fallbacks."""
    # 1. Direct.
    row = conn.execute(
        """SELECT g.id, s.id, ss.id FROM subspecies ss
           JOIN species s ON s.id = ss.species_id
           JOIN genera g ON g.id = s.genus_id
           WHERE g.name = ? AND s.epithet = ? AND ss.epithet = ?""",
        (genus_name, species_epithet, subsp_epithet),
    ).fetchone()
    if row:
        return (row[0], row[1], row[2])

    # Resolve species first via the species path (handles genus + species synonyms).
    gid, sid = _resolve_species(conn, genus_name, species_epithet)

    # 2. Exact subspecies under the resolved species.
    if sid is not None:
        row = conn.execute(
            "SELECT id FROM subspecies WHERE species_id = ? AND epithet = ?",
            (sid, subsp_epithet),
        ).fetchone()
        if row:
            return (gid, sid, row[0])

    # 3. subspecies_synonyms disambiguated by original_genus.
    row = conn.execute(
        """SELECT s.genus_id, ss.species_id, sys.valid_subspecies_id
           FROM subspecies_synonyms sys
           JOIN subspecies ss ON ss.id = sys.valid_subspecies_id
           JOIN species s ON s.id = ss.species_id
           WHERE sys.synonym_epithet = ? AND sys.original_genus = ?""",
        (subsp_epithet, genus_name),
    ).fetchone()
    if row:
        return (row[0], row[1], row[2])

    # 4. Autonym: "Genus species species" with no explicit subspecies row →
    #    link at the species level so IoNA renders it under the parent species.
    if sid is not None and subsp_epithet == species_epithet:
        return (gid, sid, None)

    # Fallback: best partial link we have.
    return (gid, sid, None)


def resolve_taxon(conn, kind, name, author=None):
    """Return (linked_genus_id, linked_species_id, linked_subspecies_id).

    Pure read. Does not create rows. `author` is accepted for API symmetry;
    the current implementation relies on genus + epithet + synonym tables.
    """
    parts = re.split(r"\s+", name.strip())
    if kind == "genus" and len(parts) >= 1:
        return (_resolve_genus(conn, parts[0]), None, None)
    if kind == "species" and len(parts) >= 2:
        gid, sid = _resolve_species(conn, parts[0], parts[1])
        return (gid, sid, None)
    if kind == "subspecies" and len(parts) >= 3:
        return _resolve_subspecies(conn, parts[0], parts[1], parts[2])
    return (None, None, None)


# --- Auto-creation of subspecies rows from monograph treatments -------------

_NEW_SUBSP_RE = re.compile(r"^\s*new\s+subspecies\b", re.IGNORECASE)


def _source_authorship(conn, source_id):
    row = conn.execute(
        "SELECT authors, year FROM sources WHERE id = ?", (source_id,)
    ).fetchone()
    return (row[0], row[1]) if row else (None, None)


def _species_authorship(conn, species_id):
    row = conn.execute(
        "SELECT author, year FROM species WHERE id = ?", (species_id,)
    ).fetchone()
    return (row[0], row[1]) if row else (None, None)


def _create_subspecies(conn, species_id, epithet, author, year, source_id):
    cur = conn.execute(
        """INSERT INTO subspecies (species_id, epithet, author, year,
                                   source_id, status)
           VALUES (?, ?, ?, ?, ?, 'valid')""",
        (species_id, epithet, author, year, source_id),
    )
    return cur.lastrowid


def resolve_or_create(conn, kind, name, author, source_id, apply_changes=True):
    """Resolve a monograph taxon; for subspecies, fall back to auto-creation.

    Returns (gid, sid, ssid, action) where action is one of:
      "resolved"              existing link found (no writes)
      "created_autonym"       inserted "Genus X X" autonym subspecies row
      "would_create_autonym"  same, but apply_changes=False (dry-run)
      "created_new_subsp"     inserted newly-described subspecies
      "would_create_new_subsp"  same, but apply_changes=False (dry-run)
      "unresolved"            no write possible (e.g. missing species)
    """
    gid, sid, ssid = resolve_taxon(conn, kind, name, author)
    if kind != "subspecies" or ssid is not None:
        note = "resolved" if (gid or sid or ssid) else "unresolved"
        return (gid, sid, ssid, note)
    if sid is None:
        return (gid, sid, ssid, "unresolved")

    parts = re.split(r"\s+", name.strip())
    if len(parts) < 3:
        return (gid, sid, ssid, "unresolved")

    # Autonym subspecies: inherit species authorship.
    if parts[2] == parts[1]:
        sp_author, sp_year = _species_authorship(conn, sid)
        if apply_changes:
            new_ssid = _create_subspecies(
                conn, sid, parts[2], sp_author, sp_year, source_id
            )
            return (gid, sid, new_ssid, "created_autonym")
        return (gid, sid, None, "would_create_autonym")

    # Newly-described subspecies (monograph is the type description).
    if author and _NEW_SUBSP_RE.match(author):
        src_authors, src_year = _source_authorship(conn, source_id)
        if apply_changes:
            new_ssid = _create_subspecies(
                conn, sid, parts[2], src_authors, src_year, source_id
            )
            return (gid, sid, new_ssid, "created_new_subsp")
        return (gid, sid, None, "would_create_new_subsp")

    return (gid, sid, ssid, "unresolved")


def insert_taxa(conn, source_id, chunk, taxa, model):
    inserted = 0
    skipped = 0
    for t in taxa:
        kind = t.get("taxon_kind")
        name = (t.get("name") or "").strip()
        body = t.get("body_md") or ""
        if not kind or not name or not body:
            skipped += 1
            continue
        gid, sid, ssid, action = resolve_or_create(
            conn, kind, name, t.get("author"), source_id, apply_changes=True,
        )
        try:
            conn.execute(
                """INSERT OR REPLACE INTO monograph_treatments
                   (taxon_kind, linked_genus_id, linked_species_id, linked_subspecies_id,
                    taxon_name_raw, author_raw, body_md, source_id,
                    raw_ocr, raw_line_start, raw_line_end, extractor_model,
                    updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?, CURRENT_TIMESTAMP)""",
                (
                    kind, gid, sid, ssid,
                    name, t.get("author"), body, source_id,
                    chunk["text"], chunk["start_line"], chunk["end_line"], model,
                ),
            )
            inserted += 1
            tag = "✓" if (gid or sid or ssid) else "?"
            extra = f"  [{action}]" if action != "resolved" else ""
            print(f"  {tag} [{kind}] {name}  -> g={gid} s={sid} ss={ssid}{extra}")
        except sqlite3.Error as e:
            skipped += 1
            print(f"  ✗ [{kind}] {name}  ERROR: {e}", file=sys.stderr)
    return inserted, skipped


def reresolve(conn, apply_changes=False):
    """Walk every monograph_treatments row whose kind-specific FK is still
    NULL and re-run resolution (including autonym / new-subspecies auto-creation
    from resolve_or_create). Prints proposed updates; writes only when
    apply_changes=True. Returns (candidates, applied)."""
    rows = conn.execute("""
        SELECT id, taxon_kind, taxon_name_raw, author_raw,
               linked_genus_id, linked_species_id, linked_subspecies_id,
               source_id
        FROM monograph_treatments
        WHERE
          (taxon_kind = 'genus'      AND linked_genus_id      IS NULL) OR
          (taxon_kind = 'species'    AND linked_species_id    IS NULL) OR
          (taxon_kind = 'subspecies' AND linked_subspecies_id IS NULL)
        ORDER BY taxon_kind, taxon_name_raw
    """).fetchall()
    candidates = 0
    applied = 0
    for (tid, kind, name, author,
         cur_gid, cur_sid, cur_ssid, source_id) in rows:
        new_gid, new_sid, new_ssid, action = resolve_or_create(
            conn, kind, name, author, source_id, apply_changes=apply_changes,
        )
        better = (
            (new_gid and not cur_gid)
            or (new_sid and not cur_sid)
            or (new_ssid and not cur_ssid)
            or action.startswith("would_create_")
        )
        if not better:
            continue
        candidates += 1
        print(
            f"  [{kind}] {name!r:40s}  "
            f"g:{cur_gid}->{new_gid}  s:{cur_sid}->{new_sid}  "
            f"ss:{cur_ssid}->{new_ssid}  [{action}]"
        )
        if apply_changes:
            conn.execute(
                """UPDATE monograph_treatments
                      SET linked_genus_id      = ?,
                          linked_species_id    = ?,
                          linked_subspecies_id = ?,
                          updated_at           = CURRENT_TIMESTAMP
                    WHERE id = ?""",
                (new_gid, new_sid, new_ssid, tid),
            )
            applied += 1
    if apply_changes:
        conn.commit()
    return candidates, applied


def main(extracted_path, model="gemma4:31b"):
    chunks = {(c["kind"], c.get("genus"), c.get("species")): c
              for c in json.loads(Path("data/townes_chunks.json").read_text())}
    payload = json.loads(Path(extracted_path).read_text())
    # Payload may be either: a list (single-chunk dump) or {chunk_key: list}.
    if isinstance(payload, list):
        # Single chunk: find which one by matching the first taxon name
        first = payload[0]["name"].split()
        if len(first) == 1:
            chunk = chunks.get(("genus", first[0], None))
        else:
            chunk = chunks.get(("species", first[0], first[1]))
        if not chunk:
            sys.exit(f"Could not locate source chunk for {payload[0]['name']!r}")
        items = [(chunk, payload)]
    else:
        items = []
        for key, taxa in payload.items():
            kind, genus, species = key.split("|")
            chunk = chunks[(kind, genus, species or None)]
            items.append((chunk, taxa))

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    source_id = ensure_source(conn)
    print(f"Source id = {source_id} ({CITATION_KEY})")
    total_in = total_skip = 0
    for chunk, taxa in items:
        label = f"{chunk['kind']} {chunk.get('genus')} {chunk.get('species') or ''}".strip()
        print(f"\nChunk: {label}  ({len(taxa)} taxa)")
        ins, sk = insert_taxa(conn, source_id, chunk, taxa, model)
        total_in += ins
        total_skip += sk
    conn.commit()
    conn.close()
    print(f"\nDone. Inserted={total_in}  Skipped={total_skip}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "extracted_path", nargs="?",
        help="Path to townes_extract JSON. Omit when using --reresolve.",
    )
    parser.add_argument(
        "--reresolve", action="store_true",
        help="Re-run resolver over existing NULL-linked rows instead of inserting.",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="Commit the updates suggested by --reresolve (default: dry-run).",
    )
    parser.add_argument("--model", default="gemma4:31b")
    args = parser.parse_args()

    if args.reresolve:
        conn = sqlite3.connect(DB_PATH)
        conn.execute("PRAGMA foreign_keys = ON")
        mode = "APPLY" if args.apply else "DRY-RUN"
        print(f"Re-resolving NULL-linked monograph_treatments ({mode})...")
        cand, applied = reresolve(conn, apply_changes=args.apply)
        conn.close()
        print(f"\nCandidates: {cand}   Applied: {applied}")
        if cand and not args.apply:
            print("Re-run with --apply to commit.")
    else:
        path = args.extracted_path or "/tmp/lophyri_split.json"
        main(path, model=args.model)
