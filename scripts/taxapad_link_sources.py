#!/usr/bin/env python3
"""
Replace the blanket "Taxapad 2016" attribution on existing distribution and
host records with the primary literature those records actually rest on.

Purely additive: it inserts the referenced papers into `sources` and links them
through `record_sources` with a distinguishing role.  Existing `source_id`
columns are never touched, and the whole import is reversible with

    DELETE FROM record_sources WHERE role = 'taxapad_primary';

Usage:
    python3 scripts/taxapad_link_sources.py              # dry run, report only
    python3 scripts/taxapad_link_sources.py --apply      # write (backs up first)
    python3 scripts/taxapad_link_sources.py --apply --no-zotero
"""

import argparse
import difflib
import re
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taxapad_reader import stem                                        # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LIVE_DB = ROOT / 'data' / 'ichneumonidae.db'
TP_DB = ROOT / 'data_taxapad' / 'taxapad.sqlite'
ZOTERO = Path('/home/brandon/Zotero_2022-09-25/zotero.sqlite')
ROLE = 'taxapad_primary'

def key_of(*parts):
    """Gender-tolerant name key: 'Bathyplectes anurus' == 'Bathyplectes anura'."""
    words = ' '.join(p for p in parts if p).split()
    if not words:
        return ''
    return ' '.join([words[0].lower()] + [stem(w.lower()) for w in words[1:]])


# Names for the same place that the two databases spell differently.
REGION_ALIASES = {
    'Canada-Quebec': 'Canada-Québec',
    'Canada-Newfoundland & Labrador': 'Canada-Newfoundland and Labrador',
    'China-Taiwan': 'Chinese Taipei',
}


def norm_title(t):
    return re.sub(r'[^a-z0-9 ]', '', (t or '').lower())[:80]


def first_surname(authors):
    a = (authors or '').split(';')[0].strip()
    return re.split(r'[,;]', a)[0].strip().lower()


# Taxapad packs journal, volume and pages into one string, in several shapes.
VOL_PAGES = re.compile(r'^(?P<journal>.*?)\.\s*(?:Volume\s*)?'
                       r'(?P<volume>(?:\([A-Za-z]+\):)?\d+[A-Za-z]?(?:\s*\([^)]*\))?)\s*:\s*'
                       r'(?P<pages>[\d,\-–\s]+?)\.?\s*$')
VOL_ONLY = re.compile(r'^(?P<journal>.*?)\.\s*Volume\s*(?P<volume>\d+)\.\s*'
                      r'(?P<pages>.+?)\.?\s*$')
# "Memoirs of the AEI. No. 26. 614 pp"  /  "... Publication No.1336. 99pp"
NUMBERED = re.compile(r'^(?P<journal>.*?)[.,]?\s*(?:No\.?|Bulletin\.?)\s*'
                      r'(?P<volume>\d+)\s*(?:\(\d{4}\))?\s*\.?\s*'
                      r'(?P<pages>\d+\s*pp\.?)\s*$', re.I)
# "Royal Entomological Society of London. 116 pp"  /  "... pp. 117-213"
PAGES_ONLY = re.compile(r'^(?P<journal>.*?)\.\s*'
                        r'(?P<pages>\d+\s*pp\.?|pp\.\s*[\d\-–]+)\.?\s*$', re.I)


def split_source(source):
    """'Proc. US Natl Mus. 106:315-329.' -> (journal, volume, pages)."""
    s = (source or '').strip()
    for rx in (VOL_PAGES, VOL_ONLY, NUMBERED):
        m = rx.match(s)
        if m:
            return (m.group('journal').strip().rstrip('.,'),
                    m.group('volume').strip(),
                    m.group('pages').strip())
    m = PAGES_ONLY.match(s)
    if m:
        return (m.group('journal').strip().rstrip('.,'), None, m.group('pages').strip())
    return (s.rstrip('.'), None, None)


def make_citation_key(ref, taken):
    surname = re.sub(r'[^A-Za-z]', '', first_surname(ref['authors']).title()) or 'Anon'
    base = '%s%s' % (surname, ref['year'] or 'nd')
    key = base
    n = 2
    while key in taken:
        key = '%s%c' % (base, ord('a') + n - 2) if n <= 27 else '%s_%d' % (base, ref['ref_id'])
        n += 1
    taken.add(key)
    return key


# ---------------------------------------------------------------- build maps

def homonym_skips(live, tp):
    """Taxapad species-rank taxa that must not be matched by name.

    Taxapad lists a few binomens twice as valid species -- unresolved
    homonyms such as Pimpla rufipes Brullé, 1846 and (Miller, 1759). Matching
    by name sends both onto our one row, which is how the two Pimpla rufipes
    got merged. Where two species-rank taxa share a name key, only the one
    whose year matches our row's is matched; the other is skipped.
    """
    live_year = {}
    for genus, epithet, year in live.execute(
            'SELECT g.name, s.epithet, s.year FROM species s JOIN genera g ON g.id = s.genus_id'):
        live_year.setdefault(key_of(genus, epithet), year)
    by_key = defaultdict(list)
    for tid, mk, year in tp.execute("SELECT taxon_id, match_key, year FROM taxon WHERE rank = 'species'"):
        by_key[mk or ''].append((tid, year))
    return {tid for mk, taxa in by_key.items() if len(taxa) > 1
            for tid, year in taxa if live_year.get(mk) != year}


def build_species_map(live, tp, report):
    """taxapad taxon_id -> live species.id"""
    live_key = {}
    for sid, genus, epithet in live.execute(
            'SELECT s.id, g.name, s.epithet FROM species s '
            'JOIN genera g ON g.id = s.genus_id'):
        live_key.setdefault(key_of(genus, epithet), sid)
    for vsid, genus, syn in live.execute(
            'SELECT y.valid_species_id, COALESCE(NULLIF(y.original_genus, \'\'), g.name), '
            '       y.synonym_epithet '
            '  FROM species_synonyms y JOIN species s ON s.id = y.valid_species_id '
            '  JOIN genera g ON g.id = s.genus_id'):
        live_key.setdefault(key_of(genus, syn), vsid)

    rank, parent, mkey = {}, {}, {}
    for tid, rk, pid, mk in tp.execute(
            'SELECT taxon_id, rank, parent_id, match_key FROM taxon'):
        rank[tid], parent[tid], mkey[tid] = rk, pid, mk

    def accepted(t):
        seen = set()
        while t and t not in seen:
            seen.add(t)
            if rank.get(t) == 'species':
                return t
            if rank.get(t) in ('genus', 'subgenus', 'tribe', 'subtribe',
                               'subfamily', 'family', 'superfamily', 'order'):
                return None
            t = parent.get(t)
        return None

    skip = homonym_skips(live, tp)
    out, unmatched = {}, set()
    for tid in rank:
        if tid in skip or accepted(tid) in skip:
            continue
        sid = live_key.get(mkey.get(tid) or '')
        if sid is None:
            acc = accepted(tid)
            if acc:
                sid = live_key.get(mkey.get(acc) or '')
        if sid:
            out[tid] = sid
        elif rank.get(tid) in ('species', 'subspecies'):
            unmatched.add(mkey.get(tid))
    report['species_mapped'] = len(out)
    report['species_unmatched'] = len(unmatched)
    return out


def build_region_map(live, tp, report):
    """Taxapad locality -> the set of live regions it is evidence for.

    The existing rows were built from Taxapad's Statistics reports, which roll
    sub-national records up into their country: a species known only from
    'Germany-Bayern' is listed under 'Germany'.  So a record for a subdivision
    is also the evidence for the country row, and 'Norway-main' feeds 'Norway'.
    """
    live_reg = {name: rid for rid, name in live.execute('SELECT id, name FROM regions')}
    out, missing = {}, []
    for (name,) in tp.execute(
            "SELECT DISTINCT subject FROM record "
            " WHERE kind_label = 'distribution' AND subject <> ''"):
        targets = set()
        for candidate in (name, REGION_ALIASES.get(name),
                          name[:-5] if name.endswith('-main') else None,
                          name.split('-', 1)[0] if '-' in name else None):
            if candidate and candidate in live_reg:
                targets.add(live_reg[candidate])
        if targets:
            out[name] = targets
        else:
            missing.append(name)
    report['regions_mapped'] = len(out)
    report['regions_missing'] = missing
    return out


def build_host_map(live, tp, report):
    """Taxapad host taxon -> the set of live host_taxa rows for that animal.

    `host_taxa` is unique on (family, genus, species, plant_host), so one host
    can occupy several rows that differ only in the plant it was taken on.
    A host citation is evidence for all of them.
    """
    live_key = defaultdict(list)
    for hid, genus, sp in live.execute(
            'SELECT id, genus, species FROM host_taxa WHERE genus IS NOT NULL AND genus <> \'\''):
        live_key[key_of(genus, sp or '')].append(hid)
    out, missing = {}, 0
    for mod, ext, name in tp.execute(
            "SELECT module, ext_id, scientific_name FROM ext_taxon WHERE scientific_name <> ''"):
        hids = live_key.get(key_of(name))
        if not hids and len(name.split()) > 2:
            # host subspecies: the import rolled these up, so 'Agelena
            # gracilens brunnea' is evidence for the 'Agelena gracilens' row
            hids = live_key.get(key_of(*name.split()[:2]))
        if hids:
            out[(mod, ext)] = hids
        else:
            missing += 1
    report['hosts_mapped'] = len(out)
    report['hosts_unmatched'] = missing
    return out


# ------------------------------------------------------------------ linking

def collect_links(live, tp, species, regions, hosts, report):
    dist_idx = {(s, r): i for i, s, r in live.execute(
        'SELECT id, species_id, region_id FROM distributions')}
    host_idx = {(s, h): i for i, s, h in live.execute(
        'SELECT id, parasitoid_species_id, host_id FROM host_records')}

    links = set()           # (table_name, record_id, ref_id)
    stats = defaultdict(int)

    for tid, subj, ref in tp.execute(
            "SELECT taxon_id, subject, ref_id FROM record "
            " WHERE kind_label = 'distribution' AND ref_id IS NOT NULL"):
        stats['dist_records'] += 1
        sid, rids = species.get(tid), regions.get(subj)
        if not sid or not rids:
            stats['dist_unresolved'] += 1
            continue
        hit = False
        for rid in rids:
            row = dist_idx.get((sid, rid))
            if row:
                links.add(('distributions', row, ref))
                hit = True
        if not hit:
            stats['dist_no_row'] += 1

    for tid, mod, ext, ref in tp.execute(
            "SELECT taxon_id, subject_module, subject_ext_id, ref_id FROM record "
            " WHERE kind_label IN ('host', 'host_uncertain') AND ref_id IS NOT NULL "
            "   AND subject_ext_id IS NOT NULL"):
        stats['host_records'] += 1
        sid, hids = species.get(tid), hosts.get((mod, ext))
        if not sid or not hids:
            stats['host_unresolved'] += 1
            continue
        hit = False
        for hid in hids:
            row = host_idx.get((sid, hid))
            if row:
                links.add(('host_records', row, ref))
                hit = True
        if not hit:
            stats['host_no_row'] += 1

    report['stats'] = stats
    report['covered_dist'] = len({r for t, r, _ in links if t == 'distributions'})
    report['covered_host'] = len({r for t, r, _ in links if t == 'host_records'})
    report['total_dist_rows'] = len(dist_idx)
    report['total_host_rows'] = len(host_idx)
    return links


# ------------------------------------------------------------------- zotero

def zotero_index():
    if not ZOTERO.exists():
        return {}
    z = sqlite3.connect('file:%s?immutable=1' % ZOTERO, uri=True)
    rows = z.execute("""
        SELECT i.key,
               (SELECT idv.value FROM itemData d
                  JOIN itemDataValues idv ON idv.valueID = d.valueID
                  JOIN fields f ON f.fieldID = d.fieldID
                 WHERE d.itemID = i.itemID AND f.fieldName = 'title'),
               (SELECT idv.value FROM itemData d
                  JOIN itemDataValues idv ON idv.valueID = d.valueID
                  JOIN fields f ON f.fieldID = d.fieldID
                 WHERE d.itemID = i.itemID AND f.fieldName = 'date'),
               (SELECT c.lastName FROM itemCreators ic
                  JOIN creators c ON c.creatorID = ic.creatorID
                 WHERE ic.itemID = i.itemID ORDER BY ic.orderIndex LIMIT 1)
          FROM items i JOIN itemTypes it ON it.itemTypeID = i.itemTypeID
         WHERE it.typeName IN ('journalArticle', 'book', 'bookSection', 'thesis', 'report')
    """).fetchall()
    idx = defaultdict(list)
    for key, title, date, surname in rows:
        if not title or not surname:
            continue
        m = re.search(r'(\d{4})', date or '')
        idx[(surname.lower(), m.group(1) if m else '')].append((key, norm_title(title)))
    return idx


def match_zotero(idx, ref):
    if not idx:
        return None
    cands = idx.get((first_surname(ref['authors']), str(ref['year'] or '')))
    if not cands:
        return None
    want = norm_title(ref['title'])
    best, score = None, 0.0
    for key, title in cands:
        r = difflib.SequenceMatcher(None, want, title).ratio()
        if r > score:
            best, score = key, r
    return best if score >= 0.85 else None


# --------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='write to the live database')
    ap.add_argument('--no-zotero', action='store_true')
    ap.add_argument('--role', default=ROLE)
    ap.add_argument('--live', default=str(LIVE_DB))
    ap.add_argument('--reparse', action='store_true',
                    help='only re-split journal/volume/pages on already-imported sources')
    args = ap.parse_args()

    live = sqlite3.connect(args.live)
    tp = sqlite3.connect('file:%s?mode=ro' % TP_DB, uri=True)
    report, t0 = {}, time.time()

    if args.reparse:
        rows = live.execute(
            "SELECT id, journal FROM sources "
            " WHERE notes LIKE 'imported from Taxapad%' AND volume IS NULL "
            "   AND pages IS NULL").fetchall()
        fixed = [(j, v, p, i) for i, raw in rows
                 for j, v, p in [split_source(raw)] if v or p]
        if args.apply:
            live.executemany(
                'UPDATE sources SET journal=?, volume=?, pages=? WHERE id=?', fixed)
            live.commit()
        print('%d of %d unparsed sources now split%s'
              % (len(fixed), len(rows), '' if args.apply else ' (dry run)'))
        return

    print('mapping taxa, regions and hosts ...')
    species = build_species_map(live, tp, report)
    regions = build_region_map(live, tp, report)
    hosts = build_host_map(live, tp, report)
    print('  taxapad names -> live species : %6d mapped, %d species-group names unmatched'
          % (report['species_mapped'], report['species_unmatched']))
    print('  taxapad localities -> regions : %6d mapped, %d unmatched %s'
          % (report['regions_mapped'], len(report['regions_missing']),
             report['regions_missing'][:4]))
    print('  taxapad hosts -> host_taxa    : %6d mapped, %d unmatched'
          % (report['hosts_mapped'], report['hosts_unmatched']))

    print('\nresolving citations onto existing rows ...')
    links = collect_links(live, tp, species, regions, hosts, report)
    s = report['stats']
    print('  distribution records read %7d  (%d unresolved name/place, %d no matching row)'
          % (s['dist_records'], s['dist_unresolved'], s['dist_no_row']))
    print('  host records read         %7d  (%d unresolved, %d no matching row)'
          % (s['host_records'], s['host_unresolved'], s['host_no_row']))
    print('  -> %d citation links across %d of %d distribution rows (%.1f%%)'
          % (len([l for l in links if l[0] == 'distributions']),
             report['covered_dist'], report['total_dist_rows'],
             100 * report['covered_dist'] / report['total_dist_rows']))
    print('  -> %d citation links across %d of %d host rows (%.1f%%)'
          % (len([l for l in links if l[0] == 'host_records']),
             report['covered_host'], report['total_host_rows'],
             100 * report['covered_host'] / report['total_host_rows']))

    ref_ids = sorted({r for _, _, r in links})
    refs = {}
    q = ','.join('?' * len(ref_ids))
    for row in tp.execute(
            'SELECT ref_id, authors, year, title, source FROM reference '
            'WHERE ref_id IN (%s)' % q, ref_ids):
        refs[row[0]] = dict(ref_id=row[0], authors=row[1], year=row[2],
                            title=row[3], source=row[4])
    print('\n  %d distinct references are needed' % len(refs))

    existing, taken, already = {}, set(), {}
    for sid, ck, authors, year, title, notes in live.execute(
            'SELECT id, citation_key, authors, year, title, notes FROM sources'):
        taken.add(ck)
        existing[(first_surname(authors), year, norm_title(title))] = sid
        m = re.match(r'imported from Taxapad 2016 \(ref (\d+)\)', notes or '')
        if m:                                   # a previous run of this script
            already[int(m.group(1))] = sid
    reuse = {rid: existing[(first_surname(r['authors']), r['year'], norm_title(r['title']))]
             for rid, r in refs.items()
             if (first_surname(r['authors']), r['year'], norm_title(r['title'])) in existing}
    reuse.update({rid: sid for rid, sid in already.items() if rid in refs})
    print('  %d already present in `sources`, %d to insert'
          % (len(reuse), len(refs) - len(reuse)))

    zidx = {} if args.no_zotero else zotero_index()
    if zidx:
        hits = sum(1 for rid, r in refs.items() if rid not in reuse and match_zotero(zidx, r))
        print('  %d of the new references match an item in Zotero' % hits)

    if not args.apply:
        print('\ndry run - nothing written.  re-run with --apply  (%.0fs)' % (time.time() - t0))
        return

    backup = Path(args.live).with_suffix('.db.bak-%s' % time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(args.live, backup)
    print('\nbacked up -> %s' % backup)

    live.execute('BEGIN')
    src_id = dict(reuse)
    new = []
    for rid, r in refs.items():
        if rid in src_id:
            continue
        journal, volume, pages = split_source(r['source'])
        new.append((make_citation_key(r, taken), r['authors'], r['year'], r['title'],
                    journal, volume, pages,
                    None if args.no_zotero else match_zotero(zidx, r), rid))
    cur = live.cursor()
    for row in new:
        cur.execute(
            'INSERT INTO sources (citation_key, authors, year, title, journal, volume, '
            '                     pages, zotero_key, notes) VALUES (?,?,?,?,?,?,?,?,?)',
            row[:8] + ('imported from Taxapad 2016 (ref %d)' % row[8],))
        src_id[row[8]] = cur.lastrowid
    print('inserted %d sources' % len(new))

    before = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    rows = [(t, r, src_id[ref], args.role) for t, r, ref in links if ref in src_id]
    cur.executemany(
        'INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) '
        'VALUES (?,?,?,?)', rows)
    live.commit()
    after = live.execute('SELECT count(*) FROM record_sources').fetchone()[0]
    print('linked %d new record_sources rows with role %r (%d were already present)'
          % (after - before, args.role, len(rows) - (after - before)))
    print('done in %.0fs' % (time.time() - t0))
    print('\nto undo:  DELETE FROM record_sources WHERE role = %r;' % args.role)


if __name__ == '__main__':
    main()
