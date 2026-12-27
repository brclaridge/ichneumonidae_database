#!/usr/bin/env python3
"""
Repair species rows whose epithet was mangled on import.

Two bugs in the nomenclature parser left 18 corrupt rows in `species`:

  * A lowercase author particle was taken for the epithet, because the fallback
    regex reads the second word as the epithet.  'Venturia saxatilis de Santis,
    1975' became `Venturia` + `de`, author `Santis`.
  * A multi-author string containing commas confused the field split, so the
    trailing original-genus parenthetical was stored as the epithet.
    'uchidai (Townes, Momoi & Townes,1965) (Trichonotus)' became `Agrypon` +
    `(Trichonotus)'.  A third variant stored the literal '(?)'.

Because `species` is unique on (genus, epithet), several species collapsing to
the same bad epithet were merged into ONE row: `Ichneumon (Pterocormus)` stands
for bicingulum, epomidius, rhicnodes and ruficinctus at once, and their
synonyms are all hanging off it.

This resolves each corrupt row against the decoded Taxapad data, repairs it in
place (keeping the id, so attached synonyms and record_sources survive),
creates the extra species it had absorbed, and moves each dependent synonym or
subspecies onto the right parent.

    python3 scripts/fix_malformed_species.py            # dry run
    python3 scripts/fix_malformed_species.py --apply
"""

import argparse
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taxapad_reader import match_key                                    # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LIVE_DB = ROOT / 'data' / 'ichneumonidae.db'
TP_DB = ROOT / 'data_taxapad' / 'taxapad.sqlite'

PARTICLE = re.compile(r'^(de|van|von|du|da|del|della|le|la|di|dos|el|al)$', re.I)


def malformed(live):
    for sid, gid, gname, epithet, author, year, src in live.execute(
            'SELECT s.id, g.id, g.name, s.epithet, s.author, s.year, s.source_id '
            '  FROM species s JOIN genera g ON g.id = s.genus_id'):
        e = epithet or ''
        if PARTICLE.match(e) or e.startswith('(') or len(e) < 3:
            yield dict(id=sid, genus_id=gid, genus=gname, epithet=e,
                       author=author, year=year, source_id=src)


def candidates(tp, live_keys, row):
    """Taxapad species in this genus that the live table is missing."""
    rows = tp.execute(
        "SELECT scientific_name, author, year FROM taxon "
        " WHERE rank = 'species' AND scientific_name LIKE ?", (row['genus'] + ' %',)).fetchall()
    out = [(n.split(' ', 1)[1], a, y) for n, a, y in rows
           if n.count(' ') == 1 and match_key(n) not in live_keys]
    if PARTICLE.match(row['epithet']):
        p = row['epithet'].lower()
        return [c for c in out
                if (c[1] or '').lower().startswith(p + ' ') and c[2] == row['year']]
    if row['epithet'] == '(?)':
        return [c for c in out if not (c[1] or '').strip()]
    return [c for c in out if (c[1] or '').strip()]          # '(OriginalGenus)'


def owner_of(tp, genus, epithet, author, year):
    """Which species does this synonym/subspecies actually belong to?"""
    rows = tp.execute(
        "SELECT p.scientific_name, t.author, t.year FROM taxon t "
        "  JOIN taxon p ON p.taxon_id = t.parent_id "
        " WHERE t.epithet = ? AND t.rank IN ('subspecies', 'synonym') "
        "   AND p.scientific_name LIKE ? AND p.rank = 'species'",
        (epithet, genus + ' %')).fetchall()
    # the same epithet recurs under several species in a genus, so pin it with
    # the author and year: Coccygodes ruficeps is Cameron 1906 under
    # pictipennis and Cameron 1909 under townesorum.
    exact = [r[0] for r in rows if r[2] == year and (r[1] or '') == (author or '')]
    if len(exact) != 1:
        exact = [r[0] for r in rows if r[2] == year]
    return exact[0].split(' ', 1)[1] if len(exact) == 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()
    live = sqlite3.connect(args.live)
    tp = sqlite3.connect('file:%s?mode=ro' % TP_DB, uri=True)

    live_keys = {match_key('%s %s' % (g, e)) for g, e in live.execute(
        'SELECT g.name, s.epithet FROM species s JOIN genera g ON g.id = s.genus_id')}

    plan, unresolved = [], []
    for row in malformed(live):
        cands = candidates(tp, live_keys, row)
        if not cands:
            unresolved.append(row)
            continue
        deps = live.execute(
            'SELECT id, synonym_epithet, author, year FROM species_synonyms '
            ' WHERE valid_species_id = ?', (row['id'],)).fetchall()
        moves = []
        primary = cands[0]
        for did, dep_epi, dep_au, dep_yr in deps:
            owner = owner_of(tp, row['genus'], dep_epi, dep_au, dep_yr)
            if owner:
                moves.append((did, dep_epi, owner))
        # keep the corrupt row for whichever species already owns a dependent
        owned = [m[2] for m in moves]
        if owned:
            primary = next((c for c in cands if c[0] == owned[0]), cands[0])
        plan.append(dict(row=row, primary=primary,
                         extra=[c for c in cands if c[0] != primary[0]], moves=moves))

    print('%-6s %-32s -> %-26s %s' % ('id', 'corrupt row', 'repaired to', 'also creates'))
    for p in plan:
        r = p['row']
        print('%-6d %-32s -> %-26s %s' % (
            r['id'], '%s %s' % (r['genus'], r['epithet']),
            '%s %s, %s' % (r['genus'], p['primary'][0], p['primary'][2]),
            [e[0] for e in p['extra']] or ''))
        for did, epi, owner in p['moves']:
            if owner != p['primary'][0]:
                print('%6s   move synonym %-16s -> %s %s' % ('', epi, r['genus'], owner))
    if unresolved:
        print('\nnot resolvable from Taxapad (imported from elsewhere):')
        for r in unresolved:
            lsid = live.execute('SELECT zoobank_lsid FROM species WHERE id = ?',
                                (r['id'],)).fetchone()[0]
            print('   %-6d %-24s %s %s  %s' % (r['id'], '%s %s' % (r['genus'], r['epithet']),
                                               r['author'], r['year'], lsid or ''))

    if not args.apply:
        print('\ndry run - nothing written.  re-run with --apply')
        return

    backup = Path(args.live).with_suffix('.db.bak-%s' % time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(args.live, backup)
    print('\nbacked up -> %s' % backup)

    cur = live.cursor()
    created = moved = 0
    for p in plan:
        r, (epi, au, yr) = p['row'], p['primary']
        cur.execute('UPDATE species SET epithet=?, author=?, year=?, '
                    'updated_at=CURRENT_TIMESTAMP WHERE id=?', (epi, au, yr, r['id']))
        new_ids = {}
        for e_epi, e_au, e_yr in p['extra']:
            cur.execute('INSERT INTO species (genus_id, epithet, author, year, status, '
                        'source_id, notes) VALUES (?,?,?,?,?,?,?)',
                        (r['genus_id'], e_epi, e_au, e_yr, 'valid', r['source_id'],
                         'split from a malformed import row'))
            new_ids[e_epi] = cur.lastrowid
            cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, "
                        "source_id, role) VALUES ('species', ?, ?, 'primary')",
                        (cur.lastrowid, r['source_id']))
            created += 1
        for did, dep_epi, owner in p['moves']:
            if owner in new_ids:
                cur.execute('UPDATE species_synonyms SET valid_species_id=? WHERE id=?',
                            (new_ids[owner], did))
                moved += 1
    live.commit()
    print('repaired %d rows, created %d species, moved %d synonyms'
          % (len(plan), created, moved))


if __name__ == '__main__':
    main()
