"""
Ingest Dal Pos & Rousse 2018, Genaemirum filipazzii from Guinea, the genus's first West African record
(Eur. J. Taxon. 473: 1-11, DOI 10.5852/ejt.2018.473, CC BY 3.0).

Read from the PDF in Zotero (item ARUH3Q8B), the ResearchGate copy, whose first page
is a cover sheet (hence first_page=0). G. filipazzii was already in from the ZooBank
import (source DalPos2018), name only. It gets its holotype (female, NHMD, Nzérékoré),
a Guinea record and its treatment. The paper has no genus diagnosis.

The paper's key is an addendum to Rousse et al. 2016 (key 191, from ZooKeys): it
replaces couplet 7 and adds a couplet 7' separating G. rhinoceros from G. filipazzii.
A fragment would render broken on the site (its second lead points at couplet 8), so
this stores the combined key under DalPos2018: Rousse's couplets 1-6 copied as stored,
the paper's couplets 7 and 7', then Rousse's 8 and 9. The site renderer jumps by
integer couplet number, so 7' is couplet 8 here and Rousse's 8 and 9 become 9 and 10;
the key's notes say so.

Plazi never processed this paper (no Zenodo deposit, no GBIF records). The figure
plates are cropped from the PDF and added to the site's figures JSON by hand.

    python3 scripts/ingest_dalpos2018_genaemirum.py --dry-run
    python3 scripts/ingest_dalpos2018_genaemirum.py --apply
"""

from pathlib import Path

from ejt_ingest import run, species_id

NHMD = ("Dmk_cph_uzm", None)
ROUSSE_KEY = 191
KEY_TITLE = "Key to species of Genaemirum (Rousse et al. 2016, with the addendum of Dal Pos & Rousse 2018)"
KEY_NOTES = ("Rousse et al. 2016's key with Dal Pos & Rousse 2018's addendum in place of its couplet 7. "
             "Couplets 1-7 are numbered as printed; the addendum's couplet 7' is couplet 8 here, and "
             "Rousse et al.'s couplets 8 and 9 are 9 and 10. Letters in brackets refer to Rousse et al.'s figures.")

COUPLET_7 = [
    ("7", "Frons with forked, horn-like projecting carina above antennal scrobes [(A)]; second tergite medially "
          "punctate [(B)].", 8, None),
    ("–", "Frons with broad to acute cordate lamella above antennal scrobes [(a)]; second tergite medially "
          "longitudinally strigose (metasoma lacking in ♀ allotype of G. varianum (Tosquinet, 1896), but ♂ "
          "holotype tergite is longitudinally strigose) [(b)].", 9, None),
]
COUPLET_7P = [
    ("8", "Apical margin of clypeus evenly rounded (Fig. 4); tergite 1 puncto-striate laterally (Fig. 5); ventral "
           "part of occipital carina slightly sinuate and not directed inward in lateral view (Fig. 7); head and "
           "mesosoma bright red interspersed with numerous large yellow markings (Figs 4, 7, 9); metasoma and legs "
           "yellowish-orange with hind coxae largely white (Figs 5, 9); Uganda.",
     None, ("G. rhinoceros Heinrich, 1967", "rhinoceros")),
    ("–", "Apical margin of clypeus slightly truncate in the middle (Fig. 3); tergite 1 punctate laterally (Fig. 6); "
          "ventral part of occipital carina strongly sinuate and directed inward in lateral view (Fig. 8); head and "
          "mesosoma black interspersed with numerous large reddish-brown markings (Figs 1–3, 8, 10–11); metasoma "
          "and legs reddish-brown with hind coxa largely black (Figs 6, 12, 14); Guinea.",
     None, ("G. filipazzii Dal Pos & Rousse sp. nov.", "filipazzii")),
]


def combined_key(cur, src, genus_id, apply):
    if cur.execute("SELECT 1 FROM identification_keys WHERE source_id = ? AND title = ?", (src, KEY_TITLE)).fetchone():
        return
    old = cur.execute("""SELECT couplet_number, lead_label, character_text, result_type, result_couplet,
                                result_taxon_name, result_species_id, result_genus_id, figure_refs
                         FROM key_couplets WHERE key_id = ? ORDER BY sort_order""", (ROUSSE_KEY,)).fetchall()
    rows = []
    for c in old:
        n = c[0]
        if n == 7:
            continue
        if n >= 8:
            nxt = c[4] + 1 if c[4] else None
            label = c[1] if c[1] == "–" else str(n + 1)
            rows.append((n + 1, label, c[2], c[3], nxt, c[5], c[6], c[7], c[8]))
        else:
            rows.append(c)
    figs7 = [c[8] for c in old if c[0] == 7]
    new = []
    for i, (label, text, nxt, taxon) in enumerate(COUPLET_7):
        new.append((7, label, text, "couplet", nxt, None, None, None, figs7[i]))
    for label, text, nxt, (printed, epithet) in COUPLET_7P:
        sid = species_id(cur, "Genaemirum", epithet)
        assert sid, epithet
        new.append((8, label, text, "taxon", None, printed, sid, None, None))
    at = next(i for i, r in enumerate(rows) if r[0] > 7)
    rows[at:at] = new
    couplets = len({r[0] for r in rows})
    print(f"  key: {KEY_TITLE} ({couplets} couplets, {len(rows)} leads)")
    for r in rows:
        print(f"    {r[0]:>2} {r[1]:<2} {r[2][:70]:<70} -> {r[4] or r[5]}")
    if not apply:
        return
    cur.execute("""INSERT INTO identification_keys (source_id, title, key_type, scope_rank, scope_genus_id,
                                                    scope_region, num_couplets, notes)
                   VALUES (?, ?, 'species', 'genus', ?, NULL, ?, ?)""",
                (src, KEY_TITLE, genus_id, couplets, KEY_NOTES))
    key_id = cur.lastrowid
    for order, r in enumerate(rows):
        cur.execute("""INSERT INTO key_couplets (key_id, couplet_number, lead_label, character_text, result_type,
                                                 result_couplet, result_taxon_name, result_species_id,
                                                 result_genus_id, figure_refs, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (key_id, *r, order))


PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/KTRNPRKN").glob("*.pdf")),
    first_page=0,
    source_key="DalPos2018",
    source=dict(authors="Dal Pos, Davide; Rousse, Pascal", year=2018,
                title="First record of the genus <em>Genaemirum</em> (Hymenoptera, Ichneumonidae, Ichneumoninae) "
                      "from West Africa, with the description of a new species from Guinea",
                journal="European Journal of Taxonomy", volume="473", pages="1-11",
                doi="10.5852/ejt.2018.473", zotero_key="ARUH3Q8B"),
    note="Dal Pos & Rousse 2018",
    article_id=473,
    genus="Genaemirum",
    genus_author="Heinrich, 1936",
    genus_heading="Genus Genaemirum Heinrich, 1936",
    end_headings=("Addendum to the key to Genaemirum (after Rousse et al. 2016)", "Discussion"),
    running_head=r"^DAL POS D\. & ROUSSE P\., On a new species of Genaemirum|^European Journal of Taxonomy 473: 1–11",
    caption=r"(Figs?\.?|Table) [\d–, ]+\.",
    species=[
        dict(epithet="filipazzii", new=True, heading="Genaemirum filipazzii sp. nov.",
             author_raw="Dal Pos & Rousse sp. nov.",
             lsid="urn:lsid:zoobank.org:act:30DC3829-233C-4D2F-978E-E1E443F6A583",
             sex="female", institution="NHMD", depository=NHMD,
             type_locality="Guinea, N’Zérékoré [Nzérékoré]",
             regions=("Guinea",)),
    ],
    text_fixes={"ge­nus": "genus", "be­yond": "beyond"},
    extra=combined_key,
)

if __name__ == "__main__":
    run(PAPER)
