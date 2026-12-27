"""Add monograph_treatments table for verbatim cleaned-up text from
older taxonomic monographs (Townes & Townes 1962, etc).

Distinct from pensoft_treatments because this content is unstructured prose
(a single Markdown body), not a set of typed sections.
"""
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path("data/ichneumonidae.db")

DDL = """
CREATE TABLE IF NOT EXISTS monograph_treatments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    taxon_kind TEXT NOT NULL CHECK (taxon_kind IN ('genus', 'species', 'subspecies')),
    linked_genus_id INTEGER REFERENCES genera(id),
    linked_species_id INTEGER REFERENCES species(id),
    linked_subspecies_id INTEGER REFERENCES subspecies(id),
    taxon_name_raw TEXT NOT NULL,        -- name as the LLM emitted it (pre-resolution)
    author_raw TEXT,
    body_md TEXT NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    source_page TEXT,
    raw_ocr TEXT,
    raw_line_start INTEGER,
    raw_line_end INTEGER,
    extractor_model TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_id, taxon_kind, taxon_name_raw)
);

CREATE INDEX IF NOT EXISTS idx_monograph_genus
    ON monograph_treatments(linked_genus_id);
CREATE INDEX IF NOT EXISTS idx_monograph_species
    ON monograph_treatments(linked_species_id);
CREATE INDEX IF NOT EXISTS idx_monograph_subspecies
    ON monograph_treatments(linked_subspecies_id);
"""


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(DDL)
    conn.commit()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(monograph_treatments)")]
    print(f"monograph_treatments columns: {cols}")
    conn.close()


if __name__ == "__main__":
    main()
