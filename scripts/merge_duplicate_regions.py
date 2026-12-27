#!/usr/bin/env python3
"""
Merge the several `regions` rows that name the same place.

`regions` accumulated variant spellings from different import passes:
'Canada-Quebec' beside 'Canada-Québec', 'Vietnam' beside 'Viet Nam', and three
rows for Taiwan.  Distributions ended up split across them.

For each group the row carrying the most distributions survives.  Its
duplicates' distributions are repointed onto it (dropping any that would
collide with a row it already has, together with their record_sources), any
child region pointing at a merged-away parent is repointed, and the emptied
rows are deleted.

    python3 scripts/merge_duplicate_regions.py            # dry run
    python3 scripts/merge_duplicate_regions.py --apply
"""

import argparse
import re
import shutil
import sqlite3
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

LIVE_DB = Path(__file__).resolve().parent.parent / 'data' / 'ichneumonidae.db'

# Groups that no string rule would find, because the names simply differ.
# Add pairs here only after checking them by hand. Edit-distance scanning finds
# these but cannot be trusted to act: 'Russia-Omsk Oblast' and
# 'Russia-Tomsk Oblast' differ by one letter and are 3,000 km apart, and the
# England vice-county numbers ('England-VC 6' vs 'England-VC 63') are all
# distinct. 'Ivano-Frankisk' is simply a misspelling of Ivano-Frankivsk.
EXPLICIT = [
    ('China-Taiwan', 'Taiwan', 'Chinese Taipei'),
    ('Ukraine-Ivano-Frankivsk region', 'Ukraine-Ivano-Frankisk region'),
]

# Cosmetic renames applied after merging, where deleting a duplicate frees up
# the tidier name.  Keeps Italy consistent with France, Spain and Japan.
RENAME_AFTER = {
    'Italy (country)': 'Italy',
    # Merging frees the plain spelling. Keep the Japanese prefectures uniform:
    # the other 43 are stored without an administrative suffix, and that
    # inconsistency is what split these rows in the first place.
    'Japan-Hyogo Pref.': 'Japan-Hyogo',
    'Japan-Kagoshima Pref.': 'Japan-Kagoshima',
    'Japan-Tochigi Pref.': 'Japan-Tochigi',
    'Japan-Wakayama Pref.': 'Japan-Wakayama',
}


# Administrative suffixes that name the same kind of unit, so a row carrying
# one is the same place as a row carrying another or none:
# 'Japan-Hyogo', 'Japan-Hyogo Pref.' and 'Japan-Hyogo Prefecture'.
#
# City and Municipality are deliberately NOT in here. In Taiwan, Chiayi City
# and Chiayi County are different places, and 'Ukraine-Kyiv city' is not
# 'Ukraine-Kyiv region'. Only strip suffixes that are genuinely interchangeable.
AREA_SUFFIXES = [
    'Prefecture', 'Pref.', 'Province', 'Oblast', 'Kray', 'Krai', 'Territory',
    'Terr.', 'Region', 'State', 'County', 'Respublika', 'Republic',
]

_AREA_RE = re.compile(r'\s+(?:%s)\s*$' % '|'.join(re.escape(s) for s in AREA_SUFFIXES),
                      re.I)


def strip_area_suffix(name):
    """Drop a trailing interchangeable administrative suffix from the subdivision."""
    head, sep, tail = name.partition('-')
    if not sep:
        return _AREA_RE.sub('', name).strip()
    return head + sep + _AREA_RE.sub('', tail).strip()


def fold(name):
    name = strip_area_suffix(name)
    s = unicodedata.normalize('NFKD', name.lower().replace('&', 'and'))
    s = re.sub(r'\((?:country|whole)\)', '', s)
    return re.sub(r'[^a-z0-9]', '', s.encode('ascii', 'ignore').decode())


def groups(live):
    rows = live.execute('SELECT id, name FROM regions').fetchall()
    count = {rid: live.execute('SELECT count(*) FROM distributions WHERE region_id = ?',
                               (rid,)).fetchone()[0] for rid, _ in rows}
    by_name = {n: i for i, n in rows}
    buckets = defaultdict(list)
    for rid, name in rows:
        buckets[fold(name)].append(rid)
    for names in EXPLICIT:
        ids = [by_name[n] for n in names if n in by_name]
        if len(ids) > 1:
            buckets['explicit:' + names[0]] = ids
    name_of = dict(rows)

    def prefix_weight(rid):
        """Break ties toward the spelling whose country prefix is the one in use,
        so 'Vietnam-Vinh Phuc Province' wins over 'Viet Nam-Vinh Phuc Province'."""
        head = name_of[rid].split('-', 1)[0]
        return count.get(by_name.get(head), 0) if head != name_of[rid] else 0

    out = []
    for ids in buckets.values():
        if len(ids) < 2:
            continue
        ids.sort(key=lambda i: (-count[i], -prefix_weight(i), name_of[i]))
        out.append((ids[0], ids[1:], count))
    return out, name_of


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()
    live = sqlite3.connect(args.live)
    found, names = groups(live)

    moved = dropped = children = 0
    plan = []
    for keep, losers, count in found:
        for loser in losers:
            rows = live.execute(
                'SELECT id, species_id FROM distributions WHERE region_id = ?',
                (loser,)).fetchall()
            clash = {s for (s,) in live.execute(
                'SELECT species_id FROM distributions WHERE region_id = ?', (keep,))}
            m = [r for r, s in rows if s not in clash]
            d = [r for r, s in rows if s in clash]
            kids = [k for (k,) in live.execute(
                'SELECT id FROM regions WHERE parent_region_id = ?', (loser,))]
            moved += len(m); dropped += len(d); children += len(kids)
            plan.append((keep, loser, m, d, kids))
        print('  keep %-32s (%d rows)  <-  %s'
              % (names[keep], count[keep],
                 ', '.join('%s (%d)' % (names[l], count[l]) for l in losers)))
    print('\n%d groups | %d distributions repointed | %d dropped as duplicates | '
          '%d child regions repointed' % (len(found), moved, dropped, children))

    if not args.apply:
        print('\ndry run - nothing written.  re-run with --apply')
        return

    backup = Path(args.live).with_suffix('.db.bak-%s' % time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(args.live, backup)
    print('\nbacked up -> %s' % backup)

    cur = live.cursor()
    for keep, loser, move, drop, kids in plan:
        if drop:
            q = ','.join('?' * len(drop))
            cur.execute("DELETE FROM record_sources WHERE table_name='distributions' "
                        "AND record_id IN (%s)" % q, drop)
            cur.execute('DELETE FROM distributions WHERE id IN (%s)' % q, drop)
        if move:
            cur.executemany('UPDATE distributions SET region_id = ? WHERE id = ?',
                            [(keep, r) for r in move])
        if kids:
            cur.executemany('UPDATE regions SET parent_region_id = ? WHERE id = ?',
                            [(keep, k) for k in kids])
        cur.execute('DELETE FROM regions WHERE id = ?', (loser,))
    for old, new in RENAME_AFTER.items():
        if live.execute('SELECT 1 FROM regions WHERE name = ?', (new,)).fetchone():
            continue
        cur.execute('UPDATE regions SET name = ? WHERE name = ?', (new, old))
    live.commit()
    print('merged.  regions now: %d'
          % live.execute('SELECT count(*) FROM regions').fetchone()[0])


if __name__ == '__main__':
    main()
