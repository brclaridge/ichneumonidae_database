"""
Ingest Khalaim & Humala 2026, type revision of Humala's 2002-2003 Cylloceria, Helictes and
Plectiscidea (Russian Entomol. J. 35(3): 423-427, doi 10.15298/rusentj.35.3.14).

Read from the publisher's PDF.
https://kmkjournals.com/upload/PDF/REJ/35/ent35_3_423_427.pdf

What it changes:
  - Helictes carinalis Humala, 2007 becomes a synonym of H. carinatus Humala, 2003 (syn. nov.).
  - Lectotypes: Cylloceria tenuicornis, Helictes carinatus, Plectiscidea fuscifemur. (That of
    H. karelica belongs to a synonym of H. fabularis, so it is only in the treatment.)
  - Plectiscidea koponeni: holotype lost.
  - C. tenuicornis: the Arkhangelsk record rests on a specimen from Ust-Tsilma, now in Komi.
  - Type localities, and the paper's account of each species as a treatment.
Already in from Taxapad and only cited here: P. aquilonia and P. fuscifemur Humala, 2008
(junior homonyms and synonyms), P. helleni Humala, 2003 (nomen nudum), H. karelica = H. fabularis.

ichdb spells it H. carinatus (Helictes is masculine); the paper prints H. carinata.
The caption printed under Figs 6-8 repeats that of Figs 4-5 (a printer's slip).
Figures are not taken: the journal states no open licence.

    python3 scripts/ingest_khalaim2026_cylloceriinae_orthocentrinae.py --dry-run
    python3 scripts/ingest_khalaim2026_cylloceriinae_orthocentrinae.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change

PAPER = dict(citation_key="Khalaim2026", authors="Khalaim, Andrey I.; Humala, Andrei E.", year=2026,
             title="Remarks on the taxonomy of some species of Cylloceriinae and Orthocentrinae "
                   "(Hymenoptera: Ichneumonidae)",
             journal="Russian Entomological Journal", volume="35(3)", pages="423-427",
             doi="10.15298/rusentj.35.3.14")
NOTE = "Khalaim & Humala 2026"
MODEL = "claude-opus-5-6 (text layer of the PDF, cleaned)"
ZISP = ("Rsa_spt_zi", "Zoological Institute, Academy of Sciences, St. Petersburg 199034, Russia.")
MZH = ("Fld_hsk_zm", "Zoological Museum, P. Rautatiekatu 13, FIN-00015 Helsinki, Finland.")
LECTO = {"status": ("lectotype", None), "designation": ("designation of lectotype", None)}

# species.type_institution, type_locality, and species_type_data rows (category -> value, detail)
TYPES = {
    ("Cylloceria", "tenuicornis"): ("ZISP", "Russia, Yamalo-Nenets Autonomous Okrug, Taz River, Krasnoselkup",
                                    {**LECTO, "sex": ("female", None)}),
    ("Helictes", "carinatus"): ("ZISP", "Russia, Primorsky Territory, 40 km SE of Chuguevka",
                                {**LECTO, "locality": ("Russia-Primor'ye Kray", None)}),
    ("Plectiscidea", "aquilonia"): ("ZISP", "Russia, Karelia, Kivach Nature Reserve", {}),
    ("Plectiscidea", "fuscifemur"): ("MZH", "Finland, N, Helsinki, Kannelmäki", LECTO),
    ("Plectiscidea", "helleni"): ("MZH", "Finland, Le, Enontekiö, Kilpisjärvi, Siilastupa", {}),
    ("Plectiscidea", "koponeni"): ("MZH", "Finland, N, Vantaa",
                                   {"status": ("holotype", None), "depository": MZH, "condition": ("lost", None)}),
}

# Regions the paper lists for each species, as ichdb names them. Yamalo-Nenets has no row of its own:
# it lies in Tyumen Oblast. "Great Britain" for P. aquilonia is Broad 2016, already in as England and Wales.
RECORDS = {
    ("Cylloceria", "tenuicornis"): ["Finland", "Russia", "Russia-Komi Respublika", "Russia-Murmansk Oblast",
                                    "Russia-Tyumen Oblast", "Russia-Yakutskaya Respublika"],
    ("Helictes", "carinatus"): ["Finland", "Russia", "Russia-Primor'ye Kray"],
    ("Plectiscidea", "aquilonia"): ["Finland", "Norway", "Russia", "Russia-Karel'skaya Respublika",
                                    "Russia-Khabarovsk Kray", "Russia-Sakhalin Oblast"],
    ("Plectiscidea", "fuscifemur"): ["Finland", "Norway", "Russia", "Russia-Karel'skaya Respublika"],
    ("Plectiscidea", "helleni"): ["Finland"],
    ("Plectiscidea", "koponeni"): ["Finland"],
}

# (valid species, synonym epithet, year) rows that this paper also treats
SYNONYMS = [("Helictes", "fabularis", "karelicus", 2003), ("Plectiscidea", "aquilonia", "aquilonia", 2008),
            ("Plectiscidea", "fuscifemur", "fuscifemur", 2008), ("Plectiscidea", "helleni", "helleni", 2003)]

# valid species, name as printed, author, pages, body
TREATMENTS = [
    ("Cylloceria", "tenuicornis", "Cylloceria tenuicornis", "Humala, 2002", "424-425", """\
**TYPE MATERIAL.** Lectotype (designated here): Female, Russia, Yamalo-Nenets Autonomous Okrug, Taz River, Krasnoselkup, 14.VIII.1992, coll. D.R. Kasparyan (ZISP).

Paralectotypes. Russia: Komi Rep., "Усть-Цыльма Печор. у., Арханг. Журавскiй 29.VII-08 [Ust-Tsilma, Pechorsky Uezd, former Arkhangelsk Governorate, 29.VII.1908, coll. Zhuravskiy]", 1 female (ZISP); Sakha Rep., Anabar River, Yuriung-Khaya, swampy lake shore, 4.VIII.1988, coll. K. Gorodkov, 1 female (ZISP). Finland: Ab, Karislojo, coll. W. Hellén, 2 females (ZMHU); Li, Ivalo, coll. J. Sahlberg, 1 female, 1 male (ZMHU); Lt, Kola, coll. R. Frey, 1 female, 2 males (ZMHU); Ta, Tavastehus, coll. J. Sahlberg, 1 female (ZMHU).

**REMARKS.** The species was described based on ten females and five males from Russia (Yamalo-Nenets, Yakutia [= Sakha], Arkhangelsk, Murmansk) and Finland. Specimens from Murmansk Prov. and Finland are deposited in ZMHU; remainder specimens from Russia are in ZISP. The author noted that the holotype is from Krasnoselkup (Yamalo-Nenets Autonomous Okrug), but he did not state its sex. Thus, the holotype was not designated properly and type specimens are syntypes. We designate lectotype here and provide its colour photograph.

Two paralectotype females are also found in the ZISP collection. One paralectotype is actually from Komi Republic (Ust-Tsilma in former Arkhangelsk Governorate), not from Arkhangelsk Prov. Number of female and male syntypes recently revised by A.E. Humala in the ZMHU collection differs from the number stated in the original description.

**CURRENT STATUS.** Valid species.

**DISTRIBUTION.** Russia (Komi, Murmansk, Yamalo-Nenets, Sakha), Finland."""),
    ("Helictes", "carinatus", "Helictes carinata", "Humala, 2003", "425", """\
**SYNONYMY.** Helictes carinalis Humala, 2007: 698 (in key, description). Holotype female [sic], Primorsky Terr., 40 km SE of Chuguevka, 24.VIII.1978, coll. D.R. Kasparyan; deposited in ZISP. Syn.n.

**TYPE MATERIAL.** Lectotype (designated here): Male, Russia, Primorsky Terr., 40 km SE of Chuguevka, 24.VIII.1978, coll. D.R. Kasparyan (ZISP).

Paralectotypes. Russia: Primorsky Terr., same data as holotype, 2 males (ZISP). Finland: N, Åggelby [= Oulunkylä], [date missing], coll. Clayhills, 1 male (ZMHU).

**REMARKS.** The species was described based on four males from Russia (Primorsky) and Finland without any details. According to the Introduction of the book [Humala 2003: 11], the type material is deposited in ZISP. The holotype is not mentioned, therefore four type specimens are syntypes. We designate lectotype here, provide its complete label data and colour photograph.

Subsequently, this species was described again as H. carinalis Humala, 2007 based on the same four males from Russia (Primorsky) and Finland. We synonymise the latter species under H. carinata Humala, 2003 here (syn.n.).

**CURRENT STATUS.** Valid species.

**DISTRIBUTION.** Russia (Primorsky), Finland."""),
    ("Helictes", "fabularis", "Helictes karelica", "Humala, 2003", "425-426", """\
**TYPE MATERIAL.** Lectotype (designated here): Female, Russia, Karelia, Kivach Nature Reserve, 3 km NE of central settlement, birch forest, Malaise trap, 17–24.VI.1991, coll. A.E. Humala (ZISP).

Paralectotypes. Russia: Karelia, Kivach Nature Reserve, environs of central settlement, aspen, birch and pine forests, Malaise traps, 17–24.VI, 12–16.VII, 6.IX–15.X.1991, coll. A.E. Humala (ZISP), 8 females, 16 males (ZISP); same data, 2–9.X.1990, 1 male (ZISP). Finland: Le, Enontekiö, 24.VII.1986, coll. T. Lammes, 5 males (ZMHU).

**REMARKS.** The species was described based on five females and 26 males from Russia (Karelia) and Finland without any details. According to the Introduction of the book [Humala 2003: 11], the type material is deposited in ZISP. The holotype is not mentioned, therefore all type specimens are syntypes. We designate lectotype female here, provide its complete label data and colour photograph. Examined syntype material actually includes nine females and 22 males.

**CURRENT STATUS.** Junior synonym of Helictes fabularis Rossem, 1987. Synonymized by Horstmann, 2004: 57."""),
    ("Plectiscidea", "aquilonia", "Plectiscidea aquilonia", "Humala, 2003", "426", """\
**SYNONYMY.** Plectiscidea aquilonia Humala, 2008: 97 (description). Holotype female, Russia, Khabarovsk Terr., Udyl Lake, 9.IX.1970, coll. D.R. Kasparyan; deposited in ZISP. Syn.n.

**TYPE MATERIAL.** Holotype: Female, Russia, Karelia, Kivach Nature Reserve, Malaise trap, 16–19.VIII.1991, coll. A.E. Humala (ZISP).

Paratype. Finland: Ab, Turku, Ruissalo, 6712:234, 18.IX.1981, coll. M. Koponen, 1 female (ZMHU).

**REMARKS.** The species was described based on two specimens – one female (holotype, ZISP) from Russia (Karelia) and another female (paratype, deposited in "DAZHU") from Finland.

Subsequently, this species was described again under the same name [Humala, 2008: 97] based on material from Russia (Khabarovsk, Sakhalin, Karelia) and Finland. In the second description, the holotype of P. aquilonia Humala, 2003 from Karelia was included as a paratype. Thus, P. aquilonia Humala, 2008 is a junior homonym and synonym of P. aquilonia Humala, 2003 (syn.n.).

The holotype of this species is not found, therefore we provide photograph of the paratype specimen from the ZMHU.

**CURRENT STATUS.** Valid species.

**DISTRIBUTION.** Russia (Karelia, Khabarovsk, Sakhalin), Great Britain [Broad, 2016: 512], Finland, Norway [Humala, 2015: 5]."""),
    ("Plectiscidea", "fuscifemur", "Plectiscidea fuscifemur", "Humala, 2003", "426-427", """\
**SYNONYMY.** Plectiscidea fuscifemur Humala, 2008: 99 (description). Holotype female, Finland, N, Helsinki, Kannelmäki, 6682:382, 16.IX.1978; deposited in ZMHU. Syn.n.

**TYPE MATERIAL.** Lectotype (designated here): Female, Finland, N, Helsinki, Kannelmäki, 6682:382, 16.IX.1978, coll. M. Koponen (ZMHU).

Paralectotypes. Finland: Ab, Vihti, Siikajärvi, 668:36, light trap, 24.IX–1.X.1971, coll. A. Petramaa, 1 female (ZMHU); N, Nurmijärvi, 6710:381, 23.IX.1993, coll. M. Koponen, 1 female (ZMHU).

**REMARKS.** The species was described based on three females from three different localities in Finland; all deposited in "DAZHU". The holotype is not mentioned, therefore all type females are syntypes. We designate lectotype female here and provide its colour photograph.

Subsequently, this species was described again under the same name [Humala, 2008: 99] based on three females (including holotype; all females are in ZMHU) from Finland and one male (deposited in ZISP) from Russia (Karelia). In the first and second descriptions females from Finland are the same. Thus, P. fuscifemur Humala, 2008 is a junior homonym and synonym of P. fuscifemur Humala, 2003 (syn.n.).

**CURRENT STATUS.** Valid species.

**DISTRIBUTION.** Russia (Karelia), Finland, Norway [Humala, 2015: 5]."""),
    ("Plectiscidea", "helleni", "Plectiscidea helleni", "Humala, 2008", "427", """\
**TYPE MATERIAL.** Holotype: Male, Finland, Le, Enontekiö, Kilpisjärvi, Siilastupa, 11.VII.1950, coll. W. Hellén (ZMHU).

**REMARKS.** The species was described based on a single holotype male.

**CURRENT STATUS.** Valid species.

**DISTRIBUTION.** Finland.

**PLECTISCIDEA HELLENI HUMALA, 2003.** Nomen nudum. The species was described based on a single male (holotype, by monotypy) from Finland. However, neither diagnosis nor description of this species was provided, therefore this taxon is nomen nudum. Subsequently, Humala [2008: 100] described this species under the same name again based on the same male from Finland (ZMHU)."""),
    ("Plectiscidea", "koponeni", "Plectiscidea koponeni", "Humala, 2003", "427", """\
**TYPE MATERIAL.** Holotype: Female, Finland, N, Vantaa, 668:39, 26.VIII.1977, coll. M. Koponen (lost).

**REMARKS.** The species was described based on a single female (holotype, by monotypy) from Finland. According to the Introduction of the book [Humala 2003: 11], the holotype is deposited in ZISP. However, actually the type collection was ZMHU. The type is lost [A.E. Humala, pers. obs.].

**CURRENT STATUS.** Valid species.

**DISTRIBUTION.** Finland."""),
]


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                       (table, record_id, src)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def species(cur, genus, epithet):
    # Plectiscidea sits under its nominate subgenus, so match on the genus name alone.
    rows = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id WHERE g.name = ? "
                      "AND s.epithet = ? AND s.author LIKE ?",
                      (genus, epithet, "%Rossem%" if epithet == "fabularis" else "%Humala%")).fetchall()
    assert len(rows) < 2, (genus, epithet, rows)
    return rows[0][0] if rows else None


def sink_carinalis(cur, src):
    sid, new = species(cur, "Helictes", "carinalis"), species(cur, "Helictes", "carinatus")
    if not sid:
        return
    print("  Helictes carinalis Humala, 2007 -> synonym of H. carinatus Humala, 2003 (syn. nov.)")
    for table, col in (("host_records", "parasitoid_species_id"), ("key_couplets", "result_species_id"),
                       ("subspecies", "species_id"), ("species_synonyms", "valid_species_id"),
                       ("species_combinations", "species_id"), ("monograph_treatments", "linked_species_id"),
                       ("monograph_figures", "linked_species_id"), ("pensoft_treatments", "linked_species_id"),
                       ("pensoft_figures", "linked_species_id"), ("type_designations", "type_species_id")):
        assert not cur.execute(f"SELECT 1 FROM {table} WHERE {col} = ?", (sid,)).fetchone(), table
    author, year, taxapad = cur.execute("SELECT author, year, taxapad_taxon_id FROM species WHERE id = ?",
                                        (sid,)).fetchone()
    # Orphaned citations sit on ids above the table's maximum; take an id past them so none are inherited.
    syn = 1 + max(cur.execute("SELECT max(id) FROM species_synonyms").fetchone()[0],
                  cur.execute("SELECT max(record_id) FROM record_sources WHERE table_name = 'species_synonyms'")
                  .fetchone()[0])
    cur.execute("INSERT INTO species_synonyms (id, valid_species_id, synonym_epithet, author, year, original_genus, "
                "source_id, taxapad_taxon_id) VALUES (?, ?, 'carinalis', ?, ?, '', ?, ?)",
                (syn, new, author, year, src, taxapad))
    _log_change(cur, "species_synonyms", syn, "insert", None,
                {"valid_species_id": new, "synonym_epithet": "carinalis", "author": author, "year": year}, src,
                f"syn. nov., {NOTE}")
    # The species' citations move first; its delete trigger would drop them.
    cur.execute("UPDATE record_sources SET table_name = 'species_synonyms', record_id = ? "
                "WHERE table_name = 'species' AND record_id = ?", (syn, sid))
    cite(cur, "species_synonyms", syn, src)
    for did, rid, region in cur.execute("SELECT d.id, d.region_id, r.name FROM distributions d JOIN regions r "
                                        "ON r.id = d.region_id WHERE d.species_id = ?", (sid,)).fetchall():
        keep = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?", (new, rid)).fetchone()
        assert keep, region  # both names rest on the same four males, so the records coincide
        for rs_id, rs_src in cur.execute("SELECT id, source_id FROM record_sources WHERE table_name = 'distributions' "
                                         "AND record_id = ?", (did,)).fetchall():
            if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                               "AND source_id = ?", (keep[0], rs_src)).fetchone():
                cur.execute("UPDATE record_sources SET record_id = ? WHERE id = ?", (keep[0], rs_id))
        cur.execute("DELETE FROM distributions WHERE id = ?", (did,))
        _log_change(cur, "distributions", did, "delete", {"species_id": sid, "region": region}, None, src,
                    f"H. carinalis syn. nov.; merged into H. carinatus's record {keep[0]}")
    for td, category, value, detail in cur.execute("SELECT id, category, value, detail FROM species_type_data "
                                                   "WHERE species_id = ?", (sid,)).fetchall():
        cur.execute("DELETE FROM species_type_data WHERE id = ?", (td,))
        _log_change(cur, "species_type_data", td, "delete",
                    {"species_id": sid, "category": category, "value": value, "detail": detail}, None, src,
                    "type data of H. carinalis, now a synonym of H. carinatus")
    cur.execute("DELETE FROM species WHERE id = ?", (sid,))
    _log_change(cur, "species", sid, "delete", {"genus": "Helictes", "epithet": "carinalis", "author": author,
                                                 "year": year, "taxapad_taxon_id": taxapad}, None, src,
                f"syn. nov. of H. carinatus, {NOTE}; now species_synonyms {syn}")
    _record_taxonomic_change(cur, src, "merge_taxa", "species", "Helictes carinalis",
                             {"junior": f"H. carinalis {author}, {year}", "senior": "H. carinatus",
                              "valid_species_id": new, "synonym_id": syn}, "syn. nov.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        row = cur.execute("SELECT id FROM sources WHERE doi = ?", (PAPER["doi"],)).fetchone()
        if row:
            src = row[0]
        else:
            cur.execute("INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi) VALUES "
                        "(:citation_key, :authors, :year, :title, :journal, :volume, :pages, :doi)", PAPER)
            src = cur.lastrowid
            _log_change(cur, "sources", src, "insert", None, {"citation_key": PAPER["citation_key"]}, src, NOTE)
            print(f"  source {PAPER['citation_key']} ({src})")
        for name in ("CYLLOCERIINAE", "ORTHOCENTRINAE"):
            cur.execute("INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) "
                        "SELECT ?, id, 'auto' FROM subfamilies WHERE name = ?", (src, name))

        sink_carinalis(cur, src)

        for (genus, epithet), (inst, locality, rows) in TYPES.items():
            sid = species(cur, genus, epithet)
            old = cur.execute("SELECT type_institution, type_locality FROM species WHERE id = ?", (sid,)).fetchone()
            if old != (inst, locality):
                print(f"  {genus} {epithet}: type locality {locality} ({inst}); was {old}")
                cur.execute("UPDATE species SET type_institution = ?, type_locality = ? WHERE id = ?",
                            (inst, locality, sid))
                _log_change(cur, "species", sid, "update", dict(type_institution=old[0], type_locality=old[1]),
                            dict(type_institution=inst, type_locality=locality), src, f"type data, {NOTE}")
            cite(cur, "species", sid, src)
            for category, (value, detail) in rows.items():
                have = cur.execute("SELECT id, value FROM species_type_data WHERE species_id = ? AND category = ?",
                                   (sid, category)).fetchall()
                hit = [i for i, v in have if v == value]
                if hit:
                    cite(cur, "species_type_data", hit[0], src)
                    continue
                for td, v in have:
                    print(f"    {category}: {v} replaced")
                    cur.execute("DELETE FROM species_type_data WHERE id = ?", (td,))
                    _log_change(cur, "species_type_data", td, "delete",
                                {"species_id": sid, "category": category, "value": v}, None, src, f"now {value}, {NOTE}")
                print(f"    {category}: {value}")
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, NOTE))
                td = cur.lastrowid
                _log_change(cur, "species_type_data", td, "insert", None,
                            {"species_id": sid, "category": category, "value": value}, src, NOTE)
                cite(cur, "species_type_data", td, src)

        ten = species(cur, "Cylloceria", "tenuicornis")
        ark = cur.execute("SELECT d.id FROM distributions d JOIN regions r ON r.id = d.region_id WHERE d.species_id = ? "
                          "AND r.name = ?", (ten, "Russia-Arkhangel'sk Oblast")).fetchone()
        if ark:
            print("  C. tenuicornis: Arkhangelsk record removed (specimen is from Komi)")
            cites = [r[0] for r in cur.execute("SELECT s.citation_key FROM record_sources rs JOIN sources s ON "
                     "s.id = rs.source_id WHERE rs.table_name = 'distributions' AND rs.record_id = ?", ark)]
            cur.execute("DELETE FROM distributions WHERE id = ?", ark)
            _log_change(cur, "distributions", ark[0], "delete",
                        {"species_id": ten, "region": "Russia-Arkhangel'sk Oblast", "cited": cites}, None, src,
                        f"Ust-Tsilma, former Arkhangelsk Governorate, is in Komi, {NOTE}")
        for (genus, epithet), regions in RECORDS.items():
            sid = species(cur, genus, epithet)
            for name in regions:
                rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
                have = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                                   (sid, rid)).fetchone()
                if have:
                    cite(cur, "distributions", have[0], src)
                    continue
                print(f"  {genus} {epithet}: new record {name}")
                cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                            (sid, rid, src, NOTE))
                did = cur.lastrowid
                _log_change(cur, "distributions", did, "insert", None, {"species_id": sid, "region": name}, src, NOTE)
                cite(cur, "distributions", did, src)

        for genus, epithet, junior, year in SYNONYMS:
            syn = cur.execute("SELECT id FROM species_synonyms WHERE valid_species_id = ? AND synonym_epithet = ? "
                              "AND year = ?", (species(cur, genus, epithet), junior, year)).fetchone()[0]
            cite(cur, "species_synonyms", syn, src)

        for genus, epithet, printed, author, pages, body in TREATMENTS:
            sid = species(cur, genus, epithet)
            gid = cur.execute("SELECT genus_id FROM species WHERE id = ?", (sid,)).fetchone()[0]
            if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, sid)).fetchone():
                continue
            print(f"  treatment of {printed} under {genus} {epithet}, {len(body)} chars")
            cur.execute("INSERT INTO monograph_treatments (taxon_kind, linked_genus_id, linked_species_id, "
                        "taxon_name_raw, author_raw, body_md, source_id, source_page, extractor_model) "
                        "VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?)",
                        (gid, sid, printed, author, body, src, pages, MODEL))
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
