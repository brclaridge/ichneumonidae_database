# Taxapad 2016 — reading the citations out of the binary database

Taxapad's own reports (Statistics → country / host / nomenclature) give you
*aggregated* lists: which species occur in Bulgaria, which wasps attack
*Monochamus sutor*. What they never give you is the **evidence**: which
published work each of those statements came from. That link exists in the
binary files, and this is how to get at it.

`scripts/taxapad_reader.py` decodes the format. `scripts/taxapad_build_db.py`
turns the Ichneumonoidea module into `data_taxapad/taxapad.sqlite`
(~365 MB). `scripts/taxapad_query.py` queries it.

```
python3 scripts/taxapad_build_db.py
python3 scripts/taxapad_query.py dossier "Coleocentrus excitator"
python3 scripts/taxapad_query.py export Ophioninae --kind host -o hosts.csv
python3 scripts/taxapad_query.py export Ophioninae --format bibtex -o ophion.bib
```

## What comes out

| table | rows | |
|---|---|---|
| `reference` | 35,317 | date, authors, title, source, cite key, PDF path (4,317 have one) |
| `taxon` | 70,035 | Ichneumonoidea names with rank, parent, classification |
| `ext_taxon` | 57,642 | hosts and host plants, resolved out of the other 24 modules |
| `record` | 2,444,268 | one assertion + the reference behind it; 99.6% carry a reference |

`record.kind_label` splits as:

| kind | rows | what it is |
|---|---|---|
| `morphology` | 896,844 | character states and measurements from the Identifier keys |
| `distribution` | 450,261 | country or region of occurrence |
| `literature` | 328,885 | catalogue, original description, description, key, revision … |
| `type_data` | 243,894 | depository, type locality, sex, type fixation |
| `genus_combination` | 180,194 | the genus a source placed the species in |
| `host` | 114,267 | arthropod host |
| `subordinate_name` | 52,944 | subspecies and synonyms as cited |
| `higher_placement` | 39,068 | tribe/subfamily assignment by a source |
| `biology` | 29,874 | endoparasitoid, solitary, overwintering stage … |
| `host_plant` | 29,671 | the plant the host was on |
| `plant_association` | 6,298 | plant recorded without a host |
| `associate` | 4,240 | hyperparasitoids and competitors |

Kinds seen too rarely to name confidently keep their raw code
(`other_0x37`). `qualifier` carries a second dimension where one exists — the
region a key covers, the plant a host was taken from. For `morphology` the
qualifier is numeric instead: `qualifier_value`, lengths in tenths of a
millimetre, ratios ×100 (`body:length (female)` = 70 means 7.0 mm).

## Verification

Rebuilt distribution and host lists were compared against the Taxapad
Statistics exports already in `data_taxapad/`. After folding sub-national
localities up into their country the way Taxapad's report does, distribution
recall is **99.87%** (225,304 of 225,600 species×locality pairs across 13
exports); host lists land at 95–100% per subfamily. The residual is dominated
by historical-country roll-ups (Yugoslavia, U.S.S.R.) that the report performs
and the raw records do not.

**Epithets are stored in their original spelling.** Taxapad applies Latin
gender agreement only when it prints, so this database has `Bathyplectes
anura` where a Taxapad report shows `Bathyplectes anurus`. Join on
`taxon.match_key` (genus + gender-stripped epithet), not on
`scientific_name`; `taxapad_query.py` already does.

## Wiring it into `data/ichneumonidae.db`

Before this, 243,775 of the 244,335 rows in `record_sources` pointed at a
single placeholder — `sources.id = 1`, "Taxapad 2016 — World Ichneumonoidea,
*Base dataset*". Every distribution and host record in IoNA effectively cited
"because Taxapad says so."

`scripts/taxapad_link_sources.py` replaces that with the papers themselves.

```
python3 scripts/taxapad_link_sources.py            # dry run, coverage report
python3 scripts/taxapad_link_sources.py --apply    # writes, backs up first
python3 scripts/taxapad_link_sources.py --reparse --apply   # re-split volume/pages only
```

It is **purely additive**. Rows go into `record_sources` with
`role = 'taxapad_primary'`; no existing `source_id` column is touched, and the
whole import comes out again with

```sql
DELETE FROM record_sources WHERE role = 'taxapad_primary';
```

Re-running is safe — imported sources are recognised by their `notes` and
reused, and `record_sources` is unique on (table, record, source).

### What the first run did

| | |
|---|---|
| sources | 785 → 11,302 (10,517 inserted; 36 already present and reused) |
| record_sources | 244,335 → 630,500 (+386,165 with `role='taxapad_primary'`) |
| distributions carrying primary citations | **152,470 of 155,382 — 98.1%** |
| host_records carrying primary citations | **24,683 of 24,803 — 99.5%** |
| median references per distribution row | 2.2 |
| volume/pages split out of the journal string | 9,589 of 10,517 (91.2%) |
| matched to an item in Zotero (`sources.zotero_key`) | 324 |

### How the three joins work

*Taxa.* `taxon.match_key` (genus + gender-stripped epithet) against live
`species`, widened with `species_synonyms`, and with Taxapad subspecies and
synonyms rolled up to the accepted species. Only 304 of 282,630 Ichneumonidae
distribution records fail to resolve. The 165,425 that go unused are
Braconidae — Taxapad's `V` module is all of Ichneumonoidea, IoNA is not.

*Localities.* Exact name, plus the roll-up the original import performed: a
record for `Germany-Bayern` is evidence for the `Germany` row, and
`Norway-main` feeds `Norway`. Without this the distribution coverage sits at
80.8% instead of 98.1%. Fourteen Taxapad localities have no matching region
(Borneo, Djibouti, Cape Verde Islands …) and are skipped.

*Hosts.* Genus + stemmed epithet against `host_taxa`, one-to-many because that
table is unique on (family, genus, species, plant_host) and one animal can
occupy several rows differing only in the plant. Host subspecies roll up the
same way the import rolled them: `Agelena gracilens brunnea` is evidence for
the `Agelena gracilens` row. These two rules take hosts from 84.9% to 99.5%.

### Backfilling the rows that were never created

`scripts/taxapad_backfill_rows.py` handles the other half: facts Taxapad has
evidence for that the live database never recorded.

The cause was ordering, not judgement. The distribution import ran on
2026-02-17 across the 24,596 species that existed then; about 1,300 more were
added on 2026-03-14 by a reclassification and never had distributions
backfilled. `Fossatyloides gracilentus` (created 2026-03-14) sat in `species`
with no `distributions` rows at all while Taxapad held 44 regions for it.

```
python3 scripts/taxapad_backfill_rows.py                # dry run
python3 scripts/taxapad_backfill_rows.py --csv out.csv  # dump the proposal
python3 scripts/taxapad_backfill_rows.py --apply
```

First run created **873 distribution rows** (312 species — 287 of which had no
distribution data whatsoever) and **235 host rows** (157 species), carrying
1,970 citations and 75 further references. Species with no distribution at all
fell from 1,801 to 1,514; what remains is fossils and species described after
2016, which Taxapad genuinely does not cover.

Unlike the citation import this creates fact rows, so every one is stamped
`notes = 'taxapad backfill'`:

```sql
DELETE FROM record_sources WHERE table_name='distributions' AND record_id IN
  (SELECT id FROM distributions WHERE notes='taxapad backfill');
DELETE FROM distributions WHERE notes='taxapad backfill';
-- and the same pair for host_records
```

Two rules keep it from inventing anything, and both cost real coverage:

- **Regions come from `regions.parent_region_id`, not from splitting names on
  a hyphen.** A new row goes to the region of that exact name and, where the
  hierarchy says so, its country. Nothing else. Guessing sideways produced
  1,777 rows in the near-empty `Italy` region (the country roll-up your import
  actually uses is `Italy (country)`, 1,787 rows) and 730 in `Chinese Taipei`
  (1 row) instead of `China-Taiwan` (726). Those were artefacts, not gaps.
- **A host counts as present when any of its `host_taxa` variants is already
  linked.** That table is unique on (family, genus, species, plant_host), so
  one animal occupies several rows differing only in the plant. Filling the
  "missing" variants would have fabricated 12,536 host associations; the real
  figure is 235. New rows go to the variant with no plant recorded.

Species whose gender-stripped name key is shared with another species (62 of
them, e.g. *Cubocephalus longicaudus* / *longicauda*) are skipped rather than
guessed at.

### Linking the literature: what each paper did

`taxapad_link_sources.py` answers "who recorded this species from Bulgaria".
It says nothing about **who named it**. Every species carried a `role='primary'`
row in `record_sources` and 27,141 of the 27,311 pointed at `taxapad_2016`, so
a species' taxonomy citation was the catalogue asserting the species exists —
never the paper that erected the name.

The `literature` records hold that link explicitly. 328,885 of them, each one
"this paper did this to this taxon", with the act named in `subject`:

| | | | |
|---|---|---|---|
| description | 103,917 | original description | 69,974 |
| catalogue | 98,740 | description in a key | 34,489 |
| key to species | 8,962 | revision | 352 |

`scripts/taxapad_link_literature.py` writes them onto the live rows.

```
python3 scripts/taxapad_link_literature.py                 # dry run, coverage report
python3 scripts/taxapad_link_literature.py --apply         # writes, backs up first
python3 scripts/taxapad_link_literature.py --only-original # original descriptions alone
```

Same contract as the citation import: purely additive, papers reused rather
than re-inserted, and reversible with

```sql
DELETE FROM record_sources WHERE role IN
    ('taxapad_original_description', 'taxapad_literature');
```

The treatment type goes in `record_sources.notes`, carrying the qualifier when
there is one (`description in a key [Fiji]`). Original descriptions get their
own role so the export can ask for them without parsing notes.

#### What the first run did

| | |
|---|---|
| record_sources | 635,791 → 838,888 (+203,097) |
| sources | 11,423 → 12,308 (885 inserted; 4,677 already present and reused) |
| **species carrying an original description** | **25,188 of 26,712 — 94.3%** |
| species synonyms with one | 10,359 |
| genera / genus synonyms / subspecies | 1,669 / 1,495 / 1,421 |

Of the 1,524 species with no original description, **996 were described after
2016** and are genuinely outside Taxapad's scope — ZooBank and Plazi cover
those. The rest are long-tail spelling mismatches.

#### Rank-strict, and on *our* ranks

The species map in `taxapad_link_sources.py` rolls a subspecies up into its
parent species. That is right for a distribution record — the subspecies
occurring in Bavaria is evidence the species does — and destructive here:

```
Diadegma semiclausa              Hellén 1949      the real original description
Diadegma semiclausa eucerophaga  Horstmann 1969   would have overwritten it
```

So every name matches at its own rank or not at all. But **Taxapad's rank
label cannot be trusted for subordinate names**: it derives rank from the
status byte that is only partly decoded (see Loose ends), and our subspecies
*Phaenolobus fulvicornis nigricaudatus* is filed there as `infrasubspecific`
while *Phaenolobus terebrator arator* is `subspecies`, with nothing separating
them. Nor is there any species-rank synonym row — a junior synonym is a
three-word name under the accepted species, so *Alcima orbitalis
alboscutellaris* is our `species_synonyms` row `alboscutellare (Thomson, 1887)`.

Names are therefore routed on **shape** — how many words the key has — and
resolved against our own curated tables, which already know which is which:

| words | tried against, in order |
|---|---|
| 1 | `genera` |
| 2 | `genus_synonyms` (for `synonym`-ranked names), else `genera` |
| 3+ | `subspecies`, then `species_synonyms` |

Reading the rank label literally cost 1,417 of the 1,419 subspecies and every
one of the 1,490 genus synonyms on the first attempt.

#### The year check, and why mismatches are still linked

Taxapad's original-description claim and our `species.author` string come from
different places, so the reference year agreeing with the authorship year is
real corroboration. It agrees for **25,017 of 25,188 — 99.2%**.

The 277 that disagree are written to `taxapad_od_year_mismatches.csv`, sorted
by the size of the gap. They are linked anyway, because most are not errors:
165 are one year apart, which is the ordinary case of an imprint dated to the
year before it appeared (Dalla Torre 1901, published 1902) — Taxapad tracks
this separately as its own `date of publication` record kind. The ~60 with a
gap of a decade or more are real errors in one database or the other and are
worth working through:

```
146  Ichneumon pictus       Gmelin 1790          ->  Bauer, E. 1936
130  Dusona dimidiata       Brullé 1846          ->  Gupta & Gupta 1976
128  Ichneumon punctulatus  Geoffroy 1785        ->  Pfeffer, W. 1913
```

#### Do not go back to matching authors and years

Deriving the original description by matching `species.author` + `species.year`
against `sources` looks tempting and scores 95% on a first pass. It is a guess.
On Campopleginae only 74% resolve to a single paper — *Gravenhorst 1829* alone
offers four candidates — and it silently breaks wherever authorship and
publication come apart: *Netelia virgata* is authored "Geoffroy, 1785" and was
published by **Fourcroy** in 1785. Taxapad's curated link gets it right; a
surname join cannot. Use the `literature` records.


### Generic combinations: where each source placed a name

`species.original_genus` records the combination a name was *erected* in and
nothing after that. Taxapad's `genus_combination` records hold the rest —
180,194 across the catalogue, of which **74,557 land on 22,396 of our species
(84%)** — each carrying the paper that made the placement.

`scripts/taxapad_import_combinations.py` imports them.

```
python3 scripts/taxapad_import_combinations.py            # dry run
python3 scripts/taxapad_import_combinations.py --apply    # writes, backs up first
```

It creates `species_combinations` (one row per distinct placement, unique on
species + genus + subgenus) and hangs the papers off it through
`record_sources` with `role='taxapad_combination'`, so citation resolution and
the `sources` reuse logic work exactly as they do for distributions. Reversible
with

```sql
DELETE FROM record_sources WHERE role = 'taxapad_combination';
DELETE FROM species_combinations WHERE notes = 'taxapad combination';
```

First run: **32,597 placements** across 22,396 species, 74,463 citation links,
76 new sources. 6,087 species were placed in more than one genus and 4,641
placements name a subgenus. Reading a history back out:

```
Megarhyssa nortoni Cresson,1864
  Rhyssa                       Cresson 1864      (species.original_genus)
  Megarhyssa (Thalessa)        Provancher 1873, Ashmead 1890, Smith 1890
  Megarhyssa                   Dalla Torre 1902, Knowlton 1939, +2
```

Two shape details. The genus is in `subject`; where a source placed the name in
a *subgenus*, `qualifier` repeats the genus and appends it (`subject='Bracon'`,
`qualifier='Bracon Orthobracon'`), and where it did not the qualifier is empty
or an exact copy of the subject. And matching is rank-strict for the same
reason the literature import is: a subspecies' combination history is its own.

`subgenus_name` is `''` rather than NULL, because SQLite's UNIQUE does not
collapse NULLs and a nullable column would admit the same placement twice.


### Primary type data

`type_designations` in the live database is genus-to-type-species and says
nothing about specimens. Taxapad's `type_data` records do: 243,894 across the
catalogue, **93,505 of them on 23,860 of our species (89%)**, each carrying the
paper that stated it.

`scripts/taxapad_import_type_data.py` imports them into `species_type_data`,
one row per distinct (species, category, value), papers on `record_sources`
under `role='taxapad_type'`. Reversible with

```sql
DELETE FROM record_sources WHERE role = 'taxapad_type';
DELETE FROM species_type_data WHERE notes = 'taxapad type data';
```

First run: **86,913 facts** across 23,799 species, 88,133 citation links, 38 new
sources. By category: sex 23,782, depository 23,774, locality 23,692, status
14,487, designation 3,072, condition 1,217, horizon 590.

```
Megarhyssa nortoni    lectotype, female, U.S.A.-Colorado
                      Academy of Natural Sciences of Philadelphia
                      designated Cresson 1916
Enicospilus purgatus  type locality U.S.A.-Indiana (Say 1835)
                      material lost (Townes & Townes 1966)
```

Three things the classifier depends on:

- **Depository codes decode from the data itself.** Taxapad spells the code out
  in the qualifier of *some* records only (`Usa_gvl_aei : American Entomological
  Institute, … Gainesville …`), so the importer harvests those once into a
  442-entry table and applies it to every record carrying the code. Only 6 of
  the 434 codes in use have no decode and keep the bare code.
- **Type localities are identified by vocabulary, not shape.** They use exactly
  the same locality list as the `distribution` records, so membership in that
  list is the test. Guessing from the string would misfile institutions and
  fossil horizons.
- 2,891 records are deliberately not modelled — almost all `description`
  (2,784), which flags that the type data came from the original description
  rather than stating anything about a specimen.


### Known gaps and things worth a look

- 2,912 distribution rows and 120 host rows still carry no primary citation.
  Some came from GBIF or Pensoft and never were Taxapad's; the rest are
  long-tail spelling mismatches.
- Duplicate region spellings were merged by
  `scripts/merge_duplicate_regions.py` (651 regions → 644): Canada-Québec,
  Canada-Newfoundland and Labrador, Viet Nam, Viet Nam-Vinh Phuc Province,
  Taiwan and Chinese Taipei were folded into the spelling already carrying the
  data, and `Italy (country)` was renamed `Italy` to match France/Spain/Japan.
  The three `Taiwan-…` counties now hang off `China-Taiwan`; rename that group
  if you would rather not follow Taxapad's convention.
- 34 rows in `distributions` point at `species_id` values that no longer
  exist, and 1,346 rows in `species_synonyms` point at a missing
  `valid_species_id`. Both predate this work and are unrelated to Taxapad.
- `scripts/fix_malformed_species.py` repaired 16 species rows whose epithet had
  been mangled on import — a lowercase author particle read as the epithet
  (`Venturia de` for *Venturia saxatilis* de Santis), or a comma-bearing
  multi-author string leaving the original-genus parenthetical in its place
  (`Agrypon (Trichonotus)` for *Agrypon uchidai*). Because `species` is unique
  on (genus, epithet), several species collapsed onto one row:
  `Ichneumon (Pterocormus)` stood for *bicingulum*, *epomidius*, *rhicnodes*
  and *ruficinctus* at once, with all four sets of synonyms hanging off it.
  The script resolves each against Taxapad, repairs in place, splits out the
  absorbed species and moves each synonym onto its right parent. Two rows
  (`Mesochorus dos` Sharkey 2023, `Ophion al` Johansson 2021) came from ZooBank
  rather than Taxapad and still need resolving from their LSIDs.
- The two parser bugs in `scripts/import_nomenclature.py` are fixed: the author
  regex now allows a lowercase nobiliary particle ("de Santis"), the original
  combination regex allows commas inside a multi-author string, and the epithet
  is taken from the FIRST token of a species-group line rather than the last,
  with anything that is not `[a-z][a-z-]+` rejected and counted instead of
  written. Across all 37,352 species-group lines in
  `ichneumonidae_nomenclature.txt` the old parser mangled **326**; the new one
  mangles none.
- `Mesochorus dos` Sharkey 2023 and `Ophion al` Johansson et al. 2021 turned out
  to be genuine names, confirmed against their ZooBank acts — so 16 rows were
  corrupt, not 18. Two-letter epithets are valid under ICZN Art. 11.8.1.
- `scripts/fix_orphan_parents.py` reattached rows whose parent id had been
  deleted and recreated by the March re-import: 1,346 `species_synonyms`,
  161 `genus_synonyms` and 4 `subspecies_synonyms`. Sixteen were unique and
  were moved; the other 1,495 turned out to be exact duplicates of rows already
  attached to the surviving parent and were folded into them, their
  `record_sources` carried across.
- The stemmer folds `-us/-a/-um`, `-is/-e`, `-er/-ra` and the major/minor
  comparatives, but deliberately **not** `-or/-us` — that would merge
  genuinely distinct epithets such as *Lissonota pectinator* and
  *L. pectinata*. Checked: it introduces no new collisions in `species`.

## The file format

Each of the 25 one-letter directories under `~/Taxapad-2016` is a taxonomic
module. `V` is Ichneumonoidea; hosts live in the others (`P`/`Q`/`R`
Lepidoptera, `I` plants, `L` Chrysomeloidea, `Z` Symphyta, …).

```
taxa.lwn     cells holding every name string
taxa.i       uint32[]; entry N = head cell of name N
taxa.tpd     52-byte taxon records, 13 uint32 fields
taxrec.lwn   cells holding module-local free text      (+ taxrec.i)
taxrec.ldt   20-byte data records, 5 uint32 fields  <- the catalogue itself
Ztaxrec.ado  20-byte rows; row N field 1 = head record of taxon N
ref.rfn      cells holding reference strings           (+ ref.irf)
```

The root directory holds one shared vocabulary — `taxrec.lwn` + `taxrec.i`,
5,041 entries — covering localities, treatment types, museum acronyms and
morphological characters for every module.

### Cells

`.lwn` and `.rfn` are linked lists of 32-byte cells: 13 UTF-16LE characters,
a 2-byte flag, then an int32 index of the next cell (1-based, ≤0 ends the
chain). A string is its chain concatenated and truncated at the first NUL.
Inside a reference, U+263C separates fields and U+25CA toggles italics.

Resolve a string through the `.i` index, **never** through the cell file's own
head order and never through `.a` (which is a sort order). Freed cells make
the head order drift out of step, which silently misnames taxa above a certain
index — every *Adelognathus* came back as a *Lycorina* before this was fixed.

### Handles

Most uint32 fields are handles: low 20 bits an index, high 12 bits a tag. The
tag's low byte names the table — `0x00`/`0x80` the shared vocabulary,
`0x41`–`0x5c` a module's `taxa.tpd`, the same value with `0x80` set that
module's `taxrec.lwn`. Tags `0x280` and `0x700` are the exception: their low
20 bits are a plain number, which is how measurements and counts are stored.

Module bytes are ASCII up to `N`, then drift — `0x4f`→`Q`, `0x50`→`P`,
`0x5a`→`G`, `0x5b`→`Z`, `0x5c`→`W`. `MODULE_CODE` in the reader has the full
map; each entry was pinned by matching observed maximum indices against module
taxon counts and confirmed against the published host lists.

### taxrec.ldt

Five uint32 fields per record: kind in the low byte of the first, then
subject, reference, qualifier, and the next record in this taxon's chain
(1-based; out of range ends it). Walk `Ztaxrec.ado[N][1]` to get taxon N's
chain — that accounts for all 2,444,268 records with none left over.

### Loose ends

- `Ztaxref.iw` (729 MB, 20.3 M × 36-byte rows) and the other `.iw` files are
  search indexes over data already decoded here; nothing needed from them.
- `taxa.tpd` field 11 bytes 1–2 carry nomenclatural status beyond the rank —
  valid vs. junior synonym vs. homonym. Kept as `taxon.status_code`, not yet
  decoded. Rank comes from the low byte; `0xc8` means "subordinate to the name
  above", read as a subspecies under a species and a synonym otherwise.
