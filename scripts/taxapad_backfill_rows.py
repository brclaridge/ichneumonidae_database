#!/usr/bin/env python3
"""
Create the distribution and host rows Taxapad has evidence for but the live
database is missing.

The February 2026 distribution import ran over the 24,596 species that existed
at the time.  Roughly 1,300 more species were added on 2026-03-14 and never had
their distributions backfilled, so species such as Fossatyloides gracilentus
and Netelia cristata sit in `species` with no `distributions` rows at all.
This fills that in, and adds the sub-national detail the Statistics-export
import flattened into country records.

Unlike taxapad_link_sources.py this CREATES fact rows.  Every row it makes is
stamped `notes = 'taxapad backfill'`, so it undoes with

    DELETE FROM record_sources WHERE record_id IN
        (SELECT id FROM distributions WHERE notes = 'taxapad backfill')
      AND table_name = 'distributions';
    DELETE FROM distributions WHERE notes = 'taxapad backfill';
    -- and the same two for host_records

Usage:
    python3 scripts/taxapad_backfill_rows.py                 # dry run
    python3 scripts/taxapad_backfill_rows.py --csv out.csv   # dump the proposal
    python3 scripts/taxapad_backfill_rows.py --apply
"""

import argparse
import csv
import re
import shutil
import sqlite3
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taxapad_link_sources import (LIVE_DB, TP_DB, ROLE, build_species_map,      # noqa: E402
                                  build_region_map, build_host_map, key_of,
                                  split_source, make_citation_key, match_zotero,
                                  zotero_index, first_surname, norm_title)

TAXAPAD_SOURCE_ID = 1          # the 'taxapad_2016' dataset row
MARK = 'taxapad backfill'


def region_canonical(live):
    """Fold split spellings onto the region that actually carries the data.

    `regions` holds several names for one place - 'Canada-Quebec' with 1,453
    distribution rows beside 'Canada-Québec' with one, 'Vietnam' beside
    'Viet Nam'.  New rows go to whichever spelling is already in use; the
    duplicates themselves are left alone.
    """
    def fold(name):
        s = unicodedata.normalize('NFKD', name.lower().replace('&', 'and'))
        s = re.sub(r'\(country\)', '', s)          # 'Italy (country)' == 'Italy'
        return re.sub(r'[^a-z0-9]', '', s.encode('ascii', 'ignore').decode())

    groups = defaultdict(list)
    for rid, name in live.execute('SELECT id, name FROM regions'):
        n = live.execute('SELECT count(*) FROM distributions WHERE region_id = ?',
                         (rid,)).fetchone()[0]
        groups[fold(name)].append((n, rid, name))
    canon, folded = {}, []
    for members in groups.values():
        members.sort(reverse=True)
        winner = members[0][1]
        for _, rid, name in members:
            canon[rid] = winner
            if rid != winner:
                folded.append((name, members[0][2]))
    return canon, folded


def backfill_regions(live, tp, canon):
    """Taxapad locality -> the live regions a new row should go to.

    Only the region of that exact name and, where `regions.parent_region_id`
    says so, its country.  Deliberately narrower than the map used for citation
    linking: no alias guessing and no splitting names on '-', because those
    invent targets.  'China-Taiwan' rolls up to 'China' via the hierarchy, not
    sideways into the near-empty 'Chinese Taipei' row.
    """
    live_reg = {name: rid for rid, name in live.execute('SELECT id, name FROM regions')}
    parent = {rid: pid for rid, pid in live.execute(
        'SELECT id, parent_region_id FROM regions WHERE parent_region_id IS NOT NULL')}
    out = {}
    for (name,) in tp.execute(
            "SELECT DISTINCT subject FROM record "
            " WHERE kind_label = 'distribution' AND subject <> ''"):
        base = live_reg.get(name)
        if base is None:
            continue
        targets = {canon.get(base, base)}
        up = parent.get(base)
        if up is None and '-' in name:              # hierarchy gap: fall back once
            up = live_reg.get(name.split('-', 1)[0])
        if up:
            targets.add(canon.get(up, up))
        out[name] = targets
    return out


def ambiguous_species(live):
    """Live species whose gender-stripped key is shared with another species."""
    seen = defaultdict(set)
    for sid, genus, epithet in live.execute(
            'SELECT s.id, g.name, s.epithet FROM species s JOIN genera g ON g.id = s.genus_id'):
        seen[key_of(genus, epithet)].add(sid)
    return {sid for ids in seen.values() if len(ids) > 1 for sid in ids}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--csv')
    ap.add_argument('--no-zotero', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()

    live = sqlite3.connect(args.live)
    tp = sqlite3.connect('file:%s?mode=ro' % TP_DB, uri=True)
    t0, rep = time.time(), {}

    species = build_species_map(live, tp, rep)
    hosts = build_host_map(live, tp, rep)
    canon, folded = region_canonical(live)
    regions = backfill_regions(live, tp, canon)
    ambiguous = ambiguous_species(live)
    print('region spellings folded onto the one in use: %d %s'
          % (len(folded), ['%s -> %s' % f for f in folded[:3]]))
    print('species with an ambiguous name key, skipped: %d' % len(ambiguous))

    dist_idx = {(s, r) for _, s, r in live.execute(
        'SELECT id, species_id, region_id FROM distributions')}
    host_idx = {(s, h) for _, s, h in live.execute(
        'SELECT id, parasitoid_species_id, host_id FROM host_records')}

    new_dist, new_host = defaultdict(set), defaultdict(set)
    for tid, subj, ref in tp.execute(
            "SELECT taxon_id, subject, ref_id FROM record "
            " WHERE kind_label = 'distribution' AND ref_id IS NOT NULL"):
        sid, rids = species.get(tid), regions.get(subj)
        if not sid or not rids or sid in ambiguous:
            continue
        for rid in rids:
            if (sid, rid) not in dist_idx:
                new_dist[(sid, rid)].add(ref)

    # `host_taxa` is unique on (family, genus, species, plant_host), so one animal
    # can occupy several rows that differ only in the plant it was reared from.
    # Those variants are not extra granularity to fill in - creating the missing
    # ones would fabricate host associations.  So a host counts as present when
    # ANY of its variants is already linked, and a new row goes to the variant
    # with no plant recorded.
    plantless = {hid for (hid,) in live.execute(
        'SELECT id FROM host_taxa WHERE plant_host IS NULL OR plant_host = \'\'')}
    for tid, mod, ext, ref in tp.execute(
            "SELECT taxon_id, subject_module, subject_ext_id, ref_id FROM record "
            " WHERE kind_label IN ('host', 'host_uncertain') AND ref_id IS NOT NULL "
            "   AND subject_ext_id IS NOT NULL"):
        sid, hids = species.get(tid), hosts.get((mod, ext))
        if not sid or not hids or sid in ambiguous:
            continue
        if any((sid, h) in host_idx for h in hids):
            continue
        target = next((h for h in sorted(hids) if h in plantless), min(hids))
        new_host[(sid, target)].add(ref)

    print('\nnew distribution rows : %5d  across %d species' % (
        len(new_dist), len({s for s, _ in new_dist})))
    print('new host rows         : %5d  across %d species' % (
        len(new_host), len({s for s, _ in new_host})))
    print('citations they carry  : %5d' % (sum(len(v) for v in new_dist.values())
                                           + sum(len(v) for v in new_host.values())))

    if args.csv:
        spn = {i: '%s %s' % (g, e) for i, g, e in live.execute(
            'SELECT s.id, g.name, s.epithet FROM species s JOIN genera g ON g.id = s.genus_id')}
        rgn = dict(live.execute('SELECT id, name FROM regions'))
        htn = {i: ' '.join(x for x in (f, g, s) if x) for i, f, g, s in live.execute(
            'SELECT id, family, genus, species FROM host_taxa')}
        with open(args.csv, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['kind', 'species', 'target', 'n_refs'])
            for (s, r), refs in sorted(new_dist.items()):
                w.writerow(['distribution', spn.get(s), rgn.get(r), len(refs)])
            for (s, h), refs in sorted(new_host.items()):
                w.writerow(['host', spn.get(s), htn.get(h), len(refs)])
        print('proposal written to %s' % args.csv)

    need = {r for v in new_dist.values() for r in v} | {r for v in new_host.values() for r in v}
    have = {}
    taken = set()
    for sid, ck, notes in live.execute('SELECT id, citation_key, notes FROM sources'):
        taken.add(ck)
        m = re.match(r'imported from Taxapad 2016 \(ref (\d+)\)', notes or '')
        if m:
            have[int(m.group(1))] = sid
    missing_refs = sorted(need - set(have))
    print('references needed %d, of which %d already in `sources`, %d to insert'
          % (len(need), len(need) - len(missing_refs), len(missing_refs)))

    if not args.apply:
        print('\ndry run - nothing written.  re-run with --apply  (%.0fs)' % (time.time() - t0))
        return

    backup = Path(args.live).with_suffix('.db.bak-%s' % time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(args.live, backup)
    print('\nbacked up -> %s' % backup)

    zidx = {} if args.no_zotero else zotero_index()
    cur = live.cursor()
    if missing_refs:
        q = ','.join('?' * len(missing_refs))
        for rid, authors, year, title, source in tp.execute(
                'SELECT ref_id, authors, year, title, source FROM reference '
                'WHERE ref_id IN (%s)' % q, missing_refs):
            ref = dict(ref_id=rid, authors=authors, year=year, title=title)
            journal, volume, pages = split_source(source)
            cur.execute(
                'INSERT INTO sources (citation_key, authors, year, title, journal, '
                '  volume, pages, zotero_key, notes) VALUES (?,?,?,?,?,?,?,?,?)',
                (make_citation_key(ref, taken), authors, year, title, journal, volume,
                 pages, None if args.no_zotero else match_zotero(zidx, ref),
                 'imported from Taxapad 2016 (ref %d)' % rid))
            have[rid] = cur.lastrowid
        print('inserted %d sources' % len(missing_refs))

    links = []
    for (sid, rid), refs in new_dist.items():
        cur.execute('INSERT OR IGNORE INTO distributions (species_id, region_id, '
                    'source_id, notes) VALUES (?,?,?,?)',
                    (sid, rid, TAXAPAD_SOURCE_ID, MARK))
        row = cur.lastrowid if cur.rowcount else live.execute(
            'SELECT id FROM distributions WHERE species_id=? AND region_id=?',
            (sid, rid)).fetchone()[0]
        links += [('distributions', row, have[r], ROLE) for r in refs if r in have]
    for (sid, hid), refs in new_host.items():
        cur.execute('INSERT OR IGNORE INTO host_records (parasitoid_species_id, host_id, '
                    'source_id, notes) VALUES (?,?,?,?)',
                    (sid, hid, TAXAPAD_SOURCE_ID, MARK))
        row = cur.lastrowid if cur.rowcount else live.execute(
            'SELECT id FROM host_records WHERE parasitoid_species_id=? AND host_id=?',
            (sid, hid)).fetchone()[0]
        links += [('host_records', row, have[r], ROLE) for r in refs if r in have]

    before = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    cur.executemany('INSERT OR IGNORE INTO record_sources (table_name, record_id, '
                    'source_id, role) VALUES (?,?,?,?)', links)
    live.commit()
    after = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    print('created %d distribution rows and %d host rows, %d citation links'
          % (len(new_dist), len(new_host), after - before))
    print('all stamped notes = %r' % MARK)
    print('done in %.0fs' % (time.time() - t0))


if __name__ == '__main__':
    main()
