"""
Ingest Reshchikov & Alvarado 2022, two new Exetastes from the Peruvian Andes
(Eur. J. Taxon. 806: 52-63, DOI 10.5852/ejt.2022.806.1701, CC BY 4.0).

Read from the PDF in Zotero (item XKYMKN85). E. andensis and E. tullu were already
in from the ZooBank import (source Reshchikov2022_2), names only. Each gets its
holotype (female, MUSM), type locality at Wayquecha Biological Station, Cusco, a
Peru record and its treatment; the genus gets the paper's updated diagnosis. The
paper has no key. Plazi deposited Figs 1-4 on Zenodo.

    python3 scripts/ingest_reshchikov2022_exetastes.py --dry-run
    python3 scripts/ingest_reshchikov2022_exetastes.py --apply
"""

from pathlib import Path

from ejt_ingest import run

MUSM = ("Pru_lma_usm", "The Natural History Museum, University of San Marcos, Lima, Peru.")
WAYQUECHA = "Peru, Cusco Region, Wayquecha Biological Station, Andean Cloud Forest"

PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/XH2AWUQV").glob("*.pdf")),
    first_page=52,
    source_key="Reshchikov2022_2",
    source=dict(authors="Reshchikov, Alexey; Alvarado, Mabel", year=2022,
                title="Two new species of <em>Exetastes</em> (Hymenoptera: Ichneumonidae: Banchinae) from the "
                      "Peruvian Andes",
                journal="European Journal of Taxonomy", volume="806", pages="52-63",
                doi="10.5852/ejt.2022.806.1701", zotero_key="XKYMKN85"),
    note="Reshchikov & Alvarado 2022",
    article_id=1701,
    genus="Exetastes",
    genus_author="Gravenhorst, 1829",
    genus_heading="Genus Exetastes Gravenhorst, 1829",
    end_headings=("Discussion",),
    running_head=r"^RESHCHIKOV A\. & ALVARADO M\., Two new species|^European Journal of Taxonomy 806: 52–63",
    species=[
        dict(epithet="andensis", new=True, heading="Exetastes andensis sp. nov.",
             author_raw="Reshchikov & Alvarado sp. nov.",
             lsid="urn:lsid:zoobank.org:act:F4191926-8B12-454B-B4D6-F1F0C43521E8",
             sex="female", institution="MUSM", depository=MUSM,
             type_locality=f"{WAYQUECHA}, 13.17448° S, 71.58691° W, 2865 m",
             regions=("Peru", "Peru-Cusco")),
        dict(epithet="tullu", new=True, heading="Exetastes tullu sp. nov.",
             author_raw="Reshchikov & Alvarado sp. nov.",
             lsid="urn:lsid:zoobank.org:act:22591EEF-C304-4EDD-A772-5D83166F7F16",
             sex="female", institution="MUSM", depository=MUSM,
             type_locality="Peru, Cusco Region, Wayquecha Biological Station, 13.175° S, 71.581° W, 2692 m",
             regions=("Peru", "Peru-Cusco")),
    ],
    text_fixes={"kiteshaped": "kite-shaped", "(l.l–1.4": "(1.1–1.4", "selerotized": "sclerotized"},
    figures={1: 6384514, 2: 6384518, 3: 6384524, 4: 6384526},
    figure_species={2: ("Exetastes", "andensis"), 3: ("Exetastes", "tullu")},
)

if __name__ == "__main__":
    run(PAPER)
