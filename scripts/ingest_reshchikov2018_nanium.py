"""
Ingest Reshchikov, Sääksjärvi & Pollet 2018, a review of the New World genus Nanium
(Eur. J. Taxon. 459: 1-18, DOI 10.5852/ejt.2018.459, CC BY 3.0).

Read from the PDF in Zotero (item ZZ2Q4ZFD). N. atitlanensis and N. medianum were
already in from the ZooBank import (source Reshchikov2018), names only. Each gets
its holotype (female; ZMUT and RBINS), type locality, records and treatment. The
five older species get the paper's diagnoses and material as treatments, and
N. capitatum its first Minnesota record. The genus gets the updated diagnosis, and
the key to all seven species goes in. Plazi deposited Figs 1-8 on Zenodo.

The paper prints N. capitatum as "Townes, 1967"; ichdb keeps Cresson, 1864.
ZMUT had no depository code yet and gets Fld_trk_zmut, after the Taxapad pattern.

    python3 scripts/ingest_reshchikov2018_nanium.py --dry-run
    python3 scripts/ingest_reshchikov2018_nanium.py --apply
"""

from pathlib import Path

from ejt_ingest import run

ZMUT = ("Fld_trk_zmut", "Zoological Museum, University of Turku, Turku, Finland.")
RBINS = ("Bgm_bxl_irsn", None)

PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/23F94YN3").glob("*.pdf")),
    first_page=1,
    source_key="Reshchikov2018",
    source=dict(authors="Reshchikov, Alexey; Sääksjärvi, Ilari E.; Pollet, Marc", year=2018,
                title="Review of the New World genus <em>Nanium</em> Townes, 1967 (Hymenoptera: Ichneumonidae: "
                      "Ctenopelmatinae), with two new species from the Neotropical region",
                journal="European Journal of Taxonomy", volume="459", pages="1-18",
                doi="10.5852/ejt.2018.459", zotero_key="ZZ2Q4ZFD"),
    note="Reshchikov et al. 2018",
    article_id=459,
    genus="Nanium",
    genus_author="Townes, 1967",
    genus_heading="Genus Nanium Townes, 1967",
    end_headings=("Identification key to the species of Nanium", "Discussion"),
    running_head=r"^RESHCHIKOV A\. et al\., Neotropical Nanium|^European Journal of Taxonomy 459: 1–18",
    species=[
        dict(epithet="atitlanensis", new=True, heading="Nanium atitlanensis Reshchikov & Sääksjärvi sp. nov.",
             author_raw="Reshchikov & Sääksjärvi sp. nov.",
             lsid="urn:lsid:zoobank.org:act:D06E464A-EB70-4805-B612-F6C8AE030443",
             sex="female", institution="ZMUT", depository=ZMUT,
             type_locality="Guatemala, Suchitepéquez, 4 km S of Volcán Atitlán, 14.54852° N, 91.19331° W, "
                           "1590 m, wet cloud forest",
             regions=("Guatemala", "Guatemala-Sololá")),
        dict(epithet="capitatum", heading="Nanium capitatum Townes, 1967", author_raw="(Cresson, 1864)",
             regions=("U.S.A.-Minnesota",)),
        dict(epithet="huberthi", heading="Nanium huberthi Gauld, 1997", author_raw="Gauld, 1997"),
        dict(epithet="mairenai", heading="Nanium mairenai Gauld, 1997", author_raw="Gauld, 1997"),
        dict(epithet="medianum", new=True, heading="Nanium medianum Reshchikov & Sääksjärvi sp. nov.",
             author_raw="Reshchikov & Sääksjärvi sp. nov.",
             lsid="urn:lsid:zoobank.org:act:4FF453E7-AD7F-4964-A5A4-CF0B4D481048",
             sex="female", institution="RBINS", depository=RBINS,
             type_locality="Ecuador, Podocarpus Parque Nacional, Cajanuma, trail Bosque Nublado, 2750 m",
             regions=("Ecuador", "Ecuador-Loja")),
        dict(epithet="nogueri", heading="Nanium nogueri Gauld, 1997", author_raw="Gauld, 1997"),
        dict(epithet="oriasi", heading="Nanium oriasi Gauld, 1997", author_raw="Gauld, 1997"),
    ],
    keys=[dict(title="Identification key to the species of Nanium",
               start="Identification key to the species of Nanium", end=r"^Fig\. 1\.")],
    text_fixes={"diamondshaped": "diamond-shaped"},
    figures={1: 1468696, 2: 1468698, 3: 1468700, 4: 1468702, 5: 1468704, 6: 1468706, 7: 1468708, 8: 1468710},
    figure_species={1: ("Nanium", "atitlanensis"), 2: ("Nanium", "capitatum"), 3: ("Nanium", "capitatum"),
                    4: ("Nanium", "huberthi"), 5: ("Nanium", "medianum"), 6: ("Nanium", "nogueri"),
                    7: ("Nanium", "oriasi")},
)

if __name__ == "__main__":
    run(PAPER)
