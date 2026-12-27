#!/usr/bin/env python3
"""
Import Taxapad's primary type data — status, sex, depository, type locality —
for each species, with the paper behind each statement.

93,505 records land on 23,860 of our species (89%).  The live database had
nothing comparable: `type_designations` is genus-to-type-species, and the
Plazi type block in the species popup covers a small fraction of the fauna.

Rows go in `species_type_data`, one per distinct (species, category, value),
with the papers hung off `record_sources` under role 'taxapad_type'.
Reversible with

    DELETE FROM record_sources WHERE role = 'taxapad_type';
    DELETE FROM species_type_data WHERE notes = 'taxapad type data';

Usage:
    python3 scripts/taxapad_import_type_data.py            # dry run
    python3 scripts/taxapad_import_type_data.py --apply    # writes, backs up first
"""

import argparse
import re
import shutil
import sqlite3
import sys
import time
from collections import defaultdict, Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taxapad_link_sources import (homonym_skips,                                 # noqa: E402
    key_of, first_surname, norm_title, split_source, make_citation_key,
    zotero_index, match_zotero, LIVE_DB, TP_DB,
)

ROLE = 'taxapad_type'
STAMP = 'taxapad type data'

TYPE_STATUS = {'holotype', 'lectotype', 'neotype', 'syntype', 'paratype',
               'paralectotype', 'cotype', 'allotype'}
SEXES = {'female', 'male', 'worker'}
CONDITION = {'lost', 'destroyed', 'missing'}
HORIZON = {'fossil', 'Miocene', 'Oligocene', 'Eocene', 'Cretaceous', 'Paleocene',
           'Pliocene', 'Jurassic', 'Baltic amber', 'Florissant shales'}
# Depository codes read Ccc_ccc_xxx — country, city, institution.  Some end in
# a truncating period, some name a private collector in title case.
DEPOSITORY_RE = re.compile(r"[A-Z][a-z]{2}_[a-z]{3}_[A-Za-z.]+")

SCHEMA = """
CREATE TABLE IF NOT EXISTS species_type_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id),
    -- status | sex | depository | locality | designation | condition | horizon
    category TEXT NOT NULL,
    value TEXT NOT NULL,
    -- full institution name and address, for depository rows
    detail TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(species_id, category, value)
);
CREATE INDEX IF NOT EXISTS idx_species_type_data_species
    ON species_type_data(species_id);
"""


def build_decode(tp):
    """Depository code -> institution name and address.

    Taxapad spells the decode out in the qualifier of some records only
    ('Usa_gvl_aei : American Entomological Institute, ... Gainesville ...'), so
    it is harvested once and applied to every record carrying that code.  442
    codes decode; 6 of the 434 in use do not and keep the bare code.
    """
    decode = {}
    for subject, qualifier in tp.execute(
            "SELECT subject, qualifier FROM record "
            " WHERE kind_label = 'type_data' AND qualifier IS NOT NULL AND qualifier <> ''"):
        if subject and qualifier.startswith(subject + ' :'):
            decode.setdefault(subject, qualifier.split(':', 1)[1].strip())
    return decode


def classify(subject, decode, localities):
    """-> (category, value) or None for a record we do not model."""
    s = (subject or '').strip()
    if not s:
        return None
    if s in decode or DEPOSITORY_RE.fullmatch(s):
        return ('depository', s)
    if s in TYPE_STATUS:
        return ('status', s)
    if s in SEXES:
        return ('sex', s)
    if s.startswith('designation'):
        return ('designation', s)
    if s in CONDITION:
        return ('condition', s)
    if s in HORIZON or 'shales' in s or 'amber' in s:
        return ('horizon', s)
    # Type localities use the same vocabulary as the distribution records, so
    # membership in that list is what identifies one — never a guess at shape.
    if s in localities:
        return ('locality', s)
    return None


def build_species_map(live, tp, report):
    live_key = {}
    for sid, genus, epithet in live.execute(
            'SELECT s.id, g.name, s.epithet FROM species s '
            'JOIN genera g ON g.id = s.genus_id'):
        live_key.setdefault(key_of(genus, epithet), sid)
    out = {}
    skip = homonym_skips(live, tp)
    for tid, mk in tp.execute(
            "SELECT taxon_id, match_key FROM taxon WHERE rank = 'species'"):
        if tid in skip:
            continue
        sid = live_key.get(mk or '')
        if sid:
            out[tid] = sid
    report['species_mapped'] = len(out)
    report['live_species'] = len(live_key)
    return out


def collect(tp, species, decode, report):
    localities = {s for (s,) in tp.execute(
        "SELECT DISTINCT subject FROM record WHERE kind_label = 'distribution'")}
    facts = defaultdict(set)        # (species_id, category, value) -> {ref_id}
    stats = Counter()
    for tid, subj, ref in tp.execute(
            "SELECT taxon_id, subject, ref_id FROM record WHERE kind_label = 'type_data'"):
        stats['read'] += 1
        sid = species.get(tid)
        if not sid:
            stats['not_our_taxon'] += 1
            continue
        hit = classify(subj, decode, localities)
        if not hit:
            stats['unmodelled'] += 1
            continue
        category, value = hit
        stats['category:' + category] += 1
        facts[(sid, category, value)].add(ref)
    report['stats'] = stats
    return facts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='write to the live database')
    ap.add_argument('--no-zotero', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()

    live = sqlite3.connect(args.live)
    tp = sqlite3.connect('file:%s?mode=ro' % TP_DB, uri=True)
    report, t0 = {}, time.time()

    decode = build_decode(tp)
    print('depository codes decoded: %d' % len(decode))

    print('\nmapping species ...')
    species = build_species_map(live, tp, report)
    print('  %d taxapad species names match one of our %d species'
          % (report['species_mapped'], report['live_species']))

    print('\nreading type data ...')
    facts = collect(tp, species, decode, report)
    s = report['stats']
    print('  %d records read (%d on taxa we do not carry, %d not modelled)'
          % (s['read'], s['not_our_taxon'], s['unmodelled']))
    covered = {sid for sid, _, _ in facts}
    print('  -> %d distinct facts across %d species (%.0f%% of ours)'
          % (len(facts), len(covered), 100 * len(covered) / report['live_species']))
    print('\n  by category:')
    for k, n in sorted(((k[9:], v) for k, v in s.items()
                        if k.startswith('category:')), key=lambda x: -x[1]):
        print('    %-14s %7d' % (k, n))

    ref_ids = sorted({r for refs in facts.values() for r in refs if r})
    refs = {}
    for i in range(0, len(ref_ids), 900):
        chunk = ref_ids[i:i + 900]
        for row in tp.execute(
                'SELECT ref_id, authors, year, title, source FROM reference '
                'WHERE ref_id IN (%s)' % ','.join('?' * len(chunk)), chunk):
            refs[row[0]] = dict(ref_id=row[0], authors=row[1], year=row[2],
                                title=row[3], source=row[4])
    print('\n  %d distinct references are needed' % len(refs))

    existing, taken, already = {}, set(), {}
    for sid, ck, authors, year, title, notes in live.execute(
            'SELECT id, citation_key, authors, year, title, notes FROM sources'):
        taken.add(ck)
        existing[(first_surname(authors), year, norm_title(title))] = sid
        m = re.match(r'imported from Taxapad 2016 \(ref (\d+)\)', notes or '')
        if m:
            already[int(m.group(1))] = sid
    reuse = {rid: existing[(first_surname(r['authors']), r['year'], norm_title(r['title']))]
             for rid, r in refs.items()
             if (first_surname(r['authors']), r['year'], norm_title(r['title'])) in existing}
    reuse.update({rid: sid for rid, sid in already.items() if rid in refs})
    print('  %d already in `sources`, %d to insert' % (len(reuse), len(refs) - len(reuse)))

    zidx = {} if args.no_zotero else zotero_index()

    if not args.apply:
        print('\ndry run - nothing written.  re-run with --apply  (%.0fs)'
              % (time.time() - t0))
        return

    backup = Path(args.live).with_suffix('.db.bak-%s' % time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(args.live, backup)
    print('\nbacked up -> %s' % backup)

    live.executescript(SCHEMA)
    live.execute('BEGIN')
    cur = live.cursor()

    src_id = dict(reuse)
    inserted_sources = 0
    for rid, r in refs.items():
        if rid in src_id:
            continue
        journal, volume, pages = split_source(r['source'])
        cur.execute(
            'INSERT INTO sources (citation_key, authors, year, title, journal, volume, '
            '                     pages, zotero_key, notes) VALUES (?,?,?,?,?,?,?,?,?)',
            (make_citation_key(r, taken), r['authors'], r['year'], r['title'],
             journal, volume, pages,
             None if args.no_zotero else match_zotero(zidx, r),
             'imported from Taxapad 2016 (ref %d)' % rid))
        src_id[rid] = cur.lastrowid
        inserted_sources += 1
    print('inserted %d sources' % inserted_sources)

    before_rows = live.execute('SELECT count(*) FROM species_type_data').fetchone()[0]
    cur.executemany(
        'INSERT OR IGNORE INTO species_type_data '
        '  (species_id, category, value, detail, notes) VALUES (?,?,?,?,?)',
        [(sid, cat, val, decode.get(val) if cat == 'depository' else None, STAMP)
         for sid, cat, val in facts])
    after_rows = live.execute('SELECT count(*) FROM species_type_data').fetchone()[0]
    print('created %d species_type_data rows (%d already present)'
          % (after_rows - before_rows, len(facts) - (after_rows - before_rows)))

    row_id = {(sid, c, v): i for i, sid, c, v in live.execute(
        'SELECT id, species_id, category, value FROM species_type_data')}
    links = [(row_id[key], src_id[ref], ROLE)
             for key, ref_set in facts.items()
             for ref in ref_set if ref in src_id and key in row_id]
    before = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    cur.executemany(
        'INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) '
        "VALUES ('species_type_data',?,?,?)", links)
    live.commit()
    after = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    print('linked %d new record_sources rows (%d were already present)'
          % (after - before, len(links) - (after - before)))
    print('done in %.0fs' % (time.time() - t0))
    print("\nto undo:  DELETE FROM record_sources WHERE role = '%s';" % ROLE)
    print("          DELETE FROM species_type_data WHERE notes = '%s';" % STAMP)


if __name__ == '__main__':
    main()
