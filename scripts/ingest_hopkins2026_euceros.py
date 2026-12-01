"""
Ingest Hopkins et al. 2026, first mainland Afrotropical Eucerotinae (ZooKeys 1295: 359-374).

DOI 10.3897/zookeys.1295.212026, CC BY 4.0. The article, its key (271), its
three figures and its two treatments came in through the normal Pensoft path:

    python3 scripts/scrape_pensoft_keys.py --doi 10.3897/zookeys.1295.212026
    python3 scripts/scrape_pensoft_keys.py --journal zookeys --treatments --skip-discovery --skip-download

Both runs re-matched 12 couplets in other papers' keys (the matcher is global);
those were reverted, as always. This script does the part the scraper cannot:
it adds Euceros ibex Hopkins, Nascimento & Santos, 2026 (holotype female,
ZMUT.28283, Kibale National Park, Uganda), its type data, combination and
ZooBank LSID, the Uganda and Cameroon records, and links the treatment, the
three figures and both key leads to it.

Cameroon is "Other material", not type material. The authors still place both
Cameroonian females in ibex (with a 3.67% COI caveat), so the record stands.

    python3 scripts/ingest_hopkins2026_euceros.py --dry-run
    python3 scripts/ingest_hopkins2026_euceros.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

DOI = "10.3897/zookeys.1295.212026"
GENUS = "Euceros"
EPITHET = "ibex"
AUTHOR = "Hopkins, Nascimento & Santos"
YEAR = 2026
LSID = "urn:lsid:zoobank.org:act:85444DD9-D631-4767-A0BA-78BDB3BB20FA"
TYPE = dict(type_institution="ZMUT", type_catalog_no="ZMUT.28283",
            type_locality="Kibale National Park, Malaise trap R01T1, 0.5532°N, 30.3592°E, Uganda")
ZMUT = ("Fld_tku_ut", "Zoological Museum of the University of Turku, Turku, Finland.")
REGIONS = ("Uganda", "Cameroon")
KEY_LEADS = ("Euceros ibex sp. nov. (Ugandan specimens)", "Euceros ibex sp. nov. (Cameroonian specimens)")
NOTE = "Hopkins et al. 2026"


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()
    art, src = cur.execute("SELECT id, source_id FROM pensoft_articles WHERE doi = ?", (DOI,)).fetchone()
    genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subfamily_id = "
                           "(SELECT id FROM subfamilies WHERE name = 'EUCEROTINAE')", (GENUS,)).fetchone()[0]

    row = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, EPITHET)).fetchone()
    if row:
        sid = row[0]
        print(f"  {GENUS} {EPITHET} already present ({sid})")
    else:
        print(f"  add {GENUS} {EPITHET} {AUTHOR}, {YEAR}; holotype {TYPE['type_catalog_no']}")
        sid = None
        if apply:
            cur.execute("INSERT INTO species (genus_id, epithet, author, year, status, source_id, "
                        "zoobank_lsid, type_institution, type_catalog_no, type_locality) "
                        "VALUES (?, ?, ?, ?, 'valid', ?, ?, ?, ?, ?)",
                        (genus_id, EPITHET, AUTHOR, YEAR, src, LSID, *TYPE.values()))
            sid = cur.lastrowid
            _log_change(cur, "species", sid, "insert", None, dict(epithet=EPITHET, author=AUTHOR, year=YEAR, **TYPE),
                        src, "new species, Hopkins et al. 2026")

    if apply:
        cite(cur, "species", sid, src, "original_description")
        if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, ?, '', ?)", (sid, GENUS, NOTE))
            cite(cur, "species_combinations", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", "Uganda", None), ("depository",) + ZMUT):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                cite(cur, "species_type_data", cur.lastrowid, src)
    print("  type data: holotype, female, Uganda, ZMUT")

    for region in REGIONS:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()[0]
        print(f"  record: {region}")
        if apply and not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                                     (sid, rid)).fetchone():
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                        (sid, rid, src, NOTE))
            cite(cur, "distributions", cur.lastrowid, src)

    trt = cur.execute("SELECT id FROM pensoft_treatments WHERE pensoft_article_id = ? AND species_epithet = ?",
                      (art, EPITHET)).fetchall()
    figs = cur.execute("SELECT id FROM pensoft_figures WHERE pensoft_article_id = ?", (art,)).fetchall()
    leads = cur.execute("SELECT kc.id FROM key_couplets kc JOIN identification_keys k ON k.id = kc.key_id "
                        f"WHERE k.pensoft_article_id = ? AND kc.result_taxon_name IN ({','.join('?' * len(KEY_LEADS))})",
                        (art, *KEY_LEADS)).fetchall()
    print(f"  link {len(trt)} treatment(s), {len(figs)} figure(s), {len(leads)} key lead(s)")
    if apply:
        cur.executemany("UPDATE pensoft_treatments SET linked_species_id = ? WHERE id = ?", [(sid, r[0]) for r in trt])
        cur.executemany("UPDATE pensoft_figures SET linked_species_id = ? WHERE id = ?", [(sid, r[0]) for r in figs])
        cur.executemany("UPDATE key_couplets SET result_species_id = ? WHERE id = ?", [(sid, r[0]) for r in leads])
        conn.commit()
        print("  applied")
    else:
        print("  dry run, nothing written")


if __name__ == "__main__":
    main()
