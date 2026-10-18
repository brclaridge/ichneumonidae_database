"""
Ingest Pook, Sharkey & Wahl 2016, Key to the species of Megarhyssa in America north of Mexico (Dtsch. Entomol. Z. 63: 137-148).

Read from the PDF in Zotero (item ZIR2DKUA); the paper is CC BY 4.0.

The species, their records and hosts were already in, as were the 8 Pensoft
figures and four partial Pensoft treatments. This adds full genus and species
treatments and the female and male keys, deletes the partial Pensoft
treatments (one treatment per taxon) and the scraper's copies of the two keys
(same couplets, but with "A."/"B." prefixes and the macrurus leads unlinked),
and links Figs 5-6 to the species: they
were attached to the genus only, because the paper spells the species
"macrurus" and ichdb has "macrura".

The paper argues macrurus is a noun and keeps that spelling; ichdb keeps
macrura, so the treatment and key text say macrurus and are linked to macrura.

Kept as published: "(Linneaus)"; the female key separates nortoni by spots on
tergites 4-6 where its diagnosis puts them on tergites 3-5; "Merill" for
Merrill in the methods.

    python3 scripts/ingest_pook2016_megarhyssa.py --dry-run
    python3 scripts/ingest_pook2016_megarhyssa.py --apply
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

PDF = Path("/home/brandon/Zotero_2022-09-25/storage/A2LBM47I")
SOURCE_KEY = "Pook2016"
MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
GENUS = "Megarhyssa"
EPITHETS = {"atrata": "atrata", "greenei": "greenei", "macrurus": "macrura", "nortoni": "nortoni"}  # paper -> ichdb

GENUS_HEADING = "Megarhyssa Ashmead, 1900"
SPECIES_HEADINGS = {  # paper epithet -> (heading, author_raw, pages)
    "atrata": ("Megarhyssa atrata (Fabricius)", "(Fabricius)", "140-141"),
    "greenei": ("Megarhyssa greenei Viereck, 1911", "Viereck, 1911", "141-143"),
    "macrurus": ("Megarhyssa macrurus (Linnaeus, 1771)", "(Linnaeus, 1771)", "143-145"),
    "nortoni": ("Megarhyssa nortoni (Cresson, 1864)", "(Cresson, 1864)", "145-147"),
}
HEADINGS = [GENUS_HEADING] + [h for h, _, _ in SPECIES_HEADINGS.values()] + ["Acknowledgements"]
RUNNING_HEAD = (r"^dez\.pensoft\.net$|^Victoria G\. Pook et al\.: Key to the species of Megarhyssa$|"
                r"^Dtsch\. Entomol\. Z\. 63 \(1\) 2016, 137–148$|^\d{3}$")
LABELS = ("Geographic range", "Hosts", "Distinguishing characters", "Diagnosis", "Note", "Male")
# Nomenclature lines (and the subspecies headings among them) open their own paragraphs.
NOMENCLATURE = (r"^(Megarhyssa|Ichneumon|Rhyssa|Thalessa\??) [a-z]+( [a-z]+)? [A-Z(].*(\d{4}[.;]|nudum)|"
                r"^There are (two|three) subspecies:$|^Megarhyssa (macrurus|nortoni) [a-z]+ \(?[A-Z][a-z]+\)?\.?$")
NOT_NOMENCLATURE = ("Ichneumon histrio Christ, 1791.",)   # ends the sentence before it
FIXES = {"Pan-­ Pacific": "Pan-Pacific", "me-sosoma": "mesosoma"}

KEYS = [  # (title, leads: (couplet, label, text, next, taxon, paper epithet))
    ("Key to species of Megarhyssa in America north of Mexico: females", [
        (1, "1", "Metasoma melanic (blackish-brown) and lacking yellow markings; ovipositor sheath about 3.7 times as "
                 "long as fore wing", None, "M. atrata (Fabricius)", "atrata"),
        (101, "–", "Metasoma ranging from brown to reddish-brown with conspicuous bright yellow markings; ovipositor "
                   "sheath 1.8 to 3 times as long as fore wing", 2, None, None),
        (2, "2", "Well-defined, yellow, roundish spot on each of tergites 4-6", None, "M. nortoni (Cresson)", "nortoni"),
        (201, "–", "Angled yellow bands on each of tergites 4-6", 3, None, None),
        (3, "3", "Vertical black stripe on face below each antennal socket; ovipositor sheath about 3 times as long as "
                 "fore wing", None, "M. macrurus (Linnaeus)", "macrurus"),
        (301, "–", "Vertical stripes on face absent; ovipositor sheath about 1.8 times as long as fore wing", None,
         "M. greenei Viereck", "greenei"),
    ]),
    ("Key to species of Megarhyssa in America north of Mexico: males", [
        (1, "1", "Fore wing marked with brown patch at base of cell 2R1", None, "M. macrurus (Linnaeus)", "macrurus"),
        (101, "–", "Fore wing lacking brown patch at base of cell 2R1", 2, None, None),
        (2, "2", "Mesopleuron blackish brown with yellow spot below wing insertion, no additional yellow markings",
         None, "M. nortoni (Cresson)", "nortoni"),
        (201, "–", "Mesopleuron ranging from blackish brown to reddish-brown, yellow spot below wing insertion and "
                   "additional yellow markings", 3, None, None),
        (3, "3", "Mesosoma color reddish-brown and yellow", None, "M. greenei Viereck", "greenei"),
        (301, "–", "Mesosoma color blackish-brown and yellow", None, "M. atrata (Fabricius)", "atrata"),
    ]),
]
KEY_NOTES = "The paper spells macrura as macrurus; its leads are linked to M. macrura."


def treatments():
    layout = pdf_treatments.pdf_text(PDF, layout=True)
    lines = pdf_treatments.restore_hyphens(pdf_treatments.pdf_text(PDF), layout).splitlines()
    bare = tuple(sorted({l.strip() for l in lines if re.match(NOMENCLATURE, l.strip())} - set(NOT_NOMENCLATURE)))
    found = pdf_treatments.sections(PDF, HEADINGS, RUNNING_HEAD, LABELS, lead=r"^Figs? \d", strict=True, bare=bare,
                                    caption=r"Figure \d+\.")
    for heading, body in found.items():
        for wrong, right in FIXES.items():
            body = body.replace(wrong, right)
        found[heading] = body
    return found


def add_treatments(cur, genus_id, ids, src, apply):
    found = treatments()
    entries = [(None, GENUS, "Ashmead, 1900", found[GENUS_HEADING], "140")]
    entries += [(ids[e], f"{GENUS} {EPITHETS[e]}", author, found[h], pp) for e, (h, author, pp) in
                SPECIES_HEADINGS.items()]
    for sid, name, author, body, pp in entries:
        kind = "species" if sid else "genus"
        if cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                       "AND taxon_name_raw = ?", (src, kind, name)).fetchone():
            continue
        print(f"  {kind} treatment {name}: {len(body)} chars, pp. {pp}")
        if apply:
            cur.execute("""INSERT INTO monograph_treatments
                               (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                source_id, source_page, raw_ocr, extractor_model)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (kind, genus_id, sid, name, author, body, src, pp, pdf_treatments.pdf_text(PDF, layout=True),
                         MODEL))


def add_keys(cur, genus_id, ids, src, apply):
    for title, leads in KEYS:
        if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, title)).fetchone():
            continue
        print(f"  add key '{title}' ({len(leads)} leads)")
        if not apply:
            continue
        cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                        scope_region, num_couplets, notes)
                       VALUES (?, ?, 'species', 'genus', ?, 'America north of Mexico', ?, ?)""",
                    (src, title, genus_id, len(leads) // 2, KEY_NOTES))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, taxon, epithet) in enumerate(leads):
            cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                     result_couplet, result_taxon_name, result_species_id, sort_order)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key_id, number, label, text, "taxon" if taxon else "couplet", nxt, taxon,
                         ids.get(epithet), order))


def link_figures(cur, ids, src, apply):
    rows = cur.execute("""SELECT f.id, f.figure_label FROM pensoft_figures f JOIN pensoft_articles a
                              ON a.id = f.pensoft_article_id
                          WHERE a.source_id = ? AND f.linked_species_id IS NULL AND f.caption LIKE '%macrurus%'""",
                       (src,)).fetchall()
    for fig_id, label in rows:
        print(f"  {label} -> M. macrura")
        if apply:
            cur.execute("UPDATE pensoft_figures SET linked_species_id = ? WHERE id = ?", (ids["macrurus"], fig_id))
            _log_change(cur, "pensoft_figures", fig_id, "update", {"linked_species_id": None},
                        {"linked_species_id": ids["macrurus"]}, src, "caption says macrurus; ichdb has macrura")


def drop_pensoft_treatments(cur, src, apply):
    """The scraper's partial treatments duplicate the full ones; keep only the full ones."""
    rows = cur.execute("""SELECT pt.id, pt.genus_name, pt.species_epithet FROM pensoft_treatments pt
                          JOIN pensoft_articles pa ON pa.id = pt.pensoft_article_id
                          WHERE pa.source_id = ?""", (src,)).fetchall()
    if rows:
        print(f"  delete {len(rows)} partial Pensoft treatments")
    if not apply:
        return
    for row_id, genus, epithet in rows:
        cur.execute("DELETE FROM pensoft_treatments WHERE id = ?", (row_id,))
        _log_change(cur, "pensoft_treatments", row_id, "delete", {"taxon": f"{genus} {epithet or ''}".strip()},
                    None, src, "partial; superseded by the full monograph treatment")


def drop_scraper_keys(cur, src, apply):
    """The Pensoft scraper's copies of the keys, superseded by the ones added here."""
    rows = cur.execute("SELECT id, title FROM identification_keys WHERE source_id = ? AND title LIKE 'Key to species — %'",
                       (src,)).fetchall()
    for key_id, title in rows:
        print(f"  delete scraper key '{title}' ({key_id})")
        if apply:
            cur.execute("DELETE FROM key_couplets WHERE key_id = ?", (key_id,))
            cur.execute("DELETE FROM identification_keys WHERE id = ?", (key_id,))
            _log_change(cur, "identification_keys", key_id, "delete", {"title": title}, None, src,
                        "duplicate of the key added from the PDF")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", choices=["genus"] + sorted(SPECIES_HEADINGS), help="print one treatment and exit")
    args = ap.parse_args()

    if args.show:
        print(treatments()[GENUS_HEADING if args.show == "genus" else SPECIES_HEADINGS[args.show][0]])
        return

    conn = connect()
    cur = conn.cursor()
    try:
        src = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (SOURCE_KEY,)).fetchone()[0]
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        ids = {e: cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, d)).fetchone()[0]
               for e, d in EPITHETS.items()}
        add_treatments(cur, genus_id, ids, src, args.apply)
        add_keys(cur, genus_id, ids, src, args.apply)
        link_figures(cur, ids, src, args.apply)
        drop_pensoft_treatments(cur, src, args.apply)
        drop_scraper_keys(cur, src, args.apply)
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
