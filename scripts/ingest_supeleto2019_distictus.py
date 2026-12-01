"""
Ingest Supeleto, Santos & Aguiar 2019, a revision of Distictus with ten new species
(Eur. J. Taxon. 542: 1-64, DOI 10.5852/ejt.2019.542, CC BY 4.0).

Read from the PDF in Zotero (item 79FQ978C). The ten new species were already in
from the ZooBank import (source Supeleto2019), names only. Each gets its holotype
(female, except the male holotype of D. caligaris), type locality, records and
treatment. D. mexicanus and D. tibialis get the paper's treatments and records
(Guatemala for mexicanus; seven Brazilian states and Peru for tibialis). The genus
gets the diagnosis and redescription, and both keys (females, males) go in.
Plazi deposited Figs 1-17 on Zenodo.

Taxonomic act: Distictus aurantium Santos & Aguiar, 2008 is transferred to
Mallochia as M. aurantia comb. nov., the ending changed to agree with Mallochia
(Yu et al. 2012 had made it aurantius). The species keeps its ichdb id.

Also designated, and kept in the treatment text only: a neotype for Mesostenus
tibialis Brullé (DZUP, Curitiba), the original type being lost.

The male key prints "Distictus tibialis sp. nov." at couplet 5; it is Brullé's
species and the lead is linked to it.

    python3 scripts/ingest_supeleto2019_distictus.py --dry-run
    python3 scripts/ingest_supeleto2019_distictus.py --apply
"""

from pathlib import Path

from ejt_ingest import run

USUC = ("Usa_lgn_emus", None)
UFES = ("Bzl_vtr_ufes", None)
CNCI = ("Cnd_otw_cnc", None)
AMNH = ("Usa_nyc_amnh", None)


def new(epithet, sex, institution, depository, locality, regions):
    return dict(epithet=epithet, new=True, heading=f"Distictus {epithet} sp. nov.",
                author_raw="Supeleto, Santos & Aguiar sp. nov.", sex=sex, institution=institution,
                depository=depository, type_locality=locality, regions=regions)


def brazil(*states):
    return ("Brazil",) + tuple(f"Brazil-{s}" for s in states)


PAPER = dict(
    title=__doc__.split("\n\n")[0],
    pdf=next(Path("/home/brandon/Zotero_2022-09-25/storage/SCI24CFA").glob("*.pdf")),
    first_page=1,
    source_key="Supeleto2019",
    source=dict(authors="Supeleto, Fernanda A.; Santos, Bernardo F.; Aguiar, Alexandre P.", year=2019,
                title="Revision of <em>Distictus</em> Townes, 1966 (Hymenoptera, Ichneumonidae, Cryptinae), with "
                      "descriptions of ten new species",
                journal="European Journal of Taxonomy", volume="542", pages="1-64",
                doi="10.5852/ejt.2019.542", zotero_key="79FQ978C"),
    note="Supeleto et al. 2019",
    article_id=542,
    genus="Distictus",
    genus_author="Townes, 1966",
    genus_heading="Genus Distictus Townes, 1966",
    end_headings=("Genus Mallochia Viereck, 1912", "Keys to species of Distictus Townes, 1966",
                  "Descriptions of species in Distictus", "Discussion"),
    running_head=r"^SUPELETO F\.A\. et al\., Revision of Distictus|^European Journal of Taxonomy 542: 1–64",
    transfers=[dict(from_genus="Distictus", from_epithet="aurantius", to_genus="Mallochia", to_epithet="aurantia",
                    original_genus="Distictus", original_note="original combination, as Distictus aurantium")],
    species=[
        dict(epithet="aurantia", genus="Mallochia", heading="Mallochia aurantia (Santos & Aguiar, 2008) comb. nov.",
             author_raw="(Santos & Aguiar, 2008)",
             regions=brazil("Bahia", "Espírito Santo") + ("Argentina", "Uruguay")),
        new("apaensis", "female", "CNCI", CNCI, "Bolivia, La Paz, Chulumani, Apa-Apa, 16°22′ S, 67°30′ W, 1800 m",
            ("Bolivia", "Bolivia-La Paz")),
        new("ardens", "female", "USUC", USUC, "Peru, Cusco, Machu Picchu", ("Peru", "Peru-Cusco")),
        new("asterios", "female", "USUC", USUC, "Ecuador, Tungurahua, Baños, Runtun",
            ("Ecuador", "Ecuador-Tungurahua")),
        new("ateles", "female", "USUC", USUC, "Brazil, Rio de Janeiro, Guanabara, Represa Rio Grande",
            brazil("Pará", "Mato Grosso", "Minas Gerais", "Rio de Janeiro", "Espírito Santo")),
        new("caligaris", "male", "USUC", USUC, "Peru, Cusco, Avispas, near Marcapata", ("Peru", "Peru-Cusco")),
        new("commatus", "female", "USUC", USUC,
            "Colombia, Magdalena, PNN Santa Marta, El Ramo, 10°48′40″ N, 73°39′32″ W, 2500 m",
            ("Colombia", "Colombia-Magdalena")),
        new("daelus", "female", "USUC", USUC, "Venezuela, Mérida, Tabay, 2200 m",
            ("Venezuela", "Venezuela-Mérida", "Venezuela-Lara")),
        dict(epithet="mexicanus", heading="Distictus mexicanus Kasparyan & Ruíz-Cancino, 2005",
             author_raw="Kasparyan & Ruíz-Cancino, 2005", regions=("Guatemala",)),
        new("notabilis", "female", "AMNH", AMNH, "Peru, Huánuco, Tingo María, 2200 ft", ("Peru", "Peru-Huánuco")),
        new("paratibialis", "female", "UFES", UFES, "Brazil, Goiás, Parque Nacional Chapada dos Veadeiros",
            brazil("Bahia", "Goiás", "Espírito Santo", "São Paulo") + ("Bolivia", "Argentina")),
        new("terrosus", "female", "UFES", UFES,
            "Brazil, Rio Grande do Sul, Pelotas, 31°44′39″ S, 52°13′22″ W, 16 m",
            brazil("São Paulo", "Paraná", "Santa Catarina", "Rio Grande do Sul") + ("Argentina",)),
        dict(epithet="tibialis", heading="Distictus tibialis (Brullé, 1846)", author_raw="(Brullé, 1846)",
             regions=brazil("Ceará", "Espírito Santo", "Rio de Janeiro", "São Paulo", "Paraná", "Santa Catarina",
                            "Rio Grande do Sul") + ("Argentina", "Bolivia", "Peru")),
    ],
    keys=[dict(title="Key to species of Distictus Townes, 1966: females",
               after="Keys to species of Distictus Townes, 1966", start="Females", end=r"^Males$"),
          dict(title="Key to species of Distictus Townes, 1966: males",
               after="Keys to species of Distictus Townes, 1966", start="Males",
               end=r"^Descriptions of species in Distictus")],
    figures={1: 3378754, 2: 3378756, 3: 3378758, 4: 3378760, 5: 3378763, 6: 3378765, 7: 3378767, 8: 3378771,
             9: 3378773, 10: 3378775, 11: 3378777, 12: 3378779, 13: 3378781, 14: 3378783, 15: 3378785, 16: 3378787,
             17: 3378789},
    figure_species={2: ("Distictus", "paratibialis"), 3: ("Distictus", "paratibialis"), 4: ("Distictus", "apaensis"),
                    5: ("Distictus", "ardens"), 6: ("Distictus", "asterios"), 7: ("Distictus", "ateles"),
                    8: ("Distictus", "caligaris"), 9: ("Distictus", "commatus"), 10: ("Distictus", "daelus"),
                    11: ("Distictus", "mexicanus"), 12: ("Distictus", "notabilis"),
                    13: ("Distictus", "paratibialis"), 14: ("Distictus", "terrosus"), 15: ("Distictus", "tibialis")},
)

if __name__ == "__main__":
    run(PAPER)
