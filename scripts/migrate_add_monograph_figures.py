"""Add monograph_figures table and figure_refs column on monograph_treatments.

monograph_figures parallels pensoft_figures but is keyed on sources.id, since
monographs (e.g. Townes 1962) have no pensoft_articles row.

figure_refs on monograph_treatments stores a JSON array of figure numbers
mentioned in the treatment's body_md, so the IoNA frontend can look up the
associated image rows without re-parsing prose at render time.
"""
import sqlite3
from pathlib import Path

DB_PATH = Path("data/ichneumonidae.db")

DDL = """
CREATE TABLE IF NOT EXISTS monograph_figures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    figure_label TEXT,
    figure_number INTEGER,
    caption TEXT,
    page_num INTEGER,
    image_path TEXT NOT NULL,
    linked_species_id INTEGER REFERENCES species(id),
    linked_genus_id INTEGER REFERENCES genera(id),
    linked_subspecies_id INTEGER REFERENCES subspecies(id),
    extraction_method TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_id, figure_label, page_num)
);

CREATE INDEX IF NOT EXISTS idx_monograph_figures_source
    ON monograph_figures(source_id);
CREATE INDEX IF NOT EXISTS idx_monograph_figures_number
    ON monograph_figures(source_id, figure_number);
CREATE INDEX IF NOT EXISTS idx_monograph_figures_species
    ON monograph_figures(linked_species_id);
CREATE INDEX IF NOT EXISTS idx_monograph_figures_genus
    ON monograph_figures(linked_genus_id);
CREATE INDEX IF NOT EXISTS idx_monograph_figures_subspecies
    ON monograph_figures(linked_subspecies_id);
"""


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(DDL)

    cols = {r[1] for r in conn.execute("PRAGMA table_info(monograph_treatments)")}
    if "figure_refs" not in cols:
        conn.execute("ALTER TABLE monograph_treatments ADD COLUMN figure_refs TEXT")
        print("added monograph_treatments.figure_refs")
    else:
        print("monograph_treatments.figure_refs already present")

    conn.commit()

    fig_cols = [r[1] for r in conn.execute("PRAGMA table_info(monograph_figures)")]
    print(f"monograph_figures columns: {fig_cols}")
    conn.close()


if __name__ == "__main__":
    main()
