"""
Shared ingest for one European Journal of Taxonomy paper (CC BY), read from its PDF in Zotero.

EJT is not a Pensoft journal, so nothing reaches ichdb through the scraper. The
per-paper scripts (ingest_reshchikov2018_nanium.py and its siblings) hold only
the facts read from the paper and call run(paper). This module does what
ingest_varga2024_stenomacrus.py did inline:

  - completes the paper's `sources` row (the ZooBank import left the pub LSID in doi)
  - gives each new species its holotype, type locality, current combination,
    records and treatment, and cites the paper as its original description
  - adds records and treatments the paper gives for species already in ichdb
  - adds the genus treatment (diagnosis and redescription)
  - files the figures Plazi deposited on Zenodo under a pensoft_articles row
    (journal 'ejt'), so the figures exporter and mirror pick them up
  - transcribes the keys, parsed from the PDF text at run time

Every write is idempotent: a second --apply prints nothing and changes nothing.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, move_species
import pdf_treatments

MODEL = "claude-opus-5-5 (text layer of the PDF, cleaned)"
OD_ROLE = "original_description"
ZENODO = "https://zenodo.org/records/{}/files/figure.png"
LABELS = ("Diagnosis", "Differential diagnosis", "Biology", "Etymology", "Type material", "Material examined", "Holotype", "Paratypes", "Paratype",
          "Neotype (here designated)", "Neotype", "Lectotype", "Other material", "Description", "Redescription", "Female",
          "Females", "Male", "Males", "Remarks", "Remark", "Distribution records", "Distribution", "Variation",
          "Comments", "Nomenclature", "Type species", "Sex", "Body length", "Measurements", "Measurement", "Head",
          "Mesosoma", "Metasoma", "Color", "Colour", "Size", "Body", "Wings", "Legs", "Specimens examined",
          "Specimen examined", "Host", "Host foodplant", "DNA barcode", "Phenology", "Ecology")


def cite(cur, table, record_id, src, role="primary"):
    """One record_sources row per record and source; an original description outranks 'primary'."""
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def text_of(paper):
    """The PDF's text layer with line-break hyphens restored from the layout pass."""
    pdf = paper["pdf"]
    return pdf_treatments.restore_hyphens(pdf_treatments.pdf_text(pdf), pdf_treatments.pdf_text(pdf, layout=True))


def treatments(paper):
    headings = [paper["genus_heading"]] + [s["heading"] for s in paper["species"]] + list(paper["end_headings"])
    found = pdf_treatments.sections(paper["pdf"], headings, paper["running_head"] + r"|^\d{1,3}$", LABELS,
                                    lead=r"^urn:lsid|^Figs?\.? \d|^Fig\. \d", strict=True,
                                    caption=paper.get("caption", r"(Fig|Table) \d+\."),
                                    from_page=paper.get("from_page", 1))
    fixes = paper.get("text_fixes", {})
    out = {}
    for heading, md in found.items():
        for wrong, right in fixes.items():
            md = md.replace(wrong, right)
        out[heading] = md
    return out


def page_ranges(paper):
    """{heading: 'first-last'} printed pages for each heading, running to the next heading."""
    pages = pdf_treatments.pdf_text(paper["pdf"]).split("\f")
    headings = [paper["genus_heading"]] + [s["heading"] for s in paper["species"]] + list(paper["end_headings"])
    starts = {}
    for n, page in enumerate(pages):
        if n + 1 < paper.get("from_page", 1):
            continue
        for line in page.splitlines():
            if line.strip() in headings:
                starts.setdefault(line.strip(), n)
    order = sorted(starts.items(), key=lambda kv: kv[1])
    out = {}
    for (heading, first), (_, nxt) in zip(order, order[1:]):
        a, b = paper["first_page"] + first, paper["first_page"] + nxt
        out[heading] = str(a) if a == b else f"{a}-{b}"
    return out


def captions(paper):
    text = pdf_treatments.pdf_text(paper["pdf"])
    return {int(n): " ".join(body.split())
            for n, body in re.findall(r"^Fig\. (\d+)\. (.*?)(?=\n\n|\n\d{1,3}\n)", text, re.S | re.M)}


def parse_key(paper, key):
    """[(couplet, label, text, next couplet, printed result)] for one key, from the PDF text.

    Leads open "N. " or "– "; a run of three or more dots separates the lead from its
    result, which is a couplet number or a name. The second lead of couplet N is
    numbered N*100+1, as in the other key ingests."""
    lines = text_of(paper).splitlines()
    a = next(n for n, l in enumerate(lines) if l.strip().startswith(key.get("after", key["start"])))
    i = next(n for n, l in enumerate(lines[a:], a) if l.strip().startswith(key["start"]))
    j = next(n for n, l in enumerate(lines[i + 1:], i + 1) if re.match(key["end"], l.strip()))
    body, in_caption = [], False
    for l in (l.strip() for l in lines[i + 1:j]):     # a plate caption at a page foot runs to the page number
        if re.match(paper.get("caption", r"(Fig|Table) \d+\."), l):
            in_caption = True
        elif in_caption and re.fullmatch(r"\d{1,3}", l):
            in_caption = False
        if not in_caption:
            body.append(l)
    body = [l for l in body if l and not re.search(paper["running_head"], l) and not re.fullmatch(r"\d{1,3}", l)]
    leads = []
    for l in body:
        if re.match(r"^\d+\.\s", l) or re.match(r"^[–−‒]\s", l):
            leads.append(l)
        elif leads:
            leads[-1] += ("" if leads[-1].endswith("-") and not leads[-1].endswith(" -") else " ") + l
    out, current = [], None
    for l in leads:
        m = re.match(r"^(\d+)\.\s+(.*)$", l)
        if m:
            current = int(m.group(1))
            number, label, rest = current, str(current), m.group(2)
        else:
            number, label, rest = current * 100 + 1, "–", l[1:].strip()
        parts = [p.strip(" .") for p in re.split(r"\s*(?:(?:\.\s*){3,}|(?:…\s*)+)\s*", rest) if p.strip(" .")]
        lead_text, result = " ".join(parts[:-1]), parts[-1]
        note = re.search(r"\s*(\[[^\]]*\])$", result)     # an editorial aside printed after the result
        if note:
            result = result[:note.start()]
        lead_text = re.sub(r"(\d)– (\d)", r"\1–\2", lead_text)
        for wrong, right in paper.get("text_fixes", {}).items():
            lead_text = lead_text.replace(wrong, right)
        if result.endswith((" nov", " rev")):
            result += "."
        lead_text += "." + (" " + note.group(1) if note else "")
        if re.fullmatch(r"\d+", result):
            out.append((number, label, lead_text, int(result), None))
        else:
            out.append((number, label, lead_text, None, result))
    return out


def resolve_terminal(paper, printed):
    """(genus, epithet) for a printed key result such as 'N. capitatum Townes, 1967'."""
    m = re.match(r"^(?:([A-Z][a-z]+)|[A-Z]\.)\s+([a-z]+)", printed)
    epithet = m.group(2)
    return paper.get("terminal_genus", {}).get(epithet, paper["genus"]), epithet


def species_id(cur, genus, epithet):
    row = cur.execute("SELECT s.id FROM species s JOIN genera g ON g.id = s.genus_id WHERE g.name = ? "
                      "AND g.subgenus IS NULL AND s.epithet = ?", (genus, epithet)).fetchone()
    return row[0] if row else None


def update_source(cur, paper, apply):
    fields = paper["source"]
    row = cur.execute(f"SELECT id, {', '.join(fields)} FROM sources WHERE citation_key = ?",
                      (paper["source_key"],)).fetchone()
    if not row:     # a paper newer than the ZooBank import; a dry run rolls the row back
        print(f"  new source {paper['source_key']}")
        cur.execute(f"INSERT INTO sources (citation_key, {', '.join(fields)}) VALUES (?{', ?' * len(fields)})",
                    [paper["source_key"]] + list(fields.values()))
        return cur.lastrowid
    src, old = row[0], dict(zip(fields, row[1:]))
    changed = {k: v for k, v in fields.items() if old[k] != v}
    if changed:
        print(f"  source {paper['source_key']} ({src}): set {', '.join(changed)}")
        if apply:
            cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?",
                        list(changed.values()) + [src])
            _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                        "completed from the PDF in Zotero")
    return src


def add_records(cur, sid, regions, src, note, apply):
    for region in regions:
        rid = cur.execute("SELECT id FROM regions WHERE name = ?", (region,)).fetchone()
        if not rid:
            raise SystemExit(f"no region named {region!r}")
        if cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                       (sid, rid[0])).fetchone():
            continue
        print(f"    record {region}")
        if apply:
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                        (sid, rid[0], src, note))
            cite(cur, "distributions", cur.lastrowid, src)


def add_treatment(cur, paper, kind, genus_id, sid, name, author, body, pages, src, apply):
    if kind == "genus":
        have = cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND taxon_kind = 'genus' "
                           "AND linked_genus_id = ?", (src, genus_id)).fetchone()
    else:
        have = cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, sid)).fetchone()
    if have:
        return
    print(f"    treatment {name}: {len(body)} chars, p. {pages}")
    if apply:
        cur.execute("""INSERT INTO monograph_treatments
                           (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                            source_id, source_page, raw_ocr, extractor_model)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (kind, genus_id, sid, name, author, body, src, pages,
                     pdf_treatments.pdf_text(paper["pdf"], layout=True), MODEL))


def depository(cur, code, detail, apply):
    """The detail string ichdb already uses for a depository code, or `detail` for a new one."""
    row = cur.execute("SELECT detail FROM species_type_data WHERE category = 'depository' AND value = ? LIMIT 1",
                      (code,)).fetchone()
    if row:
        return row[0]
    if detail is None:
        raise SystemExit(f"depository {code} is not in ichdb and has no detail")
    print(f"  new depository code {code}: {detail}")
    return detail


def do_species(cur, paper, texts, src, apply):
    note = paper["note"]
    pages = page_ranges(paper)
    for s in paper["species"]:
        genus = s.get("genus", paper["genus"])
        sid = species_id(cur, genus, s["epithet"])
        for t in paper.get("transfers", ()):    # dry run: the transfer has not happened yet
            if not sid and (t["to_genus"], t["to_epithet"]) == (genus, s["epithet"]):
                sid = species_id(cur, t["from_genus"], t["from_epithet"])
        if not sid:
            raise SystemExit(f"{genus} {s['epithet']} is not in ichdb")
        genus_id = cur.execute("SELECT genus_id FROM species WHERE id = ?", (sid,)).fetchone()[0]
        print(f"  {genus} {s['epithet']} ({sid})")
        if s.get("new"):
            old = cur.execute("SELECT type_institution, type_locality, zoobank_lsid FROM species WHERE id = ?",
                              (sid,)).fetchone()
            new = (s["institution"], s["type_locality"], s.get("lsid") or old[2])
            if old != new:
                print(f"    holotype {s['sex']} {s['institution']}, {s['type_locality']}")
                if apply:
                    cur.execute("UPDATE species SET type_institution = ?, type_locality = ?, zoobank_lsid = ?, "
                                "updated_at = CURRENT_TIMESTAMP "
                                "WHERE id = ?", (*new, sid))
                    _log_change(cur, "species", sid, "update",
                                dict(zip(("type_institution", "type_locality", "zoobank_lsid"), old)),
                                dict(zip(("type_institution", "type_locality", "zoobank_lsid"), new)), src,
                                f"holotype data, {note}")
            if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
                code, detail = s["depository"]
                detail = depository(cur, code, detail, apply)
                print(f"    type data: holotype {s['sex']}, {s['regions'][0]}, {code}")
                if apply:
                    for category, value, det in (("status", "holotype", None), ("sex", s["sex"], None),
                                                 ("locality", s["regions"][0], None), ("depository", code, detail)):
                        cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                    "VALUES (?, ?, ?, ?, ?)", (sid, category, value, det, note))
                        cite(cur, "species_type_data", cur.lastrowid, src)
            if apply:
                cite(cur, "species", sid, src, OD_ROLE)
                if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
                    cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                                "VALUES (?, ?, '', 'current combination')", (sid, genus))
                    cite(cur, "species_combinations", cur.lastrowid, src)
        elif apply:
            cite(cur, "species", sid, src)
        add_records(cur, sid, s.get("regions", ()), src, note, apply)
        body = texts.get(s["heading"])
        if body is None:
            raise SystemExit(f"no treatment text under {s['heading']!r}")
        add_treatment(cur, paper, "species", genus_id, sid, f"{genus} {s['epithet']}", s["author_raw"], body,
                      pages[s["heading"]], src, apply)


def do_genus(cur, paper, texts, src, apply):
    genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL",
                           (paper["genus"],)).fetchone()[0]
    if not texts.get(paper["genus_heading"], "").strip():     # a bare genus heading with no diagnosis under it
        return genus_id
    add_treatment(cur, paper, "genus", genus_id, None, paper["genus"], paper["genus_author"],
                  texts[paper["genus_heading"]], page_ranges(paper)[paper["genus_heading"]], src, apply)
    return genus_id


def do_figures(cur, paper, genus_id, src, apply):
    if not paper.get("figures"):
        # No Zenodo deposit: the figures are cropped from the PDF and added to the site JSON by hand.
        # A pensoft_articles row here would make the export drop those hand-added figures.
        return
    doi = paper["source"]["doi"]
    row = cur.execute("SELECT title, authors, year, volume, pages FROM sources WHERE id = ?", (src,)).fetchone()
    found = cur.execute("SELECT id FROM pensoft_articles WHERE doi = ?", (doi,)).fetchone()
    article = found[0] if found else None
    if not article:
        print(f"  article row (journal 'ejt') for the figures")
        if apply:
            cur.execute("""INSERT INTO pensoft_articles (pensoft_id, journal, doi, title, authors, year, volume, pages,
                                                         has_ichneumonidae, has_keys, xml_cached, source_id,
                                                         has_treatments, has_figures)
                           VALUES (?, 'ejt', ?, ?, ?, ?, ?, ?, 1, ?, 1, ?, 1, 1)""",
                        (paper["article_id"], doi, re.sub(r"</?em>", "", row[0]), row[1], row[2], row[3], row[4],
                         1 if paper.get("keys") else 0, src))
            article = cur.lastrowid
    caps = captions(paper)
    missing = set(paper["figures"]) - set(caps)
    if missing:
        raise SystemExit(f"no caption found for Fig. {sorted(missing)}")
    for number, record in sorted(paper["figures"].items()):
        url = ZENODO.format(record)
        if article and cur.execute("SELECT 1 FROM pensoft_figures WHERE pensoft_article_id = ? AND image_url = ?",
                                   (article, url)).fetchone():
            continue
        target = paper.get("figure_species", {}).get(number)
        sid = species_id(cur, *target) if target else None
        print(f"    Fig. {number} -> {' '.join(target) if target else 'genus'}")
        if apply:
            cur.execute("""INSERT INTO pensoft_figures (pensoft_article_id, figure_label, caption, image_url,
                                                        linked_species_id, linked_genus_id)
                           VALUES (?, ?, ?, ?, ?, ?)""", (article, f"Fig. {number}", caps[number], url, sid, genus_id))


def do_keys(cur, paper, genus_id, src, apply):
    for key in paper.get("keys", ()):
        if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?",
                       (src, key["title"])).fetchone():
            continue
        leads = parse_key(paper, key)
        unresolved = []
        rows = []
        for number, label, text, nxt, printed in leads:
            sid = None
            if printed:
                sid = species_id(cur, *resolve_terminal(paper, printed))
                if not sid:
                    unresolved.append(printed)
            rows.append((number, label, text, nxt, printed, sid))
        if unresolved:
            raise SystemExit(f"unresolved terminals in {key['title']!r}: {unresolved}")
        couplets = len({n for n, *_ in leads if n < 100})
        print(f"  key: {key['title']} ({couplets} couplets, {len(leads)} leads)")
        if not apply:
            continue
        cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                        scope_region, num_couplets, notes)
                       VALUES (?, ?, 'species', 'genus', ?, ?, ?, ?)""",
                    (src, key["title"], genus_id, key.get("region"), couplets, "Figure numbers refer to the paper."))
        key_id = cur.lastrowid
        for order, (number, label, text, nxt, printed, sid) in enumerate(rows):
            cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                     result_couplet, result_taxon_name, result_species_id, sort_order)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key_id, number, label, text, "taxon" if printed else "couplet", nxt, printed, sid, order))


def do_transfers(cur, conn, paper, src, apply):
    """Species the paper moves to another genus (comb. nov.), with any epithet ending it changes."""
    for t in paper.get("transfers", ()):
        sid = species_id(cur, t["from_genus"], t["from_epithet"]) or species_id(cur, t["to_genus"], t["to_epithet"])
        genus, epithet = cur.execute("SELECT g.name, s.epithet FROM species s JOIN genera g ON g.id = s.genus_id "
                                     "WHERE s.id = ?", (sid,)).fetchone()
        if (genus, epithet) == (t["to_genus"], t["to_epithet"]):
            continue
        print(f"  transfer {genus} {epithet} ({sid}) -> {t['to_genus']} {t['to_epithet']} comb. nov.")
        if not apply:
            continue
        new_genus = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL",
                                (t["to_genus"],)).fetchone()[0]
        if epithet != t["to_epithet"]:
            cur.execute("UPDATE species SET epithet = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (t["to_epithet"], sid))
            _log_change(cur, "species", sid, "update", {"epithet": epithet}, {"epithet": t["to_epithet"]}, src,
                        f"ending agrees with {t['to_genus']}, {paper['note']}")
        if t.get("original_genus"):
            cur.execute("UPDATE species SET original_genus = ? WHERE id = ? AND original_genus IS NULL",
                        (t["original_genus"], sid))
        for genus_name, note in ((t["from_genus"], t.get("original_note", "original combination")),
                                 (t["to_genus"], "current combination")):
            if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ?",
                               (sid, genus_name)).fetchone():
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', ?)", (sid, genus_name, note))
                cite(cur, "species_combinations", cur.lastrowid, src)
        move_species(conn, sid, new_genus, src, f"comb. nov., {paper['note']}")   # commits
        add_records(cur, sid, t.get("regions", ()), src, paper["note"], apply)


def do_hosts(cur, paper, src, apply):
    """{epithet: [(family, genus, species, plant_host, note)]}, filed against existing host_taxa where they exist."""
    for epithet, hosts in paper.get("hosts", {}).items():
        sid = species_id(cur, paper["genus"], epithet)
        for family, hgenus, hspecies, plant, hnote in hosts:
            hid = cur.execute("SELECT id FROM host_taxa WHERE genus = ? AND species IS ? AND plant_host IS ? "
                              "AND subspecies IS NULL", (hgenus, hspecies, plant)).fetchone()
            if hid and cur.execute("SELECT 1 FROM host_records WHERE parasitoid_species_id = ? AND host_id = ?",
                                   (sid, hid[0])).fetchone():
                continue
            print(f"  host of {paper['genus']} {epithet}: {hgenus} {hspecies or 'sp.'} ({family})"
                  + (f" on {plant}" if plant else ""))
            if not apply:
                continue
            if hid:
                hid = hid[0]
            else:
                cur.execute("INSERT INTO host_taxa (family, genus, species, plant_host) VALUES (?, ?, ?, ?)",
                            (family, hgenus, hspecies, plant))
                hid = cur.lastrowid
            cur.execute("INSERT INTO host_records (parasitoid_species_id, host_id, source_id, notes) "
                        "VALUES (?, ?, ?, ?)", (sid, hid, src, hnote))
            rec = cur.lastrowid
            cite(cur, "host_records", rec, src)
            _log_change(cur, "host_records", rec, "insert", None,
                        dict(parasitoid_species_id=sid, host=f"{hgenus} {hspecies or 'sp.'}"), src, paper["note"])


def run(paper):
    ap = argparse.ArgumentParser(description=paper["title"])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--show", metavar="HEADING_PREFIX", help="print the treatment(s) whose heading starts with this")
    g.add_argument("--show-key", type=int, metavar="N", help="print key N as parsed")
    args = ap.parse_args()

    texts = treatments(paper)
    if args.show:
        for heading, md in texts.items():
            if heading.startswith(args.show):
                print(f"## {heading}\n\n{md}")
        return
    if args.show_key is not None:
        for row in parse_key(paper, paper["keys"][args.show_key]):
            print(row)
        return

    conn = connect()
    cur = conn.cursor()
    try:
        src = update_source(cur, paper, args.apply)
        do_transfers(cur, conn, paper, src, args.apply)
        if paper.get("before"):    # nomenclatural acts the species need first; a dry run sees them, then rolls back
            paper["before"](cur, src, args.apply)
        do_species(cur, paper, texts, src, args.apply)
        genus_id = do_genus(cur, paper, texts, src, args.apply)
        do_figures(cur, paper, genus_id, src, args.apply)
        do_keys(cur, paper, genus_id, src, args.apply)
        do_hosts(cur, paper, src, args.apply)
        if paper.get("extra"):     # paper-specific writes, e.g. a key the parser cannot read
            paper["extra"](cur, src, genus_id, args.apply)
        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()
