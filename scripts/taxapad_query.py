#!/usr/bin/env python3
"""
Query the Taxapad citation database built by taxapad_build_db.py.

    taxapad_query.py dossier "Coleocentrus excitator"
    taxapad_query.py dossier "Coleocentrus excitator" --kind distribution host
    taxapad_query.py export Ophioninae -o ophioninae_citations.csv
    taxapad_query.py export Ophioninae --kind host --format bibtex
    taxapad_query.py ref 11132
"""

import argparse
import csv
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taxapad_reader import match_key                                   # noqa: E402

DEFAULT_DB = Path(__file__).resolve().parent.parent / 'data_taxapad' / 'taxapad.sqlite'


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


def find_taxa(con, name):
    """Accept any gender spelling, and pull in subspecies and synonyms."""
    rows = con.execute(
        'SELECT taxon_id, scientific_name, rank FROM taxon WHERE match_key = ?',
        (match_key(name),)).fetchall()
    if not rows:
        rows = con.execute(
            'SELECT taxon_id, scientific_name, rank FROM taxon '
            'WHERE scientific_name LIKE ?', (name + '%',)).fetchall()
    ids = [r['taxon_id'] for r in rows]
    frontier = list(ids)
    while frontier:
        q = ','.join('?' * len(frontier))
        kids = con.execute(
            'SELECT taxon_id FROM taxon WHERE parent_id IN (%s)' % q, frontier).fetchall()
        frontier = [k['taxon_id'] for k in kids if k['taxon_id'] not in ids]
        ids.extend(frontier)
    return rows, ids


def fetch(con, ids, kinds=None):
    q = ','.join('?' * len(ids))
    sql = ("SELECT r.kind_label, r.subject, r.subject_module, r.qualifier, "
           "       r.qualifier_value, r.ref_id, t.scientific_name AS on_taxon, "
           "       f.cite_key, f.authors, f.year, f.title, f.source, f.pdf "
           "  FROM record r JOIN taxon t USING (taxon_id) "
           "  LEFT JOIN reference f USING (ref_id) "
           " WHERE r.taxon_id IN (%s)" % q)
    args = list(ids)
    if kinds:
        sql += ' AND r.kind_label IN (%s)' % ','.join('?' * len(kinds))
        args += list(kinds)
    sql += ' ORDER BY r.kind_label, r.subject, f.year'
    return con.execute(sql, args).fetchall()


def cmd_dossier(con, args):
    rows, ids = find_taxa(con, args.name)
    if not rows:
        sys.exit('no taxon matching %r' % args.name)
    head = rows[0]
    print('%s  (%s)  [%d name%s incl. subordinate taxa]'
          % (head['scientific_name'], head['rank'], len(ids), '' if len(ids) == 1 else 's'))
    cls = con.execute('SELECT classification FROM taxon WHERE taxon_id = ?',
                      (head['taxon_id'],)).fetchone()['classification']
    print(cls)
    current = None
    for r in fetch(con, ids, args.kind):
        if r['kind_label'] != current:
            current = r['kind_label']
            print('\n== %s ==' % current.upper())
        subject = r['subject'] or ''
        if r['qualifier_value'] is not None:
            subject += ' = %s' % r['qualifier_value']
        elif r['qualifier']:
            subject += ' (%s)' % r['qualifier']
        if r['subject_module']:
            subject += ' [%s]' % r['subject_module']
        note = '' if r['on_taxon'] == head['scientific_name'] else '  <%s>' % r['on_taxon']
        print('  %-52s %s%s' % (subject[:52], r['cite_key'] or '-', note))


def cmd_export(con, args):
    rows, ids = find_taxa(con, args.name)
    if not rows:
        sys.exit('no taxon matching %r' % args.name)
    # a clade: everything whose classification passes through this name
    clade = con.execute(
        'SELECT taxon_id FROM taxon WHERE classification LIKE ? OR taxon_id IN (%s)'
        % ','.join('?' * len(ids)), ('%%%s%%' % args.name, *ids)).fetchall()
    ids = [r['taxon_id'] for r in clade] or ids
    data = fetch(con, ids, args.kind)
    if args.format == 'bibtex':
        seen, out = set(), []
        for r in data:
            if not r['ref_id'] or r['ref_id'] in seen:
                continue
            seen.add(r['ref_id'])
            key = re.sub(r'[^A-Za-z0-9]', '', (r['cite_key'] or 'ref%d' % r['ref_id']))
            out.append('@article{%s,\n  author = {%s},\n  year = {%s},\n'
                       '  title = {%s},\n  journal = {%s}\n}\n'
                       % (key, r['authors'], r['year'] or '', r['title'], r['source']))
        text = '\n'.join(out)
        Path(args.output).write_text(text) if args.output else print(text)
        print('%d references' % len(seen), file=sys.stderr)
        return
    fh = open(args.output, 'w', newline='') if args.output else sys.stdout
    w = csv.writer(fh)
    w.writerow(['taxon', 'kind', 'subject', 'subject_module', 'qualifier',
                'value', 'ref_id', 'cite_key', 'authors', 'year', 'title', 'source', 'pdf'])
    for r in data:
        w.writerow([r['on_taxon'], r['kind_label'], r['subject'], r['subject_module'],
                    r['qualifier'], r['qualifier_value'], r['ref_id'], r['cite_key'],
                    r['authors'], r['year'], r['title'], r['source'], r['pdf']])
    if args.output:
        fh.close()
        print('%d rows -> %s' % (len(data), args.output), file=sys.stderr)


def cmd_ref(con, args):
    r = con.execute('SELECT * FROM reference WHERE ref_id = ?', (args.ref_id,)).fetchone()
    if not r:
        sys.exit('no reference %d' % args.ref_id)
    for k in r.keys():
        print('%-9s %s' % (k, r[k]))
    n = con.execute('SELECT count(*) FROM record WHERE ref_id = ?', (args.ref_id,)).fetchone()[0]
    print('%-9s %d records rest on this reference' % ('used', n))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--db', default=str(DEFAULT_DB))
    sub = ap.add_subparsers(dest='cmd', required=True)

    d = sub.add_parser('dossier', help='everything Taxapad records for one taxon')
    d.add_argument('name')
    d.add_argument('--kind', nargs='*')
    d.set_defaults(func=cmd_dossier)

    e = sub.add_parser('export', help='dump a clade to CSV or BibTeX')
    e.add_argument('name')
    e.add_argument('--kind', nargs='*')
    e.add_argument('-o', '--output')
    e.add_argument('--format', choices=('csv', 'bibtex'), default='csv')
    e.set_defaults(func=cmd_export)

    r = sub.add_parser('ref', help='show one reference')
    r.add_argument('ref_id', type=int)
    r.set_defaults(func=cmd_ref)

    args = ap.parse_args()
    args.func(connect(args.db), args)


if __name__ == '__main__':
    main()
