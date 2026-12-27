#!/usr/bin/env python3
"""
Reattach synonym and child rows whose parent id no longer exists.

At some point in March 2026 a re-import deleted and recreated 453 species and
161 genera under fresh ids without repointing the rows that referenced them, so
`species_synonyms` and friends were left pointing into thin air:

    species_synonyms    1346 orphans   genus_synonyms  161
    subspecies_synonyms    4 orphans   host_records      2

Every one of those parents still exists under the same name with a different
id, so the rows can simply be moved.  The old id -> name mapping is recovered
from the database backups in data/; where two backups disagree about an id the
row is left alone and reported rather than guessed at.

    python3 scripts/fix_orphan_parents.py            # dry run
    python3 scripts/fix_orphan_parents.py --apply
"""

import argparse
import shutil
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_DB = ROOT / 'data' / 'ichneumonidae.db'

# child table, fk column, parent table, and how to name a parent row
SPECIES_SQL = ('SELECT s.id, lower(g.name), lower(s.epithet) FROM species s '
               'JOIN genera g ON g.id = s.genus_id')
GENERA_SQL = 'SELECT id, lower(name) FROM genera'
SUBSPECIES_SQL = ('SELECT b.id, lower(g.name), lower(s.epithet), lower(b.epithet) '
                  '  FROM subspecies b JOIN species s ON s.id = b.species_id '
                  '  JOIN genera g ON g.id = s.genus_id')

JOBS = [
    ('species_synonyms', 'valid_species_id', 'species', SPECIES_SQL),
    ('genus_synonyms', 'valid_genus_id', 'genera', GENERA_SQL),
    ('subspecies_synonyms', 'valid_subspecies_id', 'subspecies', SUBSPECIES_SQL),
    ('host_records', 'parasitoid_species_id', 'species', SPECIES_SQL),
]


def index_of(conn, sql):
    """{id: name-key} and {name-key: id} for a parent table."""
    by_id, by_key = {}, {}
    for row in conn.execute(sql):
        by_id[row[0]] = tuple(row[1:])
        by_key.setdefault(tuple(row[1:]), row[0])
    return by_id, by_key


def unique_columns(conn, table):
    """Columns of the table's unique index, if it has one."""
    for _, name, uniq, _, _ in conn.execute('PRAGMA index_list(%s)' % table):
        if uniq:
            return [r[2] for r in conn.execute('PRAGMA index_info(%s)' % name)]
    return []


def backups():
    return sorted(p for p in (ROOT / 'data').glob('ichneumonidae.db*')
                  if p.name != 'ichneumonidae.db')


# ---------------------------------------------------------------------------
# record_sources rows point at a table and a row id.  The same March re-import
# left 21,177 of them aimed at synonym and species rows that no longer exist,
# so the citation for those names is unreachable.  Same repair: recover what
# the old id meant from a backup, find the row that replaced it, repoint.

SYNONYM_SQL = ("SELECT y.id, lower(g.name), lower(s.epithet), lower(y.synonym_epithet), "
               "       coalesce(y.author,''), coalesce(y.year,-1) "
               "  FROM species_synonyms y JOIN species s ON s.id = y.valid_species_id "
               "  JOIN genera g ON g.id = s.genus_id")
GENSYN_SQL = ("SELECT y.id, lower(g.name), lower(y.synonym_name), "
              "       coalesce(y.author,''), coalesce(y.year,-1) "
              "  FROM genus_synonyms y JOIN genera g ON g.id = y.valid_genus_id")

RS_JOBS = [('species_synonyms', SYNONYM_SQL),
           ('genus_synonyms', GENSYN_SQL),
           ('species', SPECIES_SQL)]


def fix_record_sources(live, apply_):
    moved = dropped = stuck = 0
    for table, sql in RS_JOBS:
        _, cur_by_key = index_of(live, sql)
        dangling = [r[0] for r in live.execute(
            'SELECT DISTINCT rs.record_id FROM record_sources rs '
            '  LEFT JOIN %s t ON t.id = rs.record_id '
            ' WHERE rs.table_name = ? AND t.id IS NULL' % table, (table,))]
        if not dangling:
            continue
        found = {}
        for bak in backups():
            if not dangling:
                break
            try:
                b = sqlite3.connect('file:%s?mode=ro' % bak, uri=True)
                b_by_id, _ = index_of(b, sql)
            except sqlite3.Error:
                continue
            for old in list(dangling):
                if old in b_by_id and old not in found:
                    found[old] = b_by_id[old]
            b.close()
        remap = {old: cur_by_key[key] for old, key in found.items() if key in cur_by_key}
        n = live.execute('SELECT count(*) FROM record_sources WHERE table_name = ? '
                         'AND record_id NOT IN (SELECT id FROM %s)' % table,
                         (table,)).fetchone()[0]
        print('  record_sources -> %-20s %5d dangling, %4d ids resolvable'
              % (table, n, len(remap)))
        if not apply_:
            stuck += n
            continue
        cur = live.cursor()
        for old, new in remap.items():
            cur.execute('UPDATE OR IGNORE record_sources SET record_id = ? '
                        ' WHERE table_name = ? AND record_id = ?', (new, table, old))
            moved += cur.rowcount
            cur.execute('DELETE FROM record_sources WHERE table_name = ? AND record_id = ?',
                        (table, old))
            dropped += cur.rowcount
    return moved, dropped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()
    live = sqlite3.connect(args.live)

    plan, conflicts, unresolved = [], [], []
    for child, fk, parent, sql in JOBS:
        cur_by_id, cur_by_key = index_of(live, sql)
        missing = [r[0] for r in live.execute(
            'SELECT DISTINCT %s FROM %s WHERE %s NOT IN (SELECT id FROM %s)'
            % (fk, child, fk, parent))]
        if not missing:
            continue
        found = defaultdict(set)
        for bak in backups():
            try:
                b = sqlite3.connect('file:%s?mode=ro' % bak, uri=True)
                b_by_id, _ = index_of(b, sql)
            except sqlite3.Error:
                continue
            for old in missing:
                if old in b_by_id:
                    found[old].add(b_by_id[old])
            b.close()
        moves = {}
        for old in missing:
            names = found.get(old, set())
            if len(names) > 1:
                conflicts.append((child, old, names))
            elif not names:
                unresolved.append((child, old, 'not in any backup'))
            else:
                new = cur_by_key.get(next(iter(names)))
                if new:
                    moves[old] = new
                else:
                    unresolved.append((child, old, 'name gone: %s' % (next(iter(names)),)))
        n = live.execute('SELECT count(*) FROM %s WHERE %s IN (%s)'
                         % (child, fk, ','.join(map(str, moves)) or 'NULL')).fetchone()[0] \
            if moves else 0
        print('%-20s %4d orphan rows across %3d missing parents -> %d reattachable'
              % (child, live.execute('SELECT count(*) FROM %s WHERE %s NOT IN '
                                     '(SELECT id FROM %s)' % (child, fk, parent)).fetchone()[0],
                 len(missing), n))
        plan.append((child, fk, moves))

    if conflicts:
        print('\nbackups disagree, left alone: %d' % len(conflicts))
        for c in conflicts[:5]:
            print('   ', c)
    if unresolved:
        print('\nunresolvable, left alone: %d' % len(unresolved))
        for u in unresolved[:5]:
            print('   ', u)

    print('\nrecord_sources aimed at rows that no longer exist:')
    fix_record_sources(live, False)

    if not args.apply:
        print('\ndry run - nothing written.  re-run with --apply')
        return

    backup = Path(args.live).with_suffix('.db.bak-%s' % time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(args.live, backup)
    print('\nbacked up -> %s' % backup)

    cur = live.cursor()
    total = merged = 0
    for child, fk, moves in plan:
        # Several of the deleted parents were duplicates of one another, so two
        # orphan rows can land on the same survivor.  Honour the table's unique
        # index: move the first, and fold each later duplicate into it, taking
        # its record_sources along rather than dropping the citation.
        key_cols = unique_columns(live, child)
        seen = set()
        if key_cols:
            for row in live.execute('SELECT %s FROM %s' % (','.join(key_cols), child)):
                seen.add(tuple(row))
        for old, new in moves.items():
            for row in live.execute('SELECT id, %s FROM %s WHERE %s = ?'
                                    % (','.join(key_cols), child, fk), (old,)).fetchall():
                rid, key = row[0], list(row[1:])
                key[key_cols.index(fk)] = new
                key = tuple(key)
                if key in seen:
                    keeper = live.execute(
                        'SELECT id FROM %s WHERE %s' % (child, ' AND '.join(
                            '%s IS ?' % c for c in key_cols)), key).fetchone()
                    if keeper:
                        cur.execute("UPDATE OR IGNORE record_sources SET record_id = ? "
                                    "WHERE table_name = ? AND record_id = ?",
                                    (keeper[0], child, rid))
                        cur.execute("DELETE FROM record_sources WHERE table_name = ? "
                                    "AND record_id = ?", (child, rid))
                    cur.execute('DELETE FROM %s WHERE id = ?' % child, (rid,))
                    merged += 1
                else:
                    cur.execute('UPDATE %s SET %s = ? WHERE id = ?' % (child, fk, fk if False else 'id'),
                                (new, rid)) if False else cur.execute(
                        'UPDATE %s SET %s = ? WHERE id = ?' % (child, fk), (new, rid))
                    seen.add(key)
                    total += 1
    moved, dropped = fix_record_sources(live, True)
    live.commit()
    print('reattached %d rows, folded %d exact duplicates into their twin' % (total, merged))
    print('record_sources: %d repointed, %d dropped as already-present duplicates'
          % (moved, dropped))
    for child, fk, _ in plan:
        parent = dict((j[0], j[2]) for j in [(x[0], x[1], x[2], x[3]) for x in JOBS])[child]
        left = live.execute('SELECT count(*) FROM %s WHERE %s NOT IN (SELECT id FROM %s)'
                            % (child, fk, parent)).fetchone()[0]
        print('   %-20s orphans remaining: %d' % (child, left))


if __name__ == '__main__':
    main()
