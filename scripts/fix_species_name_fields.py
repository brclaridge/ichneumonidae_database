"""
Fix species rows whose name fields hold something other than a name.

  Brachyscleroma "Chen", 2016 (Taxapad import): the epithet holds an author
    and the year is the dataset's. Taxapad (taxon 63332) has it as
    B. nigricans He & Chen, with no year, cited only from He, Chen & Ma 2001
    (Zhejiang). Renamed; year left empty as Taxapad gives none.
  Ctenocalus "maculipennis rufopetiolatus" Riedel & Dal Pos, 2019 (ZooBank):
    a subspecies (ssp. nov. in the paper) stored as a species. Moved to
    `subspecies` under C. maculipennis, ZooBank act kept in its notes.
  Cryptus "guttatus [DELETE]" Wesmael, 1837 (ZooBank): flagged for deletion
    in ZooBank itself; the source is Wesmael's Braconides monograph. Deleted.
  Nemeritis kophosa and N. petila (ZooBank): author "Yuanyuan, Chengxue,
    Rongling & Chen" is given names. The paper (Zootaxa 5679(2): 286-292,
    doi 10.11646/zootaxa.5679.2.8, per Crossref) is by Han, Wei, Xu & Chen;
    the source row is corrected with it and the species get their
    original-description citation.

None of the moved or deleted rows has records, type data or citations.

    python3 scripts/fix_species_name_fields.py --dry-run
    python3 scripts/fix_species_name_fields.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

BRACHY = 102284
BRACHY_NEW = dict(epithet="nigricans", author="He & Chen", year=None, taxapad_taxon_id=63332)
SUBSP, SUBSP_PARENT = 130402, 13044
CRYPTUS = 130966
NEMERITIS = (130139, 130140)
NEM_AUTHOR = "Han, Wei, Xu & Chen"
NEM_SOURCE = 126
NEM_SOURCE_NEW = dict(citation_key="Han2025", authors="Han, Yuan-Yuan; Wei, Cheng-Xue; Xu, Rong-Lin; Chen, Xue-Xin",
                      volume="5679(2)", doi="10.11646/zootaxa.5679.2.8")
DEPENDENTS = (("distributions", "species_id"), ("species_type_data", "species_id"),
              ("species_combinations", "species_id"), ("host_records", "parasitoid_species_id"),
              ("monograph_treatments", "linked_species_id"), ("key_couplets", "result_species_id"),
              ("subspecies", "species_id"), ("species_synonyms", "valid_species_id"))


def update(cur, table, row_id, new, src, note, apply):
    old = dict(zip(new, cur.execute(f"SELECT {', '.join(new)} FROM {table} WHERE id = ?", (row_id,)).fetchone()))
    if old == new:
        return
    print(f"  {table} {row_id}: {old} -> {new}")
    if apply:
        cur.execute(f"UPDATE {table} SET {', '.join(f'{k} = :{k}' for k in new)} WHERE id = {row_id}", new)
        _log_change(cur, table, row_id, "update", old, new, src, note)


def check_free(cur, sid):
    for table, col in DEPENDENTS:
        if cur.execute(f"SELECT 1 FROM {table} WHERE {col} = ?", (sid,)).fetchone():
            raise SystemExit(f"species {sid} has rows in {table}")
    if cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species' AND record_id = ?", (sid,)).fetchone():
        raise SystemExit(f"species {sid} has citations")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        update(cur, "species", BRACHY, BRACHY_NEW, 1,
               "epithet held the author; name and author from Taxapad taxon 63332", args.apply)

        row = cur.execute("SELECT epithet, author, year, status, source_id, zoobank_lsid FROM species WHERE id = ?",
                          (SUBSP,)).fetchone()
        if row:
            check_free(cur, SUBSP)
            epithet, author, year, status, src, lsid = row
            sub = epithet.split()[-1]
            print(f"  move species {SUBSP} {epithet!r} to subspecies of {SUBSP_PARENT}")
            if args.apply:
                cur.execute("INSERT INTO subspecies (species_id, epithet, author, year, status, source_id, notes) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (SUBSP_PARENT, sub, author, year, status, src, f"ssp. nov. ZooBank act: {lsid}."))
                sub_id = cur.lastrowid
                cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                            "VALUES ('subspecies', ?, ?, 'original_description')", (sub_id, src))
                _log_change(cur, "subspecies", sub_id, "insert", None,
                            {"species_id": SUBSP_PARENT, "epithet": sub}, src, f"moved from species {SUBSP}")
                cur.execute("DELETE FROM species WHERE id = ?", (SUBSP,))
                _log_change(cur, "species", SUBSP, "delete", {"epithet": epithet, "zoobank_lsid": lsid}, None, src,
                            f"subspecies stored as a species; now subspecies {sub_id}")

        row = cur.execute("SELECT epithet, author, year, source_id, zoobank_lsid FROM species WHERE id = ?",
                          (CRYPTUS,)).fetchone()
        if row:
            check_free(cur, CRYPTUS)
            print(f"  delete species {CRYPTUS} Cryptus {row[0]!r}")
            if args.apply:
                cur.execute("DELETE FROM species WHERE id = ?", (CRYPTUS,))
                _log_change(cur, "species", CRYPTUS, "delete",
                            dict(zip(("epithet", "author", "year", "source_id", "zoobank_lsid"), row)), None, None,
                            "ZooBank record flagged [DELETE]; braconid source")

        old_src = cur.execute("SELECT notes FROM sources WHERE id = ?", (NEM_SOURCE,)).fetchone()[0]
        update(cur, "sources", NEM_SOURCE, NEM_SOURCE_NEW, NEM_SOURCE,
               "ZooBank stub had given names as surnames; authors from Crossref", args.apply)
        for sid in NEMERITIS:
            update(cur, "species", sid, {"author": NEM_AUTHOR}, NEM_SOURCE,
                   "ZooBank author string was given names", args.apply)
            if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species' AND record_id = ? "
                               "AND source_id = ?", (sid, NEM_SOURCE)).fetchone():
                print(f"  cite species {sid} original description")
                if args.apply:
                    cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                                "VALUES ('species', ?, ?, 'original_description')", (sid, NEM_SOURCE))
        assert "Pub LSID" in old_src   # pub LSID already kept in notes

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
