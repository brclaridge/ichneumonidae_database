"""
Ingest Campos-Moreno et al. 2025, Enicospilus carmenae from southern Mexico (Diversity 17: 466).

Read from the PDF in Zotero (item 2KFWAK79); the paper is CC BY 4.0.

E. carmenae was already in from a ZooBank import (source CamposMoreno2024),
which registered the work as a 2024 Biodiversity Data Journal article
(e119072). No such article was published: Crossref has only the Diversity
paper (3 July 2025), which carries the same ZooBank act. The name is
therefore available from 2025. The source is corrected to the Diversity paper
and the species dated 2025.

This also gives the species its holotype (female, ECOSUR, AR730), type data,
its record and its host, Zanola verago (Apatelodidae); the food plant, Piper
neesianum, stays in the text. ECOSUR had no depository code; it gets
Mxc_cht_ecosur.

The PDF carries the peer-review draft's text under the final text on most
pages, so the treatment is taken from the final text layer (via PyMuPDF) and
checked against the page images, not from pdftotext.

The paper gives the holotype locality only as 19.28° N, 88.62° W, "southeast of
Yucatán Peninsula"; the record is Quintana Roo, from those coordinates.

    python3 scripts/ingest_camposmoreno2025_enicospilus.py --dry-run
    python3 scripts/ingest_camposmoreno2025_enicospilus.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change, _record_taxonomic_change

SOURCE_ID = 770
SOURCE = dict(citation_key="CamposMoreno2025",
              authors="Campos-Moreno, Diego Fernando; Palacio, Edgard; Lara-Pérez, Luis Alberto; Whitfield, James B.; "
                      "Pozo, Carmen; Dyer, Lee A.",
              year=2025,
              title="A New Species of Enicospilus Stephens, 1835 (Ichneumonidae, Ophioninae), from Southern Mexico, "
                    "Parasitic on Zanola verago Cramer, 1777 (Lepidoptera, Apatelodidae), Feeding on Piper neesianum "
                    "C. DC. (Piperaceae)",
              journal="Diversity", volume="17(7)", pages="466", doi="10.3390/d17070466", zotero_key="2KFWAK79")
NOTE_ADD = (" Corrected 2026-10-18: ZooBank registered the work as Biodiversity Data Journal 12: e119072 (2024), "
            "which was never published; the name was published in Diversity 17: 466 (2025).")
MODEL = "claude-opus-5-5 (final text layer of the PDF via PyMuPDF; the draft layer beneath it ignored)"
OD_ROLE = "original_description"
GENUS, EPITHET = "Enicospilus", "carmenae"
AUTHOR = "Campos & Palacio in Campos-Moreno, Palacio, Lara-Pérez, Whitfield, Pozo & Dyer"
TYPE = dict(type_institution="ECOSUR", type_catalog_no="AR730",
            type_locality="Semi-evergreen forest, 19.28° N, 88.62° W, southeast of Yucatán Peninsula, Mexico")
ECOSUR = ("Mxc_cht_ecosur", "Arthropod Collection of El Colegio de la Frontera Sur (ECOSUR), Chetumal, Quintana Roo, "
                            "Mexico.")
REGIONS = ["Mexico", "Mexico-Quintana Roo"]
HOST = dict(family="Apatelodidae", genus="Zanola", species="verago")

TREATMENT = """**Holotype.** Zoobank: 3C55513F-C906-416F-927F-52CE8C57BA51; Locality: 19.28°N; 88.62°W semi-evergreen forest in the southeast of Yucatán Peninsula; Mexico; female; adult; Catalog Code: AR730

**Female.** Length of body 21.0 mm. Fore wing length 16 mm. AI = 1.285; CI = 0.421; ICI = 0.633; SDI = 1.254.

**Head.** Clypeus in profile weakly convex, in frontal view 1.6× as broad as long, margin subtruncate (Figure 2A). Lower face as broad as long, polished, punctate. Head in dorsal view with genae rounded behind eyes; posterior ocellus very close to eye; FI = 0.651 (65%); occipital carina mediodorsally distinct, not joining hypostomal carina. Antenna with 61 flagellomeres, central flagellomeres at least 2.0× as long as broad.

**Mesosoma.** Mesoscutum polished, with fine shallow punctures, in profile evenly rounded, with anterior margin slightly turned forwards, notauli vestigial. Mesopleuron polished, the upper and lower parts punctostriate; epicnemial carina abruptly curved towards anterior margin of pleuron. Scutellum, in profile weakly convex, laterally carinate entire length; in dorsal view 1.11× as long as anteriorly wide, virtually smooth. Metapleuron strongly convex, with fine diagonal striation; submetapleural carina broadened towards base; posterior transverse carina of mesosternum complete. Propodeum in profile declivous; anterior transverse carina complete, strong (Figure 3A); posterior transverse carina absent; anterior area coriaceous to striate; spiracular area short, slightly rugulose; posterior area strongly rugose; metapleural carina complete, not joined to spiracular margin by a short carina. Fore tibia slightly flattened, with scattered spines on outer surface. Mid-leg with longer tibial spur 1.40× the length of the shorter. Hind leg with tarsomere IV 3.3× as long as broad; claws evenly down-curved on apical quarter (Figure 3C), with long stout pecten.

**Wings.** Fore wing with vein Rs + 2r strongly sinuate, not basally angulate below (Figure 2E) fenestra without distinct sclerites, basally not extending to level of base of pterostigma, its apex clearly separated from base of vein Rs; cu-a proximal to base of RS and M by about 0.27× its own length; marginal cell proximally evenly hirsute; first subdiscal cell with anterior 0.4 sparsely hirsute; second discal cell 3.29× as long as wide. Hind wing with eight hamuli on R1, first abscissa of Rs straight, second abscissa slightly curved.

**Metasoma.** Slender, tergite 2 in profile 4.4× as long as posteriorly deep, laterotegite not pendant, thyridia oval and separated from anterior margin of tergite by about 3.9× its own length (Figure 3B). Ovipositor slender, its sheath narrow.

**Colour.** Pale yellowish-brown, with basal antennomeres and metasomal segment V darker (Figure 4A); interocellar area with black markings bordering the ocelli. Pterostigma golden, wings hyaline.

**Male.** Unknown.

**Diagnosis.** E. carmenae can be distinguished from other species of Enicospilus by the combination of the following characteristics: fore wing with vein Rs + 2r tubular, sinuous, not basally angulate below; fenestra without distinctive sclerites (Figure 3E); apex of fenestra detached from Rs vein base; second discal cell 3.29× longer than high; anterior transverse carina of propodeum complete, strong (Figure 4A).

**Remarks.** E. carmenae sp. nov. links to E. gamezi in couplet 20 of Gauld’s [23] key to Enicospilus species. As in E. gamezi (Figure 4B), the new species has central flagellar segments 2 or more times as long as broad and a propodeum without posterior transverse carina, but differs in the more slender mandibles with a subtruncated upper tooth (Figure 3C) (thicker mandibles, with the upper tooth pointed in E. gamezi—Figure 2D), the clypeus 1.6× as broad as long (Figure 2A) (1.4–1.5× in E. gamezi—Figure 3B), the vein Rs + 2r of the fore wing not basally angulated below (Figure 2E) (clearly angulated below in E. gamezi—Figure 3F), and the hind leg tarsal claw evenly down-curved on its apical quarter (Figure 3C) (abruptly down-curved in E. gamezi—Figure 3D).

**Etymology.** It is named after Carmen Pozo, who has dedicated most of her life to the study of the taxonomy, biogeography, and ecology of Lepidoptera and the conservation of biodiversity in southeastern Mexico.

**Distribution.** Southern Mexico, Yucatan Peninsula.

**Ecology.** Habitat: Known in semi-evergreen tropical forests.

**Biology.** All species of Ophioninae are known as koinobiont endoparasitoids, and this is also the case for E. carmenae, which was parasitizing the Zanola verago larva while it was still actively feeding on Piper leaves. The exact moment at which the host caterpillar was parasitized is unknown, but it became a pupa eight days after being collected and the female parasitoid wasp emerged as an adult 18 days later.

**DNA Barcode.** A single 584 bp sequence was recovered from the holotype (AR730, Bold no. DFCM CH752B07, NCBI MZ960307). The closest related species was E. gamezi, with a variation p-distance of 1.5% (Figure 5), with differences in nucleotide positions 238G, 268A, 340C, 373G, 442C, 460C, 562C, and 629A. These differences are sufficient to separate many morphologically and ecologically distinctive species [40–42]. Interspecific variations with other related species (E. cameronii, E. bozai, E. chiriquensis) show p-distances of 6–8%.
"""


def cite(cur, table, record_id, src, role="primary"):
    row = cur.execute("SELECT id, role FROM record_sources WHERE table_name = ? AND record_id = ? AND source_id = ?",
                      (table, record_id, src)).fetchone()
    if not row:
        cur.execute("INSERT INTO record_sources (table_name, record_id, source_id, role) VALUES (?, ?, ?, ?)",
                    (table, record_id, src, role))
    elif role == OD_ROLE and row[1] != OD_ROLE:
        cur.execute("UPDATE record_sources SET role = ? WHERE id = ?", (OD_ROLE, row[0]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apply = args.apply

    conn = connect()
    cur = conn.cursor()
    try:
        src = SOURCE_ID
        keys = list(SOURCE)
        old = dict(zip(keys, cur.execute(f"SELECT {', '.join(keys)} FROM sources WHERE id = ?", (src,)).fetchone()))
        changed = {k: v for k, v in SOURCE.items() if old[k] != v}
        if changed:
            print(f"  source {src}: {old['citation_key']} -> the Diversity 2025 paper ({', '.join(changed)})")
            if apply:
                cur.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in changed)}, notes = notes || ? "
                            "WHERE id = ?", list(changed.values()) + [NOTE_ADD, src])
                _log_change(cur, "sources", src, "update", {k: old[k] for k in changed}, changed, src,
                            "ZooBank-registered BDJ article never published; the name was published in Diversity")

        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        sid = cur.execute("SELECT id FROM species WHERE genus_id = ? AND epithet = ?", (genus_id, EPITHET)).fetchone()[0]
        cols = ["author", "year"] + list(TYPE)
        old = dict(zip(cols, cur.execute(f"SELECT {', '.join(cols)} FROM species WHERE id = ?", (sid,)).fetchone()))
        new = dict(TYPE, author=AUTHOR, year=2025)
        diff = {k: v for k, v in new.items() if old[k] != v}
        if diff:
            print(f"  {GENUS} {EPITHET} ({sid}): {', '.join(diff)} (year {old['year']} -> 2025; holotype ♀ ECOSUR AR730)")
            if apply:
                cur.execute(f"UPDATE species SET {', '.join(f'{k} = ?' for k in diff)}, updated_at = CURRENT_TIMESTAMP "
                            "WHERE id = ?", list(diff.values()) + [sid])
                _log_change(cur, "species", sid, "update", {k: old[k] for k in diff}, diff, src,
                            "published in Diversity 2025; holotype data from the paper")
                if "year" in diff:
                    _record_taxonomic_change(cur, src, "correction", "species", f"{GENUS} {EPITHET}",
                                             {"species_id": sid, "old_year": old["year"], "new_year": 2025},
                                             "name published 2025 (ZooBank's 2024 BDJ registration never published)")
        if apply:
            cite(cur, "species", sid, src, OD_ROLE)
            if not cur.execute("SELECT 1 FROM species_type_data WHERE species_id = ?", (sid,)).fetchone():
                for category, value, detail in (("status", "holotype", None), ("sex", "female", None),
                                                ("locality", "Mexico-Quintana Roo", None), ("depository",) + ECOSUR):
                    cur.execute("INSERT INTO species_type_data (species_id, category, value, detail, notes) "
                                "VALUES (?, ?, ?, ?, ?)", (sid, category, value, detail, "Campos-Moreno et al. 2025"))
                    cite(cur, "species_type_data", cur.lastrowid, src)
            if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone():
                cur.execute("INSERT INTO species_combinations (species_id, genus_name, subgenus_name, notes) "
                            "VALUES (?, ?, '', 'current combination')", (sid, GENUS))
                cite(cur, "species_combinations", cur.lastrowid, src)
        for name in REGIONS:
            rid = cur.execute("SELECT id FROM regions WHERE name = ?", (name,)).fetchone()[0]
            if not cur.execute("SELECT 1 FROM distributions WHERE species_id = ? AND region_id = ?",
                               (sid, rid)).fetchone():
                print(f"  record {name}")
                if apply:
                    cur.execute("INSERT INTO distributions (species_id, region_id, source_id) VALUES (?, ?, ?)",
                                (sid, rid, src))
                    cite(cur, "distributions", cur.lastrowid, src)
        host = cur.execute("SELECT id FROM host_taxa WHERE family = ? AND genus = ? AND species = ?",
                           tuple(HOST.values())).fetchone()
        has_record = host and cur.execute("SELECT 1 FROM host_records WHERE parasitoid_species_id = ? AND host_id = ?",
                                          (sid, host[0])).fetchone()
        if not has_record:
            print("  host Zanola verago (Apatelodidae)")
            if apply:
                if not host:
                    cur.execute("INSERT INTO host_taxa (family, genus, species) VALUES (?, ?, ?)", tuple(HOST.values()))
                    host = (cur.lastrowid,)
                cur.execute("INSERT INTO host_records (parasitoid_species_id, host_id, source_id, notes) "
                            "VALUES (?, ?, ?, ?)", (sid, host[0], src, "reared; larva feeding on Piper neesianum"))
                cite(cur, "host_records", cur.lastrowid, src)
        if not cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, sid)).fetchone():
            print(f"  species treatment: {len(TREATMENT)} chars, pp. 3-6")
            if apply:
                cur.execute("""INSERT INTO monograph_treatments
                                   (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw, body_md,
                                    source_id, source_page, raw_ocr, extractor_model)
                               VALUES ('species', ?, ?, ?, 'Campos & Palacio sp. nov.', ?, ?, '3-6', NULL, ?)""",
                            (genus_id, sid, f"{GENUS} {EPITHET}", TREATMENT, src, MODEL))
        if apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
