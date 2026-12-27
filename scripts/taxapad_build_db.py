#!/usr/bin/env python3
"""
Build a SQLite database of every citation-bearing record in the Taxapad 2016
Ichneumonoidea module.

    python3 scripts/taxapad_build_db.py [-o data_taxapad/taxapad.sqlite]

Each row of `record` is one assertion about one taxon together with the
reference it rests on: a country of occurrence, a host, a description, a key,
a type depository, a morphological character state, and so on.
"""

import argparse
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import taxapad_reader as tp

SCHEMA = """
PRAGMA journal_mode = OFF;
PRAGMA synchronous = OFF;

CREATE TABLE reference (
    ref_id   INTEGER PRIMARY KEY,
    date     TEXT,
    year     INTEGER,
    authors  TEXT,
    title    TEXT,
    source   TEXT,
    cite_key TEXT,
    pdf      TEXT
);

CREATE TABLE taxon (
    taxon_id          INTEGER PRIMARY KEY,
    scientific_name   TEXT,
    epithet           TEXT,
    author            TEXT,
    year              INTEGER,
    rank              TEXT,
    status_code       INTEGER,
    match_key         TEXT,
    parent_id         INTEGER,
    original_genus_id INTEGER,
    classification    TEXT,
    cite_key          TEXT
);

CREATE TABLE ext_taxon (
    module          TEXT,
    ext_id          INTEGER,
    scientific_name TEXT,
    match_key       TEXT,
    classification  TEXT,
    PRIMARY KEY (module, ext_id)
);

CREATE TABLE record (
    record_id      INTEGER PRIMARY KEY,
    taxon_id       INTEGER REFERENCES taxon(taxon_id),
    kind           INTEGER,
    kind_label     TEXT,
    subject        TEXT,
    subject_type   TEXT,
    subject_module TEXT,
    subject_ext_id INTEGER,
    qualifier        TEXT,
    qualifier_type   TEXT,
    qualifier_module TEXT,
    qualifier_ext_id INTEGER,
    qualifier_value  INTEGER,
    ref_id           INTEGER REFERENCES reference(ref_id)
);
"""

INDEXES = """
CREATE INDEX ix_record_taxon ON record(taxon_id);
CREATE INDEX ix_record_ref   ON record(ref_id);
CREATE INDEX ix_record_kind  ON record(kind_label);
CREATE INDEX ix_record_subj  ON record(subject);
CREATE INDEX ix_taxon_name   ON taxon(scientific_name);
CREATE INDEX ix_taxon_key    ON taxon(match_key);
CREATE INDEX ix_ext_name     ON ext_taxon(scientific_name);

CREATE VIEW v_distribution AS
  SELECT t.scientific_name AS taxon, r.subject AS locality, r.qualifier,
         f.cite_key, f.authors, f.year, r.ref_id, r.taxon_id
    FROM record r JOIN taxon t USING (taxon_id)
    LEFT JOIN reference f USING (ref_id)
   WHERE r.kind_label IN ('distribution', 'distribution_note');

CREATE VIEW v_host AS
  SELECT t.scientific_name AS parasitoid, r.subject AS host,
         r.subject_module AS host_module, r.kind_label,
         r.qualifier AS host_plant,
         f.cite_key, f.authors, f.year, r.ref_id, r.taxon_id
    FROM record r JOIN taxon t USING (taxon_id)
    LEFT JOIN reference f USING (ref_id)
   WHERE r.kind_label IN ('host', 'host_uncertain', 'host_plant',
                          'plant_association', 'associate');

CREATE VIEW v_literature AS
  SELECT t.scientific_name AS taxon, r.subject AS treatment, r.qualifier AS scope,
         f.cite_key, f.authors, f.year, f.title, f.source, f.pdf, r.ref_id, r.taxon_id
    FROM record r JOIN taxon t USING (taxon_id)
    LEFT JOIN reference f USING (ref_id)
   WHERE r.kind_label = 'literature';

CREATE VIEW v_type_data AS
  SELECT t.scientific_name AS taxon, r.subject AS datum, r.qualifier,
         f.cite_key, f.authors, f.year, r.ref_id, r.taxon_id
    FROM record r JOIN taxon t USING (taxon_id)
    LEFT JOIN reference f USING (ref_id)
   WHERE r.kind_label = 'type_data';

CREATE VIEW v_biology AS
  SELECT t.scientific_name AS taxon, r.subject AS trait, r.qualifier,
         f.cite_key, f.authors, f.year, r.ref_id, r.taxon_id
    FROM record r JOIN taxon t USING (taxon_id)
    LEFT JOIN reference f USING (ref_id)
   WHERE r.kind_label = 'biology';

CREATE VIEW v_morphology AS
  SELECT t.scientific_name AS taxon, r.subject AS character,
         r.qualifier_value AS raw_value,
         f.cite_key, f.authors, f.year, r.ref_id, r.taxon_id
    FROM record r JOIN taxon t USING (taxon_id)
    LEFT JOIN reference f USING (ref_id)
   WHERE r.kind_label = 'morphology';
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-o', '--output', default='data_taxapad/taxapad.sqlite')
    ap.add_argument('--module', default='V')
    args = ap.parse_args()

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    m = tp.module(args.module)
    con = sqlite3.connect(out)
    con.executescript(SCHEMA)
    t0 = time.time()

    # -- references ---------------------------------------------------------
    refs = []
    for rid in range(1, len(m.ref_heads)):
        r = m.reference(rid)
        if r:
            refs.append((r['ref_id'], r['date'], r['year'], r['authors'],
                         r['title'], r['source'], r['cite_key'], r['pdf']))
    con.executemany('INSERT INTO reference VALUES (?,?,?,?,?,?,?,?)', refs)
    print(f'  references : {len(refs):>9,}  ({time.time()-t0:.0f}s)')

    # -- taxa ---------------------------------------------------------------
    taxa, names = [], {}
    for tid in range(1, len(m.taxa) + 1):
        row = m.taxa[tid - 1]
        sci = m.scientific_name(tid)
        names[tid] = sci
        taxa.append((tid, sci, m.name(row[5]), m.name(row[7]), int(row[9]) or None,
                     m.rank(tid), m.status_code(tid), tp.match_key(sci),
                     int(row[1]) & 0xFFFFF or None,
                     int(row[4]) & 0xFFFFF or None,
                     ' > '.join(m.lineage(tid)[:-1]), m.name(row[10])))
    con.executemany('INSERT INTO taxon VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', taxa)
    print(f'  taxa       : {len(taxa):>9,}  ({time.time()-t0:.0f}s)')

    # -- records ------------------------------------------------------------
    owner = tp.record_owners(args.module)
    rows = m.records
    home = ord(args.module)
    ext_cache = {}
    batch, total = [], 0

    def resolve(handle):
        kind, payload = tp.decode(handle)
        if kind == 'none':
            return ('', None, None, None, None)
        if kind == 'number':
            return ('', 'number', None, None, payload)
        if kind in ('vocab', 'string'):
            return (payload, kind, None, None, None)
        if kind == 'taxon':
            letter, idx = payload
            key = (letter, idx)
            if key not in ext_cache:
                mod = tp.module(letter)
                if idx <= len(mod.taxa):
                    sci = mod.scientific_name(idx)
                    ext_cache[key] = (sci, ' > '.join(mod.lineage(idx)[:-1]))
                else:
                    ext_cache[key] = ('', '')
            return (ext_cache[key][0], 'taxon', letter, idx, None)
        return ('', 'unknown', None, None, None)

    for i in range(len(rows)):
        f0, f1, f2, f3 = int(rows[i][0]), int(rows[i][1]), int(rows[i][2]), int(rows[i][3])
        kind = f0 & 0xFF
        subj, stype, smod, sext, _ = resolve(f1)
        qual, qtype, qmod, qext, qval = resolve(f3)
        ref_id = (f2 & 0xFFFFF) if ((f2 >> 20) & 0xFF) == home else None
        batch.append((i + 1, int(owner[i]), kind,
                      tp.KIND_LABELS.get(kind, 'other_0x%02x' % kind),
                      subj, stype, smod, sext,
                      qual, qtype, qmod, qext, qval, ref_id or None))
        if len(batch) >= 100_000:
            con.executemany('INSERT INTO record VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', batch)
            total += len(batch); batch = []
            print(f'    ... {total:>9,} records ({time.time()-t0:.0f}s)', end='\r')
    if batch:
        con.executemany('INSERT INTO record VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', batch)
        total += len(batch)
    print(f'  records    : {total:>9,}  ({time.time()-t0:.0f}s)')

    ext = [(letter, idx, sci, tp.match_key(sci), cls)
           for (letter, idx), (sci, cls) in ext_cache.items()]
    con.executemany('INSERT INTO ext_taxon VALUES (?,?,?,?,?)', ext)
    print(f'  host taxa  : {len(ext):>9,}')

    con.executescript(INDEXES)
    con.commit()
    con.close()
    print(f'\nWrote {out} ({out.stat().st_size/1e6:.0f} MB) in {time.time()-t0:.0f}s')


if __name__ == '__main__':
    main()
