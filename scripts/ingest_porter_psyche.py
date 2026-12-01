"""
Ingest C. C. Porter's Psyche papers: treatments, plus each paper's DOI and Zotero key.

Psyche back issues are CC0 (Wiley's Crossref records), so descriptions go in whole.
Each paper is one hand-checked transcription in scripts/porter_psyche/{citation_key}.md:

    ---
    citation_key: Porter1986c
    doi: 10.1155/1986/70683
    zotero_key: 4GMBMEAQ
    ---
    ## species | Thyreodon santarosae | Porter, 1986 | 133-137 | 1,2
    body ...
    ## genus | Aeliopotes | Porter, 1985 | 520-522 |
    body ...

Heading fields: kind (species|subspecies|genus), the name as printed, author, pages, figure
numbers (comma list, may be empty). A species heading may carry "= Genus epithet"
after the printed name when the current combination differs from the printed one,
e.g. "## species | Mesostenus gracilis = Mesostenus gracilis | ...". A subspecies
heading gives the current trinomial there. The name is
resolved against ichdb; one that does not resolve is reported and skipped.

Re-running is safe: a treatment already in for that source and taxon is replaced,
so corrections to a transcription go in by running again.

    python3 scripts/ingest_porter_psyche.py Porter1986c --dry-run
    python3 scripts/ingest_porter_psyche.py Porter1986c --apply
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

HERE = Path(__file__).resolve().parent / "porter_psyche"
MODEL = "claude-opus-5-5 (text layer checked against page images)"


def parse(path):
    text = path.read_text()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    meta = dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)
    entries = []
    for block in re.split(r"^## ", text[m.end():], flags=re.M)[1:]:
        head, _, body = block.partition("\n")
        parts = [p.strip() for p in head.split("|")]
        kind, name, author, pages = parts[:4]
        figs = [int(x) for x in parts[4].split(",") if x.strip()] if len(parts) > 4 else []
        printed, _, current = (s.strip() for s in name.partition("="))
        entries.append(dict(kind=kind, printed=printed, current=current or printed,
                            author=author, pages=pages, figs=figs, body=body.strip()))
    return meta, entries


def resolve(cur, e):
    words = re.sub(r"\(.*?\)", "", e["current"]).split()
    genus = words[0]
    g = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (genus,)).fetchone() or \
        cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus = name", (genus,)).fetchone()
    if not g:
        return None, None, None
    if e["kind"] == "genus":
        return g[0], None, None
    epithet = words[1] if e["kind"] == "subspecies" else words[-1]
    s = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (g[0], epithet)).fetchone()
    if not s:   # the species may sit under a subgenus row of that genus
        s = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id "
                        "WHERE g.name = ? AND s.epithet = ?", (genus, epithet)).fetchone()
    if not s or e["kind"] != "subspecies":
        return g[0], (s[0] if s else None), None
    ss = cur.execute("SELECT id FROM subspecies WHERE species_id = ? AND epithet = ?", (s[0], words[-1])).fetchone()
    return g[0], s[0], (ss[0] if ss else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("keys", nargs="+", help="citation keys, one transcription file each")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    missing = 0
    try:
        for key in args.keys:
            meta, entries = parse(HERE / f"{key}.md")
            src, doi, zkey = cur.execute("SELECT id, doi, zotero_key FROM sources WHERE citation_key = ?",
                                         (meta["citation_key"],)).fetchone()
            print(f"{key} (source {src}): {len(entries)} treatments")
            new = {"doi": meta["doi"], "zotero_key": meta.get("zotero_key") or zkey}
            if (doi, zkey) != (new["doi"], new["zotero_key"]):
                print(f"  source: doi {new['doi']}, zotero {new['zotero_key']}")
                if args.apply:
                    cur.execute("UPDATE sources SET doi = ?, zotero_key = ? WHERE id = ?",
                                (new["doi"], new["zotero_key"], src))
                    _log_change(cur, "sources", src, "update", {"doi": doi, "zotero_key": zkey}, new, src,
                                "Crossref DOI and Zotero item, Porter Psyche ingest")
            for e in entries:
                if not e["body"]:
                    continue    # a bare genus heading carries no text of its own
                gid, sid, ssid = resolve(cur, e)
                if gid is None or (e["kind"] != "genus" and sid is None) or (e["kind"] == "subspecies" and ssid is None):
                    missing += 1
                    print(f"  ! not in ichdb: {e['current']} ({e['kind']}), skipped")
                    continue
                where = ("linked_subspecies_id = ?", ssid) if ssid else ("linked_species_id = ? AND linked_subspecies_id IS NULL", sid) if sid else ("linked_species_id IS NULL AND linked_genus_id = ?", gid)
                old = cur.execute(f"SELECT id FROM monograph_treatments WHERE source_id = ? AND taxon_kind = ? "
                                  f"AND {where[0]}", (src, e["kind"], where[1])).fetchone()
                print(f"  {'replace' if old else 'add'} {e['kind']} {e['printed']} "
                      f"({len(e['body'])} chars, pp. {e['pages']}{', figs ' + str(e['figs']) if e['figs'] else ''})")
                if not args.apply:
                    continue
                vals = (e["kind"], gid, sid, ssid, e["printed"], e["author"], e["body"], src, e["pages"], MODEL,
                        json.dumps(e["figs"]) if e["figs"] else None)
                if old:
                    cur.execute("""UPDATE monograph_treatments SET taxon_kind = ?, linked_genus_id = ?,
                                   linked_species_id = ?, linked_subspecies_id = ?, taxon_name_raw = ?, author_raw = ?, body_md = ?,
                                   source_id = ?, source_page = ?, extractor_model = ?, figure_refs = ?,
                                   updated_at = CURRENT_TIMESTAMP WHERE id = ?""", vals + (old[0],))
                else:
                    cur.execute("""INSERT INTO monograph_treatments
                                   (taxon_kind, linked_genus_id, linked_species_id, linked_subspecies_id, taxon_name_raw,
                                    author_raw, body_md, source_id, source_page, extractor_model, figure_refs)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", vals)
        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
        if missing:
            print(f"{missing} taxa not in ichdb")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
