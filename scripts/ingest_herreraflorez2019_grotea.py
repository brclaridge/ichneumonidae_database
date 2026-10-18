"""
Complete the four Grotea of Herrera-Flórez & Penteado-Dias 2019 (Zootaxa 4613: 53-70) from Plazi.

The paper is not in Zotero; its treatments are read from Plazi TreatmentBank
(GBIF dataset 9a3cb769-b9a2-436d-98f9-e02647d9956b, CC0). The species were
added by ingest_lima2024_grotea.py from Lima & Kumagai's citations; this gives
them their holotypes, type-locality records and treatments, and adds the
paper's key to the species of Brazil and Suriname.

All four names are attributed in the paper to Herrera-Flórez alone ("Grotea
manausi Herrera-Flórez sp. n."), which is how they are already stored; Plazi's
"Herrera-Flórez & Penteado-Dias" comes from the paper's authorship.

The key uses "G. amazonensis" for manausi; Lima & Kumagai (2024) treat that
name as a nomen nudum. The lead is linked to manausi with a note.

Plazi expands the holotype's "AM" (Amazonas) as "Australian Museum"; it is the
Brazilian state.

    python3 scripts/ingest_herreraflorez2019_grotea.py --dry-run
    python3 scripts/ingest_herreraflorez2019_grotea.py --apply
"""

import argparse
import html
import re
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

SOURCE_KEY = "HerreraFlorez2019_grotea"
SOURCE_NOTES = ("Treatments read from Plazi TreatmentBank (GBIF dataset 9a3cb769-b9a2-436d-98f9-e02647d9956b); "
                "PDF not seen.")
PLAZI = "https://tb.plazi.org/GgServer/xhtml/"
MODEL = "claude-opus-5-5 (Plazi TreatmentBank xhtml, cleaned)"
GENUS = "Grotea"
DCBU = ("Bzl_scl_ufsc", "Departamento de Ecologia e Biologia Evolutiva, Universidade Federal de São Carlos, São "
                        "Carlos, São Paulo, Brazil.")
ZSM = ("Gmn_mcn_zs", "Zoologische Staatssammlung, Münchhausenstrasse 21, D-81247 München, Germany.")

# epithet -> (Plazi treatment, institution, catalog no, type locality, type-data locality, depository, regions)
SPECIES = {
    "goianiense": ("C75187FDFFC2FFB2778EFD76FC42B323", "DCBU", None, "Fazenda Aceiro Jatai, Goiás, Brazil",
                   "Brazil-Goiás", DCBU, ["Brazil", "Brazil-Goiás"]),
    "manausi": ("C75187FDFFC5FFB7778EFF50FC14B450", "DCBU", None, "Reserva KM 41, Manaus, Amazonas, Brazil",
                "Brazil-Amazonas", DCBU, ["Brazil", "Brazil-Amazonas"]),
    "paulista": ("C75187FDFFC0FFB2778EFE5CFBB1B52F", "DCBU", None,
                 "Parque Estadual de Intervales, Base Barra Grande, São Paulo, Brazil", "Brazil-São Paulo", DCBU,
                 ["Brazil", "Brazil-São Paulo"]),
    "surinamese": ("C75187FDFFC5FFB9778EF9BEFCC1B6C3", "ZSM", "ZSM-HYM-25450", "Suriname", "Suriname", ZSM,
                   ["Suriname"]),
}
LABELS = ("Material examined", "Diagnosis", "Description", "Head", "Mesosoma", "Metasoma", "Coloration",
          "Remarks", "Etymology")

KEY_TITLE = "Key to the species of Grotea occurring in Brazil and Suriname"
KEY_NOTES = ("Lead 3 uses G. amazonensis, a nomen nudum for G. manausi (Lima & Kumagai 2024); it is linked to "
             "manausi. Figure numbers refer to the paper.")
KEY = [  # (couplet, label, text, next, taxon, epithet)
    (1, "1", "Propodeum with anterior transverse carina forming a smooth arc (Fig. 22)", 2, None, None),
    (101, "-", "Propodeum with anterior transverse carina centrally indented", 4, None, None),
    (2, "2", "Gena with ventroposterior angle modified to form a conspicuous tooth or process (Fig. 7)",
     None, "G. surinamese Herrera-Flórez sp. n.", "surinamese"),
    (201, "-", "Gena with ventroposterior angle modified to form an inconspicuous tooth or process", 3, None, None),
    (3, "3", "Metasoma with tergite I slightly longer than mesosoma; fore wing hyaline with a distal brownish spot "
             "(Fig. 6)", None, "G. amazonensis Herrera-Flórez sp. n. [= G. manausi; nomen nudum]", "manausi"),
    (301, "-", "Metasoma with tergite I slightly shorter than mesosoma; fore wing hyaline lacking distal brownish spot "
               "(Figs 22 & 23)", None, "G. perplexa Slobodchikoff 1970", "perplexa"),
    (4, "4", "Gena with ventroposterior angle modified to form a sharp tooth (Fig. 1)",
     None, "G. goianiense Herrera-Flórez sp. n.", "goianiense"),
    (401, "-", "Gena with ventroposterior angle modified into a spatulate, ellipsoid lobe (Figs 4 & 11)", 5, None, None),
    (5, "5", "Head in dorsal view with gena flat, not concave; a mostly reddish and black species (Fig. 2)",
     None, "G. paulista Herrera-Flórez sp. n.", "paulista"),
    (501, "-", "Head in dorsal view with gena slightly concave; a mostly yellow species (Figs 11–18)",
     None, "G. delicator (Thunberg 1822)", "delicator"),
]


def fetch(uuid):
    req = Request(PLAZI + uuid, headers={"User-Agent": "IoNA/1.0 (ichsofna.org; taxonomic research)"})
    with urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def plazi_text(page):
    """The treatment body of a Plazi xhtml page as plain text."""
    t = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", page)
    t = re.sub(r"<br\s*/?>|</p>|</div>|</h\d>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", t))
    start = t.find(" Treatment ")
    end = re.search(r"\n ?(?:References|Figures) ?\n", t[start:])
    return t[start:start + end.start()] if end else t[start:]


def to_markdown(text):
    """Join Plazi's fragmented lines, drop its link labels, one paragraph per label."""
    t = re.sub(r"View (?:FIGURES?|in CoL|at ENA)[^\n]*", " ", text)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^Treatment .*?sp\. n\.\.? (?:\([^)]*\))? ?", "", t)   # heading and figure list
    t = re.sub(r"\( ", "(", t)
    t = re.sub(r" \)", ")", t)
    t = re.sub(r" ([,.;:])", r"\1", t)
    labels = "|".join(sorted(LABELS, key=len, reverse=True))
    t = re.sub(rf" (?=(?:{labels})(?: \([^)]*\))?[.:])", "\n\n", t)
    t = re.sub(rf"^((?:{labels})(?: \([^)]*\))?[.:])", r"**\1**", t, flags=re.M)
    return t.strip() + "\n"


def cite(cur, table, record_id, src, role="primary"):
    if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ? "
                       "AND role = ?", (table, record_id, src, role)).fetchone():
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=sorted(SPECIES), help="print one cleaned treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(to_markdown(plazi_text(fetch(SPECIES[args.show][0]))))
        return

    conn = connect()
    cur = conn.cursor()
    try:
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        src, notes = cur.execute("SELECT id, notes FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()
        if notes != SOURCE_NOTES:
            print(f"  source {SOURCE_KEY}: notes -> read from Plazi")
            if args.apply:
                cur.execute("UPDATE sources SET notes = ? WHERE id = ?", (SOURCE_NOTES, src))
                _log_change(cur, "sources", src, "update", {"notes": notes}, {"notes": SOURCE_NOTES}, src, None)

        for epithet, (uuid, inst, catalog, locality, td_locality, depository, regions) in SPECIES.items():
            sid, old_loc = cur.execute("SELECT id, type_locality FROM species WHERE genus_id = ? AND epithet = ?",
                                       (genus_id, epithet)).fetchone()
            if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, sid)).fetchone():
                continue
            page = fetch(uuid)
            time.sleep(0.5)
            body = to_markdown(plazi_text(page))
            print(f"  {epithet} ({sid}): holotype ♀ {inst}{' ' + catalog if catalog else ''}, {locality}")
            print(f"    regions {', '.join(regions)}; treatment {len(body)} chars")
            if not args.apply:
                continue
            cur.execute("UPDATE species SET type_institution = ?, type_catalog_no = ?, type_locality = ?, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = ?", (inst, catalog, locality, sid))
            _log_change(cur, "species", sid, "update", {"type_locality": old_loc},
                        {"type_institution": inst, "type_catalog_no": catalog, "type_locality": locality}, src,
                        "holotype data from the Plazi treatment")
            for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                            ("locality", td_locality, None), ("depository",) + depository):
                cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                            "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Herrera-Flórez & "
                                                                                     "Penteado-Dias 2019"))
                cite(cur, "species_type_data", cur.lastrowid, src)
            for name in regions:
                rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
                if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                                   (sid, rid)).fetchone():
                    cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                                (sid, rid, src))
                    cite(cur, "distributions", cur.lastrowid, src)
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES ('species', ?, ?, ?, 'Herrera-Flórez sp. n.', ?, ?, NULL, ?, ?)""",
                        (genus_id, sid, f"{GENUS} {epithet}", body, src, plazi_text(page), MODEL))

        if not cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?",
                           (src, KEY_TITLE)).fetchone():
            print(f"  add key '{KEY_TITLE}' ({len(KEY)} leads)")
            if args.apply:
                cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                                scope_region, num_couplets, notes)
                               VALUES (?, ?, 'species', 'genus', ?, 'Brazil and Suriname', ?, ?)""",
                            (src, KEY_TITLE, genus_id, len(KEY) // 2, KEY_NOTES))
                key_id = cur.lastrowid
                for order, (number, label, text, nxt, taxon, epithet) in enumerate(KEY):
                    sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?",
                                      (genus_id, epithet)).fetchone() if epithet else None
                    cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text,
                                                             result_type, result_couplet, result_taxon_name,
                                                             result_species_id, sort_order)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                                 sid[0] if sid else None, order))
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
