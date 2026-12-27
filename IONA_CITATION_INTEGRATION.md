# IoNA Frontend: Citation & Figure Integration

This document describes changes to the ichneumonidae database export format that the IoNA frontend needs to consume. The database now tracks data provenance per-record, and the export includes citations, bibliographies, and Pensoft figure images alongside the existing nomenclature/distribution/host data.

## What changed in the exports

All four export types now live under the same `data/` output directory:
- `nomenclature/{subfamily}_nomenclature.json` (updated)
- `distribution/{subfamily}_distribution.json` (updated)
- `hosts/{subfamily}_hosts.json` (updated)
- `figures/{subfamily}_figures.json` (new)
- `sources/{subfamily}_sources.json` (now the full subfamily bibliography)
- `bibliography/{subfamily}_bibliography.json` (new — per-species reference lists)

The nomenclature, distribution, and host JSON files are **backward-compatible** — all existing fields are unchanged. New fields are additive. If a citation source is missing from the database, the citation fields are simply absent from the output.

---

## August 2026 update: primary literature replaces the catalogue attribution

Every distribution and host record used to cite `"Yu 2016"` — the Taxapad
catalogue itself — because that was the only source the database held. The
catalogue's internal reference tables have since been read out into
`record_sources` (role `taxapad_primary`), so **388,105 record→paper links**
across **10,627 distinct references, 1762–2016**, are now available.

What that changes in the exports:

| File | Change |
|---|---|
| `distribution/{sf}_distribution.json` | `citations[species]` is now an **array of citation keys**, oldest first, instead of a `{citation, doi}` object |
| `hosts/{sf}_hosts.json` | each host gains `refs` (citation keys); `citation` now names the *earliest primary paper*, not the catalogue |
| `sources/{sf}_sources.json` | grew from a few dozen manually tagged papers to the **complete bibliography** for the subfamily (e.g. Ichneumoninae 26 → 2,822), with `recordCounts` per reference |
| `nomenclature/{sf}_nomenclature.json` | per-species `bibliography` **moved out** to `bibliography/{sf}_bibliography.json`; species now carry `referenceCount` |
| `bibliography/{sf}_bibliography.json` | **new file**, keyed by `"Genus epithet"` |

`sources/{sf}_sources.json` is now the resolution table for everything: every
citation key emitted anywhere in a subfamily's files is guaranteed to appear
in it. Load it once per subfamily and resolve keys client-side.

**Only 34 of the 10,627 references carry a DOI** — this is mostly pre-1990
literature. Citation rendering must not depend on DOI links; the useful
payload is `authors / year / title / journal / volume / pages` from
`sources.json`.

---

## August 2026 update: original descriptions

Taxapad records the *act* a paper performed on a name — original description,
revision, description in a key, catalogue — in 328,885 `literature` records
that had never been imported. Until now a species' only taxonomy citation was
`taxapad_2016`: the catalogue asserting the species exists, never the paper
that erected the name.

`scripts/taxapad_link_literature.py` links them. **25,188 of 26,712 species
carry an original description — 94.3%**, plus 10,359 species synonyms, 1,669
genera, 1,495 genus synonyms and 1,421 subspecies. Of the species with none,
996 were described after 2016 and are outside Taxapad's coverage entirely.

### `originalDescription`

Emitted on species, species synonyms, subspecies, genera and genus synonyms in
`nomenclature/{sf}_nomenclature.json`. Absent when Taxapad recorded no claim —
never null, never a guess.

```json
{
  "epithet": "anurus",
  "author": "Thomson,1887",
  "originalDescription": {
    "citationKey": "Thomson1887",
    "citation": "Thomson 1887"
  }
}
```

- `citationKey` resolves against `sources/{sf}_sources.json` for the full
  reference — same contract as every other key in these exports
- `citation` is the short form, so the field renders without that lookup
- `doi` present only when the source has one (rare — 34 of 10,627 references)

Each name's is its own. A synonym's original description is the paper that
*erected* it, which is a different paper from the one that later sank it into
the accepted species, and a subspecies' is different again from its parent's.
Nothing rolls up.

### `treatments` in the bibliography

Entries in `bibliography/{sf}_bibliography.json` gain an optional `treatments`
array naming what that paper did to that species, with the region qualifier
where Taxapad recorded one:

```json
{"citationKey": "Bennett2009", "citation": "Bennett 2009",
 "data_types": ["taxonomy"],
 "treatments": ["description in a key [Fiji]"]}
```

Values seen most often: `catalogue`, `description`, `original description`,
`description in a key [<region>]`, `key to species`, `check list [<region>]`,
`revision`, `phylogenetics`. `data_types` only says a paper is cited somewhere
under taxonomy; `treatments` is what separates the original description from a
passing catalogue entry.

### Do not derive this from author and year

Matching `species.author` + `species.year` against `sources` scores 95% on a
first pass and is a guess. On Campopleginae only 74% resolve to a single paper
— *Gravenhorst 1829* alone offers four candidates — and it breaks wherever
authorship and publication come apart: *Netelia virgata* is authored
"Geoffroy, 1785" and was published by **Fourcroy**. Use `originalDescription`.

---


## August 2026 update: generic combinations

Species entries gain an optional `combinations` array — which genus each
published source placed the name in, oldest first. 22,251 species carry one.

```json
"combinations": [
  {"genus": "Bathyplectes", "subgenus": "Canidiella",
   "citation": "Dalla Torre 1902", "refs": ["DallaTorre1902"]},
  {"genus": "Bathyplectes", "citation": "Bauer 1961",
   "refs": ["Bauer1961", "Yu1997", "Ozbek2000", "Horstmann2001b"]}
]
```

- `subgenus` present only when a source placed the name in one
- `citation` is the short form of `refs[0]`, so a row reads without a lookup
- `refs` are citation keys resolvable against `sources.json`, oldest first

This is the history *after* the name was erected. The original combination is
`originalGenus` (null when the name still sits in the genus it was described
in) together with `originalDescription`.

**Do not build a binomen from these.** The epithet in the nomenclature file is
the current spelling, and Latin gender agreement in a genus the name has since
left is often different — `Canidia anura` became `Bathyplectes anurus`. Pairing
the stored epithet with a historical genus prints a name that was never
published. Render the genus alone.

---


## August 2026 update: primary type data

Species entries gain an optional `typeData` object, grouped by category so the
consumer does not have to sort the parts. 23,576 species carry one (89%).

```json
"typeData": {
  "status":     [{"value": "lectotype", "citation": "Cresson 1916", "refs": ["Cresson1916"]}],
  "sex":        [{"value": "female",    "citation": "Cresson 1916", "refs": ["Cresson1916"]}],
  "locality":   [{"value": "U.S.A.-Colorado", "citation": "Cresson 1864", "refs": ["Cresson1864b"]}],
  "depository": [{"value": "Usa_pld_ansp",
                  "detail": "Academy of Natural Sciences of Philadelphia, 19th and the Parkway, Philadelphia, Pennsylvania, 19103, U.S.A.",
                  "citation": "Cresson 1916", "refs": ["Cresson1916"]}]
}
```

Categories, in the order they are emitted: `status`, `sex`, `designation`,
`locality`, `depository`, `condition`, `horizon`.

- `detail` appears on `depository` only — the institution name and full postal
  address. Its first clause is the institution; the rest suits a tooltip.
- `condition` is `lost` / `destroyed` — 1,082 species have type material on
  record as gone, which is worth showing rather than hiding.
- `locality` uses the same vocabulary as the distribution export
  (`U.S.A.-Colorado`, `Japan-main`), so it can be matched against regions.
- Every category is a list: a species can have both a holotype and a lectotype
  claim from different papers. The first entry is the earliest.

This is separate from the Plazi type block, which covers a small fraction of
the fauna. In IoNA's CSS the Plazi one owns the `.nomenclature-hover-type-*`
class prefix; the Taxapad block uses `.nomenclature-hover-tm-*`.

---


## 1. Nomenclature JSON changes

### Species synonyms now include citation

Previously:
```json
{
  "epithet": "oldname",
  "author": "OldAuthor,2000",
  "originalGenus": "OldGenus",
  "annotations": []
}
```

Now (new fields: `citation`, `doi`):
```json
{
  "epithet": "oldname",
  "author": "OldAuthor,2000",
  "originalGenus": "OldGenus",
  "annotations": [],
  "citation": "Santos 2024",
  "doi": "https://doi.org/10.1234/example"
}
```

`citation` and `doi` are optional — omitted when the synonym has no linked source.

### Per-species reference count

`bibliography` no longer appears inline here — it moved to
`bibliography/{subfamily}_bibliography.json` (see 3b). Each species instead
carries `referenceCount`:

```json
{
  "epithet": "albicrus",
  "author": "Smith,2010",
  "originalGenus": null,
  "annotations": [],
  "synonyms": [...],
  "subspecies": {},
  "sourceUrl": "https://doi.org/10.1234/example",
  "referenceCount": 47
}
```

- `referenceCount` is omitted when the species has no source records
- Use it to render a "References (47)" header and to decide whether the
  bibliography file is worth fetching

---

## 2. Distribution JSON changes

Each region entry carries a `citations` dict mapping the exact species strings
from the `species` array to an array of citation keys, **oldest first**:

```json
{
  "name": "U.S.A.-California",
  "density": 2,
  "species": [
    "Acrotaphus wiltii Cresson,1868",
    "Dolichomitus irritator (Fabricius,1775) (Ichneumon)"
  ],
  "citations": {
    "Acrotaphus wiltii Cresson,1868": ["Cresson1868", "Townes1960"],
    "Dolichomitus irritator (Fabricius,1775) (Ichneumon)": ["Aubert1969"]
  }
}
```

- Keys are the exact same strings as in the `species` array
- Values are citation keys resolvable against `sources/{sf}_sources.json`
- Ordered oldest first, so `refs[0]` is the **first published record** of that
  species in that region
- A species missing from the dict has no source recorded at all
- A record Taxapad gave no primary literature for falls back to the
  catalogue's own key (`"taxapad_2016"`), which is also present in
  `sources.json` — so a key never fails to resolve

This is a **shape change** from the previously documented `{citation, doi}`
object. It was made because the median record now has 2–3 references and some
have more than 40; inlining the citation text more than doubled the file
(Ichneumoninae: 5.8 MB → 12.5 MB). With bare keys it is 6.0 MB.

---

## 3. Hosts JSON changes

Each host record object:

```json
{
  "family": "Cerambycidae",
  "genus": "Callidium",
  "species": "aeneum",
  "citation": "Györfi 1958",
  "refs": ["Gyrfi1958"],
  "refCount": 3
}
```

- `refs` — citation keys, oldest first, same contract as distribution
- `citation` — short form of `refs[0]`, so a host table reads without a
  `sources.json` lookup. **This now names the primary paper**, not `"Yu 2016"`
- `refCount` — present only when there is more than one reference
- `doi` — present only when `refs[0]` has one (rare)

---

## 3b. Bibliography JSON (new file)

`bibliography/{subfamily}_bibliography.json`, keyed by `"Genus epithet"`:

```json
{
  "subfamily": "Acaenitinae",
  "species": {
    "Acaenitus dubitator": [
      {"citationKey": "Aubert1969", "citation": "Aubert 1969",
       "data_types": ["distribution", "hosts"]},
      {"citationKey": "Strobl1902", "citation": "Strobl 1902",
       "data_types": ["distribution"]}
    ]
  }
}
```

- `data_types` values: `"taxonomy"`, `"distribution"`, `"hosts"`, `"synonymy"`
- Sorted by citation string
- Written without indentation — machine-read only
- This array used to be inlined per species in the nomenclature file. With the
  Taxapad literature linked in, one species can cite 300+ papers and the
  nomenclature files quadrupled, so it moved to its own lazily-loaded file.
  `nomenclature.json` now carries `referenceCount` on each species instead.

---

## 4. Figures JSON (new file)

New export: `figures/{subfamily}_figures.json`

Only generated for subfamilies that have Pensoft figure data. Structure:

```json
{
  "Acrotaphus wiltii": {
    "figures": [
      {
        "label": "Figure 1A",
        "caption": "Acrotaphus wiltii sp. nov., female holotype. Head, frontal view.",
        "url": "https://zookeys.pensoft.net/article/12345/download/fig/1/",
        "source": "Santos 2024"
      },
      {
        "label": "Figure 1B",
        "caption": "Acrotaphus wiltii sp. nov., female holotype. Habitus, lateral view.",
        "url": "https://zookeys.pensoft.net/article/12345/download/fig/2/",
        "source": "Santos 2024"
      }
    ]
  },
  "Dolichomitus irritator": {
    "figures": [
      {
        "label": "Figure 3",
        "caption": "Dolichomitus irritator, habitus.",
        "url": "https://jhr.pensoft.net/article/67890/download/fig/5/"
      }
    ]
  }
}
```

- Top-level keys: `"Genus epithet"` (if linked to a species) or `"Genus"` (if linked to genus only)
- Sorted alphabetically by key
- Each figure object fields (all optional, but at least one will be present):
  - `label`: figure label from the paper (e.g. "Figure 1A", "Plate 2")
  - `caption`: full caption text
  - `url`: direct image URL from Pensoft
  - `source`: short citation of the Pensoft article
- File is not generated if the subfamily has no figure records

---

## Monograph treatments

Export: `monograph_treatments/{subfamily}_monograph_treatments.json`

Verbatim prose captured from older monographs (e.g., Townes & Townes 1962), keyed by resolved taxon name so IoNA pages can render the full treatment body alongside clear provenance.

```json
{
  "subfamily": "Cryptinae",
  "treatments": {
    "Gelis agilis": [
      {
        "taxon_kind": "species",
        "name": "Gelis agilis",
        "author": "(Fabricius, 1775)",
        "body_md": "Fore wing 4.2–5.0 mm. Head and mesosoma black...",
        "source": "Townes & Townes 1962",
        "sourceKey": "townes_townes_1962_p3",
        "sourceUrl": "https://doi.org/10.5479/si.03629236.216.1",
        "sourcePage": "217"
      }
    ]
  }
}
```

- `source`: short citation (`"Author(s) Year"`), falls back to `sourceKey` if authors/year missing.
- `sourceKey`: the `citation_key` on the `sources` row — stable identifier for joins back to a sources bibliography.
- `sourceUrl`: present only when the source has a DOI. Built as `https://doi.org/<doi>`.
- `sourcePage`: page number in the original monograph, when recorded.

**Provenance is driven by `sources` row completeness.** If a treatment shows only `source` + `sourceKey` with no `sourceUrl`, the underlying `sources` row has no DOI yet. Open the admin app, go to `/monographs` → "Upgrade from Zotero" on that source, and pick the matching Zotero entry. This overwrites the row's citation / authors / year / title / journal / volume / pages / doi and stores `sources.zotero_key` for internal reference. Re-run `export_nomenclature.py` and `sourceUrl` will appear automatically.

`zotero_key` is stored in the DB but **not** emitted in the export — the public link is the DOI-backed `sourceUrl`.

---

## Image gallery: merge GBIF + Pensoft figures

Load the corresponding `{subfamily}_figures.json`. For a given species, merge:
1. GBIF occurrence images (existing)
2. Pensoft figures from the `figures` array for that species key

Display Pensoft figures with their caption and source attribution. The `url` field points to the image on Pensoft's servers.

---

## Sources JSON (`sources/{subfamily}_sources.json`)

The resolution table for every citation key in the subfamily.

```json
{
  "subfamily": "Acaenitinae",
  "sources": [
    {
      "citationKey": "Aubert1969",
      "authors": "Aubert, J.F.",
      "year": 1969,
      "title": "Les Ichneumonides ouest-palearctiques et leurs hotes 1. Pimplinae, Xoridinae, Acaenitinae.",
      "journal": "Laboratoire d'Evolution des Etres Organises, Paris",
      "pages": "302pp",
      "dataTypes": ["distribution", "hosts"],
      "recordCounts": {"distribution": 22, "hosts": 6}
    }
  ]
}
```

- Sorted by first-author surname, then year
- `recordCounts` — how many records in this subfamily rest on this paper.
  Enough to build a "most-cited references" or "who built this subfamily's
  distribution data" view without touching the database.
- `citationKey` is opaque. Some keys lost diacritics during generation
  (`Györfi 1958` → key `Gyrfi1958`); always display `authors`/`year`, never
  the key.

---

## Suggested rendering in IoNA

**Resolve once per subfamily.** Fetch `sources/{sf}_sources.json`, build
`Map(citationKey → source)`, and keep it for the page's lifetime. Every other
file refers into it.

**Distribution list / map tooltip.** Show the earliest reference inline and
fold the rest:

```
Albania      Aubert 1969
Austria      Strobl 1902 · +3 more
```

`refs[0]` is a real claim worth surfacing — the first published record of that
species from that region. Hovering or clicking `+3 more` expands to the full
list; each entry links to a DOI when one exists, otherwise renders the full
reference from `sources.json`.

**Host table.** Add a Sources column using `citation` directly, with `refCount`
driving a "+n" affordance.

**Species page references section.** Fetch the bibliography file lazily on
species-page open, take `species["Genus epithet"]`, and group by `data_types`:

```
References (47)
  Distribution (31)   Aubert 1969 · Strobl 1902 · Roman 1912 · …
  Hosts (9)           Györfi 1958 · Thompson 1957 · …
  Taxonomy (7)        Cresson 1868 · Townes 1960 · …
```

Use `referenceCount` from `nomenclature.json` to render the header and decide
whether to fetch at all.

**A subfamily references page.** `sources.json` with `recordCounts` is enough
on its own: a sortable table of the whole literature behind a subfamily, with
"cited by N distribution records / N host records" per entry. There is nothing
like this published for Ichneumonidae.

**Attribution.** Taxapad is still the aggregator that made this possible and
should be credited at the page or site level ("Distribution and host data
compiled via Yu, van Achterberg & Horstmann 2016; primary references shown
per record"). It just no longer stands in for the papers underneath it.

---

## Citation format reference

Citations are formatted as:
- Single author: `"Smith 2020"`
- Two authors: `"Smith & Jones 2018"`
- Three or more: `"Smith et al. 2015"`
- Missing year: `"Smith"` (no year suffix)
- Missing author: field is omitted entirely (never null)
