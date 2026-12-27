"""
Ingest Ranjith et al. 2026, a revision of Cisaris with 21 new species and a key
(Eur. J. Taxon. 1137: 1-83, DOI 10.5852/ejt.2026.1137.3372, CC BY 4.0).

Read from the journal's PDF (data/pensoft_cache/ejt/, not in Zotero yet). Nothing from the paper
was in ichdb, so the `before` hook creates its source and the 21 new species. It also adds the
four Vietnamese species of Pham & Cao 2025 (Zootaxa 5683: 573-583, not open), which the key
needs: names, authorship and the country, from its abstract and this paper.

Two Distribution lines contradict the type data: thailandensis (holotype and paratype from
Thailand) says "India (Nagaland)" and unidens (holotype from Selangor, Malaysia) says "Thailand".
Records follow the specimens, and the treatment text marks both lines [sic].

The abstract once spells pichyangkurai "pichyankurai"; the heading, key and captions have the g.
The character states the paper gives once for all species are appended to the genus treatment.
Zenodo refuses this network, so the plates come from the PDF and are added to the site's figures
JSON by the site's scripts/wire_ranjith2026_cisaris.py.

    python3 scripts/ingest_ranjith2026_cisaris.py --dry-run
    python3 scripts/ingest_ranjith2026_cisaris.py --apply
"""

from pathlib import Path

from ejt_ingest import OD_ROLE, cite, run, species_id, treatments
from reclassify import _log_change

ZSIK = ("ZSIK", ("Ida_clc_wgfrs", None))
QSBG = ("QSBG", ("Tld_cmi_qsbg", None))
CUMZ = ("CUMZ", ("Tld_bkk_cumz", "Chulalongkorn University Museum of Natural History, Bangkok, Thailand."))
NOTE = "Ranjith et al. 2026"
PROVINCES = ("Chanthaburi", "Chiang Mai", "Kanchanaburi", "Nakhon Ratchasima", "Phetchaburi", "Ratchaburi")
PHAM = dict(citation_key="Pham2025_cisaris", authors="Pham, Nhi Thi; Cao, Nga Thi Quynh", year=2025,
            title="First record of the genus <em>Cisaris</em> Townes (Ichneumonidae: Phygadeuontinae) from "
                  "Vietnam, with descriptions of four new species",
            journal="Zootaxa", volume="5683", pages="573-583", doi="10.11646/zootaxa.5683.4.7")
FIXED = "Fixed character states of Cisaris unless otherwise stated"


def new(epithet, author, museum, locality, regions, lsid):
    return dict(epithet=epithet, new=True, author=author, heading=f"Cisaris {epithet} {author} sp. nov.",
                author_raw=f"{author} sp. nov.", sex="female", institution=museum[0], depository=museum[1],
                type_locality=locality, regions=regions, lsid=f"urn:lsid:zoobank.org:act:{lsid}")


SPECIES = [
    new('confluens', 'Ranjith', ZSIK, "India, Arunachal Pradesh, Nyereng",
        ('India', 'India-Arunachal Pradesh'),
        "A22DE6C0-E1E8-4406-83A3-2D9B284D6F1A"),
    new('dhithyae', 'Ranjith', QSBG, "Thailand, Phetchaburi, Kaeng Krachan National Park",
        ('Thailand', 'Thailand-Phetchaburi', 'Thailand-Chiang Mai'),
        "F340888C-449F-4D08-B2FB-462AE291FDF1"),
    new('divergens', 'Ranjith', CUMZ, "Thailand, Nakhon Ratchasima, Khao Yai National Park",
        ('Thailand', 'Thailand-Nakhon Ratchasima', 'Thailand-Chiang Mai'),
        "CEE8F182-2C30-46A8-8DA5-A267B288005D"),
    new('felis', 'Ranjith', ZSIK, "India, Arunachal Pradesh, Ramsing",
        ('India', 'India-Arunachal Pradesh'),
        "386B99B8-4929-4428-BE7D-EF3269F1A607"),
    new('ferrugineus', 'Ranjith', QSBG, "Thailand, Chiang Mai, Doi Pha Hom Pok National Park",
        ('Thailand', 'Thailand-Chiang Mai'),
        "B96DE5D8-7456-4F38-9F03-77A26BEF9672"),
    new('khaoyaiensis', 'Ranjith', CUMZ, "Thailand, Nakhon Ratchasima, Khao Yai National Park, 14.471° N, 101.373° E, 779 m",
        ('Thailand', 'Thailand-Nakhon Ratchasima'),
        "CF7D0B44-99C1-4125-B32E-173B62375EA7"),
    new('levis', 'Ranjith, Quicke & Butcher', CUMZ, "Thailand, Nan, Pua, Doi Phu Kha National Park",
        ('Thailand', 'Thailand-Nan', 'Thailand-Ratchaburi', 'Thailand-Chiang Mai', 'Thailand-Nakhon Ratchasima'),
        "2E5F8C84-B4DB-4040-9699-AC934880C0BD"),
    new('nigrorufus', 'Ranjith', QSBG, "Thailand, Chiang Mai, Doi Chiang Dao National Park",
        ('Thailand', 'Thailand-Chiang Mai'),
        "CE8FB597-8324-4C1C-AE0C-E56575A2B00F"),
    new('obscuratus', 'Ranjith', CUMZ, "Thailand, Nakhon Ratchasima, Khao Yai National Park, 14.426° N, 101.385° E, 697 m",
        ('Thailand', 'Thailand-Nakhon Ratchasima'),
        "9A00B0D1-3E2F-4388-A28F-B0F0DB4C9568"),
    new('pichyangkurai', 'Ranjith, Quicke & Butcher', CUMZ, "Thailand, Nan, Pua, Doi Phu Kha National Park",
        ('Thailand', 'Thailand-Nan'),
        "626A39C8-AFAA-492A-82D3-39E890A69141"),
    new('prasanthi', 'Ranjith', QSBG, "Thailand, Chiang Mai, Doi Chiang Dao National Park",
        ('Thailand', 'Thailand-Chiang Mai'),
        "E9CD40AA-8806-48BA-B37F-882C76A08EA5"),
    new('propodealis', 'Ranjith', QSBG, "Thailand, Chiang Mai, Doi Pha Hom Pok National Park",
        ('Thailand', 'Thailand-Chiang Mai'),
        "1FEAE856-9FDA-4AF2-8BA0-B0B58BEB6F82"),
    new('punctatus', 'Ranjith', ZSIK, "India, Nagaland, Phek, Zapami Village, 25.533° N, 94.244° E",
        ('India', 'India-Nagaland'),
        "5615E297-CFC5-4047-93A4-5FB5BF1B9411"),
    new('pustulatus', 'Ranjith', ZSIK, "India, Nagaland, Pfutsero, Zapami",
        ('India', 'India-Nagaland'),
        "35C6F41F-2C80-458B-8A9D-BA8216DAF998"),
    new('rashatasakhoni', 'Ranjith, Quicke & Butcher', CUMZ, "Thailand, Nan, Pua, Doi Phu Kha National Park",
        ('Thailand', 'Thailand-Nan', 'Thailand-Nakhon Ratchasima', 'Thailand-Chiang Mai'),
        "1AF133E4-6444-4D10-B92E-01889570A9AF"),
    new('reshmae', 'Ranjith', QSBG, "Thailand, Kanchanaburi, Khuen Srinagarindra",
        ('Thailand', 'Thailand-Kanchanaburi', 'Thailand-Chanthaburi'),
        "C935733D-63B9-4B92-9E36-5408ABFD6113"),
    new('sharkeyi', 'Ranjith', CUMZ, "Thailand, Nakhon Ratchasima, Khao Yai National Park, 14.426° N, 101.385° E, 697 m",
        ('Thailand', 'Thailand-Nakhon Ratchasima'),
        "A757DD63-28BE-47AD-BC86-ACE258F37E9C"),
    new('striatus', 'Ranjith, Quicke & Butcher', CUMZ, "Thailand, Nakhon Ratchasima, Wang Nam Khiao, Udom Sap, Sakaerat Environmental Research Station",
        ('Thailand', 'Thailand-Nakhon Ratchasima', 'Thailand-Nan', 'Thailand-Chiang Mai'),
        "1F647C32-8FB7-4692-B4B8-91145AB60D9B"),
    new('thailandensis', 'Ranjith, Quicke & Butcher', CUMZ, "Thailand, Nakhon Ratchasima, Wang Nam Khiao, Udom Sap, Sakaerat Environmental Research Station",
        ('Thailand', 'Thailand-Nakhon Ratchasima'),
        "A5765135-95D3-477A-B184-495F066778CE"),
    new('transversalis', 'Ranjith', QSBG, "Thailand, Chanthaburi, Khao Khitchakut National Park",
        ('Thailand', 'Thailand-Chanthaburi'),
        "09DE4CEB-93E7-4708-847E-CD8C490D4784"),
    new('unidens', 'Ranjith', CUMZ, "Malaysia, Selangor, Gombak Field Studies Centre, 3.3167° N, 101.75° E",
        ('Malaysia', 'Malaysia-Selangor'),
        "5BDEE2FF-82BA-4E7F-BC53-48CF6CE3F835"),
]


def source(cur, fields):
    row = cur.execute("SELECT id FROM sources WHERE citation_key = ?", (fields["citation_key"],)).fetchone()
    if row:
        return row[0]
    print(f"  new source {fields['citation_key']}")
    cur.execute(f"INSERT INTO sources ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
                list(fields.values()))
    return cur.lastrowid


def add_species(cur, epithet, author, year, src, lsid=None):
    if species_id(cur, "Cisaris", epithet):
        return
    gid = cur.execute("SELECT id FROM genera WHERE name = 'Cisaris' AND subgenus IS NULL").fetchone()[0]
    print(f"  new species Cisaris {epithet} {author}, {year}")
    cur.execute("INSERT INTO species (genus_id, epithet, author, year, status, source_id, zoobank_lsid) "
                "VALUES (?, ?, ?, ?, 'valid', ?, ?)", (gid, epithet, author, year, src, lsid))
    sid = cur.lastrowid
    _log_change(cur, "species", sid, "insert", None, {"epithet": epithet, "author": author, "year": year}, src, NOTE)
    cite(cur, "species", sid, src, OD_ROLE)
    return sid


def before(cur, src, apply):
    """Rows the shared steps expect. A dry run writes them too, then rolls back."""
    for p in PROVINCES:
        name = f"Thailand-{p}"
        if not cur.execute("SELECT 1 FROM regions WHERE name = ?", (name,)).fetchone():
            print(f"  new region {name}")
            add_region(cur, name)
    for s in SPECIES:
        add_species(cur, s["epithet"], s["author"], 2026, src, s["lsid"])
    pham = source(cur, PHAM)
    for epithet in ("carinatus", "robustus", "rugosus", "tergalis"):
        sid = add_species(cur, epithet, "Pham & Cao", 2025, pham)
        if sid:
            cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                        "VALUES (?, 'Cisaris', '', 'current combination')", (sid,))
            cite(cur, "species_combinations", cur.lastrowid, pham)
            region = cur.execute("SELECT id FROM regions WHERE name = 'Vietnam'").fetchone()[0]
            cur.execute("INSERT INTO distributions (species_id, region_id, source_id, notes) VALUES (?, ?, ?, ?)",
                        (sid, region, pham, "Pham & Cao 2025"))
            cite(cur, "distributions", cur.lastrowid, pham)


def add_region(cur, name):
    parent = cur.execute("SELECT id FROM regions WHERE name = ?", (name.split("-")[0],)).fetchone()[0]
    cur.execute("INSERT INTO regions (name, region_type, parent_region_id) VALUES (?, 'subdivision', ?)", (name, parent))


def extra(cur, src, genus_id, apply):
    """Mark the two wrong Distribution lines, and give the genus the shared character states."""
    if not apply:
        return
    for epithet, printed, note in (("thailandensis", "India (Nagaland).", "[sic: the types are from Thailand]"),
                                   ("unidens", "Thailand.", "[sic: the holotype is from Malaysia]")):
        sid = species_id(cur, "Cisaris", epithet)
        tid, body = cur.execute("SELECT id, body_md FROM monograph_treatments WHERE source_id = ? "
                                "AND linked_species_id = ?", (src, sid)).fetchone()
        if note in body:
            continue
        head, sep, tail = body.rpartition("Distribution")
        assert sep and tail.count(printed) == 1, (epithet, tail)
        cur.execute("UPDATE monograph_treatments SET body_md = ? WHERE id = ?",
                    (head + sep + tail.replace(printed, f"{printed} {note}"), tid))
    tid, body = cur.execute("SELECT id, body_md FROM monograph_treatments WHERE source_id = ? AND taxon_kind = 'genus' "
                            "AND linked_genus_id = ?", (src, genus_id)).fetchone()
    if "Fixed character states" not in body:
        fixed = treatments(PAPER)["Description of new species"].replace(FIXED, "").strip()
        cur.execute("UPDATE monograph_treatments SET body_md = ? WHERE id = ?",
                    (f"{body}\n\n**Fixed character states** {fixed}", tid))


PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=Path(__file__).resolve().parent.parent / "data/pensoft_cache/ejt/Ranjith2026_ejt1137.pdf",
    first_page=1,
    from_page=6,     # the specimen table on pp. 4-6 prints some species headings
    source_key="Ranjith2026",
    source=dict(authors="Ranjith, A. P.; Quicke, Donald L. J.; Priyadarsanan, Dharma Rajan; Hebert, Paul D. N.; "
                        "Butcher, Buntika A.", year=2026,
                title="Revision of the Darwin wasp genus <em>Cisaris</em> Townes, 1970 (Ichneumonidae: "
                      "Phygadeuontinae) with description of 21 new species",
                journal="European Journal of Taxonomy", volume="1137", pages="1-83",
                doi="10.5852/ejt.2026.1137.3372"),
    note=NOTE,
    article_id=3372,
    genus="Cisaris",
    genus_author="Townes, 1970",
    genus_heading="Genus Cisaris Townes, 1970",
    end_headings=("Key to females of species of Cisaris Townes, 1970", "Description of new species",
                  "Phylogenetic analysis"),
    running_head=r"^RANJITH A\.P\. et al\., Revision of Cisaris|^European Journal of Taxonomy 1137: 1–83",
    caption=r"(Fig\. \d+\. (Cisaris|Maximum)|Table \d+\.)",
    text_fixes={"2mcu": "2m-cu"},
    species=SPECIES,
    keys=[dict(title="Key to females of species of Cisaris Townes, 1970",
               start="Key to females of species of Cisaris Townes, 1970", end=r"^Description of new species$")],
    before=before,
    extra=extra,
)

if __name__ == "__main__":
    run(PAPER)
