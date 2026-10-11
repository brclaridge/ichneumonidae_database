"""
Split Pimpla rufipes (Miller, 1759) from P. rufipes Brullé, 1846 = P. patirrufa.

Taxapad 2016 lists two valid names "Pimpla rufipes": Brullé, 1846 (a
Neotropical species, lectotype in MNHN from Uruguay) and (Miller, 1759) (the
common Palaearctic species, formerly hypochondriaca / instigator).
`import_nomenclature.py` inserted species with INSERT OR IGNORE on
(genus, epithet), so Miller's entry folded into Brullé's row, and every
Taxapad importer since has matched both taxa by name onto that one row.

Pádua, Fernandes & Sääksjärvi (2020, ZooKeys 1007: 23-47) replaced Brullé's
junior homonym with P. patirrufa. They also note that the Turkish (Çoruh et
al.) and German (Horstmann 2001) records published as "rufipes Brullé" most
probably mean Miller's species; those stay on Miller's row here.

What moves to patirrufa is decided record by record from Taxapad itself
(`data_taxapad/taxapad.sqlite`, taxon 11644 = Brullé, 36579 = Miller): a row
moves only when every paper it cites is one of Brullé's taxon's papers and
not one of the misapplied ones. Everything else -- including all the data
that reached the row through Miller's synonyms -- stays on Miller's row.

Also untangles source 555: the Pensoft ingest grafted the Uruguay paper's DOI
onto Taxapad's `Pdua2020` (the Zootaxa Acrotaphus review), and filed both the
Uruguay paper and the Hymenoepimecis paper (ZooKeys 935, our `Pdua2020_1`)
under it.

    python3 scripts/split_pimpla_rufipes.py --dry-run
    python3 scripts/split_pimpla_rufipes.py --apply

Afterwards: import_pensoft_distributions.py --apply (patirrufa's treatment),
then export Pimplinae.
"""

import argparse
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from db import connect
from reclassify import _log_change, _record_taxonomic_change

TAXAPAD = ROOT / "data_taxapad" / "taxapad.sqlite"
LIVE_ID = 22414                      # the merged row; becomes Miller's
BRULLE_TAXON, MILLER_TAXON = 11644, 36579
# Taxapad refs on Brullé's taxon that Pádua et al. (2020) say were Miller's
# species all along: Horstmann 2001 (Germany) and the Turkish papers.
MISAPPLIED_REFS = {23555, 30558, 31220, 32076, 33507, 34302}

ACROTAPHUS_SRC = 555                 # Taxapad Pdua2020, Zootaxa 4719
HYMENOEPIMECIS_SRC = 574             # Pdua2020_1, ZooKeys 935
URUGUAY_ARTICLE, HYMENOEPIMECIS_ARTICLE = 119, 146
URUGUAY = {
    "citation_key": "Pdua2020_pensoft56328",
    "authors": "Pádua, Diego G.; Fernandes, Daniell R. R.; Sääksjärvi, Ilari E.",
    "year": 2020,
    "title": "Pimpla Fabricius, 1804 (Ichneumonidae, Pimplinae) from Uruguay: a replacement "
             "name, new records, and an identification key to the species",
    "journal": "ZooKeys", "volume": "1007", "pages": "23-47",
    "doi": "10.3897/zookeys.1007.56328",
}
PATIRRUFA_AUTHOR = "Pádua, Fernandes & Sääksjärvi"
DIRECT_OD_ROLE = "original_description"


def taxapad_refs(tp, taxon_id):
    return {r for (r,) in tp.execute("SELECT DISTINCT ref_id FROM record WHERE taxon_id = ?", (taxon_id,))}


def ref_to_source(cur):
    """Taxapad ref_id -> our source id, from the 'imported from Taxapad 2016 (ref N)' notes."""
    out = {}
    for sid, notes in cur.execute("SELECT id, notes FROM sources WHERE notes LIKE '%Taxapad 2016 (ref %'"):
        m = re.search(r"\(ref (\d+)\)", notes)
        if m:
            out[int(m.group(1))] = sid
    return out


def cited(cur, table, record_id, roles=None):
    q = "SELECT source_id FROM record_sources WHERE table_name = ? AND record_id = ?"
    args = [table, record_id]
    if roles:
        q += f" AND role IN ({','.join('?' * len(roles))})"
        args += roles
    return {s for (s,) in cur.execute(q, args)}


def log(cur, *a, **k):
    if not ARGS.apply:
        return
    _log_change(cur, *a, **k)


def untangle_sources(cur):
    cur.execute("SELECT id FROM sources WHERE citation_key = ?", (URUGUAY["citation_key"],))
    row = cur.fetchone()
    if row:
        uruguay_id = row[0]
    else:
        print(f"  source: add {URUGUAY['citation_key']} ({URUGUAY['doi']})")
        uruguay_id = None
        if ARGS.apply:
            cur.execute("""INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, notes)
                           VALUES (:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi,
                                   'Pensoft article 56328; split from Taxapad Pdua2020 (source 555)')""", URUGUAY)
            uruguay_id = cur.lastrowid
            log(cur, "sources", uruguay_id, "insert", None, {"citation_key": URUGUAY["citation_key"]},
                uruguay_id, "Pensoft DOI had been grafted onto source 555")
            cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                        "SELECT ?, id, 'auto' FROM subfamilies WHERE name = 'PIMPLINAE'", (uruguay_id,))

    moves = [
        ("pensoft_articles", "id = ?", (URUGUAY_ARTICLE,), "uruguay"),
        ("pensoft_articles", "id = ?", (HYMENOEPIMECIS_ARTICLE,), "hymeno"),
        ("identification_keys", "pensoft_article_id = ? AND source_id = 555", (URUGUAY_ARTICLE,), "uruguay"),
        ("distributions", "source_id = 555 AND species_id IN (SELECT s.id FROM species s JOIN genera g "
                          "ON g.id = s.genus_id WHERE g.name = 'Pimpla')", (), "uruguay"),
        ("distributions", "source_id = 555 AND species_id IN (SELECT s.id FROM species s JOIN genera g "
                          "ON g.id = s.genus_id WHERE g.name = 'Hymenoepimecis')", (), "hymeno"),
    ]
    for table, where, args, target in moves:
        ids = [r for (r,) in cur.execute(f"SELECT id FROM {table} WHERE source_id = 555 AND {where}", args)]
        if not ids:
            continue
        new = uruguay_id if target == "uruguay" else HYMENOEPIMECIS_SRC
        print(f"  source: {len(ids)} {table} rows 555 -> {URUGUAY['citation_key'] if target == 'uruguay' else 'Pdua2020_1'}")
        if ARGS.apply:
            for i in ids:
                cur.execute(f"UPDATE {table} SET source_id = ? WHERE id = ?", (new, i))
                log(cur, table, i, "update", {"source_id": 555}, {"source_id": new}, new,
                    "source 555 was a chimera of three Pádua 2020 papers")

    cur.execute("SELECT doi FROM sources WHERE id = ?", (ACROTAPHUS_SRC,))
    if (cur.fetchone()[0] or "").startswith("10.3897/"):
        print("  source: clear the grafted DOI off 555; give 574 its DOI 10.3897/zookeys.935.50492")
        if ARGS.apply:
            cur.execute("UPDATE sources SET doi = NULL WHERE id = ?", (ACROTAPHUS_SRC,))
            log(cur, "sources", ACROTAPHUS_SRC, "update", {"doi": URUGUAY["doi"]}, {"doi": None},
                ACROTAPHUS_SRC, "Pensoft DOI grafted onto a Zootaxa paper")
            cur.execute("SELECT doi FROM sources WHERE id = ?", (HYMENOEPIMECIS_SRC,))
            old = cur.fetchone()[0]
            cur.execute("UPDATE sources SET doi = '10.3897/zookeys.935.50492' WHERE id = ?", (HYMENOEPIMECIS_SRC,))
            log(cur, "sources", HYMENOEPIMECIS_SRC, "update", {"doi": old},
                {"doi": "10.3897/zookeys.935.50492"}, HYMENOEPIMECIS_SRC, "LSID kept in notes")
    return uruguay_id


def main():
    conn = connect()
    cur = conn.cursor()
    tp = sqlite3.connect(f"file:{TAXAPAD}?mode=ro", uri=True)
    refmap = ref_to_source(cur)

    brulle = {refmap[r] for r in taxapad_refs(tp, BRULLE_TAXON) - MISAPPLIED_REFS if r in refmap}
    miller = {refmap[r] for r in taxapad_refs(tp, MILLER_TAXON) if r in refmap}
    shared = brulle & miller
    movable = brulle - miller
    taxapad_2016 = cur.execute("SELECT id FROM sources WHERE citation_key = 'taxapad_2016'").fetchone()[0]
    print(f"Brullé-only papers: {len(movable)}, shared with Miller: {len(shared)}")

    cur.execute("SELECT author, year, original_genus FROM species WHERE id = ?", (LIVE_ID,))
    author, year, og = cur.fetchone()
    done = author == "Miller"

    uruguay_id = untangle_sources(cur)

    # --- the two species rows -------------------------------------------------
    cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                "WHERE g.name = 'Pimpla' AND s.epithet = 'patirrufa'")
    row = cur.fetchone()
    new_id = row[0] if row else None
    genus_id = cur.execute("SELECT genus_id FROM species WHERE id = ?", (LIVE_ID,)).fetchone()[0]

    if not done:
        print(f"  species {LIVE_ID}: Brullé, 1846 -> (Miller, 1759), original genus Ichneumon")
        if ARGS.apply:
            cur.execute("UPDATE species SET author = 'Miller', year = 1759, original_genus = 'Ichneumon', "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = ?", (LIVE_ID,))
            log(cur, "species", LIVE_ID, "update", {"author": author, "year": year, "original_genus": og},
                {"author": "Miller", "year": 1759, "original_genus": "Ichneumon"}, 1,
                "Taxapad's two Pimpla rufipes were merged on import; this row is Miller's")
    if new_id is None:
        print(f"  species: add Pimpla patirrufa {PATIRRUFA_AUTHOR}, 2020 (nom. nov. for rufipes Brullé, 1846)")
        if ARGS.apply:
            cur.execute("""INSERT INTO species (genus_id, epithet, author, year, status, source_id)
                           VALUES (?, 'patirrufa', ?, 2020, 'valid', ?)""",
                        (genus_id, PATIRRUFA_AUTHOR, uruguay_id))
            new_id = cur.lastrowid
            log(cur, "species", new_id, "insert", None,
                {"genus_id": genus_id, "epithet": "patirrufa", "author": PATIRRUFA_AUTHOR, "year": 2020},
                uruguay_id, "nom. nov. for Pimpla rufipes Brullé, 1846")
            # One row per paper per record: the original-description link is
            # enough, species.source_id already names the paper.
            cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                        "VALUES ('species', ?, ?, ?)", (new_id, uruguay_id, DIRECT_OD_ROLE))
            cur.execute("""INSERT INTO species_synonyms (valid_species_id, synonym_epithet, author, year,
                                                         original_genus, annotations, source_id)
                           VALUES (?, 'rufipes', 'Brullé', 1846, '', '["homonym"]', ?)""", (new_id, uruguay_id))
            syn_id = cur.lastrowid
            log(cur, "species_synonyms", syn_id, "insert", None,
                {"valid_species_id": new_id, "synonym_epithet": "rufipes", "author": "Brullé", "year": 1846},
                uruguay_id, "replaced junior homonym")
            # Brullé's original description now belongs to the replaced name.
            brulle_od = cur.execute("SELECT id FROM sources WHERE citation_key = 'Brull1846a'").fetchone()[0]
            cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                        "VALUES ('species_synonyms', ?, ?, 'taxapad_original_description')", (syn_id, brulle_od))

    target = new_id if new_id is not None else -1

    def move_rows(table, fk, ids, why):
        for i in ids:
            print(f"  {table} {i} -> patirrufa  ({why(i)})")
            if ARGS.apply:
                cur.execute(f"UPDATE {table} SET {fk} = ? WHERE id = ?", (target, i))
                log(cur, table, i, "update", {fk: LIVE_ID}, {fk: target}, uruguay_id,
                    "record of Pimpla rufipes Brullé (= patirrufa), merged into Miller's row on import")

    def names(ids):
        return ", ".join(sorted(cur.execute(f"SELECT citation_key FROM sources WHERE id = {i}").fetchone()[0]
                                for i in ids))

    # Distributions and hosts: move when every paper behind the row is Brullé's.
    for table, fk, label in (("distributions", "species_id",
                              "SELECT r.name FROM distributions d JOIN regions r ON r.id = d.region_id WHERE d.id = ?"),
                             ("host_records", "parasitoid_species_id",
                              "SELECT t.genus || ' ' || COALESCE(t.species, '') FROM host_records h "
                              "JOIN host_taxa t ON t.id = h.host_id WHERE h.id = ?")):
        ids = []
        for (i,) in cur.execute(f"SELECT id FROM {table} WHERE {fk} = ?", (LIVE_ID,)).fetchall():
            papers = cited(cur, table, i) - {taxapad_2016}
            if papers and papers <= movable:
                ids.append((i, papers))
        move_rows(table, fk, [i for i, _ in ids],
                  lambda i: f"{cur.execute(label, (i,)).fetchone()[0]}; {names(dict(ids)[i])}")

    # Type data: every fact on the row cites only Brullé's papers -> move.
    ids = []
    for (i,) in cur.execute("SELECT id FROM species_type_data WHERE species_id = ?", (LIVE_ID,)).fetchall():
        papers = cited(cur, "species_type_data", i)
        if papers and papers <= movable:
            ids.append((i, papers))
    move_rows("species_type_data", "species_id", [i for i, _ in ids],
              lambda i: f"{'/'.join(cur.execute('SELECT category, value FROM species_type_data WHERE id = ?', (i,)).fetchone())}; {names(dict(ids)[i])}")

    # Combinations are matched on (combination, paper) pairs, because one
    # paper (Yu & Horstmann 1997) cites both taxa, in different genera.
    def combos(taxon, skip=()):
        out = set()
        for subj, ref in tp.execute("SELECT subject, ref_id FROM record WHERE taxon_id = ? "
                                    "AND kind_label = 'genus_combination'", (taxon,)):
            if ref in refmap and ref not in skip:
                out.add((subj.strip(), refmap[ref]))
        return out
    brulle_c, miller_c = combos(BRULLE_TAXON, MISAPPLIED_REFS), combos(MILLER_TAXON)
    for (cid, g, sg) in cur.execute("SELECT id, genus_name, subgenus_name FROM species_combinations "
                                    "WHERE species_id = ?", (LIVE_ID,)).fetchall():
        label = f"{g} {sg}".strip() if sg else g
        papers = cited(cur, "species_combinations", cid)
        mine = {s for s in papers if (label, s) in brulle_c}
        if not mine:
            continue
        if mine == papers:
            move_rows("species_combinations", "species_id", [cid], lambda i: f"{label}; {names(papers)}")
            continue
        drop = {s for s in mine if (label, s) not in miller_c}
        print(f"  combination {label}: {names(mine)} -> patirrufa"
              f"{'' if drop == mine else '; ' + names(mine - drop) + ' also kept on Miller'}")
        if ARGS.apply:
            cur.execute("SELECT id FROM species_combinations WHERE species_id = ? AND genus_name = ? "
                        "AND COALESCE(subgenus_name, '') = COALESCE(?, '')", (target, g, sg))
            r = cur.fetchone()
            if r:
                new_c = r[0]
            else:
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, ?, 'taxapad combination')", (target, g, sg or ''))
                new_c = cur.lastrowid
            for s_ in mine:
                cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                            "VALUES ('species_combinations', ?, ?, 'taxapad_combination')", (new_c, s_))
            for s_ in drop:
                cur.execute("DELETE FROM record_sources WHERE table_name = 'species_combinations' "
                            "AND record_id = ? AND source_id = ?", (cid, s_))

    # The replacement name is itself a combination in Pimpla, made by Pádua et al.
    if ARGS.apply:
        cur.execute("SELECT id FROM species_combinations WHERE species_id = ? AND genus_name = 'Pimpla' "
                    "AND COALESCE(subgenus_name, '') = ''", (target,))
        c = cur.fetchone()
        if not c:
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, 'Pimpla', '', 'current combination')", (target,))
            c = (cur.lastrowid,)
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                    "SELECT 'species_combinations', ?, ?, 'primary' WHERE NOT EXISTS (SELECT 1 FROM record_sources "
                    "WHERE table_name = 'species_combinations' AND record_id = ? AND source_id = ?)",
                    (c[0], uruguay_id, c[0], uruguay_id))

    # Species-level literature: Brullé-only papers move, shared ones are copied.
    lit = cur.execute("SELECT id, source_id, role FROM record_sources WHERE table_name = 'species' "
                      "AND record_id = ? AND role IN ('taxapad_literature', 'taxapad_original_description')",
                      (LIVE_ID,)).fetchall()
    for rs_id, s, role in lit:
        key = cur.execute("SELECT citation_key FROM sources WHERE id = ?", (s,)).fetchone()[0]
        if s in movable:
            dest = "rufipes Brullé (synonym)" if role == "taxapad_original_description" else "patirrufa"
            print(f"  literature {key} [{role}] -> {dest}")
            if ARGS.apply:
                if role == "taxapad_original_description":
                    cur.execute("DELETE FROM record_sources WHERE id = ?", (rs_id,))   # recreated on the synonym above
                else:
                    cur.execute("UPDATE record_sources SET record_id = ? WHERE id = ?", (target, rs_id))
        elif s in shared:
            if cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species' AND record_id = ? "
                           "AND source_id = ?", (target, s)).fetchone():
                continue
            print(f"  literature {key} [{role}] -> copied to patirrufa")
            if ARGS.apply:
                cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) "
                            "VALUES ('species', ?, ?, ?)", (target, s, role))

    # Pensoft: the Uruguay paper's patirrufa treatment, plates and key terminals.
    for table, col, where in (("pensoft_treatments", "linked_species_id", "species_epithet = 'patirrufa'"),
                              ("pensoft_figures", "linked_species_id",
                               "pensoft_article_id = 119 AND caption LIKE 'Pimpla patirrufa%'"),
                              ("key_couplets", "result_species_id", "result_taxon_name LIKE '%patirrufa%'")):
        ids = [r for (r,) in cur.execute(f"SELECT id FROM {table} WHERE {where} AND COALESCE({col}, 0) != ?",
                                         (target,))]
        if ids:
            print(f"  link {len(ids)} {table} -> patirrufa")
            if ARGS.apply:
                other = "linked_genus_id" if table != "key_couplets" else "result_genus_id"
                cur.executemany(f"UPDATE {table} SET {col} = ?, {other} = NULL WHERE id = ?",
                                [(target, i) for i in ids])

    if ARGS.apply and not done:
        _record_taxonomic_change(cur, 1, "correction", "species", "Pimpla rufipes", {
            "action": "split_merged_homonyms", "kept_species_id": LIVE_ID, "kept": "rufipes (Miller, 1759)",
            "new_species_id": target, "taxapad_taxa": [MILLER_TAXON, BRULLE_TAXON],
        }, "import_nomenclature merged Taxapad's two Pimpla rufipes into one row")
        _record_taxonomic_change(cur, uruguay_id, "replacement_name", "species", "Pimpla patirrufa", {
            "species_id": target, "replaces": "Pimpla rufipes Brullé, 1846",
        }, "nom. nov. for a junior homonym of P. rufipes (Miller, 1759)")

    if ARGS.apply:
        conn.commit()
        print("Applied.")
    else:
        conn.rollback()
        print("Dry run; nothing written.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ARGS = ap.parse_args()
    main()
