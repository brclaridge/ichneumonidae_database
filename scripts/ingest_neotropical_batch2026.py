#!/usr/bin/env python3
"""
Ingest a batch of open-licence Neotropical papers (records, four new species, treatments).

The papers are faunistic notes in SciELO and small society journals, so nothing came in
through the Pensoft scraper. This script adds each `sources` row, the country and state
records of the specimens the authors examined, six species ichdb lacked, and the
treatments in scripts/neotropical_papers/<citation key>.md. Figures and Higa's two keys
go to the IoNA site directly.

Read and found to hold only genus-level records, so nothing to add:
    Antunes & Fernandes 2020, 10.1590/1808-1657000832018 (guarana)
    Fernandes et al. 2019, 10.12741/ebrasilis.v12i3.837 (Caatinga genera)

Decisions worth knowing:
  * Zonopimpla tundisii is filed under Clistopyga, where Higa et al. 2024 moved it.
  * The Higa & Penteado-Dias names are dated 2020, the print issue. The 2019 online
    version prints no ZooBank registration, which an electronic-only date would need.
  * Alvarado & Figueroa 2019 print Trieces wascia as "wasnia", and head the Ecuadorian
    material of Colpotrochia feroza "MEXICO". Both are read as the intended name.
  * Curacao is filed under the existing "Netherlands Antilles" region.
  * Lists of countries quoted from the literature are not entered, only new material.

    python3 scripts/ingest_neotropical_batch2026.py --dry-run
    python3 scripts/ingest_neotropical_batch2026.py --apply
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

BODIES = Path(__file__).resolve().parent / "neotropical_papers"
BY = "CC BY 4.0"
DCBU = ("Bzl_scl_ufsc", "Departamento de Ecologia e Biologia Evolutiva, Universidade Federal de São Carlos, "
                        "São Carlos, São Paulo, Brazil.")
SP = "São Paulo"


def src(authors, year, title, journal, volume, pages, doi, licence):
    note = f"{licence}. Ingested by scripts/ingest_neotropical_batch2026.py" if licence else \
        "Added by scripts/ingest_neotropical_batch2026.py for a name it publishes"
    return dict(authors=authors, year=year, title=title, journal=journal, volume=volume, pages=pages,
                doi=doi, notes=note)


SOURCES = {
    "Victorino2023": src("Victorino, B. I.; Penteado-Dias, A. M.; Dias Filho, M. M.", 2023,
        "New species and new records of Ichneumonidae (Hymenoptera) in Southeast Brazil",
        "Brazilian Journal of Biology", "83", "e266746", "10.1590/1519-6984.266746", BY),
    "Lima2023": src("Lima, K. G.; Nascimento, E. S.; Fernandes, D. R. R.", 2023, None,
        "Papéis Avulsos de Zoologia", "63", "e202363009", "10.11606/1807-0205/2023.63.009", BY),
    "Sobczak2019": src("Sobczak, J. F.; Loffredo, A. P. S.; Penteado-Dias, A. M.; Messas, Y. F.; Pádua, D. G.", 2019,
        None, "Brazilian Journal of Biology", "79(1)", "154-157", "10.1590/1519-6984.178889", BY),
    "Fernandes2019": src("Fernandes, D. R. R.; Díaz, F.", 2019, None, "Anais da Academia Brasileira de Ciências",
        "91(2)", "e20180291", "10.1590/0001-3765201920180291", BY),
    "Higa2020": src("Higa, P. T.; Penteado-Dias, A. M.", 2020, None, "Brazilian Journal of Biology", "80(2)",
        "377-385", "10.1590/1519-6984.210438", BY),
    "Alvarado2019": src("Alvarado, M.; Figueroa, L.", 2019, None, "Entomological Communications", "1", "ec01010",
        "10.37486/2675-1305.ec01010", BY),
    "Fernandes2020_coffee": src("Fernandes, D. R. R.; Lara, R. I. R.; Perioto, N. W.", 2020, None,
        "Entomological Communications", "2", "ec02031", "10.37486/2675-1305.ec02031", BY),
    "VillanuevaBonilla2021": src("Villanueva-Bonilla, G. A.; Pádua, D. G.; Sobczak, J. F.", 2021, None,
        "Check List", "17(1)", "159-165", "10.15560/17.1.159", BY),
    "Araujo2022": src("Araujo, R. O.; Alvarado, M.; Fernandes, D. R. R.; Mazariegos, L. A.", 2022, None,
        "Acta Biológica Colombiana", "27(2)", "308-311", "10.15446/abc.v27n2.89666", "CC BY-NC-SA 4.0"),
    "Padua2017": src("Pádua, D. G.; Nunes, J. F.", 2017, None, "Check List", "13(3)", "2152",
        "10.15560/13.3.2152", "CC BY-NC-ND 4.0 (records only, no figures)"),
    "Fernandes2020_caatinga": src("Fernandes, D. R. R.; Antunes, D. S.; Araujo, C. R.; Lara, R. I. R.; Perioto, N. W.",
        2020, None, "EntomoBrasilis", "13", "e0874", "10.12741/ebrasilis.v13.e0874", "CC BY-NC-SA 4.0"),
    # Cited for a name only
    "Higa2024": src("Higa, P. T.; Victorino, B. I.; Dias, M. M.; Penteado-Dias, A. M.", 2024,
        "New species and new records of Clistopyga (Ichneumonidae: Pimplinae) in Brazil",
        "Zootaxa", "5523(3)", "354-362", "10.11646/zootaxa.5523.3.3", None),
    "Alvarado2018_aphanistes": src("Alvarado, M.", 2018,
        "Nocturnal Aphanistes (Hymenoptera: Ichneumonidae: Anomaloninae) in the Neotropical region, "
        "with the description of five new species",
        "Zootaxa", "4369(2)", "221-236", "10.11646/zootaxa.4369.2.4", None),
    "Mazon2016": src("Mazón, M.; Bordera, S.", 2016,
        "Description of the First Species of Trieces (Hymenoptera: Ichneumonidae) with Tyloids in the Male "
        "Antennae and New Records of Neotropical Species",
        "Neotropical Entomology", "45(3)", "280-287", "10.1007/s13744-016-0381-2", None),
}
for _k, _t in {
    "Lima2023": "Creagrura Townes, 1971 and Ptilobaptus Townes, 1971 (Hymenoptera: Ichneumonidae) from Brazilian Amazon: new records and comments about morphological variation",
    "Sobczak2019": "Description of the male of Hymenoepimecis bicolor (Brullé, 1846) (Hymenoptera, Ichneumonidae, Pimplinae)",
    "Fernandes2019": "New records of nocturnal Anomaloninae (Hymenoptera: Ichneumonidae) in South America",
    "Higa2020": "Altitudinal effects on diversity of Pimplinae (Hymenoptera, Ichneumonidae) from Southeast Brazil and description of new species",
    "Alvarado2019": "New country records of the Metopiinae (Hymenoptera: Ichneumonidae) in the Neotropical region",
    "Fernandes2020_coffee": "New records of Ichneumonidae (Hymenoptera: Ichneumonoidea) from a coffee agroecosystem of southeastern Brazil",
    "VillanuevaBonilla2021": "New records of Pimpla Fabricius, 1804 (Hymenoptera, Ichneumonidae, Pimplinae) from Brazilian northeast",
    "Araujo2022": "New records for the Neotropical Anomaloninae (Hymenoptera: Ichneumonidae) in South America",
    "Padua2017": "A checklist of Pimplinae (Hymenoptera, Ichneumonidae) from the Estação Ecológica dos Caetetus in São Paulo state, with new records of Neotheronia Krieger, 1899 from Brazil",
    "Fernandes2020_caatinga": "Hymenoptera fauna, with emphasis on Ichneumonidae from an area of Caatinga in Northeast Brazil",
}.items():
    SOURCES[_k]["title"] = _t

# (genus, epithet) -> dict. od = the source of the original description.
NEW = [
    dict(genus="Clistopyga", epithet="tundisii", author="Penteado-Dias & Victorino", year=2023, od="Victorino2023",
         original_genus="Zonopimpla", moved_by="Higa2024", catalog_no="DCBU 482925", types=True,
         locality="Brazil, São Paulo, São Carlos, Escola Estadual Conde do Pinhal, 21°50'46\"S 47°54'14\"W, 823 m"),
    dict(genus="Acrotaphus", epithet="japi", author="Higa & Penteado-Dias", year=2020, od="Higa2020",
         catalog_no="DCBU 209459", types=True,
         locality="Brazil, São Paulo, Jundiaí, Reserva Biológica da Serra do Japi, 23°13'56\"S 46°56'29\"W, 1190 m"),
    dict(genus="Polysphincta", epithet="jundiai", author="Higa & Penteado-Dias", year=2020, od="Higa2020",
         catalog_no="DCBU 320055", types=True,
         locality="Brazil, São Paulo, Jundiaí, Reserva Biológica da Serra do Japi, 23°14'32\"S 46°56'10\"W, 1082 m"),
    dict(genus="Polysphincta", epithet="soaresi", author="Higa & Penteado-Dias", year=2020, od="Higa2020",
         catalog_no="DCBU 320069", types=True,
         locality="Brazil, São Paulo, Jundiaí, Reserva Biológica da Serra do Japi, 23°13'56\"S 46°56'29\"W, 1190 m"),
    # Described elsewhere, type data not seen
    dict(genus="Aphanistes", epithet="ruthae", author="Alvarado", year=2018, od="Alvarado2018_aphanistes"),
    dict(genus="Trieces", epithet="tyloidalis", author="Mazón & Bordera", year=2016, od="Mazon2016"),
]

BR = lambda *st: {"Brazil": st}
R = {
    "Victorino2023": {"Clistopyga tundisii": BR(SP), "Lissonota pseudeleboea": BR(SP), "Syzeuctus vedoris": BR(SP)},
    "Lima2023": {"Creagrura nigripes": BR("Acre", "Amapá", "Amazonas", "Pará", "Roraima"),
                 "Ptilobaptus cinctus": BR("Amazonas", "Roraima")},
    "Sobczak2019": {"Hymenoepimecis bicolor": BR("Amazonas", SP)},
    "Fernandes2019": {
        "Aphanistes ruthae": {"Venezuela": ("Trujillo", "Portuguesa"), "Peru": ("Cusco", "Pasco")},
        "Castrosion renei": {"Costa Rica": ("Guanacaste",), "Venezuela": ("Lara", "Barinas"),
                             "Brazil": ("Amazonas", "Maranhão")}},
    "Higa2020": {n: BR(SP) for n in (
        "Acrotaphus japi;Polysphincta jundiai;Polysphincta soaresi;Zonopimpla aguilari;Zonopimpla carolinae;"
        "Apechthis zapoteca;Neotheronia charli;Neotheronia cyrusi;Neotheronia hespenheidei;Neotheronia jugaldei;"
        "Neotheronia lineata;Neotheronia lloydi;Neotheronia matamorosi;Neotheronia montezuma;Neotheronia murilloi;"
        "Neotheronia tacubaya;Neotheronia tolteca;Pimpla azteca;Pimpla caerulea;Pimpla croceiventris;Pimpla perssoni;"
        "Pimpla sumichrasti;Xanthopimpla aurita").split(";")},
    "Alvarado2019": {
        "Colpotrochia beluga": {"Panama": ("Colón",)},
        "Colpotrochia diabella": {"Venezuela": ("Aragua", "Mérida")},
        "Colpotrochia feroza": {"Ecuador": ("Esmeraldas", "Sucumbíos")},
        "Colpotrochia texana": {"Ecuador": ("Los Ríos",)},
        "Colpotrochia watanka": {"Ecuador": ("Sucumbíos",), "French Guiana": ()},
        "Cubus validus": {"Peru": ("Cusco", "Madre de Dios", "Loreto")},
        "Exochus krellus": {"Mexico": ("Oaxaca",)},
        "Exochus navitus": {"Ecuador": ("Napo", "Pichincha"), "Honduras": ("El Paraíso", "Francisco Morazán"),
                            "Venezuela": ("Lara",)},
        "Exochus obezus": {"Peru": ("Cusco",)},
        "Exochus ozanus": {"Argentina": ("Salta", "Tucumán")},
        "Exochus pedanticus": {"Panama": ("Chiriquí",)},
        "Exochus pubitus": {"Guatemala": ("Guatemala",)},
        "Exochus ravetus": {"Peru": ("Cusco",)},
        "Exochus spinalis": {"Ecuador": ("Pichincha",)},
        "Exochus vanitus": {"Guatemala": ("Escuintla",), "Nicaragua": ("Carazo",), "Panama": ("Chiriquí",)},
        "Exochus voxanus": {"Guatemala": ("Zacapa",), "Mexico": ("Chiapas",), "Panama": ("Chiriquí",)},
        "Exochus xetus": {"Panama": ("Chiriquí",)},
        "Exochus yorizus": {"Panama": ("Chiriquí",)},
        "Trieces horisme": {"Argentina": ("Buenos Aires", "Tucumán"), "Belize": ("Stann Creek",),
                            "Ecuador": ("Pichincha", "Santo Domingo de los Tsáchilas"),
                            "Mexico": ("Chiapas", "Oaxaca", "San Luis Potosí"), "Panama": ("Panamá",),
                            "Venezuela": ("Aragua",)},
        "Trieces platysoma": {"Suriname": ("Marowijne",)},
        "Trieces riodinis": {"Netherlands Antilles": (), "Ecuador": ("Napo", "Pichincha"),
                             "Mexico": ("Hidalgo", "Veracruz", "Chiapas", "Oaxaca", "Sinaloa"),
                             "Panama": ("Colón",), "St. Vincent": ()},
        "Trieces tuvule": {"Belize": ("Stann Creek",), "Colombia": ("Valle del Cauca",), "Ecuador": ("Pichincha",),
                           "Mexico": ("Nuevo León",)},
        "Trieces tyloidalis": {"Bolivia": ("Beni",)},
        "Trieces wardae": {"Ecuador": ("Sucumbíos",)},
        "Trieces wascia": {"Panama": ("Colón",), "Peru": ("Madre de Dios",)},
        "Trieces zwizarmae": {"Peru": ("Huánuco",)}},
    # Brazil is the type country, as this paper cites it from the original description
    "Mazon2016": {"Trieces tyloidalis": {"Brazil": ()}},
    "Fernandes2020_coffee": {n: BR(SP) for n in (
        "Brachycyrtus cosmetus;Campoletis flavicincta;Microcharops peronatus;Microcharops plaumanni;Eiphosoma dentator;"
        "Eiphosoma laphygmae;Eiphosoma nigrovittatum;Pristomerus spinator;Temelucha hilux;Xiphosomella bonera;"
        "Acerastes pertinax;Lymeon haemorrhoidalis;Mesostenus alvarengae;Messatoporus variegatus;"
        "Pachysomoides stupidus;Polycyrtus albolineatus;Diplazon laetatorius;Diplazon mulleolus;Colpotrochia diabella;"
        "Colpotrochia mexicana;Colpotrochia neblina;Colpotrochia texana;Trieces horisme;Nonnus niger;"
        "Enicospilus flavoscutellatus;Enicospilus flavostigma;Enicospilus flavus;Enicospilus glabratus;"
        "Enicospilus purgatus;Enicospilus trilineatus;Ophiogastrella maculithorax;Ophion flavidus;"
        "Chilocyrtus carinatus;Zaglyptus simonis").split(";")},
    "VillanuevaBonilla2021": {"Pimpla croceiventris": BR("Ceará", "Bahia"),
                              "Pimpla golbachi": BR("Bahia", "Rio Grande do Norte"),
                              "Pimpla sumichrasti": BR("Ceará", "Bahia")},
    "Araujo2022": {
        "Anomalon fuscipes": BR(SP),
        "Anomalon sinuatum": {"Trinidad & Tobago": (), "Peru": ("Tumbes",), "Brazil": (SP,)},
        "Anomalon ugaldei": {"Peru": ("Cusco", "Loreto", "Pasco", "Ucayali")},
        "Aphanistes ruthae": {"Colombia": ("Antioquia",)}, "Habronyx flavus": {"Colombia": ("Antioquia",)},
        "Castrosion renei": {"Peru": ("Tumbes",)}, "Ophiopterus coarctatus": {"Peru": ("Loreto",)}},
    "Padua2017": {n: BR(SP) for n in (
        "Clistopyga jakobii;Dolichomitus moacyri;Flacopimpla sulina;Flacopimpla varelae;Hymenoepimecis bicolor;"
        "Neotheronia charli;Neotheronia cherfasi;Neotheronia lizzae;Neotheronia chiriquensis;Neotheronia lineata;"
        "Neotheronia lloydi;Neotheronia tolteca;Pimpla caerulea;Pimpla croceiventris;Pimpla sumichrasti;"
        "Zaglyptus simonis;Zatypota alborhombarta").split(";")},
    "Fernandes2020_caatinga": {"Cryptophion espinozai": BR("Rio Grande do Norte"),
                               "Labena marginata": BR("Rio Grande do Norte")},
}
NOTES = {("Trieces riodinis", "Netherlands Antilles"): "Curaçao"}


def cite(cur, table, rid, source, role="primary"):
    cur.execute("INSERT OR IGNORE INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                (table, rid, source, role))


def label(key):
    names = [a.split(",")[0] for a in SOURCES[key]["authors"].split(";")]
    names = [n.strip() for n in names]
    who = names[0] if len(names) == 1 else " & ".join(names) if len(names) == 2 else names[0] + " et al."
    return f"{who} {SOURCES[key]['year']}"


def species_id(cur, name, missing_ok=False):
    genus, epithet = name.split()
    rows = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                       "WHERE g.name = ? AND s.epithet = ? AND s.status = 'valid'", (genus, epithet)).fetchall()
    if not rows and missing_ok:
        return None
    if len(rows) != 1:
        sys.exit(f"{name}: {len(rows)} valid species in ichdb, expected one")
    return rows[0][0]


def treatments(key):
    f = BODIES / f"{key}.md"
    if not f.exists():
        return
    for block in re.split(r"^## ", f.read_text(encoding="utf-8"), flags=re.M)[1:]:
        head, body = block.split("\n", 1)
        kind, name, author, pages = [p.strip() for p in head.split("|")]
        yield name, author, pages, body.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    apply = ap.parse_args().apply

    conn = connect()
    cur = conn.cursor()
    cur.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
    # A dry run does every write and rolls back, so it meets the same constraints as the real run.
    ids = {}
    for key, s in SOURCES.items():
        row = cur.execute("SELECT id, citation_key FROM sources WHERE doi = ?", (s["doi"],)).fetchone()
        clash = cur.execute("SELECT doi FROM sources WHERE citation_key = ?", (key,)).fetchone()
        if row:
            ids[key] = row[0]
        elif clash:
            sys.exit(f"citation key {key} is taken by {clash[0]}")
        else:
            row = dict(citation_key=key, **s)
            cur.execute(f"INSERT INTO sources ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                        tuple(row.values()))
            ids[key] = cur.lastrowid
            print(f"source  {key}: {label(key)}. {s['title'][:90]}")

    for sp in NEW:
        name = f"{sp['genus']} {sp['epithet']}"
        od, note = ids[sp["od"]], label(sp["od"])
        sid = species_id(cur, name, missing_ok=True)
        if sid is None:
            gid = cur.execute("SELECT id FROM genera WHERE name = ?", (sp["genus"],)).fetchone()[0]
            row = dict(genus_id=gid, epithet=sp["epithet"], author=sp["author"], year=sp["year"], status="valid",
                       original_genus=sp.get("original_genus"), source_id=od, type_locality=sp.get("locality"),
                       type_institution="DCBU" if sp.get("types") else None, type_catalog_no=sp.get("catalog_no"))
            cur.execute(f"INSERT INTO species ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                        tuple(row.values()))
            sid = cur.lastrowid
            _log_change(cur, "species", sid, "insert", None, {k: v for k, v in row.items() if v is not None}, od,
                        f"species missing from ichdb, {note}")
            print(f"species {name} {sp['author']}, {sp['year']}")
        cite(cur, "species", sid, od, "original_description")
        placements = [(sp.get("original_genus") or sp["genus"], sp["od"])]
        if sp.get("moved_by"):
            placements.append((sp["genus"], sp["moved_by"]))
        for genus, by in placements:
            if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ?",
                               (sid, genus)).fetchone():
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', ?)", (sid, genus, label(by)))
                cite(cur, "species_combinations", cur.lastrowid, ids[by])
        if sp.get("types") and not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?",
                                               (sid,)).fetchone():
            for cat, val, det in (("status", "holotype", None), ("sex", "female", None), ("locality", "Brazil", None),
                                  ("depository",) + DCBU):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, cat, val, det, note))
                cite(cur, "species_type_data", cur.lastrowid, od)

    touched, new_countries, total = set(), [], 0
    # Oldest first, so a record two papers share is credited to the earlier one
    for key, records in sorted(R.items(), key=lambda kv: SOURCES[kv[0]]["year"]):
        added = present = 0
        for name, places in records.items():
            sid = species_id(cur, name)
            touched.add(cur.execute("SELECT sf.name FROM species s JOIN genera g ON g.id = s.genus_id JOIN subfamilies "
                                    "sf ON sf.id = g.subfamily_id WHERE s.id = ?", (sid,)).fetchone()[0])
            for country, subs in places.items():
                for region in (country,) + tuple(f"{country}-{s}" for s in subs):
                    rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()
                    if not rid:
                        sys.exit(f"no region {region!r}: run scripts/add_missing_regions.py --apply first")
                    have = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                                       (sid, rid[0])).fetchone()
                    if have:
                        present += 1
                        continue
                    note = label(key) + (f"; {NOTES[(name, region)]}" if (name, region) in NOTES else "")
                    cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) "
                                "VALUES (?, ?, ?, ?)", (sid, rid[0], ids[key], note))
                    cite(cur, "distributions", cur.lastrowid, ids[key])
                    added += 1
                    if region == country:
                        new_countries.append(f"{name}: {country} ({key})")
        total += added
        print(f"records {key}: {added} added, {present} already in ichdb")

    # A later combination of the same species keeps the printed name in taxon_name_raw.
    moved = {"Zonopimpla tundisii": "Clistopyga tundisii"}
    n = 0
    for key in SOURCES:
        for name, author, pages, body in treatments(key):
            sid = species_id(cur, moved.get(name, name))
            gid = cur.execute("SELECT genus_id FROM species WHERE id = ?", (sid,)).fetchone()[0]
            cur.execute("INSERT OR IGNORE INTO monograph_treatments (taxon_kind, linked_genus_id, linked_species_id, "
                        "taxon_name_raw, author_raw, body_md, source_id, source_page, extractor_model) "
                        "VALUES ('species', ?, ?, ?, ?, ?, ?, ?, 'claude-opus-5-6 (publisher text layer)')",
                        (gid, sid, name, author, body, ids[key], pages))
            n += cur.rowcount
    print(f"treatments: {n} added")
    print("new country records:\n  " + "\n  ".join(new_countries))
    print(f"{total} records; subfamilies: {', '.join(sorted(touched))}")
    if apply:
        conn.commit()
        print("applied")
    else:
        conn.rollback()
        print("dry run, rolled back")


if __name__ == "__main__":
    main()
