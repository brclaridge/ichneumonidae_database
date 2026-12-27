#!/usr/bin/env python3
"""
Import the generic combinations Taxapad records for each species — which genus
each published source placed the name in.

`species.original_genus` gives the combination a name was *erected* in, and
nothing recorded where it went afterwards.  Taxapad's `genus_combination`
records do: 74,557 of them land on 22,396 of our species (84%), each carrying
the paper that made the placement, so a name's movement between genera becomes
a cited sequence instead of a single parenthetical.

Creates `species_combinations` (one row per distinct placement) and links the
papers through `record_sources` with role 'taxapad_combination', so citation
resolution, the `sources` reuse logic and the export all work exactly as they
do for distributions.  Reversible with

    DELETE FROM record_sources WHERE role = 'taxapad_combination';
    DELETE FROM species_combinations WHERE notes = 'taxapad combination';

Usage:
    python3 scripts/taxapad_import_combinations.py            # dry run
    python3 scripts/taxapad_import_combinations.py --apply    # writes, backs up first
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

ROLE = 'taxapad_combination'
STAMP = 'taxapad combination'

SCHEMA = """
CREATE TABLE IF NOT EXISTS species_combinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id),
    genus_name TEXT NOT NULL,
    -- '' rather than NULL: SQLite's UNIQUE does not collapse NULLs, so a
    -- nullable subgenus would let the same placement in twice.
    subgenus_name TEXT NOT NULL DEFAULT '',
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(species_id, genus_name, subgenus_name)
);
CREATE INDEX IF NOT EXISTS idx_species_combinations_species
    ON species_combinations(species_id);
"""


def parse_placement(subject, qualifier):
    """('Bracon', 'Bracon Orthobracon') -> ('Bracon', 'Orthobracon').

    `subject` is the genus.  Where the source placed the name in a subgenus,
    `qualifier` repeats the genus and appends it; where it did not, the
    qualifier is either empty or an exact copy of the subject.
    """
    subject = (subject or '').strip()
    if not subject:
        return None
    words = subject.split()
    qual = (qualifier or '').strip().split()
    if qual and qual[0] == words[0] and len(qual) > len(words):
        words = qual
    if len(words) > 2:          # 'Microgaster fusca phryne' and friends
        return None
    genus = words[0]
    if not re.fullmatch(r"[A-Z][A-Za-z-]+", genus):
        return None
    subgenus = words[1] if len(words) > 1 else ''
    if subgenus and not re.fullmatch(r"[A-Z][A-Za-z-]+", subgenus):
        subgenus = ''
    return genus, subgenus


def build_species_map(live, tp, report):
    """taxapad species-rank taxon_id -> live species.id, strictly at rank.

    A subspecies' or synonym's combination history is its own; rolling either
    up would attribute placements to the accepted species that no source ever
    made for it.
    """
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


def collect(tp, species, report):
    """-> ({(species_id, genus, subgenus): {ref_id, ...}}, stats)"""
    placements = defaultdict(set)
    stats = Counter()
    for tid, subj, qual, ref in tp.execute(
            "SELECT taxon_id, subject, qualifier, ref_id FROM record "
            " WHERE kind_label = 'genus_combination'"):
        stats['read'] += 1
        sid = species.get(tid)
        if not sid:
            stats['not_our_taxon'] += 1
            continue
        parsed = parse_placement(subj, qual)
        if not parsed:
            stats['unparsed'] += 1
            continue
        genus, subgenus = parsed
        stats['kept'] += 1
        if ref is None:
            # 5 records across the catalogue.  The placement is still real, so
            # the row is created; it simply carries no citation.
            stats['no_reference'] += 1
        placements[(sid, genus, subgenus)].add(ref)
    report['stats'] = stats
    return placements


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='write to the live database')
    ap.add_argument('--no-zotero', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()

    live = sqlite3.connect(args.live)
    tp = sqlite3.connect('file:%s?mode=ro' % TP_DB, uri=True)
    report, t0 = {}, time.time()

    print('mapping species ...')
    species = build_species_map(live, tp, report)
    print('  %d taxapad species names match one of our %d species'
          % (report['species_mapped'], report['live_species']))

    print('\nreading generic combinations ...')
    placements = collect(tp, species, report)
    s = report['stats']
    print('  %d records read (%d on taxa we do not carry, %d unparsable)'
          % (s['read'], s['not_our_taxon'], s['unparsed']))
    covered = {sid for sid, _, _ in placements}
    print('  -> %d distinct placements across %d species (%.0f%% of ours)'
          % (len(placements), len(covered), 100 * len(covered) / report['live_species']))
    multi = sum(1 for sid in covered
                if sum(1 for k in placements if k[0] == sid) > 1)
    print('  %d species were placed in more than one genus' % multi)
    with_subg = sum(1 for _, _, sg in placements if sg)
    print('  %d placements name a subgenus' % with_subg)

    ref_ids = sorted({r for refs in placements.values() for r in refs if r})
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

    before_rows = live.execute('SELECT count(*) FROM species_combinations').fetchone()[0]
    cur.executemany(
        'INSERT OR IGNORE INTO species_combinations '
        '  (species_id, genus_name, subgenus_name, notes) VALUES (?,?,?,?)',
        [(sid, g, sg, STAMP) for sid, g, sg in placements])
    after_rows = live.execute('SELECT count(*) FROM species_combinations').fetchone()[0]
    print('created %d species_combinations rows (%d already present)'
          % (after_rows - before_rows, len(placements) - (after_rows - before_rows)))

    row_id = {(sid, g, sg): i for i, sid, g, sg in live.execute(
        'SELECT id, species_id, genus_name, subgenus_name FROM species_combinations')}
    links = [(row_id[key], src_id[ref], ROLE)
             for key, ref_set in placements.items()
             for ref in ref_set if ref in src_id and key in row_id]
    before = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    cur.executemany(
        'INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) '
        "VALUES ('species_combinations',?,?,?)", links)
    live.commit()
    after = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    print('linked %d new record_sources rows (%d were already present)'
          % (after - before, len(links) - (after - before)))
    print('done in %.0fs' % (time.time() - t0))
    print("\nto undo:  DELETE FROM record_sources WHERE role = '%s';" % ROLE)
    print("          DELETE FROM species_combinations WHERE notes = '%s';" % STAMP)


if __name__ == '__main__':
    main()
