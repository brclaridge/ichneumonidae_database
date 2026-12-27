"""
Ingest Johansson & Cederberg 2019, a review of the Swedish Ophion with 18 new species and a key
(Eur. J. Taxon. 550: 1-136, DOI 10.5852/ejt.2019.550, CC BY 4.0).

Read from the PDF in Zotero (item 92LR2UHQ). The 18 new species were already in from the
ZooBank import (source Johansson2019), names only. Each gets its holotype (female; NHRS, or
MZLU for O. kallanderi), type locality, records and treatment. All 41 species treated get
their treatment and a record for each country in their material examined.

Nomenclatural acts, written before the species step (the `before` hook):
  - O. slaviceki Kriechbaumer, 1892 stat. rev., out of synonymy with O. luteus, taking
    O. pictus Kokujev, 1906 and O. calcaratus Morley, 1915 with it
  - O. variegatus Rudow, 1883 stat. rev., out of synonymy with O. obscuratus, with the
    neotype designated here (MNHN, France, Chalampé)
  - O. frontalis Strobl, 1904 syn. nov. of O. areolaris Brauns, 1889
  - O. albistylus Szépligeti, 1905 syn. nov. of O. pteridis Kriechbaumer, 1879
A sunk species' records move to its senior synonym (merged where the senior already has
the region), its citations to the new synonym row, and its type data and combination go:
ichdb has nowhere to hold type data on a synonym, so the change log keeps them.

Left alone: O. fuscicollis Hellén, which the paper lists under O. ocellaris with a "?" but
expressly does not synonymize, and O. polyguttator (Thunberg), which it excludes from
synonymy with O. obscuratus as a nomen inquirendum (ichdb has no status for that yet).

Plazi never processed this paper (no GBIF records), so the figure plates are cropped from
the PDF and added to the site's figures JSON by hand.

    python3 scripts/ingest_johansson2019_ophion.py --dry-run
    python3 scripts/ingest_johansson2019_ophion.py --apply
"""

from pathlib import Path

from ejt_ingest import cite, run, species_id
from reclassify import _log_change, _record_taxonomic_change

NHRS = ("Swd_shm_nr", None)
MZLU = ("Swd_lnd_zi", None)
MNHN = ("Fce_prs_mnhn", None)
NOTE = "Johansson & Cederberg 2019"


def genus_id(cur):
    return cur.execute("SELECT id FROM genera WHERE name = 'Ophion' AND subgenus IS NULL").fetchone()[0]


def revive(cur, src, epithet, senior, takes=()):
    """Bring a synonym of O. `senior` back as a valid species (stat. rev.)."""
    if species_id(cur, "Ophion", epithet):
        return species_id(cur, "Ophion", epithet)
    old = species_id(cur, "Ophion", senior)
    syn_id, author, year, original_genus = cur.execute(
        "SELECT id, author, year, original_genus FROM species_synonyms WHERE valid_species_id = ? "
        "AND synonym_epithet = ?", (old, epithet)).fetchone()
    print(f"  O. {epithet} {author}, {year}: synonym of O. {senior} -> valid species (stat. rev.)")
    cur.execute("INSERT INTO species (genus_id, epithet, author, year, original_genus, status, source_id) "
                "VALUES (?, ?, ?, ?, ?, 'valid', ?)", (genus_id(cur), epithet, author, year, original_genus or None, src))
    sid = cur.lastrowid
    _log_change(cur, "species", sid, "insert", None, {"epithet": epithet, "author": author, "year": year}, src,
                f"stat. rev., out of synonymy with O. {senior}, {NOTE}")
    # The synonym's citations move to the species before the row goes; the delete trigger would drop them.
    cur.execute("UPDATE record_sources SET table_name = 'species', record_id = ? "
                "WHERE table_name = 'species_synonyms' AND record_id = ?", (sid, syn_id))
    cur.execute("DELETE FROM species_synonyms WHERE id = ?", (syn_id,))
    _log_change(cur, "species_synonyms", syn_id, "delete", {"valid_species_id": old, "synonym_epithet": epithet},
                None, src, "revived as a species, stat. rev.")
    cite(cur, "species", sid, src)
    cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                "VALUES (?, 'Ophion', '', 'current combination')", (sid,))
    cite(cur, "species_combinations", cur.lastrowid, src)
    for junior in takes:
        row = cur.execute("SELECT id FROM species_synonyms WHERE valid_species_id = ? AND synonym_epithet = ?",
                          (old, junior)).fetchone()
        print(f"    O. {junior} moves with it")
        cur.execute("UPDATE species_synonyms SET valid_species_id = ? WHERE id = ?", (sid, row[0]))
        _log_change(cur, "species_synonyms", row[0], "update", {"valid_species_id": old}, {"valid_species_id": sid},
                    src, f"synonym of O. {epithet}, {NOTE}")
        cite(cur, "species_synonyms", row[0], src)
    _record_taxonomic_change(cur, src, "correction", "species", f"Ophion {epithet}",
                             {"species_id": sid, "action": "revived from synonymy",
                              "former_senior": f"Ophion {senior}", "synonyms_moved": list(takes)}, "stat. rev.")
    return sid


def sink(cur, src, epithet, senior):
    """Make the valid species O. `epithet` a junior synonym of O. `senior` (syn. nov.)."""
    sid = species_id(cur, "Ophion", epithet)
    if not sid:
        return
    new = species_id(cur, "Ophion", senior)
    author, year, original_genus = cur.execute("SELECT author, year, original_genus FROM species WHERE id = ?",
                                               (sid,)).fetchone()
    print(f"  O. {epithet} {author}, {year} -> synonym of O. {senior} (syn. nov.)")
    for table, col in (("host_records", "parasitoid_species_id"), ("key_couplets", "result_species_id"),
                       ("subspecies", "species_id"), ("species_synonyms", "valid_species_id"),
                       ("monograph_treatments", "linked_species_id"), ("pensoft_figures", "linked_species_id"),
                       ("type_designations", "type_species_id")):
        assert not cur.execute(f"SELECT 1 FROM {table} WHERE {col} = ?", (sid,)).fetchone(), (epithet, table)
    # Orphaned citations sit on ids above the table's maximum; take an id past them so none are inherited.
    syn_id = 1 + max(cur.execute("SELECT max(id) FROM species_synonyms").fetchone()[0],
                     cur.execute("SELECT max(record_id) FROM record_sources WHERE table_name = 'species_synonyms'")
                     .fetchone()[0])
    cur.execute("INSERT INTO species_synonyms (id, valid_species_id, synonym_epithet, author, year, original_genus, "
                "source_id) VALUES (?, ?, ?, ?, ?, ?, ?)", (syn_id, new, epithet, author, year, original_genus or "", src))
    _log_change(cur, "species_synonyms", syn_id, "insert", None,
                {"valid_species_id": new, "synonym_epithet": epithet, "author": author, "year": year}, src,
                f"syn. nov., {NOTE}")
    cur.execute("UPDATE record_sources SET table_name = 'species_synonyms', record_id = ? "
                "WHERE table_name = 'species' AND record_id = ?", (syn_id, sid))
    cite(cur, "species_synonyms", syn_id, src)
    for dist_id, region_id, region in cur.execute(
            "SELECT d.id, d.region_id, r.name FROM distributions d JOIN regions r ON r.id = d.region_id "
            "WHERE d.species_id = ?", (sid,)).fetchall():
        have = cur.execute("SELECT id FROM distributions WHERE species_id = ? AND region_id = ?",
                           (new, region_id)).fetchone()
        if have:
            # Its citations join the senior's record for the region; a source already citing that record is dropped.
            for rs_id, rs_src in cur.execute("SELECT id, source_id FROM record_sources WHERE table_name = "
                                             "'distributions' AND record_id = ?", (dist_id,)).fetchall():
                if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'distributions' AND record_id = ? "
                                   "AND source_id = ?", (have[0], rs_src)).fetchone():
                    cur.execute("UPDATE record_sources SET record_id = ? WHERE id = ?", (have[0], rs_id))
            cur.execute("DELETE FROM distributions WHERE id = ?", (dist_id,))
            _log_change(cur, "distributions", dist_id, "delete", {"species_id": sid, "region": region}, None, src,
                        f"O. {epithet} syn. nov.; merged into O. {senior}'s record {have[0]}")
            print(f"    record {region}: merged into O. {senior}'s")
        else:
            cur.execute("UPDATE distributions SET species_id = ? WHERE id = ?", (new, dist_id))
            _log_change(cur, "distributions", dist_id, "update", {"species_id": sid}, {"species_id": new}, src,
                        f"O. {epithet} syn. nov.; record moved to O. {senior}")
            print(f"    record {region}: moved to O. {senior}")
    for td_id, category, value, detail, notes in cur.execute(
            "SELECT id, category, value, detail, notes FROM species_type_data WHERE species_id = ?", (sid,)).fetchall():
        cur.execute("DELETE FROM species_type_data WHERE id = ?", (td_id,))
        _log_change(cur, "species_type_data", td_id, "delete",
                    {"species_id": sid, "category": category, "value": value, "detail": detail, "notes": notes},
                    None, src, f"type data of O. {epithet}, now a synonym of O. {senior}")
    for sc_id, genus_name in cur.execute("SELECT id, genus_name FROM species_combinations WHERE species_id = ?",
                                         (sid,)).fetchall():
        cur.execute("DELETE FROM species_combinations WHERE id = ?", (sc_id,))
        _log_change(cur, "species_combinations", sc_id, "delete", {"species_id": sid, "genus_name": genus_name},
                    None, src, f"O. {epithet} syn. nov.")
    cur.execute("DELETE FROM species WHERE id = ?", (sid,))
    _log_change(cur, "species", sid, "delete", {"genus": "Ophion", "epithet": epithet, "author": author,
                                                 "year": year}, None, src,
                f"syn. nov. of O. {senior}, {NOTE}; now species_synonyms {syn_id}")
    _record_taxonomic_change(cur, src, "merge_taxa", "species", f"Ophion {epithet}",
                             {"junior": f"O. {epithet} {author}, {year}", "senior": f"O. {senior}",
                              "valid_species_id": new, "synonym_id": syn_id}, "syn. nov.")


def neotype_variegatus(cur, src, sid):
    if cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
        return
    print("    neotype MNHN, France, Haut-Rhin, Mulhouse, Chalampé")
    locality = "France, Haut-Rhin, Mulhouse, Chalampé"
    cur.execute("UPDATE species SET type_institution = 'MNHN', type_locality = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ?", (locality, sid))
    _log_change(cur, "species", sid, "update", {"type_institution": None, "type_locality": None},
                {"type_institution": "MNHN", "type_locality": locality}, src, f"neotype designated, {NOTE}")
    detail = cur.execute("SELECT detail FROM species_type_data WHERE category = 'depository' AND value = ? LIMIT 1",
                         (MNHN[0],)).fetchone()[0]
    for category, value, det in (("status", "neotype", None), ("locality", "France", None),
                                 ("depository", MNHN[0], detail)):
        cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) VALUES (?, ?, ?, ?, ?)",
                    (sid, category, value, det, NOTE))
        cite(cur, "species_type_data", cur.lastrowid, src)


def acts(cur, src, apply):
    # Writes in a dry run too: run() rolls the dry run back, and the species step needs these first.
    revive(cur, src, "slaviceki", "luteus", takes=("pictus", "calcaratus"))
    neotype_variegatus(cur, src, revive(cur, src, "variegatus", "obscuratus"))
    sink(cur, src, "frontalis", "areolaris")
    sink(cur, src, "albistylus", "pteridis")


PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/QMINVZBU").glob("*.pdf")),
    first_page=1,
    source_key="Johansson2019",
    source=dict(authors="Johansson, Niklas; Cederberg, Björn", year=2019,
                title="Review of the Swedish species of <em>Ophion</em> (Hymenoptera: Ichneumonidae: Ophioninae), "
                      "with the description of 18 new species and an illustrated key to Swedish species",
                journal="European Journal of Taxonomy", volume="550", pages="1-136",
                doi="10.5852/ejt.2019.550", zotero_key="92LR2UHQ"),
    note=NOTE,
    article_id=550,
    genus="Ophion",
    genus_author="Fabricius, 1798",
    genus_heading="Systematics",     # the genus heading's text is the Results prose, not a diagnosis
    end_headings=("Discussion",),
    running_head=r"^JOHANSSON N\. & CEDERBERG B\., Swedish species of Ophion|^European Journal of Taxonomy 550: 1–136",
    caption=r"(Figs?\.?|Table) [\d–, ]+\.",
    before=acts,
    species=[
    dict(epithet="angularis", new=True, heading="Ophion angularis Johansson & Cederberg sp. nov.",
         author_raw="Johansson & Cederberg sp. nov.", lsid="urn:lsid:zoobank.org:act:BB40BE24-344A-40B6-AF63-078ED2FFCDB3",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Östergötland, Norrköping, Kimstad", regions=('Sweden', 'France', 'Estonia')),
    dict(epithet="arenarius", new=True, heading="Ophion arenarius Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:70C3C785-54E2-4B53-AAC0-04F401704FF1",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Skåne, Ystad, Kåseberga", regions=('Sweden', 'Lithuania')),
    dict(epithet="areolaris", heading="Ophion areolaris Brauns, 1889", author_raw="Brauns, 1889", regions=('Sweden', 'Norway', 'Lithuania')),
    dict(epithet="artemisiae", heading="Ophion artemisiae Boie, 1855", author_raw="Boie, 1855", regions=('Sweden', 'Germany', 'Norway')),
    dict(epithet="autumnalis", new=True, heading="Ophion autumnalis Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:6A2AA4E5-7561-4E8F-863A-BF19DCD642ED",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Skåne, Ystad, Järahusen", regions=('Sweden', 'United Kingdom', 'Finland', 'Norway')),
    dict(epithet="borealis", new=True, heading="Ophion borealis Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:FD4E1CFA-420C-4058-9814-8343D1554BBA",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Småland, Jönköping, Dummemosse", regions=('Sweden', 'Finland')),
    dict(epithet="brevicornis", heading="Ophion brevicornis Morley, 1915", author_raw="Morley, 1915", regions=('Sweden', 'Norway')),
    dict(epithet="broadi", new=True, heading="Ophion broadi Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:3F3D4D37-F034-450E-8F64-41D9E2B2094E",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Öland, Mörbylånga, Strandskogen", regions=('Sweden',)),
    dict(epithet="brocki", new=True, heading="Ophion brocki Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:D38092CC-5A67-43A6-9722-7A76774F16B1",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Blekinge, Karlskrona, Tullaretorpet", regions=('Sweden', 'Italy', 'Germany', 'United Kingdom')),
    dict(epithet="confusus", new=True, heading="Ophion confusus Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:0619F1A2-3A6F-494F-AA8D-95E19990DF3C",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Skåne, Ystad, Kåseberga", regions=('Sweden', 'Finland', 'Germany', 'United Kingdom', 'Estonia', 'Norway')),
    dict(epithet="costatus", heading="Ophion costatus Ratzeburg, 1848", author_raw="Ratzeburg, 1848", regions=('Sweden', 'United Kingdom', 'Germany', 'Hungary', 'Norway', 'Lithuania')),
    dict(epithet="crassicornis", heading="Ophion crassicornis Brock, 1982", author_raw="Brock, 1982", regions=('Sweden', 'Croatia', 'United Kingdom', 'France')),
    dict(epithet="dispar", heading="Ophion dispar Brauns, 1895", author_raw="Brauns, 1895", regions=('Sweden',)),
    dict(epithet="ellenae", new=True, heading="Ophion ellenae Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:66D1B37B-DDE5-44DA-8B9E-968A65D91769",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Närke, Lerbäck, Hugghult", regions=('Sweden', 'Finland', 'Estonia', 'Lithuania')),
    dict(epithet="forticornis", heading="Ophion forticornis Morley, 1915", author_raw="Morley, 1915", regions=('Sweden',)),
    dict(epithet="inclinans", new=True, heading="Ophion inclinans Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:53FE412C-94FB-4D9B-A4EF-10EA7145189A",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Norrbotten, Haparanda, Reikkola", regions=('Sweden', 'Finland', 'Italy', 'Estonia', 'Norway')),
    dict(epithet="kallanderi", new=True, heading="Ophion kallanderi Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:9D7922E7-EC2C-40EE-8CCD-FAF3739F463E",
         sex="female", institution="MZLU", depository=MZLU,
         type_locality="Sweden, Västmanland, Sala, 1.4 km W Sala Station", regions=('Sweden', 'United Kingdom', 'Lithuania')),
    dict(epithet="kevoensis", heading="Ophion kevoensis Jussila, 1965", author_raw="Jussila, 1965", regions=('Sweden', 'Finland', 'Norway')),
    dict(epithet="longigena", heading="Ophion longigena Thomson, 1888", author_raw="Thomson, 1888", regions=('Sweden', 'Germany', 'Estonia')),
    dict(epithet="luteus", heading="Ophion luteus (Linnaeus, 1758) stat. rev.", author_raw="(Linnaeus, 1758) stat. rev.", regions=('Sweden', 'Estonia', 'Norway')),
    dict(epithet="matti", new=True, heading="Ophion matti Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:515CEEAD-824B-43BB-986C-BA08669504EA",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Halland, Kungsbacka, Nidingen", regions=('Sweden', 'Norway')),
    dict(epithet="minutus", heading="Ophion minutus Kriechbaumer, 1879", author_raw="Kriechbaumer, 1879", regions=('Sweden', 'France', 'Norway')),
    dict(epithet="mocsaryi", heading="Ophion mocsaryi Brauns, 1889", author_raw="Brauns, 1889", regions=('Sweden', 'Croatia', 'Germany', 'United Kingdom', 'France', 'Estonia', 'Norway')),
    dict(epithet="norei", new=True, heading="Ophion norei Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:5425028E-9DCF-4D80-99F9-59ECDA17AC00",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Öland, Mörbylånga, Hönstorp", regions=('Sweden',)),
    dict(epithet="obscuratus", heading="Ophion obscuratus Fabricius, 1798", author_raw="Fabricius, 1798", regions=('Sweden', 'United Kingdom', 'Germany')),
    dict(epithet="ocellaris", heading="Ophion ocellaris Ulbricht, 1926", author_raw="Ulbricht, 1926", regions=('Sweden', 'Croatia', 'Norway')),
    dict(epithet="paraparvulus", new=True, heading="Ophion paraparvulus Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:27180696-5ED4-4907-9603-0584ACEE7B66",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Blekinge, Karlskrona, Tullaretorpet", regions=('Sweden', 'Estonia', 'Norway')),
    dict(epithet="parvulus", heading="Ophion parvulus Kriechbaumer, 1879", author_raw="Kriechbaumer, 1879", regions=('Sweden', 'Italy', 'United Kingdom', 'Germany', 'Estonia')),
    dict(epithet="paukkuneni", new=True, heading="Ophion paukkuneni Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:166B3CC0-E787-4045-885B-7DB3E9E4BA6C",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Bohuslän, Tossene, Stora Hultet", regions=('Sweden', 'Norway')),
    dict(epithet="perkinsi", heading="Ophion perkinsi Brock, 1982", author_raw="Brock, 1982", regions=('Sweden', 'Estonia', 'Norway')),
    dict(epithet="pteridis", heading="Ophion pteridis Kriechbaumer, 1879", author_raw="Kriechbaumer, 1879", regions=('Sweden', 'Germany', 'Estonia', 'Lithuania')),
    dict(epithet="scutellaris", heading="Ophion scutellaris Thomson, 1888", author_raw="Thomson, 1888", regions=('Sweden', 'Estonia', 'Norway')),
    dict(epithet="slaviceki", heading="Ophion slaviceki Kriechbaumer, 1892 stat. rev.", author_raw="Kriechbaumer, 1892 stat. rev.", regions=('Sweden', 'United Kingdom', 'Estonia', 'Norway', 'Lithuania')),
    dict(epithet="splendens", new=True, heading="Ophion splendens Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:C4C67AA3-D220-487F-9DE3-16244C907BC9",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Öland, Mörbylånga, Gamla skogsby, Diversitetsängen", regions=('Sweden', 'United Kingdom', 'Croatia')),
    dict(epithet="subarcticus", heading="Ophion subarcticus Hellén, 1926", author_raw="Hellén, 1926", regions=('Sweden',)),
    dict(epithet="sylvestris", new=True, heading="Ophion sylvestris Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:0300DD41-25C8-4585-8301-D89C2C78D810",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Västergötland, Habo, Aspåsen", regions=('Sweden', 'Finland', 'United Kingdom', 'Estonia', 'Norway')),
    dict(epithet="tenuicornis", new=True, heading="Ophion tenuicornis Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:C1A3799F-344E-49E3-AA66-3083A9D3FF27",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Sweden, Öland, Mörbylånga, Strandskogen", regions=('Sweden', 'Germany', 'Norway', 'Lithuania')),
    dict(epithet="vardali", new=True, heading="Ophion vardali Johansson sp. nov.",
         author_raw="Johansson sp. nov.", lsid="urn:lsid:zoobank.org:act:2395488B-9203-4CB7-BE81-62510D5989BA",
         sex="female", institution="NHRS", depository=NHRS,
         type_locality="Norway, Nordland, Bodø, Ausvika", regions=('Norway', 'Sweden')),
    dict(epithet="variegatus", heading="Ophion variegatus Rudow, 1883 stat. rev.", author_raw="Rudow, 1883 stat. rev.", regions=('Sweden', 'Finland', 'United Kingdom', 'Germany', 'France', 'Estonia', 'Bulgaria', 'Norway')),
    dict(epithet="ventricosus", heading="Ophion ventricosus Gravenhorst, 1829", author_raw="Gravenhorst, 1829", regions=('Sweden', 'France', 'Norway')),
    dict(epithet="wuestneii", heading="Ophion wuestneii Kriechbaumer, 1892", author_raw="Kriechbaumer, 1892", regions=('Sweden',)),
    ],
    keys=[dict(title="Identification key to the Swedish species of Ophion",
               start="Identification key to the Swedish species of Ophion", after="234 specimens produced barcodes",
               end=r"^Systematics$", region="Sweden")],
)

if __name__ == "__main__":
    run(PAPER)
