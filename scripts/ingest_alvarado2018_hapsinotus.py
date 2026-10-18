"""
Ingest Alvarado, Bordera, Rodríguez-Berrío & Figueroa 2018, revision of Hapsinotus (Can. Entomol. 150: 716-801).

Read from the PDF in Zotero (item YXQUXRM9).

The 31 new species and the source were in only as ZooBank stubs: no type data,
records, treatments or citations, and the source had one author, no volume or
pages, and the pub LSID in its doi field. This completes the source, gives
each new species its holotype (all female) with type data, combination and
records, adds the new records for the 14 older species, all 45 species
treatments, and the key to females.

Records are each species' countries (Table 2 and the distribution statements)
plus the states/departments printed on the labels in the material examined.
Localities whose labels name no state (Marcapata, Quincemil, Avispas, Coca,
Abitagua, Sto. Domingo, Serra da Bocaina) count for the country only. The
Bolivian and Costa Rican subdivisions come from scripts/add_missing_regions.py
(run it first). "Guanabara" (H. mariannae) is the former state now part of Rio de
Janeiro; "Prov. Punta" is read as Puntarenas.

Depositories: USUC (Utah State University, Logan) reuses Usa_lgn_emus; NBCN
(Naturalis) reuses Ntl_ldn_nnm; MEKRB reuses Pru_lma_mekrbq.

Kept as published: the paper spells the type species both "atripleurum" and
"atripleuron" (ichdb has atripleurum); H. surinen's "Material examined" runs on
from its etymology, given its own paragraph here.

    python3 scripts/ingest_alvarado2018_hapsinotus.py --dry-run
    python3 scripts/ingest_alvarado2018_hapsinotus.py --apply
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change
import pdf_treatments

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/P9LW2Z9G")
FIRST_PAGE = 716
COLUMNS = 252
SOURCE_ID = 70
SOURCE = dict(authors="Alvarado, Mabel; Bordera, Santiago; Rodríguez-Berrío, Alexander; Figueroa, Luis",
              journal="The Canadian Entomologist", volume="150(6)", pages="716-801", doi="10.4039/tce.2018.42",
              zotero_key="YXQUXRM9")
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
GENUS = "Hapsinotus"

DEPOSITORIES = {
    "MUSM": ("Pru_lma_usm", "The Natural History Museum, University of San Marcos, Lima, Peru."),
    "USUC": ("Usa_lgn_emus", "Entomology Museum, Utah State University, Logan, Utah, USA."),
    "NHML": ("Ukd_ldn_nhm", "The Natural History Museum, Department of Entomology, Cromwell Road, London, England, "
                            "SW7 5BD, United Kingdom."),
    "CNC": ("Cnd_otw_cnc", "Canadian National Collections, Agriculture & Agri-Food Canada, Ottawa, Ontario, K1A 0C6, "
                           "Canada."),
    "NBCN": ("Ntl_ldn_nnm", "Nationaal Natuurhistorisch Museum, Postbus 9517, NL-2300 RA Leiden, The Netherlands."),
    "MEKRB": ("Pru_lma_mekrbq", "Museo de Entomologia Klaus Raven Buller, Av. La Molina, Lima, Peru."),
}

# epithet: (depository, type locality, type-locality region, records)
NEW = {
    "amallulla": ("MUSM", "Timpia, Rio Shiguaniro, La Convención, Cusco, Peru", "Peru-Cusco",
                  ["Peru", "Peru-Cusco", "Peru-Madre de Dios"]),
    "amaquella": ("MUSM", "Reserva Comunal Amarakaeri, Madre de Dios, Peru", "Peru-Madre de Dios",
                  ["Peru", "Peru-Madre de Dios"]),
    "amarakaeri": ("USUC", "Quincemil, near Marcapata, Peru", "Peru", ["Peru"]),
    "amasua": ("MUSM", "Reserva Comunal Matsigenga, La Convención, Cusco, Peru", "Peru-Cusco",
               ["Peru", "Peru-Cusco", "French Guiana"]),
    "amazonensis": ("USUC", "Amazonas, Brazil", "Brazil-Amazonas", ["Brazil", "Brazil-Amazonas"]),
    "bicolor": ("NHML", "Boquerón Abad, Loreto, Peru", "Peru-Loreto",
                ["Peru", "Peru-Loreto", "Ecuador", "Ecuador-Napo"]),
    "brevis": ("USUC", "Cristal Mayu, Cochabamba, Bolivia", "Bolivia-Cochabamba", ["Bolivia", "Bolivia-Cochabamba"]),
    "chiquita": ("CNC", "Sacha Lodge, Rio Napo, Sucumbios, Ecuador", "Ecuador-Sucumbíos",
                 ["Ecuador", "Ecuador-Sucumbíos"]),
    "ete": ("MUSM", "CCNN Shaim, Bagua, Amazonas, Peru", "Peru-Amazonas", ["Peru", "Peru-Amazonas"]),
    "guntheri": ("MUSM", "Explorer's Inn, Tambopata, Madre de Dios, Peru", "Peru-Madre de Dios",
                 ["Peru", "Peru-Madre de Dios", "Peru-Cusco"]),
    "huaorani": ("NHML", "Nueva Rocafuerte, Orellana, Ecuador", "Ecuador-Orellana", ["Ecuador", "Ecuador-Orellana"]),
    "killa": ("MUSM", "Explorer's Inn, Tambopata, Madre de Dios, Peru", "Peru-Madre de Dios",
              ["Peru", "Peru-Madre de Dios", "Peru-Cusco", "Peru-Ucayali", "Peru-Loreto", "Peru-Junín"]),
    "mariannae": ("USUC", "Floresta de Tijuca, Guanabara, Brazil", "Brazil-Rio de Janeiro",
                  ["Brazil", "Brazil-Rio de Janeiro", "Brazil-Espírito Santo"]),
    "mashco": ("MEKRB", "Fundo Génova, La Merced, Junín, Peru", "Peru-Junín",
               ["Peru", "Peru-Junín", "Brazil", "Brazil-Pará", "Brazil-Mato Grosso"]),
    "petirrojo": ("USUC", "Baeza, Napo, Ecuador", "Ecuador-Napo", ["Ecuador", "Ecuador-Napo"]),
    "pittieri": ("USUC", "Rancho Grande, Aragua, Venezuela", "Venezuela-Aragua", ["Venezuela", "Venezuela-Aragua"]),
    "plaumanni": ("NHML", "Nova Teutonia, Brazil", "Brazil-Santa Catarina", ["Brazil", "Brazil-Santa Catarina"]),
    "prolixus": ("USUC", "Tucuco, Zulia, Venezuela", "Venezuela-Zulia", ["Venezuela", "Venezuela-Zulia"]),
    "secoya": ("CNC", "Sacha Lodge, Rio Napo, Sucumbios, Ecuador", "Ecuador-Sucumbíos",
               ["Ecuador", "Ecuador-Sucumbíos"]),
    "shushufindi": ("CNC", "Sacha Lodge, Rio Napo, Sucumbios, Ecuador", "Ecuador-Sucumbíos",
                    ["Ecuador", "Ecuador-Sucumbíos"]),
    "sofiae": ("USUC", "Sto. Domingo, Ecuador", "Ecuador", ["Ecuador"]),
    "surinen": ("NBCN", "Resort Leiding, Paramaribo, Suriname", "Suriname", ["Suriname", "French Guiana"]),
    "taino": ("CNC", "Lalaja Trace, 19 km N Arima, Trinidad", "Trinidad & Tobago", ["Trinidad & Tobago"]),
    "tupi": ("USUC", "Itaum, Mato Grosso, Brazil", "Brazil-Mato Grosso", ["Brazil", "Brazil-Mato Grosso"]),
    "yana": ("MUSM", "SN Pampa Hermosa, Chanchamayo, Junín, Peru", "Peru-Junín", ["Peru", "Peru-Junín", "Peru-Pasco"]),
    "yumbo": ("NHML", "Mindo, Pichincha, Ecuador", "Ecuador-Pichincha", ["Ecuador", "Ecuador-Pichincha"]),
    "kentori": ("MUSM", "C.I. Wayquecha, Cusco, Peru", "Peru-Cusco", ["Peru", "Peru-Cusco"]),
    "lamasi": ("MUSM", "SN Pampa Hermosa, Chanchamayo, Junín, Peru", "Peru-Junín", ["Peru", "Peru-Junín"]),
    "micheneri": ("MUSM", "Qosñipata valley, Cusco, Peru", "Peru-Cusco", ["Peru", "Peru-Cusco"]),
    "puka": ("MUSM", "Qosñipata valley, Cusco, Peru", "Peru-Cusco", ["Peru", "Peru-Cusco"]),
    "vilcai": ("MUSM", "C.I. Wayquecha, Cusco, Peru", "Peru-Cusco", ["Peru", "Peru-Cusco"]),
}
OLD = {
    "albomaculatus": ["Costa Rica", "Costa Rica-Puntarenas"],
    "atripleurum": ["Peru", "Peru-Ucayali", "Peru-Cusco", "Brazil", "Brazil-Amazonas", "Ecuador", "Ecuador-Sucumbíos",
                    "Ecuador-Napo"],
    "brevicaudus": ["Costa Rica", "Costa Rica-Limón"],
    "carinatus": ["Costa Rica", "Costa Rica-Limón", "Costa Rica-Heredia"],
    "convexus": ["Costa Rica", "Costa Rica-Limón"],
    "granulatus": ["Costa Rica", "Costa Rica-San José"],
    "morenus": ["Costa Rica", "Costa Rica-Puntarenas", "Panama", "Panama-Chiriquí"],
    "nigrogena": ["Costa Rica", "Costa Rica-Guanacaste", "Ecuador"],
    "notaulator": ["Costa Rica", "Costa Rica-Limón", "Panama", "Panama-Chiriquí"],
    "parvatus": ["Costa Rica", "Costa Rica-Puntarenas", "Mexico", "Mexico-Veracruz"],
    "planifascies": ["Costa Rica", "Costa Rica-Puntarenas"],
    "scutellatus": ["Costa Rica", "Costa Rica-Puntarenas"],
    "singulatus": ["Costa Rica"],
    "transversus": ["Costa Rica", "Costa Rica-Limón", "Brazil", "Brazil-Espírito Santo", "Peru", "Peru-Loreto"],
}

RUNNING_HEAD = (r"^© 2018 Entomological Society of Canada$|^Downloaded from https://www\.cambridge\.org"
                r"|^https://www\.cambridge\.org/core/terms|^Can\. Entomol\. Vol\. 00, 2018$|^Alvarado et al\.$"
                r"|^\d{1,3}$")
LABELS = ("Diagnosis", "Description", "Male", "Distribution", "Etymology", "Material examined", "Remarks", "Comments")
# the second line of a two-line heading, ZooBank act and figure list under each heading
LEAD = (r"^(and Gauld, 2002|new species|species|(and )?Rodríguez-Berrío, new species|http://zoobank\.org"
        r"|[0-9A-F-]+$|Figures? \d)")
CAPTION = r"Fig\. \d+\."
SKIP = ((r"^Table 2\. Hierarchical", r"^H\. vilcai Alvarado, new species$"),)
END_MARKERS = ["The Hapsinotus convexus species group", "The Hapsinotus granulatus species group", "Acknowledgements"]
FIXES = {"ﬁ": "fi", "ﬂ": "fl", "UgaldeGómez": "Ugalde-Gómez",
         "1.3 times Peru as long": "1.3 times as long",     # stray cell of Table 2
         "noun in apposition. Material examined.": "noun in apposition.\n\n**Material examined.**"}

KEY_TITLE = "Key to species of Hapsinotus (females)"


def fix(text):
    for wrong, right in FIXES.items():
        text = text.replace(wrong, right)
    return text


def headings(lines):
    """First line of each species heading, in page order (the headings wrap onto a second line)."""
    hs = [l.strip() for l in lines if re.match(r"^Hapsinotus [a-zﬁ]+ (Ugalde|Alvarado|Townes, 1970$)", l.strip())]
    return list(dict.fromkeys(hs))


def treatments():
    """{epithet: (author as printed, markdown, pages)}"""
    lines = pdf_treatments.pdf_text(PDF, columns=COLUMNS).splitlines()
    hs = headings(lines)
    secs = pdf_treatments.sections(PDF, hs + END_MARKERS, RUNNING_HEAD, LABELS, lead=LEAD, strict=True,
                                   caption=CAPTION, skip=SKIP, columns=COLUMNS)
    flow = pdf_treatments.pdf_text(PDF)
    page = {}
    for h in hs + END_MARKERS[-1:]:
        i = re.search(rf"\n{re.escape(h)} *\n", flow).start()
        page[h] = FIRST_PAGE + flow[:i].count("\f")
    out = {}
    for h, nxt in zip(hs, hs[1:] + END_MARKERS[-1:]):
        body = secs[h]
        paras = body.split("\n\n")
        if not paras[0].startswith("**"):
            paras.pop(0)   # heading's second line and leftover act/figures
        author = re.match(r"^Hapsinotus [a-zﬁ]+ (.*)$", h).group(1)
        if not h.endswith(("species", "1970")):
            author += " " + lines[[l.strip() for l in lines].index(h) + 1].strip()
        epithet = fix(h.split()[1])
        pages = f"{page[h]}-{page[nxt]}" if page[nxt] > page[h] else str(page[h])
        out[epithet] = (fix(author), fix("\n\n".join(paras)), pages)
    return out


def key():
    """[(couplet, label, text, next, taxon, epithet)] from the full-width key."""
    text = fix(pdf_treatments.restore_hyphens(pdf_treatments.pdf_text(PDF), pdf_treatments.pdf_text(PDF, layout=True)))
    lines = text.splitlines()
    a = lines.index(KEY_TITLE) + 1
    b = lines.index("The Hapsinotus atripleurum species group")
    leads = []
    for l in lines[a:b]:
        s = l.strip()
        if not s or re.search(RUNNING_HEAD, s):
            continue
        m = re.match(r"^(\d+)\.(?:\s+|$)(.*)$", s) or re.match(r"^(—)\.\s*(.*)$", s)
        if m:
            leads.append([m.group(1), m.group(2)])
        elif leads[-1][1] and leads[-1][1][-1] in "-–":
            leads[-1][1] += s
        else:
            leads[-1][1] = (leads[-1][1] + " " + s).strip()
    out, n = [], 0
    for label, t in leads:
        body, res = re.match(r"^(.*?)\s*\.{2,}[.\s]*(\S.*)$", t).groups()
        if label != "—":
            n = int(label)
        number = n if label != "—" else n * 100 + 1
        if res.isdigit():
            out.append((number, label, body, int(res), None, None))
        else:
            out.append((number, label, body, None, res, re.match(r"H\. ([a-z]+)", res).group(1)))
    return out


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", action="store_true", help="print the treatments and key and exit")
    args = ap.parse_args()

    if args.show:
        for epithet, (author, body, pages) in treatments().items():
            print(f"===== {GENUS} {epithet} {author} (pp. {pages})\n{body}")
        for row in key():
            print(row)
        return

    conn = connect()
    cur = conn.cursor()
    src = SOURCE_ID
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        old = dict(zip(SOURCE, cur.execute(f"SELECT {', '.join(SOURCE)} FROM sources WHERE id = ?", (src,)).fetchone()))
        if old != SOURCE:
            print(f"  complete source {src}: {', '.join(k for k in SOURCE if old[k] != SOURCE[k])}")
            if args.apply:
                cur.execute(f"UPDATE sources SET {', '.join(f'{k} = :{k}' for k in SOURCE)} WHERE id = {src}", SOURCE)
                _log_change(cur, "sources", src, "update", old, SOURCE, src,
                            "ZooBank stub completed from the PDF in Zotero (pub LSID kept in notes)")
        species = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                  (genus_id, e)).fetchone()[0] for e in list(NEW) + list(OLD)}

        added = 0
        for epithet, (dep, locality, region, _) in NEW.items():
            sid = species[epithet]
            if cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
                continue
            added += 1
            if args.apply:
                new = {"type_institution": dep, "type_locality": locality}
                cur.execute("UPDATE species SET type_institution = ?, type_locality = ? WHERE id = ?",
                            (dep, locality, sid))
                _log_change(cur, "species", sid, "update", {"type_institution": None, "type_locality": None}, new,
                            src, "type data from the original description")
                cite(cur, "species", sid, src, OD_ROLE)
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", region, None), ("depository",) + DEPOSITORIES[dep]):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Alvarado et al. 2018"))
                    cite(cur, "species_type_data", cur.lastrowid, src)
                if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
                    cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                                "VALUES (?, ?, '', 'current combination')", (sid, GENUS))
                    cite(cur, "species_combinations", cur.lastrowid, src)
        if added:
            print(f"  type data, citation and combination for {added} new species")
        for epithet, (_, _, region, _) in NEW.items():
            row = cur.execute("SELECT id, value FROM species_type_data WHERE species_id = ? AND category = 'locality'",
                              (species[epithet],)).fetchone()
            if row and row[1] != region:
                print(f"  H. {epithet} type locality region {row[1]} -> {region}")
                if args.apply:
                    cur.execute("UPDATE species_type_data SET value = ? WHERE id = ?", (region, row[0]))
                    _log_change(cur, "species_type_data", row[0], "update", {"value": row[1]}, {"value": region},
                                src, "subdivision now in regions")

        counts = {"add": 0, "cite": 0}
        for epithet, regions in [(e, v[3]) for e, v in NEW.items()] + list(OLD.items()):
            for name in dict.fromkeys(regions):
                rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
                row = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                                  (species[epithet], rid)).fetchone()
                if row and cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' "
                                       "AND record_id = ? AND source_id = ?", (row[0], src)).fetchone():
                    continue
                counts["cite" if row else "add"] += 1
                if not row and epithet in OLD:
                    print(f"  add H. {epithet} {name}")
                if args.apply:
                    if not row:
                        cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                                    (species[epithet], rid, src))
                    cite(cur, "distributions", row[0] if row else cur.lastrowid, src)
        if any(counts.values()):
            print(f"  records: {counts['add']} added, {counts['cite']} existing cited")

        done = {r[0] for r in cur.execute("SELECT linked_species_id FROM monograph_treatments WHERE source_id = ?",
                                          (src,))}
        if set(species.values()) - done:
            ts = treatments()
            raw = pdf_treatments.pdf_text(PDF, layout=True)
            todo = [e for e in ts if species[e] not in done]
            print(f"  {len(todo)} species treatments, {sum(len(ts[e][1]) for e in todo)} chars")
            if args.apply:
                for e in todo:
                    author, body, pages = ts[e]
                    cur.execute("""INSERT INTO monograph_treatments
                                       (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw,
                                        body_md, source_id, source_page, raw_ocr, extractor_model)
                                   VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (genus_id, species[e], f"{GENUS} {e}", author, body, src, pages, raw, MODEL))

        if not cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ?", (src,)).fetchone():
            leads = key()
            print(f"  add key ({len(leads)} leads)")
            if args.apply:
                cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                                scope_region, num_couplets, notes)
                               VALUES (?, ?, 'species', 'genus', ?, 'Neotropical', ?, ?)""",
                            (src, KEY_TITLE, genus_id, sum(1 for l in leads if l[1] != "—"),
                             "Females only. Figure numbers refer to the paper."))
                key_id = cur.lastrowid
                for order, (number, label, text, nxt, taxon, epithet) in enumerate(leads):
                    cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text,
                                                             result_type, result_couplet, result_taxon_name,
                                                             result_species_id, sort_order)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                                 species[epithet] if epithet else None, order))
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
