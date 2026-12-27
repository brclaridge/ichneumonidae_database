"""
Ingest Sheng, Sun, Zhang & Liang 2016, three new Notosemus from China and a key to the world species
(Eur. J. Taxon. 209: 1-19, DOI 10.5852/ejt.2016.209, CC BY 3.0).

Read from the PDF in Zotero (item ZD5LG7FX). N. albimaculatus, N. planus and N. wugongicus
were already in from the ZooBank import (source Sheng2016_1), names only. Each gets its
holotype (female, GSFPM), type locality, records and treatment. Four older species get the
paper's diagnoses and material as treatments: N. bohemani with its first Chinese record
(Ningxia) and its first host, Zeiraphera griseana on Larix principis-rupprechtii; N. inornatus,
N. polyambonios and N. variegatus. The genus gets its diagnosis and the key to all eight
species goes in.

Plazi never processed this paper (no Zenodo deposit, no GBIF records), so it has no figures
here. The seven plates are cropped from the PDF and added to the site's figures JSON by hand.

The paper says the N. variegatus holotype is a female, not the male Tosquinet described;
ichdb already records it as female.

    python3 scripts/ingest_sheng2016_notosemus.py --dry-run
    python3 scripts/ingest_sheng2016_notosemus.py --apply
"""

from pathlib import Path

from ejt_ingest import run

GSFPM = ("Cna_syg_mf", None)

PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/EDQS42PK").glob("*.pdf")),
    first_page=1,
    source_key="Sheng2016_1",
    source=dict(authors="Sheng, Mao-Ling; Sun, Shu-Ping; Zhang, Ying; Liang, Yan-Ping", year=2016,
                title="Three new species of the genus <em>Notosemus</em> Förster, 1869 (Hymenoptera, "
                      "Ichneumonidae, Ichneumoninae) from China, with a key to the world species",
                journal="European Journal of Taxonomy", volume="209", pages="1-19",
                doi="10.5852/ejt.2016.209", zotero_key="ZD5LG7FX"),
    note="Sheng et al. 2016",
    article_id=209,
    genus="Notosemus",
    genus_author="Förster, 1869",
    genus_heading="Genus Notosemus Förster, 1869",
    end_headings=("Key to species of Notosemus Förster, 1869", "Discussion"),
    running_head=r"^SHENG M\.-L\. et al\., Species of the genus Notosemus|^European Journal of Taxonomy 209: 1–19",
    caption=r"(Figs?|Table) [\d–, ]+\.",
    species=[
        dict(epithet="albimaculatus", new=True, heading="Notosemus albimaculatus Sheng & Sun, sp. nov.",
             author_raw="Sheng & Sun, sp. nov.",
             lsid="urn:lsid:zoobank.org:act:11838933-E2C5-4524-8BA1-F187CEEE9DEE",
             sex="female", institution="GSFPM", depository=GSFPM,
             type_locality="China, Xizang Autonomous Region, Bomi, 2750 m",
             regions=("China-Xizang", "China")),
        dict(epithet="planus", new=True, heading="Notosemus planus Sheng & Sun, sp. nov.",
             author_raw="Sheng & Sun, sp. nov.",
             lsid="urn:lsid:zoobank.org:act:2254FFA5-96BB-4B24-9870-1A8DA7CD1D6A",
             sex="female", institution="GSFPM", depository=GSFPM,
             type_locality="China, Xizang Autonomous Region, Shangcaiyu, 1690 m",
             regions=("China-Xizang", "China")),
        dict(epithet="bohemani", heading="Notosemus bohemani (Wesmael, 1855)", author_raw="(Wesmael, 1855)",
             regions=("China", "China-Ningxia")),
        dict(epithet="inornatus", heading="Notosemus inornatus Gokhman, 1993", author_raw="Gokhman, 1993"),
        dict(epithet="polyambonios", heading="Notosemus polyambonios Kusigemati, 1986",
             author_raw="Kusigemati, 1986"),
        dict(epithet="variegatus", heading="Notosemus variegatus (Tosquinet, 1903)", author_raw="(Tosquinet, 1903)"),
        dict(epithet="wugongicus", new=True, heading="Notosemus wugongicus Sheng & Sun, sp. nov.",
             author_raw="Sheng & Sun, sp. nov.",
             lsid="urn:lsid:zoobank.org:act:CC6D1283-7BD4-44B9-8988-5C10D86D78ED",
             sex="female", institution="GSFPM", depository=GSFPM,
             type_locality="China, Jiangxi Province, Pingxiang, Wugongshan, 1350 m",
             regions=("China-Jiangxi", "China")),
    ],
    keys=[dict(title="Key to species of Notosemus Förster, 1869",
               start="Key to species of Notosemus Förster, 1869", end=r"^Discussion$")],
    hosts={"bohemani": [("Tortricidae", "Zeiraphera", "griseana", "Larix principis-rupprechtii",
                         "reared from pupae, Ningxia, China")]},
    text_fixes={"(Fig. 2）": "(Fig. 2)"},
)

if __name__ == "__main__":
    run(PAPER)
