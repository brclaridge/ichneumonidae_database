"""
Ingest Alvarado 2022, Seticornuta in the Neotropical region, with a key to species
(Eur. J. Taxon. 839: 149-175, DOI 10.5852/ejt.2022.839.1939, CC BY 4.0).

Read from the PDF in Zotero (item 8DPYSQHT). The nine new species were already in
from the ZooBank import (source Alvarado2022), names only. Each gets its holotype
(all female), type locality, records and treatment. The four older Neotropical
species get the paper's diagnoses and material, and S. cortesi a Los Lagos record.
The genus gets the diagnosis and redescription, and the key to the Neotropical
species goes in. Plazi deposited Figs 1-11 on Zenodo.

The paper's jacutinga heading misspells the authors as "Arauco"; the key and ichdb
have Araujo & Penteado-Dias.

    python3 scripts/ingest_alvarado2022_seticornuta.py --dry-run
    python3 scripts/ingest_alvarado2022_seticornuta.py --apply
"""

from pathlib import Path

from ejt_ingest import run

NHMUK = ("Ukd_ldn_nhm", None)
USUC = ("Usa_lgn_emus", None)
MUSM = ("Pru_lma_usm", None)
SEMC = ("Usa_lrc_uk", None)
USNM = ("Usa_wst_usnm", None)
BOCAINA = "Brazil, São Paulo, São José do Barreiro, Serra da Bocaina, 1650 m"
TEUTONIA = "Brazil, Santa Catarina, Nova Teutônia"


def new(epithet, institution, depository, locality, regions):
    return dict(epithet=epithet, new=True, heading=f"Seticornuta {epithet} sp. nov.", author_raw="Alvarado sp. nov.",
                sex="female", institution=institution, depository=depository, type_locality=locality,
                regions=regions)


PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/UASZZEYQ").glob("*.pdf")),
    first_page=149,
    source_key="Alvarado2022",
    source=dict(authors="Alvarado, Mabel", year=2022,
                title="Darwin wasps of the genus <em>Seticornuta</em> Morley, 1913 (Ichneumonidae: Metopiinae) in "
                      "the Neotropical region, with a key to species",
                journal="European Journal of Taxonomy", volume="839", pages="149-175",
                doi="10.5852/ejt.2022.839.1939", zotero_key="8DPYSQHT"),
    note="Alvarado 2022",
    article_id=1939,
    genus="Seticornuta",
    genus_author="Morley, 1913",
    genus_heading="Genus Seticornuta Morley, 1913",
    end_headings=("Key to species of Seticornuta Morley, 1913 occurring in the Neotropical region", "Discussion"),
    running_head=r"^ALVARADO M\., Darwin wasps of the genus Seticornuta|^European Journal of Taxonomy 839: 149–175",
    species=[
        dict(epithet="altamirae", heading="Seticornuta altamirae Gauld & Sithole, 2002",
             author_raw="Gauld & Sithole, 2002"),
        new("anchanchu", "NHMUK", NHMUK, "Bolivia, Santa Cruz, Los Volcanes field station, 18°6′ S, 63°36′ W, 1000 m",
            ("Bolivia", "Bolivia-Santa Cruz")),
        new("carinata", "USUC", USUC, BOCAINA, ("Brazil", "Brazil-São Paulo")),
        dict(epithet="cortesi", heading="Seticornuta cortesi Porter, 1998", author_raw="Porter, 1998",
             regions=("Chile-Los Lagos",)),
        dict(epithet="cryptica", heading="Seticornuta cryptica Gauld & Sithole, 2002",
             author_raw="Gauld & Sithole, 2002"),
        new("cuckoo", "USUC", USUC, "Ecuador, Ascázubi / Pito, 2600 m", ("Ecuador", "Ecuador-Pichincha")),
        new("curupira", "USUC", USUC, TEUTONIA, ("Brazil", "Brazil-Santa Catarina")),
        new("flava", "NHMUK", NHMUK, TEUTONIA, ("Brazil", "Brazil-Santa Catarina")),
        dict(epithet="jacutinga", heading="Seticornuta jacutinga Arauco & Penteado-Dias, 2012",
             author_raw="Araujo & Penteado-Dias, 2012"),
        new("muqui", "MUSM", MUSM,
            "Peru, Apurímac, Mina Las Bambas, Sector Saqrapeña, 14°4′37″ S, 72°18′33″ W, 4265 m",
            ("Peru", "Peru-Apurímac")),
        new("nigroflava", "SEMC", SEMC, "Guatemala, Huehuetenango, Puerta del Cielo, 15.55307, -91.60338, 3400 m",
            ("Guatemala", "Guatemala-Huehuetenango")),
        new("quilmes", "USNM", USNM, "Argentina, Tucumán, Dpto. Tafí", ("Argentina",)),
        new("rufa", "USUC", USUC, BOCAINA, ("Brazil", "Brazil-São Paulo")),
    ],
    keys=[dict(title="Key to species of Seticornuta Morley, 1913 occurring in the Neotropical region",
               region="Neotropical",
               start="Key to species of Seticornuta Morley, 1913 occurring in the Neotropical region",
               end=r"^Seticornuta altamirae Gauld & Sithole, 2002$")],
    figures={1: 7195160, 2: 7195164, 3: 7195166, 4: 7195168, 5: 7195172, 6: 7195176, 7: 7195178, 8: 7195182,
             9: 7195184, 10: 7195188, 11: 7195190},
    figure_species={1: ("Seticornuta", "anchanchu"), 2: ("Seticornuta", "carinata"), 3: ("Seticornuta", "cuckoo"),
                    4: ("Seticornuta", "curupira"), 5: ("Seticornuta", "flava"), 6: ("Seticornuta", "muqui"),
                    7: ("Seticornuta", "nigroflava"), 8: ("Seticornuta", "quilmes"), 9: ("Seticornuta", "rufa")},
)

if __name__ == "__main__":
    run(PAPER)
