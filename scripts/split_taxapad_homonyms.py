"""
Give each of Taxapad's same-name species pairs its own row.

Taxapad 2016 lists a few binomens twice as valid species: unresolved
homonyms that nobody has yet replaced. `import_nomenclature.py` folded the
second onto the first row, and every name-keyed Taxapad importer piled both
taxa's records there. Pimpla rufipes, which does have a replacement name, was
split by `split_pimpla_rufipes.py`; these three have none:

  Dusona dimidiata      (Brullé, 1846)      vs  Gupta & Gupta, 1976
  Dinocryptus rufus     (Uchida, 1956)      vs  Sheng & Sun, 2013
  Macrojoppa rufa       (Brullé, 1846)      vs  Szépligeti, 1900

The older name keeps the valid row. The junior gets a row with
status = 'homonym' (allowed since `migrate_taxapad_ids.py` made the binomen
unique among valid names only), so its records stop being shown as the senior
species' and are not lost. The export reads valid species only.

Records are attributed from `data_taxapad/taxapad.sqlite`, fact by fact:
a distribution or host row moves when every paper behind it belongs only to
the junior taxon; type data, combinations and literature are matched on
(fact, paper) pairs and copied when both taxa carry them; synonyms follow
Taxapad's parent links. Anything that cannot be attributed stays and is
reported.

    python3 scripts/split_taxapad_homonyms.py --dry-run
    python3 scripts/split_taxapad_homonyms.py --apply

`--pairs FILE` takes a CSV with columns genus, epithet, senior, junior
(Taxapad taxon ids) instead of the three pairs below. The 2026-10-12 audit
built one for the 71 further pairs, deciding the senior from Taxapad's own
"[homonym]" flag where it has one and from the older date where it does not.
"""

import argparse
import csv
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from db import connect
from reclassify import _log_change, _record_taxonomic_change
from taxapad_link_sources import TP_DB
from taxapad_reader import stem

# (genus, epithet, senior taxon, junior taxon, junior's original genus)
PAIRS = [
    ("Dusona", "dimidiata", 12497, 17226, "Kartika"),
    ("Dinocryptus", "rufus", 7655, 67325, None),
    ("Macrojoppa", "rufa", 13403, 13386, None),
]
TAXAPAD_SOURCE = 1


def fold(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def main():
    conn = connect()
    cur = conn.cursor()
    tp = sqlite3.connect(f"file:{TP_DB}?mode=ro", uri=True)

    refmap = {}
    for sid, notes in cur.execute("SELECT id, notes FROM sources WHERE notes LIKE '%Taxapad 2016 (ref %'"):
        m = re.search(r"\(ref (\d+)\)", notes)
        if m:
            refmap[int(m.group(1))] = sid
    taxapad_2016 = cur.execute("SELECT id FROM sources WHERE citation_key = 'taxapad_2016'").fetchone()[0]
    key = lambda s: cur.execute("SELECT citation_key FROM sources WHERE id = ?", (s,)).fetchone()[0]

    def facts(taxon, kind):
        return {(subj.strip(), refmap[ref]) for subj, ref in
                tp.execute("SELECT subject, ref_id FROM record WHERE taxon_id = ? AND kind_label = ?", (taxon, kind))
                if ref in refmap}

    def papers(taxon):
        return {refmap[r] for (r,) in tp.execute("SELECT DISTINCT ref_id FROM record WHERE taxon_id = ?", (taxon,))
                if r in refmap}

    def cited(table, rid):
        return {s for (s,) in cur.execute("SELECT source_id FROM record_sources WHERE table_name = ? "
                                          "AND record_id = ?", (table, rid))}

    def log(*a):
        if ARGS.apply:
            _log_change(cur, *a)

    def original_genus(taxon, genus):
        og = tp.execute("SELECT (SELECT scientific_name FROM taxon WHERE taxon_id = t.original_genus_id) "
                        "FROM taxon t WHERE taxon_id = ?", (taxon,)).fetchone()[0]
        if not og or (og.split()[0] == genus and len(og.split()) == 1):
            return None
        return og.split()[-1]

    pairs = PAIRS
    if ARGS.pairs:
        pairs = [(r["genus"], r["epithet"], int(r["senior"]), int(r["junior"]), None)
                 for r in csv.DictReader(open(ARGS.pairs))]
    for genus, epithet, senior, junior, junior_og in pairs:
        s_name, s_author, s_year = tp.execute("SELECT scientific_name, author, year FROM taxon "
                                              "WHERE taxon_id = ?", (senior,)).fetchone()
        j_name, j_author, j_year = tp.execute("SELECT scientific_name, author, year FROM taxon "
                                              "WHERE taxon_id = ?", (junior,)).fetchone()
        s_og = original_genus(senior, genus)
        if junior_og is None:
            junior_og = original_genus(junior, genus)
        print(f"\n== {genus} {epithet}: senior {s_author}, {s_year} (taxon {senior}); "
              f"junior {j_author}, {j_year} (taxon {junior})")

        live_id, l_author, l_year, l_og, l_taxon = cur.execute(
            "SELECT s.id, s.author, s.year, s.original_genus, s.taxapad_taxon_id FROM species s "
            "JOIN genera g ON g.id = s.genus_id "
            "WHERE g.name = ? AND s.epithet = ? AND s.status = 'valid'", (genus, epithet)).fetchone()
        genus_id = cur.execute("SELECT genus_id FROM species WHERE id = ?", (live_id,)).fetchone()[0]

        # --- the senior keeps the valid row --------------------------------------
        # Only rewrite the row when it currently holds the junior taxon (a swap).
        # When it already is the senior, its author/year stay as curated.
        if l_taxon == junior or (l_taxon is None and (l_author, l_year) != (s_author, s_year)):
            print(f"  row {live_id}: {l_author}, {l_year} ({l_og}) -> {s_author}, {s_year} ({s_og})")
            if ARGS.apply:
                cur.execute("UPDATE species SET author = ?, year = ?, original_genus = ?, "
                            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", (s_author, s_year, s_og, live_id))
                log("species", live_id, "update", {"author": l_author, "year": l_year, "original_genus": l_og},
                    {"author": s_author, "year": s_year, "original_genus": s_og}, TAXAPAD_SOURCE,
                    f"Taxapad's two {genus} {epithet} were merged on import; this row is the senior name")
        if ARGS.apply:
            cur.execute("UPDATE species SET taxapad_taxon_id = ? WHERE id = ?", (senior, live_id))

        # --- the junior gets a homonym row ---------------------------------------
        row = cur.execute("SELECT id FROM species WHERE taxapad_taxon_id = ? AND id != ?",
                          (junior, live_id)).fetchone()
        jid = row[0] if row else None
        if jid is None:
            print(f"  add {genus} {epithet} {j_author}, {j_year} as status 'homonym'")
            if ARGS.apply:
                cur.execute("""INSERT INTO species (genus_id, epithet, author, year, original_genus, status,
                                                    source_id, notes, taxapad_taxon_id)
                               VALUES (?, ?, ?, ?, ?, 'homonym', ?, ?, ?)""",
                            (genus_id, epithet, j_author, j_year, junior_og, TAXAPAD_SOURCE,
                             f"Junior homonym of {genus} {epithet} {s_author}, {s_year}. Listed as valid by "
                             f"Taxapad 2016; no replacement name known (checked 2026-10-12).", junior))
                jid = cur.lastrowid
                log("species", jid, "insert", None,
                    {"genus_id": genus_id, "epithet": epithet, "author": j_author, "year": j_year,
                     "status": "homonym"}, TAXAPAD_SOURCE, "split from the merged row")
                _record_taxonomic_change(cur, TAXAPAD_SOURCE, "correction", "species", f"{genus} {epithet}", {
                    "action": "split_merged_homonyms", "senior_species_id": live_id, "junior_species_id": jid,
                    "taxapad_taxa": [senior, junior],
                }, f"import_nomenclature merged Taxapad's two {genus} {epithet}; junior kept as status 'homonym'")
        target = jid if jid is not None else -1

        def move(table, fk, rid, why):
            print(f"  {table} {rid} -> junior  ({why})")
            if ARGS.apply:
                cur.execute(f"UPDATE {table} SET {fk} = ? WHERE id = ?", (target, rid))
                log(table, rid, "update", {fk: live_id}, {fk: target}, TAXAPAD_SOURCE,
                    f"record of {genus} {epithet} {j_author}, {j_year}")

        p_sen, p_jun = papers(senior), papers(junior)
        junior_only = p_jun - p_sen

        # Where each taxon is recorded, per Taxapad, rolled up to country too.
        def regions(taxon):
            out = set()
            for (r,) in tp.execute("SELECT subject FROM record WHERE taxon_id = ? AND kind_label = 'distribution'",
                                   (taxon,)):
                r = r.strip().replace("-main", "")
                out |= {r, r.split("-")[0]}
            return out
        r_sen, r_jun = regions(senior), regions(junior)

        def split_region(rid, region, jpapers):
            """A row citing both taxa's papers: decide by where each taxon is recorded."""
            reg = region.replace("-main", "")
            in_j, in_s = reg in r_jun, reg in r_sen
            names = ", ".join(sorted(map(key, jpapers)))
            if in_j and not in_s:
                move("distributions", "species_id", rid, f"{region}; only the junior is recorded there")
                return
            if in_j and in_s:
                print(f"  distributions {rid} {region}: both recorded there; copy to junior with {names}")
                if ARGS.apply:
                    region_id = cur.execute("SELECT region_id FROM distributions WHERE id = ?", (rid,)).fetchone()[0]
                    cur.execute("INSERT OR IGNORE INTO distributions (species_id, region_id, source_id, notes) "
                                "VALUES (?, ?, ?, 'split from merged homonym row')",
                                (target, region_id, taxapad_2016))
                    new = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                                      (target, region_id)).fetchone()[0]
                    for p in jpapers:
                        cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) "
                                    "VALUES ('distributions', ?, ?, 'taxapad_primary')", (new, p))
            else:
                print(f"  distributions {rid} {region}: junior not recorded there; drop its papers ({names})")
            if ARGS.apply:
                for p in jpapers:
                    cur.execute("DELETE FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                                "AND source_id = ?", (rid, p))

        # distributions and hosts: whole rows, by the papers behind them
        for table, fk, label in (
                ("distributions", "species_id",
                 "SELECT r.name FROM distributions d JOIN regions r ON r.id = d.region_id WHERE d.id = ?"),
                ("host_records", "parasitoid_species_id",
                 "SELECT t.genus || ' ' || COALESCE(t.species, '') FROM host_records h JOIN host_taxa t "
                 "ON t.id = h.host_id WHERE h.id = ?")):
            for (rid,) in cur.execute(f"SELECT id FROM {table} WHERE {fk} = ?", (live_id,)).fetchall():
                ps = cited(table, rid) - {taxapad_2016}
                what = cur.execute(label, (rid,)).fetchone()[0]
                if ps and ps <= junior_only:
                    move(table, fk, rid, f"{what}; {', '.join(sorted(map(key, ps)))}")
                elif ps & junior_only and table == "distributions":
                    split_region(rid, what, ps & junior_only)
                elif ps & junior_only:
                    print(f"  ?? {table} {rid} {what}: cites both taxa's papers; left on senior")
                elif not ps:
                    print(f"  ?? {table} {rid} {what}: no paper recorded; left on senior")

        # type data and combinations: (fact, paper) pairs; copied when shared
        def split_facts(table, cols, kind, label_of, role):
            j_f, s_f = facts(junior, kind), facts(senior, kind)
            for row in cur.execute(f"SELECT id, {cols} FROM {table} WHERE species_id = ?", (live_id,)).fetchall():
                rid, lab = row[0], label_of(row[1:])
                ps = cited(table, rid)
                jun = {p for p in ps if (lab, p) in j_f or (lab.replace("-main", ""), p) in j_f}
                sen = {p for p in ps if (lab, p) in s_f or (lab.replace("-main", ""), p) in s_f}
                if not jun:
                    continue
                if jun == ps and not sen:
                    move(table, "species_id", rid, f"{lab}; {', '.join(sorted(map(key, ps)))}")
                    continue
                only_j = jun - sen
                have = cur.execute(f"SELECT id FROM {table} WHERE species_id = ? AND "
                                   + " AND ".join(f"COALESCE({c}, '') = COALESCE(?, '')" for c in cols.split(", ")),
                                   (target, *row[1:])).fetchone()
                if have and jun <= cited(table, have[0]) and not (only_j & ps):
                    continue
                print(f"  {table} {lab}: copy {', '.join(sorted(map(key, jun)))} to junior"
                      f"{'; drop ' + ', '.join(sorted(map(key, only_j))) + ' from senior' if only_j else ''}")
                if ARGS.apply:
                    vals = row[1:]
                    found = cur.execute(f"SELECT id FROM {table} WHERE species_id = ? AND "
                                        + " AND ".join(f"COALESCE({c}, '') = COALESCE(?, '')" for c in cols.split(", ")),
                                        (target, *vals)).fetchone()
                    if found:
                        new = found[0]
                    else:
                        cur.execute(f"INSERT INTO {table} (species_id, {cols}) VALUES (?, {', '.join('?' * len(vals))})",
                                    (target, *vals))
                        new = cur.lastrowid
                    for p in jun:
                        cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) "
                                    "VALUES (?, ?, ?, ?)", (table, new, p, role))
                    for p in only_j:
                        cur.execute("DELETE FROM record_sources WHERE table_name = ? AND record_id = ? "
                                    "AND source_id = ?", (table, rid, p))

        split_facts("species_type_data", "category, value, detail, notes", "type_data",
                    lambda v: v[1], "taxapad_type")
        split_facts("species_combinations", "genus_name, subgenus_name, notes", "genus_combination",
                    lambda v: f"{v[0]} {v[1]}".strip() if v[1] else v[0], "taxapad_combination")

        # species-level literature, matched by role
        j_lit, s_lit = facts(junior, "literature"), facts(senior, "literature")
        for rs_id, src, role in cur.execute("SELECT id, source_id, role FROM record_sources WHERE table_name = 'species' "
                                            "AND record_id = ? AND role IN ('taxapad_literature', "
                                            "'taxapad_original_description')", (live_id,)).fetchall():
            od = role == "taxapad_original_description"
            in_j = any(p == src and (subj == "original description") == od for subj, p in j_lit)
            in_s = any(p == src and (subj == "original description") == od for subj, p in s_lit)
            if in_j and not in_s:
                print(f"  literature {key(src)} [{role}] -> junior")
                if ARGS.apply:
                    cur.execute("UPDATE record_sources SET record_id = ? WHERE id = ?", (target, rs_id))
            elif in_j and in_s:
                if cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species' AND record_id = ? "
                               "AND source_id = ?", (target, src)).fetchone():
                    continue
                print(f"  literature {key(src)} [{role}] -> copied to junior")
                if ARGS.apply:
                    cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) "
                                "VALUES ('species', ?, ?, ?)", (target, src, role))

        # synonyms: Taxapad files a junior synonym as a child of its valid taxon
        kids = {(stem(fold(sc.split()[-1])), y) for sc, y in
                tp.execute("SELECT scientific_name, year FROM taxon WHERE parent_id = ?", (junior,))}
        for yid, ep, au, yr in cur.execute("SELECT id, synonym_epithet, author, year FROM species_synonyms "
                                           "WHERE valid_species_id = ?", (live_id,)).fetchall():
            if (stem(fold(ep)), yr) in kids:
                move("species_synonyms", "valid_species_id", yid, f"{ep} {au}, {yr}")

    if ARGS.apply:
        conn.commit()
        print("\nApplied.")
    else:
        conn.rollback()
        print("\nDry run; nothing written.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--pairs", help="CSV of genus, epithet, senior, junior Taxapad taxon ids")
    ARGS = ap.parse_args()
    main()
