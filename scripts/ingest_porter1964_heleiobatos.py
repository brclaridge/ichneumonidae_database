"""
Ingest Porter 1964, the original description of Vulgichneumon heleiobatos (Psyche 71: 130-133).

Read from the page images of the PDF in Zotero (item K2KHAU6T, an Internet
Archive scan). The OCR layer is too broken to slice (stray semicolons, "zb" for
"±", lines out of order), so the treatment is transcribed here by hand. The
printed spelling "scrutellum" and "subalaum" are kept as printed.

Wiley's Crossref record licenses the article CC0. The paper has no figures.

The source row (Porter1964) already exists from the Taxapad import; it gets its
DOI and Zotero key. The holotype data (MCZ, female, New Jersey) is already in
from Taxapad; the type locality is added. Description runs from the species
heading to the conclusions; the introduction and reference list are left out.

    python3 scripts/ingest_porter1964_heleiobatos.py --dry-run
    python3 scripts/ingest_porter1964_heleiobatos.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

CITATION_KEY = "Porter1964"
DOI = "10.1155/1964/25947"
ZOTERO_KEY = "K2KHAU6T"
GENUS, EPITHET = "Vulgichneumon", "heleiobatos"
PRINTED = "Melanichneumon (Vulgichneumon) heleiobatos"
AUTHOR = "Porter, 1964"
PAGES = "130-133"
MODEL = "claude-opus-5-5 (transcribed from page images)"
TYPE_LOCALITY = ("Metuchen, New Jersey, swampy area along the Lehigh Valley Railroad tracks just north of the "
                 "bridge which carries the Reading Railroad across the Lehigh Valley")

BODY = """**Types:** *Holotype:* female, Metuchen, New Jersey, June 28, 1964, in Museum of Comparative Zoology, Cambridge, Massachusetts. *Allotype:* male, Metuchen, New Jersey, June 29, 1964, Museum of Comparative Zoology, Cambridge, Massachusetts. *Paratypes:* four males, Metuchen, New Jersey, June 30, July 2, and July 3, 1964; one in Museum of Comparative Zoology, Cambridge, Massachusetts, three in the Porter Collection, Metuchen, New Jersey.

**Female:** *Color:* black, shining, the following white: annulus, incomplete below, on flagellar segments 7 to 12 (in greater part); short, narrow mark on frontal orbit above; most of outer face of fore-tibia dully; a very large dorsal blotch on gastral tergites 6 and 7. Wings hyaline. *Flagellum:* moderately long and slender, very slightly attenuate toward apex; distinctly flattened below beyond middle; 31 segments, the first ± 18 times as long as wide apically. *Head:* temple profile narrowed, a little curved; cheek profile narrowed, about straight. Malar space subequal to basal width of mandible. *Thorax:* mesoscutum finely and densely punctate, extensively micro-aciculate between punctures, rather weakly shining; scutellum highly polished, with sharp, well separated punctures, the lateral carinae distinct for about one half its length; pleura conspicuously shining with abundant but generally discrete fine to rather large punctures, mesopleuron with subadjacent to adjacent punctures and some longitudinal wrinkling mainly in lower hind quadrant — otherwise generally with distinct polished interspaces between the punctures, area immediately below subalarum with a few punctures and rather weak wrinkling. *Legs:* hind-coxa without a clearly defined scopa, finely and densely punctate beneath. *Propodeum:* areolation sharp and complete; area superomedia distinctly a little longer than wide, considerably narrowed anteriorly, its surface highly polished, with only vague wrinkling; the rather large, strong punctures of area superoexterna (sparser) and area dentipara mostly well separated by polished interspaces. *Gaster:* median field of postpetiole discrete, with weak longitudinal striation and a few scattered, large punctures; gastrocoeli distinct but rather small and shallow, thyridium defined; second and third tergites strongly and densely punctured, the rest much more sparsely and weakly so; narrow anterior band on second tergite between gastrocoeli with distinct longitudinal striation in addition to punctures. *Length:* ± 8.5 mm.

**Male:** *Color:* black, the following white: maxillary palpi; mandibles except toward tips; clypeus; face; frontal orbits about to level of anterior ocellus; hind orbits on a little more than lower half of eye, broadly interrupted in malar space; most of scape beneath; collare in great part; pronotal ridge, broadly interrupted in front; scutellum except for a basal triangular area occupying about one-fourth its surface; subalarum except toward apex; outer face of fore femur toward apex and outer face of fore tibia dully; dullish area on outer face of mid-femur apically; most of gastral tergites six and seven conspicuously. Wings hyaline. *Flagellum:* 32 segments, bacilliform tyloides on segments 5 to 13. *Head:* malar space slightly less than half basal width of mandible. *Thorax:* generally as in female, punctation slightly finer and sparser, the surface a little more shining; scutellum with lateral carina distinct basally for about one-third its length. *Propodeum:* area superomedia no longer than wide, horse-shoe shaped, its surface highly polished with obscure wrinkling; areae superoexternae and dentiparae polished with rather large but weak punctures and obscure wrinkling. *Gaster:* gastrocoeli rather broad and short, distinctly wider than long, considerably stronger and deeper than in female; central portion of second tergite between and to some distance behind gastrocoeli longitudinally striate; second and third tergites rather strongly punctured, fourth and following less strongly so. *Length:* ± 9.5 mm.

**Variation:** the flagellum may have 33 or 34 segments; the lateral carinae of the scrutellum, in specimens before me, vary from being defined only at base to extending about half the length of the sclerite; area superomedia sometimes distinctly wider than long, its surface often more strongly wrinkled than described above — by no means coarsely so; punctures of areae superoexternae and dentiparae often strongly defined, but generally discrete with highly polished intervals. The white markings, which are constant in location, vary only slightly in extent.

**Affinities:** The female holotype will run directly to the couplet containing *M. brevicinctor* (Say) and *M. saevus* (Cresson) in Heinrich's key (Heinrich 1962) to the eastern Nearctic species of the subgenus *Vulgichneumon* Heinrich.

From *M. saevus* (Cresson) it differs in the frontal orbits which are only white for a short distance above; in the flagellar annulus on segments 7 to 12 rather than 6 to 14 or 15; in lacking all white maculation on the collare, apex of pronotal ridge, and scutellum; by reason of the 31 segmented flagellum [38 or 39 segments in *saevus* (Cresson)]; in the area superomedia which is distinctly longer than wide, and in its smaller size ± 8.5 mm. as compared to 11-13 mm.

The female of *M. heleiobatos* displays also many points of distinction from that of *M. brevicinctor* (Say). As to color, there is the white line on the frontal orbit above, the black scutellum and black hind trochanters as compared to the black frontal orbits, wholly white scutellum, and white hind trochanter of *brevicinctor* (Say). Furthermore *heleiobatos* has a white macula on gastral tergites 6 and 7, *brevicinctor* (Say) only on 7. The lateral carinae of the scutellum, which in *brevicinctor* (Say) are only present at the extreme base, extend in *heleiobatos* almost half the length of the scutellum. The mesopleuron (and thoracic pleura in general) is much more shining and sparsely punctate than in *brevicinctor* (Say), where the surface is dull, closely punctured and extensively wrinkled, not only below but also above beneath the subalaum. The hind coxa is without a distinct scopa, whereas *brevicinctor* (Say) has a comparatively weak but easily visible and clearly delimited scopa. The surface of the areasuperomedia is smooth and polished with obscure wrinkles, while in *brevicinctor* (Say) it is completely reticulo-rugose. Likewise the areaesuperoexternae and dentiparae are more shining and less closely punctured in *heleiobatos*. Finally, in the females of *brevicinctor* (Say) examined, the area between the gastrocoeli has much less tendency to longitudinal striation than in the present species.

The male may at once be distinguished from all eastern Nearctic species of *Melanichneumon* Thomson with mostly black abdomen by three characters in combination: no white flagellar annulus, black legs, prominent white marks on gastral tergites 6 and 7.

From the male of *saevus* (Cresson) this species is moreover distinct in its completely white clypeus and face, 32 to 34 segmented antennal flagellum [as compared to 37 to 38 segments in *saevus* (Cresson)], and its smaller size ± 9 to ± 10 mm. as against 13 to 14 mm.

*Heleiobatos* is also very distinct from *brevicinctor* (Say) in the male. The white maculations are more extensive, *brevicinctor* (Say) being entirely black except for its white scutellum and mark on gastral tergite 7. In structure the most significant distinction concerns the gastrocoeli, which in *brevicinctor* (Say) are shallow and conspicuously longer than wide, whereas those of *heleiobatos* are a little wider than long and comparatively deep. The characters of scutellar carination and sculpture described for the female also apply in general for the male, although there are some specimens of *brevicinctor* (Say) in which the dorsal areae of the propodeum are almost as smooth as in many specimens of *heleiobatos*.

**Derivation of specific name:** *Heleiobatos* is a Greek adjective signifying "inhabitant of swamps".

**Type locality:** The type specimens were collected, all within a few yards of each other, at Metuchen, New Jersey, in a swampy area along the Lehigh Valley Railroad tracks just north of the bridge which carries the Reading Railroad across the Lehigh Valley.

The locality is along a very small stream draining a pond. It is overshadowed by *Salix discolor* and supports a moderately thick ground cover of various grasses and clumps of *Impatiens*. Like the abundant tenthredinid sawflies and such ichneumonid genera as *Cteniscus*, *Orthomiscus*, and *Smicroplectrus*, which are also found here, *M. heleiobatos* appears to be a species of particularly moist habitats. This is in contradistinction to its close relative, *M. brevicinctor* (Say), which occurs commonly in a wide range of habitats from woods to the margins of fields.

**Conclusions:** Unless it should turn out to be conspecific with some Palaearctic form, *M. heleiobatos* is an easily recognized new species distinct from its relatives by ample characters of color and structure. The association of sexes is, of course, only tentative, but appears logical both from characters displayed by the specimens themselves and from the fact that all examples were obtained within a very limited area where no other *Melanichneumon* of similar aspect has been taken."""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    try:
        src, doi, zkey = cur.execute("SELECT id, doi, zotero_key FROM sources WHERE citation_key = ?",
                                     (CITATION_KEY,)).fetchone()
        genus_id = cur.execute("SELECT id FROM genera WHERE name = ? AND subgenus IS NULL", (GENUS,)).fetchone()[0]
        species_id, locality = cur.execute("SELECT id, type_locality FROM species WHERE genus_id = ? AND epithet = ?",
                                           (genus_id, EPITHET)).fetchone()

        if (doi, zkey) != (DOI, ZOTERO_KEY):
            print(f"  source {CITATION_KEY}: doi {DOI}, zotero {ZOTERO_KEY}")
            if args.apply:
                cur.execute("UPDATE sources SET doi = ?, zotero_key = ? WHERE id = ?", (DOI, ZOTERO_KEY, src))
                _log_change(cur, "sources", src, "update", {"doi": doi, "zotero_key": zkey},
                            {"doi": DOI, "zotero_key": ZOTERO_KEY}, src, "read from the PDF in Zotero")

        if not locality:
            print(f"  {EPITHET}: type locality")
            if args.apply:
                cur.execute("UPDATE species SET type_locality = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                            (TYPE_LOCALITY, species_id))
                _log_change(cur, "species", species_id, "update", {"type_locality": None},
                            {"type_locality": TYPE_LOCALITY}, src, "type locality from the original description")

        if not cur.execute("SELECT 1 FROM monograph_treatments WHERE source_id = ? AND linked_species_id = ?",
                           (src, species_id)).fetchone():
            print(f"  add species treatment for {PRINTED} ({len(BODY)} chars, pp. {PAGES})")
            if args.apply:
                cur.execute("""INSERT INTO monograph_treatments
                                   (taxon_kind, linked_genus_id, linked_species_id, taxon_name_raw, author_raw,
                                    body_md, source_id, source_page, extractor_model)
                               VALUES ('species', ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (genus_id, species_id, PRINTED, AUTHOR, BODY, src, PAGES, MODEL))

        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
