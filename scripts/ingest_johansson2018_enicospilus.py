"""
Ingest Johansson 2018, a review of the Swedish Enicospilus with three new species and a key
(Eur. J. Taxon. 483: 1-21, DOI 10.5852/ejt.2018.483, CC BY 3.0).

Read from the PDF in Zotero (item BLKDFKW5). E. cederbergi, E. intermedius and E. ryrholmi
were already in from the ZooBank import (source Johansson2018), names only. Each gets its
holotype (female, NHRS), type locality, records and treatment. E. intermedius is also known
from Croatia. The paper has no genus diagnosis.

The Discussion reports E. cerebrator, E. combustus, E. merdarius and E. myricae as new to
Sweden and gives E. adustus and E. inflexus as Swedish too, so each gets a Sweden record
(merdarius already had one). The key to the 11 Swedish species goes in.

Plazi never processed this paper (no Zenodo deposit, no GBIF records). The figure plates
are cropped from the PDF and added to the site's figures JSON by hand.

    python3 scripts/ingest_johansson2018_enicospilus.py --dry-run
    python3 scripts/ingest_johansson2018_enicospilus.py --apply
"""

from pathlib import Path

from ejt_ingest import add_records, run, species_id

NHRS = ("Swd_shm_nr", None)
SWEDISH = ("adustus", "cerebrator", "combustus", "inflexus", "merdarius", "myricae")


def sweden_records(cur, src, genus_id, apply):
    for epithet in SWEDISH:
        sid = species_id(cur, "Enicospilus", epithet)
        assert sid, epithet
        print(f"  Enicospilus {epithet} ({sid})")
        add_records(cur, sid, ("Sweden",), src, "Johansson 2018", apply)


PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/ZLPBWI32").glob("*.pdf")),
    first_page=1,
    source_key="Johansson2018",
    source=dict(authors="Johansson, Niklas", year=2018,
                title="Review of the Swedish <em>Enicospilus</em> (Hymenoptera; Ichneumonidae; Ophioninae) with "
                      "description of three new species and an illustrated key to species",
                journal="European Journal of Taxonomy", volume="483", pages="1-21",
                doi="10.5852/ejt.2018.483", zotero_key="BLKDFKW5"),
    note="Johansson 2018",
    article_id=483,
    genus="Enicospilus",
    genus_author="Stephens, 1835",
    genus_heading="Description of the new species",     # straight after the bare genus heading
    end_headings=("Discussion",),
    running_head=r"^JOHANSSON N\., Review of the Swedish Enicospilus|^European Journal of Taxonomy 483: 1–21",
    caption=r"(Figs?\.?|Table) [\d–, ]+\.",
    species=[
        dict(epithet="cederbergi", new=True, heading="Enicospilus cederbergi sp. nov.",
             author_raw="Johansson sp. nov.",
             lsid="urn:lsid:zoobank.org:act:9368EFAF-9601-4672-843F-A9EE71B82DB0",
             sex="female", institution="NHRS", depository=NHRS,
             type_locality="Sweden, Öland, Mörbylånga, Strandskogen",
             regions=("Sweden",)),
        dict(epithet="intermedius", new=True, heading="Enicospilus intermedius sp. nov.",
             author_raw="Johansson sp. nov.",
             lsid="urn:lsid:zoobank.org:act:08FEDAED-6F73-4BE9-BFEA-74EBD882B0E1",
             sex="female", institution="NHRS", depository=NHRS,
             type_locality="Sweden, Gotland, Kräklingbo, Torsburgen",
             regions=("Sweden", "Croatia")),
        dict(epithet="ryrholmi", new=True, heading="Enicospilus ryrholmi sp. nov.",
             author_raw="Johansson sp. nov.",
             lsid="urn:lsid:zoobank.org:act:75A2F3F0-0F8E-419A-A2D9-DD55298C7534",
             sex="female", institution="NHRS", depository=NHRS,
             type_locality="Sweden, Öland, Mörbylånga, Strandskogen",
             regions=("Sweden",)),
    ],
    keys=[dict(title="Identification key to the Swedish species of Enicospilus",
               start="Identification key to the Swedish species of Enicospilus", end=r"^Acknowledgements$", region="Sweden")],
    extra=sweden_records,
)

if __name__ == "__main__":
    run(PAPER)
