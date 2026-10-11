# Pensoft Imports — Status

Where the Pensoft ingest stands, what runs in what order, and the traps that
have already cost time. Last worked: **2026-09-07**.

Companion to `MONOGRAPH_INGESTION.md` (Townes OCR pipeline) and
`EXPORTING_TO_IONA.md` (how any of this reaches the website).

---

## Current state

| | |
|---|---|
| Articles ingested | **161** — jhr 86, zookeys 60, dez 6, bdj 5, alpento 4 |
| Identification keys | **109** (1,732 couplets) |
| Treatments | **1,103** |
| Figures | **1,109** |
| Regions | **817** |
| Distributions from Pensoft prose | **497** |
| Distributions from BDJ occurrence records | **233** |
| Host records from Pensoft | **20** (6 new `host_taxa` rows) |

The site copy under `data/scraped_keys/` on the IoNA drive carries **101 keys
across 22 subfamily files**. That is fewer than the 109 in the database because
a key with no resolvable scope cannot be filed under a subfamily and is dropped
from the export — see `backfill_key_scope.py` below.

## Journals

All eight Pensoft journals are registered in `scrape_pensoft_keys.py::JOURNALS`.
Before this run only **jhr** and **zookeys** had ever been mined.

| key | host | notes |
|---|---|---|
| zookeys | zookeys.pensoft.net | |
| jhr | jhr.pensoft.net | |
| dez | dez.pensoft.net | |
| zse | zse.pensoft.net | ISSN was wrong (held Alpine Entomology's), now 1860-0743 |
| alpento | alpineentomology.pensoft.net | added — was missing entirely |
| bdj | bdj.pensoft.net | added — see the BDJ section |
| afriinvertebr | africaninvertebrates.pensoft.net | nothing ingested yet |
| asp | asp.pensoft.net | DOI form unsupported, see Known gaps |

---

## Run order

Do these in order for each paper. Skipping step 1 is the single most expensive
mistake, because every record then lands at country level and looks fine.

**1. Check the place vocabulary first.** Pull the paper's XML and list its
`dwc:stateProvince` values (or read its Distribution prose). If the country's
first-level subdivisions are not in `regions`, add them to
`scripts/add_missing_regions.py` and apply. It skips anything already present in
any spelling, so re-running is safe.

```bash
python3 scripts/add_missing_regions.py --dry-run
python3 scripts/add_missing_regions.py --apply
```

**2. Ingest the article — always by DOI, never by article id.**

```bash
python3 scripts/scrape_pensoft_keys.py --doi 10.3897/bdj.3.e4832
```

**3. Extract treatments.** The `--doi` path does keys and figures only.

```bash
python3 scripts/scrape_pensoft_keys.py --journal bdj --treatments \
        --skip-discovery --skip-download
```

**4. Give scopeless keys a scope**, or they vanish from the export.

```bash
python3 scripts/backfill_key_scope.py --apply
```

**5. BDJ only — structured occurrence records.**

```bash
python3 scripts/ingest_bdj_occurrences.py --doi <doi> --dry-run
python3 scripts/ingest_bdj_occurrences.py --doi <doi> --apply
```

**6. Distribution prose** (all journals, including BDJ's Distribution section).

```bash
python3 scripts/import_pensoft_distributions.py --dry-run
python3 scripts/import_pensoft_distributions.py --apply
```

**7. Host records** from the Biology section.

```bash
python3 scripts/import_pensoft_hosts.py --dry-run
python3 scripts/import_pensoft_hosts.py --apply
```

**8. Export to the IoNA drive.**

```bash
python3 export_nomenclature.py
```

Always read the `--dry-run` output before applying. Every importer reports what
it could not resolve, and that report is the point — a silent success is how
records get filed at the wrong level.

---

## Scripts

| Script | Does |
|---|---|
| `scrape_pensoft_keys.py` | Discovery, download, keys, figures, treatments. `--doi` follows the DOI and verifies the XML against it |
| `backfill_key_scope.py` | Fills `scope_genus_id` / `scope_subfamily_id` from the article's own treatments |
| `import_pensoft_distributions.py` | Parses Distribution prose. Precision-first: rejects prose outright |
| `ingest_bdj_occurrences.py` | Reads BDJ Darwin Core occurrence records. Nothing is guessed |
| `import_pensoft_hosts.py` | Parses rearing records out of Biology sections |
| `add_missing_regions.py` | Adds a country's first-level subdivisions |
| `merge_duplicate_regions.py` | Merges `regions` rows naming one place |

`import_pensoft_distributions.py` also holds the shared `Resolver`, which the
BDJ ingester and the region scripts import. Place-name matching lives there.

---

## Traps

Each of these was found by something looking correct and being wrong. They are
listed because none of them announce themselves.

### Article ids are not DOI tails

For papers before roughly 2016 the trailing number in a DOI is a different
sequence from the article id. `10.3897/zookeys.234.3794` lives at
`/article/3246/`, and `/article/3794/` is a real but unrelated paper about a
flea. Guessing the id caches and ingests the **wrong article** silently —
`10.3897/zookeys.249.4069` fetched a PhytoKeys paper about a Peruvian plant.

Use `--doi`. It follows the DOI and refuses the article if the downloaded XML
declares a different one. Three pre-existing database rows had foreign content
from this and were purged and re-fetched. Five more rows are off-topic papers
(a chalcid, a bark beetle, a paper wasp, a moth, a carabid) correctly ingested
from keyword false positives — they are the source of the `genera` rows with a
null `subfamily_id`, and have been left alone.

### Add subdivisions before ingesting a country's checklist

Otherwise every record resolves to the country and the importer counts it as a
success. This cost 21 of 30 records on the first BDJ paper before the reporting
was fixed to separate province-level from country-level matches.

### Region vocabulary is mostly aliasing, not gaps

Taiwan is filed as `China-Taiwan` with counties named `Taiwan-Nantou County`.
Russian subdivisions carry `Oblast` / `Kray`. Creating rows for these would
duplicate them. The `Resolver` folds accents and dashes, treats space and hyphen
alike, tries administrative suffixes both ways, maps Korean two-letter province
codes and Italian Checklist-of-the-Italian-Fauna codes, and resolves a bare
subdivision when it is unambiguous.

### Suffix groups are not interchangeable

An early version stripped one administrative suffix and tried every other, which
matched "Kiyv **Region**" to `Ukraine-Kyiv **city**`. `SUFFIX_GROUPS` now only
swaps within a group. Chiayi City and Chiayi County are different Taiwanese
places. **Do not flatten that list.**

### Do not merge regions on edit distance

`Russia-Omsk Oblast` and `Russia-Tomsk Oblast` differ by one letter and are
3,000 km apart. The England vice-county numbers (`England-VC 6` vs
`England-VC 63`) are all distinct. Verified pairs go in
`merge_duplicate_regions.py::EXPLICIT` by hand.

### One paper spells one place several ways

`10.3897/bdj.2.e1047` has "Akerhus" 13 times beside "Akershus" 5 times, and
"Nord Trøndelag" beside "Nord-Trøndelag". `10.3897/bdj.3.e5057` has
`dwc:country` = "Itay". Misspellings go in `SUBDIVISION_ALIASES` or
`COUNTRY_ALIASES`.

### dwc fields carry decoration

`dwc:stateProvince` can read "Piedmont [PIE]" or
"Trentino-Alto Adige [TAA], South Tyrol". The BDJ ingester strips this in
`clean_place()`, because it hands raw dwc values to the resolver rather than
going through the prose parser's noise stripping.

### Checklists cite the combination current at publication

"Glypta cylindrator" is now *Diblastomorpha cylindrator*, and three subfamilies
each hold a *cylindrator*. `resolve_species` retries the epithet **within the
cited genus's subfamily** and accepts only a unique hit. Expect this constantly
on older papers.

### A key with no taxon in its title is dropped from the export

`export_keys` files a key by its scope, and a key titled "Key to species" or
"Females" has none. A 124-couplet Western Palaearctic *Temelucha* key sat
unexported for months because of this. `backfill_key_scope.py` fixes it from the
article's treatments.

### Two same-titled keys in one article

A female key and a male key often share one section heading, with the sex given
only in a bare paragraph before each table. `UNIQUE(source_id, title)` silently
dropped the second, and `cur.lastrowid` after `INSERT OR IGNORE` then crashed
the run. Both fixed — titles now pick up the "Females" / "Males" marker.

### Shared `sources` rows

Several distinct articles can share one `sources` row, so the
article → source → species route can name a sibling paper's genus. It once filed
an Afrotropical Phaeogenini key under Cremastinae as *Pristomerus*. Scope comes
from the article's own treatments instead.

The same confusion reaches the data: `import_pensoft_distributions.py` files
every record under `pensoft_articles.source_id`, and that row is matched by
DOI. The Phaeogenini paper (`10.3897/zookeys.354.5968`) had its DOI hung on the
Pristomerus EJT row (source 143), so 20 province records and the key were cited
to the wrong paper until 2026-09-17, when they were repointed to `Rousse2013c`
(10998) and given `record_sources` rows. Before ingesting, check that the
article's `source_id` row is the paper it says it is.

### `choropleth.js` never drew most subdivisions

Its `nameAliases` maps each non-Nearctic subdivision to its country by hand and
was never complete — 258 subdivisions, including all 48 English and 22 Scottish
counties, matched no polygon and silently did not draw. `normalizeRegionName`
now falls back to the country before the first hyphen when that country has a
polygon. Nearctic prefixes are still handled by `splitNearcticSubdivisionName`.
**This has not been checked in a browser yet.**

---

## Biodiversity Data Journal

BDJ is shaped unlike the revisionary journals. Few keys, but the Materials
sections are marked up field by field:

```xml
<named-content content-type="dwc:country">Ukraine</named-content>
<named-content content-type="dwc:stateProvince">Kiyv Region</named-content>
```

Taxon names come from `<tp:taxon-name-part>` rather than a heading. Nothing is
parsed out of prose, which makes BDJ the most trustworthy distribution source
available. Its Distribution *section* is still prose and goes through
`import_pensoft_distributions.py`.

BDJ treatments are mostly nomenclatural stubs, not descriptions — expect
occurrence data, not diagnoses.

### Done (5)

| DOI | Paper | Result |
|---|---|---|
| `10.3897/bdj.3.e4832` | Ukrainian Xoridinae | 30/30 occurrences at province level, 23 records |
| `10.3897/bdj.3.e5057` | Italian fauna | 93/93 province level, 94 records |
| `10.3897/bdj.2.e1047` | Norway | 90/90 province level, 72 records |
| `10.3897/bdj.12.e139683` | Italian Tersilochinae | 36/37 province level, 77 records |
| `10.3897/bdj.13.e175760` | Pantalica, Sicily | 135/135 province level, 50 records across 17 subfamilies |

### Remaining (20)

Two need their own session:

- `10.3897/bdj.4.e9042` — **British and Irish Hymenoptera checklist**, 3,196
  treatments, 2,400 distribution sections. Uses **vice-county numbers**, which
  the vocabulary holds (`England-VC 6` … ) but which nothing has been tested
  against. The largest single prize in the whole backlog.
- `10.3897/bdj.13.e176441` — hibernating Darwin wasps of the Western
  Palaearctic, 460 treatments, no distribution sections.

The other 18 are small — 24 treatments down to 0. In rough order of value:
Ukrainian Anomaloninae (`bdj.3.e6890`, vocabulary already in place), Iraq
(`bdj.13.e161156`, needs Iraqi governorates), Acaenitinae of Ukraine
(`bdj.1.e1008`), Orientoglypta (`bdj.13.e174852`), then a tail of one- and
two-treatment papers.

---

### Orientoglypta (2026-10-07)

`10.3897/bdj.13.e174852` had ingested cleanly but linked to nothing: Taxapad
holds *Orientoglypta* Kuslitzky, 1973 as a synonym of *Glyptopimpla*, and
Watanabe (2017, Insects of Japan 8) reinstated it. `scripts/revalidate_orientoglypta.py`
adds the genus (Glyptini), drops the synonym row, moves *aditiae*, *lota* and
*watanabei* through `reclassify.move_species`, and adds the four new species
with holotype data. Combinations and type data entered this way are cited with
`record_sources.role = 'primary'`, which `export_nomenclature` now reads beside
the Taxapad roles. Key 236, 6 treatments and 5 figures linked; 21 distribution
records added (14 specimen, 7 prose).

The 71 older links the relink also proposed were reviewed and applied the same
day: 56 *Dusona* habitus plates (jhr.91.83318), 6 *Coleocentrus* (bdj.1.e1008),
1 *Hymenoepimecis bicolor*, 1 *Enicospilus kikuchii* treatment, and 7 *Dusona*
character plates. The caption linker used to file a comparative plate under
the first species named in it. It now links a caption that cites several
species, without opening on one, to their shared genus (or nothing).

---

## Also outstanding

**18 non-BDJ papers** verified extractable and not yet ingested — 10 ZooKeys,
7 JHR, 1 ASP. Several are the ichneumonid papers that the article-id confusion
displaced, so they have never actually been read: Cryptopimpla from Sulawesi
(`jhr.23.1595`), Collyriinae (`jhr.25.2319`), Hybrizon from Hunan
(`jhr.30.3182`), Triclistus (`jhr.30.4121`), Western Amazonian Ateleutina
(`jhr.29.3661`, 4 keys).

## Known gaps

- **ASP (fixed 2026-10-11).** The journal moved to
  `arthropod-systematics.arphahub.com`; `asp.pensoft.net` no longer resolves.
  `_pensoft_id_from_doi` now reads the `e` prefix. The Stenarella revision
  (`10.3897/asp.83.e151385`) is in: keys 237-238 (24 terminals), 19
  treatments, 29 figures, 44 distribution records. Its terminals carry a species
  number ("2. S. brykella Roman"), which `match_taxa` now strips; that also
  linked the 26 terminals of the Korean *Orthocentrus* key (81). The prose
  importer learned the "Afrotropical. Known records from ..." lead-in and the
  flush "BruneiNR" / "DenmarkNR-G" new-record markers.
- **Six early ZooKeys papers (2009–2010, volumes 5–49) serve no TaxPub XML.**
  The journal predates the format. Not extractable.
- **51 legacy DEZ papers, 1894–2013**, sit under Wiley `10.1002/mmnd.*` DOIs
  with no XML at all. They would need OCR like the Townes pipeline.
- **Host parsing yields little.** Only 20 records from 152 biology texts. 112
  clauses were rejected as hedged or negated and 228 for naming no insect
  family. The strictness is deliberate — a Biology paragraph names the food
  plant, the parasitoid itself, and bycatch alongside the actual host.
- **`Diplazon sp.1`, `Lissonota carbunculus`, `Lissonota corsicator`,
  `Misetus obscurus`** are cited by ingested papers but absent from the
  nomenclature baseline. Gaps for the taxonomy side, not parser failures. No
  species rows were created from a distribution ingest.
- **Second-level provinces are not modelled.** A record giving only
  `dwc:municipality` (Mantova, inside Lombardy) correctly falls back to country.
- **`data/keys/*.json`** — 17 orphaned files. `run_export` used to write the key
  JSONs there while the site reads `data/scraped_keys/`. That is now repointed,
  and nothing reads the old copies.

## Not deployed

Everything above is exported to the IoNA drive but `ichdeploy` has not been run.
The `choropleth.js` rollup change has been verified statically only — a Japanese
or Korean species map should be opened in a browser before deploying.
