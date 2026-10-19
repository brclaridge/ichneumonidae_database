"""
Reduce species author strings to the authors of the name.

ZooBank gives authorship as "X in X, Y & Z" (the name's authors, then the
paper's). ichdb, like Taxapad, keeps only the name's authors, so the "in ..."
part goes. Also from ZooBank: years inside the string ("Sääksjärvi, 2022 in
..."), "and" for "&", lists without "&", non-breaking and double spaces,
and a few spellings ("PENIGOT", "PenteaDo-dias", "Fabricii", "Mccormack",
"Linnæus"). The Ichneumon rows are resolved first by fix_zoobank_ichneumon.py.

Three Pensoft-scraped papers put the source's full author list in the species
author field; those become the short form, and the sources, which held only
the first author, get the full list.

    python3 scripts/fix_zoobank_authors.py --dry-run
    python3 scripts/fix_zoobank_authors.py --apply
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

SPELLING = {"PENIGOT": "Penigot", "PenteaDo-dias": "Penteado-Dias", "Fabricii": "Fabricius", "Linnæus": "Linnaeus",
            "Mccormack": "McCormack"}
PENSOFT = {190: ("Bordera, Santiago; Santos, Bernardo F.", "Bordera & Santos"),
           25: ("Tang, Pu; He, Jun-hua; Chen, Xue-xin", "Tang, He & Chen")}
DOUBLE_SPACE = {84390: "Melo, Onody & Penteado-Dias"}


def clean(author):
    a = author.replace("\xa0", " ")
    a = re.sub(r"\s+in\s+.*$", "", a)
    a = re.sub(r",\s*\d{4}\b", "", a)
    a = re.sub(r",?\s+and\s+", " & ", a)
    a = re.sub(r"\s{2,}", " ", a).strip()
    for old, new in SPELLING.items():
        a = a.replace(old, new)
    if "&" not in a and "," in a:
        head, _, last = a.rpartition(",")
        a = f"{head} & {last.strip()}"
    return a


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        changes = [(sid, a, clean(a), "ZooBank author string reduced to the name's authors")
                   for sid, a in cur.execute("SELECT id, author FROM species WHERE annotations LIKE '%zoobank%' "
                                             "AND author IS NOT NULL").fetchall()]
        for src, (full, short) in PENSOFT.items():
            changes += [(sid, full, short, "source author list in the species author field")
                        for (sid,) in cur.execute("SELECT id FROM species WHERE source_id = ? AND author = ?",
                                                  (src, full)).fetchall()]
            if cur.execute("SELECT authors FROM sources WHERE id = ?", (src,)).fetchone()[0] != full:
                print(f"  source {src}: authors -> {full}")
                if args.apply:
                    old = cur.execute("SELECT authors FROM sources WHERE id = ?", (src,)).fetchone()[0]
                    cur.execute("UPDATE sources SET authors = ? WHERE id = ?", (full, src))
                    _log_change(cur, "sources", src, "update", {"authors": old}, {"authors": full}, src,
                                "full author list from the species rows")
        for sid, new in DOUBLE_SPACE.items():
            changes.append((sid, cur.execute("SELECT author FROM species WHERE id = ?", (sid,)).fetchone()[0], new,
                            "double space"))

        n = 0
        for sid, old, new, note in changes:
            if old == new:
                continue
            n += 1
            if args.apply:
                cur.execute("UPDATE species SET author = ? WHERE id = ?", (new, sid))
                _log_change(cur, "species", sid, "update", {"author": old}, {"author": new}, None, note)
        print(f"  {n} species authors changed")
        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
