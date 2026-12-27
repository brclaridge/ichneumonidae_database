#!/usr/bin/env python3
"""
Fill `type_designations` (genus -> type species) from Taxapad for every genus
that has none. Until now only Ichneumoninae had them (388 rows, from
Ichneumoninae_typeof.txt by import_types.py), plus three set by hand on
`genera.type_species_id`.

Taxapad gives a genus's type species as a `type_data` record (kind 12) on the
genus or subgenus taxon, naming the species ("Grotea anguina"). The name is
resolved to one of our valid species, in this order:

  1. the same genus and epithet;
  2. the same genus, epithet differing only in its gender ending
     (bellicosum / bellicosus);
  3. one of our species synonyms with that genus and epithet, when the type
     species is now a junior synonym. The nominal name is kept in `notes`,
     so the site can say "Grotea anguina Cresson, 1864, now a synonym of ...";
  4. a species described in that genus (`original_genus`) and since moved.

Each step must give exactly one species, or the genus is left for a person
and listed at the end. A subspecies resolves to its species. Rows cite the
Taxapad 2016 catalogue (source 1), as the Ichneumoninae rows do. Taxapad's
fixation is copied only where it is unambiguous ("monotype" -> monotypy).

Reversible with

    DELETE FROM type_designations WHERE notes LIKE 'taxapad type species%';

    python3 scripts/taxapad_import_type_species.py            # dry run
    python3 scripts/taxapad_import_type_species.py --apply
"""

import argparse
import re
import sys
from collections import defaultdict, Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import sqlite3
from db import connect
from reclassify import _log_change

TP_DB = Path(__file__).resolve().parent.parent / "data_taxapad" / "taxapad.sqlite"
STAMP = "taxapad type species"
TAXAPAD_SOURCE = 1          # "Taxapad 2016 - World Ichneumonoidea"

ENDING = re.compile(r"(us|um|a|is|e|er|ra|rum|os|on|es|i)$")


def stem(epithet):
    return ENDING.sub("", epithet)


def taxapad_types(tp):
    """genus or subgenus name -> (species name, author, year, fixation)."""
    named, fixation = defaultdict(Counter), {}
    for genus, subject, n in tp.execute(
            "SELECT tx.scientific_name, r.subject, count(*) FROM record r "
            "JOIN taxon tx ON tx.taxon_id = r.taxon_id "
            "WHERE r.kind = 12 AND tx.rank IN ('genus', 'subgenus') GROUP BY 1, 2"):
        subject = subject.replace("*", "").strip()   # some are written in markdown italics
        if re.fullmatch(r"[A-Z][a-z]+ [a-z]+( [a-z]+)?", subject):
            named[genus][" ".join(subject.split()[:2])] += n
        elif subject in ("monotype", "designation"):
            fixation[genus] = subject
    out = {}
    for genus, names in named.items():
        (name, _), = names.most_common(1)
        row = tp.execute("SELECT author, year FROM taxon WHERE scientific_name = ? AND rank = 'species'",
                         (name,)).fetchone()
        out[genus] = (name, row[0] if row else None, row[1] if row else None, fixation.get(genus))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    tp = sqlite3.connect(f"file:{TP_DB}?mode=ro", uri=True)
    types = taxapad_types(tp)

    conn = connect()
    cur = conn.cursor()
    valid = defaultdict(list)          # (genus, epithet) -> species ids
    by_genus = defaultdict(list)       # genus -> [(epithet, id)]
    moved = defaultdict(list)          # (original genus, stem) -> species ids
    for sid, gname, ep, og in cur.execute(
            "SELECT s.id, g.name, s.epithet, s.original_genus FROM species s JOIN genera g ON g.id = s.genus_id "
            "WHERE coalesce(s.status, 'valid') = 'valid'"):
        valid[(gname, ep)].append(sid)
        by_genus[gname].append((ep, sid))
        if og:
            moved[(og, stem(ep))].append(sid)
    synonym = defaultdict(set)         # (genus, stem) -> valid species ids
    for vid, ep, og, gname in cur.execute(
            "SELECT ss.valid_species_id, ss.synonym_epithet, ss.original_genus, g.name FROM species_synonyms ss "
            "JOIN species s ON s.id = ss.valid_species_id JOIN genera g ON g.id = s.genus_id"):
        for gn in {og, gname} - {None, ""}:
            synonym[(gn, stem(ep))].add(vid)
    name_of = {sid: f"{g} {e}" for (g, e), ids in valid.items() for sid in ids}

    def resolve(name):
        g, e = name.split()[:2]
        if len(valid[(g, e)]) == 1:
            return valid[(g, e)][0], "same name"
        same = {sid for ep, sid in by_genus[g] if stem(ep) == stem(e)}
        if len(same) == 1:
            return same.pop(), "gender ending"
        if len(synonym[(g, stem(e))]) == 1:
            return next(iter(synonym[(g, stem(e))])), "synonym"
        if len(set(moved[(g, stem(e))])) == 1:
            return moved[(g, stem(e))][0], "moved"
        return None, None

    have = {gid for (gid,) in cur.execute("SELECT genus_id FROM type_designations")}
    have |= {gid for (gid,) in cur.execute("SELECT id FROM genera WHERE type_species_id IS NOT NULL")}
    genera = cur.execute(
        "SELECT g.id, g.name, g.subgenus, sf.name FROM genera g JOIN subfamilies sf ON sf.id = g.subfamily_id "
        "WHERE coalesce(g.status, 'valid') = 'valid' ORDER BY sf.name, g.name").fetchall()

    how, missing, unresolved, rows = Counter(), [], [], []
    for gid, gname, sub, sf in genera:
        if gid in have:
            how["already had one"] += 1
            continue
        key = sub or gname
        if key not in types:
            missing.append(f"{sf} {key}")
            continue
        name, author, year, fix = types[key]
        sid, way = resolve(name)
        if not sid:
            unresolved.append(f"{sf} {key}: {name}")
            continue
        how[way] += 1
        nominal = f"{name} {author}, {year}" if author and year else name
        # A gender ending is a spelling of the same name, not a different one.
        note = STAMP + (f"; nominal species {nominal}" if way in ("synonym", "moved") else "")
        rows.append((gid, sid, "monotypy" if fix == "monotype" else None, note, key, name, name_of[sid], way))

    for k, n in how.most_common():
        print(f"  {k:16s} {n}")
    print(f"  {'no Taxapad type':16s} {len(missing)}")
    print(f"  {'unresolved':16s} {len(unresolved)}")
    for r in rows:
        if r[7] != "same name":
            print(f"    {r[4]}: {r[5]} -> {r[6]} ({r[7]})")
    print("\nUnresolved, for a person:")
    for u in unresolved:
        print("   ", u)

    if apply:
        for gid, sid, fix, note, *_ in rows:
            cur.execute("INSERT INTO type_designations (genus_id, type_species_id, designation_type, source_id, notes) "
                        "VALUES (?, ?, ?, ?, ?)", (gid, sid, fix, TAXAPAD_SOURCE, note))
            _log_change(cur, "type_designations", cur.lastrowid, "insert", None,
                        {"genus_id": gid, "type_species_id": sid}, TAXAPAD_SOURCE, STAMP)
        conn.commit()
        print(f"\nApplied: {len(rows)} type designations.")
    else:
        conn.rollback()
        print(f"\nDry run: {len(rows)} would be added. Re-run with --apply.")
    conn.close()


if __name__ == "__main__":
    main()
