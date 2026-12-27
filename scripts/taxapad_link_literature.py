#!/usr/bin/env python3
"""
Link every taxon to the papers that *treated* it, with the kind of treatment
each one performed — above all the original description.

Taxapad records 328,885 `literature` assertions of the form "this paper did
this to this taxon", where the subject names the act:

    original description   description in a key   revision
    description            key to species         catalogue   ...

Nothing in the live database captured this.  `record_sources` held one
`role='primary'` row per species and 27,141 of the 27,311 pointed at
`taxapad_2016` itself, so a species' "taxonomy" citation was the catalogue
asserting the species exists -- never the paper that erected the name.

Purely additive, exactly like `taxapad_link_sources.py`: papers go into
`sources`, links go into `record_sources` under their own roles, and no
existing `source_id` column is touched.  Reversible with

    DELETE FROM record_sources WHERE role IN
        ('taxapad_original_description', 'taxapad_literature');

Usage:
    python3 scripts/taxapad_link_literature.py                    # dry run
    python3 scripts/taxapad_link_literature.py --apply            # write
    python3 scripts/taxapad_link_literature.py --only-original    # ODs alone
    python3 scripts/taxapad_link_literature.py --review-csv q.csv
"""

import argparse
import re
import shutil
import sqlite3
import sys
import time
import csv
from collections import defaultdict, Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taxapad_link_sources import (homonym_skips,                                 # noqa: E402
    key_of, first_surname, norm_title, split_source, make_citation_key,
    zotero_index, match_zotero, LIVE_DB, TP_DB,
)

OD = 'original description'
ROLE_OD = 'taxapad_original_description'
ROLE_LIT = 'taxapad_literature'

# `record_sources` is UNIQUE(table_name, record_id, source_id), so when one
# paper treated the same taxon twice -- described it and later catalogued it --
# only one row can exist.  Keep the strongest act.  Anything unlisted sorts
# after these and ties break on the subject string for a stable result.
PRIORITY = [
    OD, 'revision', 'new status', 'description', 'description (larva)',
    'description (cocoon)', 'description (egg)', 'description (male)',
    'description in a key', 'key to species', 'key to subspecies',
    'key to genera', 'key to subgenera', 'key to tribes',
    'phylogenetics', 'genetics-molecular', 'genetics',
    'check list', 'catalogue',
]
RANK = {s: i for i, s in enumerate(PRIORITY)}


def rank_of(subject):
    return (RANK.get(subject, len(PRIORITY)), subject or '')


# ---------------------------------------------------------------- build maps

def build_taxon_map(live, tp, report):
    """taxapad taxon_id -> (live table_name, live row id).

    Rank-strict on purpose.  `taxapad_link_sources.py` rolls a subspecies up
    into its parent species, which is right for a distribution record -- the
    subspecies occurring in Bavaria *is* evidence the species does.  It is
    wrong here: the original description of `Diadegma semiclausa eucerophaga`
    (Horstmann 1969) is not the original description of `D. semiclausa`
    (Hellen 1949), and rolling it up would overwrite the real one.  Every name
    is matched at its own rank or not at all.

    "Its own rank" means *ours*, not Taxapad's.  Taxapad derives rank from a
    status byte that `docs/TAXAPAD.md` records as only partly decoded, and for
    subordinate names it shows: our subspecies `Phaenolobus fulvicornis
    nigricaudatus` is filed there as `infrasubspecific` while `Phaenolobus
    terebrator arator` is `subspecies`, with nothing to tell them apart.  So a
    name is routed on its shape -- how many words it has -- and then resolved
    against our own curated tables, which already know which names are
    subspecies and which are junior synonyms.
    """
    species_key, subsp_key, syn_key, genus_key = {}, {}, {}, {}

    for sid, genus, epithet in live.execute(
            'SELECT s.id, g.name, s.epithet FROM species s '
            'JOIN genera g ON g.id = s.genus_id'):
        species_key.setdefault(key_of(genus, epithet), sid)

    for gid, name in live.execute('SELECT id, name FROM genera'):
        genus_key.setdefault(key_of(name), gid)

    for bid, genus, sp_ep, ss_ep in live.execute(
            'SELECT b.id, g.name, s.epithet, b.epithet FROM subspecies b '
            '  JOIN species s ON s.id = b.species_id '
            '  JOIN genera g ON g.id = s.genus_id'):
        subsp_key.setdefault(key_of(genus, sp_ep, ss_ep), bid)

    # Taxapad has no species-rank synonym row.  A junior synonym is stored as a
    # three-word `subspecies` taxon under the accepted name -- `Alcima
    # orbitalis alboscutellaris` is our synonym `alboscutellare (Thomson,
    # 1887)`.  Which of the two a three-word name is comes from our own curated
    # tables, not from Taxapad's undecoded `status_code`: try the real
    # subspecies first, then the synonyms.
    for yid, genus, sp_ep, syn_ep in live.execute(
            'SELECT y.id, g.name, s.epithet, y.synonym_epithet '
            '  FROM species_synonyms y '
            '  JOIN species s ON s.id = y.valid_species_id '
            '  JOIN genera g ON g.id = s.genus_id'):
        syn_key.setdefault(key_of(genus, sp_ep, syn_ep), yid)

    # A genus synonym is a two-word Taxapad name -- `Phaenolobus
    # Moldacoenitus` is our genus_synonyms row (Phaenolobus, Moldacoenitus).
    gsyn_key = {}
    for yid, genus, syn_name in live.execute(
            'SELECT y.id, g.name, y.synonym_name FROM genus_synonyms y '
            '  JOIN genera g ON g.id = y.valid_genus_id'):
        gsyn_key.setdefault(key_of(genus, syn_name), yid)

    # Taxapad rank -> the shape we treat the name as having.  `synonym` covers
    # both suprageneric names (one word, nothing here to attach them to) and
    # genus synonyms (two words); `subspecies` and `infrasubspecific` both hold
    # a mix of real subspecies and species-level junior synonyms.
    SPECIES_LIKE = ('species',)
    GENUS_LIKE = ('genus', 'subgenus')
    SUBORDINATE = ('subspecies', 'infrasubspecific', 'synonym')

    out = {}
    unmatched = Counter()
    skip = homonym_skips(live, tp)
    for tid, rk, mk in tp.execute('SELECT taxon_id, rank, match_key FROM taxon'):
        mk = mk or ''
        words = len(mk.split())
        hit = None
        if tid in skip:
            continue
        if rk in SPECIES_LIKE:
            sid = species_key.get(mk)
            if sid:
                hit = ('species', sid)
        elif rk in GENUS_LIKE:
            gid = genus_key.get(mk)
            if gid:
                hit = ('genera', gid)
        elif rk in SUBORDINATE:
            if words == 2:
                yid = gsyn_key.get(mk)
                if yid:
                    hit = ('genus_synonyms', yid)
            elif words >= 3:
                bid = subsp_key.get(mk)
                if bid:
                    hit = ('subspecies', bid)
                else:
                    yid = syn_key.get(mk)
                    if yid:
                        hit = ('species_synonyms', yid)
        if hit:
            out[tid] = hit
        elif rk in SPECIES_LIKE + GENUS_LIKE:
            unmatched[rk] += 1
        elif rk in SUBORDINATE and words > 1:
            # One-word `synonym` rows are suprageneric (Townesioninae,
            # Coleocentrinae).  We have no table to hang those on, so they are
            # skipped rather than counted as a failure to match.
            unmatched[rk] += 1

    report['mapped'] = Counter(t for t, _ in out.values())
    report['unmatched'] = unmatched
    return out


# ------------------------------------------------------------------ linking

def collect_links(tp, taxa, subjects, report):
    """-> {(table, record_id, ref_id): subject}, best treatment per pair."""
    where = "kind_label = 'literature' AND ref_id IS NOT NULL"
    params = []
    if subjects:
        where += ' AND subject IN (%s)' % ','.join('?' * len(subjects))
        params = list(subjects)

    best, stats = {}, Counter()
    for tid, subj, qual, ref in tp.execute(
            'SELECT taxon_id, subject, qualifier, ref_id FROM record WHERE ' + where,
            params):
        stats['read'] += 1
        target = taxa.get(tid)
        if not target:
            stats['unresolved_taxon'] += 1
            continue
        table, rid = target
        stats['by_subject:' + (subj or '?')] += 1
        key = (table, rid, ref)
        note = subj or ''
        if qual:
            note += ' [%s]' % qual
        prev = best.get(key)
        if prev is None or rank_of(subj) < rank_of(prev[0]):
            best[key] = (subj, note)
    report['stats'] = stats
    return best


def original_description_report(live, tp, taxa, links, report, csv_path):
    """Coverage of the thing this was built for, plus a review queue.

    The reference year is an independent check on the link: Taxapad's OD claim
    and our `species.author` string come from different places, so agreement is
    real corroboration.  Disagreement is usually a genuine bibliographic
    subtlety -- Dalla Torre's 1901 imprint published in 1902 -- not an error,
    so these are linked anyway and written out for a human to look at.
    """
    sp_year, sp_name = {}, {}
    for sid, genus, ep, yr, auth in live.execute(
            'SELECT s.id, g.name, s.epithet, s.year, s.author FROM species s '
            'JOIN genera g ON g.id = s.genus_id'):
        sp_year[sid] = (yr, auth)
        sp_name[sid] = '%s %s' % (genus, ep)

    ref_meta = {r[0]: r[1:] for r in tp.execute(
        'SELECT ref_id, authors, year FROM reference')}

    covered, mismatch = set(), []
    for (table, rid, ref), (subj, _note) in links.items():
        if subj != OD or table != 'species':
            continue
        covered.add(rid)
        yr = sp_year.get(rid, (None, None))[0]
        rauth, ryear = ref_meta.get(ref, (None, None))
        if yr and ryear and yr != ryear:
            mismatch.append((sp_name.get(rid, rid), sp_year[rid][1], yr,
                             rauth, ryear))

    total = live.execute('SELECT count(*) FROM species').fetchone()[0]
    report['od_species'] = len(covered)
    report['od_total'] = total
    report['od_mismatch'] = mismatch

    # Sorted by how far apart the two years are, worst first.  A one-year gap is
    # nearly always an imprint dated to the year before it actually appeared
    # (Dalla Torre 1901 published 1902) and needs no action; a fifty-year gap is
    # a real error in one database or the other.  Putting the big ones on top
    # means the review queue is worth opening.
    if csv_path and mismatch:
        with open(csv_path, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['delta', 'species', 'species_author', 'species_year',
                        'reference_authors', 'reference_year'])
            w.writerows(sorted(((r[4] - r[2],) + r for r in mismatch),
                               key=lambda r: (-abs(r[0]), r[1])))
    return covered


# --------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='write to the live database')
    ap.add_argument('--only-original', action='store_true',
                    help='link original descriptions and nothing else')
    ap.add_argument('--subjects', help='comma-separated treatment types to link')
    ap.add_argument('--review-csv', default='taxapad_od_year_mismatches.csv')
    ap.add_argument('--no-zotero', action='store_true')
    ap.add_argument('--live', default=str(LIVE_DB))
    args = ap.parse_args()

    subjects = None
    if args.only_original:
        subjects = [OD]
    elif args.subjects:
        subjects = [s.strip() for s in args.subjects.split(',') if s.strip()]

    live = sqlite3.connect(args.live)
    tp = sqlite3.connect('file:%s?mode=ro' % TP_DB, uri=True)
    report, t0 = {}, time.time()

    print('mapping taxa at their own rank ...')
    taxa = build_taxon_map(live, tp, report)
    for table, n in report['mapped'].most_common():
        print('  %-18s %6d mapped' % (table, n))
    print('  unmatched: %s' % dict(report['unmatched']))

    print('\nreading literature records ...')
    links = collect_links(tp, taxa, subjects, report)
    s = report['stats']
    print('  %d records read, %d on taxa we do not carry' % (s['read'], s['unresolved_taxon']))
    print('  -> %d links after collapsing repeat treatments by the same paper' % len(links))
    print('\n  by treatment type:')
    for k, n in sorted(((k[11:], v) for k, v in s.items()
                        if k.startswith('by_subject:')), key=lambda x: -x[1])[:12]:
        print('    %-24s %7d' % (k, n))

    original_description_report(live, tp, taxa, links, report, args.review_csv)
    print('\n  original descriptions land on %d of %d live species (%.1f%%)'
          % (report['od_species'], report['od_total'],
             100 * report['od_species'] / report['od_total']))
    nm = len(report['od_mismatch'])
    if nm:
        print('  %d disagree with the authorship year on the species row '
              '(linked anyway, written to %s)' % (nm, args.review_csv))
        for row in sorted(report['od_mismatch'])[:5]:
            print('      %-34s %s, %s  ->  %s %s' % row)

    ref_ids = sorted({r for _, _, r in links})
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
        if m:                       # taxapad_link_sources.py already brought it in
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

    live.execute('BEGIN')
    cur = live.cursor()
    src_id = dict(reuse)
    inserted = 0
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
        inserted += 1
    print('inserted %d sources' % inserted)

    before = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    rows = [(table, rid, src_id[ref],
             ROLE_OD if subj == OD else ROLE_LIT, note)
            for (table, rid, ref), (subj, note) in links.items() if ref in src_id]
    cur.executemany(
        'INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role, notes) '
        'VALUES (?,?,?,?,?)', rows)
    live.commit()
    after = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    print('linked %d new record_sources rows (%d were already present)'
          % (after - before, len(rows) - (after - before)))
    print('done in %.0fs' % (time.time() - t0))
    print("\nto undo:  DELETE FROM record_sources WHERE role IN ('%s', '%s');"
          % (ROLE_OD, ROLE_LIT))


if __name__ == '__main__':
    main()
