# Exporting Data to IoNA

This document covers how data flows from the `ichneumonidae_database` project into the **Ichneumonids of North America** (IoNA) website at `/media/brandon/9C33-6BBD/1_ICHofNA`.

---

## Overview

The database (`data/ichneumonidae.db`) is the single source of truth for all taxonomic data. The IoNA website is a static site — it reads pre-generated JSON files from its `data/` directory. The export step converts live database records into those static files.

```
ichneumonidae.db  →  export scripts  →  IoNA /data/{nomenclature,distribution,hosts}/
```

---

## Data Types and Their Output Locations

| Data type | IoNA path | Format |
|---|---|---|
| Nomenclature (genera, species, synonyms) | `/data/nomenclature/{subfamily}_nomenclature.json` | JSON |
| Distribution (country/state species lists) | `/data/distribution/{subfamily}_distribution.json` | JSON |
| Hosts | `/data/hosts/{subfamily}_hosts.json` | JSON |
| Figures (Pensoft article images) | `/data/figures/{subfamily}_figures.json` | JSON |
| Identification Keys (dichotomous keys) | `/data/keys/{subfamily}_keys.json` | JSON |
| Treatments (species descriptions from Pensoft) | `/data/treatments/{subfamily}_treatments.json` | JSON |
| Plazi/GBIF type specimens | `/data/plazi/{subfamily}/{genus}.json` | JSON |
| Sources (full subfamily bibliography) | `/data/sources/{subfamily}_sources.json` | JSON |
| Per-species reference lists | `/data/bibliography/{subfamily}_bibliography.json` | JSON |

Distribution and host records cite the primary literature recovered from the
Taxapad catalogue, not the catalogue itself — see `IONA_CITATION_INTEGRATION.md`
for the citation-key contract shared by these files.

---

## Method 1: Export Nomenclature via CLI Script (recommended)

This is the primary export method. It reads the database directly and writes all subfamily nomenclature JSONs to the IoNA data directory in one shot.

```bash
cd /home/brandon/Projects/ichneumonidae_database
python export_nomenclature.py
```

**What it does:**
- Connects to `data/ichneumonidae.db`
- Iterates over all subfamilies in the database
- For each subfamily, writes `/media/brandon/9C33-6BBD/1_ICHofNA/data/nomenclature/{subfamily}_nomenclature.json`
- Each JSON contains: subfamily authorship, all genera (with authors, tribes, synonyms), all valid species (with authors, original genus, synonyms, subspecies, ZooBank UUIDs, source URLs), and Plazi annotations if available

The output directory is hardcoded in `export_nomenclature.py`:
```python
OUT_DIR = Path("/media/brandon/9C33-6BBD/1_ICHofNA/data/nomenclature")
```

---

## Method 2: Export via Admin Web App

The Flask admin app (`admin_app.py`) has an export page for previewing and downloading individual subfamilies.

```bash
cd /home/brandon/Projects/ichneumonidae_database
python admin_app.py
# Open http://localhost:5000/export
```

From the export page, select a subfamily and export type:

- **Nomenclature** — same format as the CLI script, but for one subfamily at a time. Download as JSON, then place it in `/data/nomenclature/` on the IoNA drive.
- **Distributions** — per-genus region/species breakdown. Download and place in `/data/distribution/`.
- **Hosts** — species-to-host-taxon records. Download and place in `/data/hosts/`.

This method is useful for spot-checking a single subfamily before a full CLI export, or for exporting distribution/host data which the CLI script does not handle.

---

## Method 3: Full Plazi Pipeline (type specimen data)

For updating type specimen data from GBIF/Plazi, use the pipeline shell script. This is slow (1–2 hours for all genera) and is only needed after new Plazi treatments have been published.

```bash
cd /media/brandon/9C33-6BBD/1_ICHofNA
bash scripts/run_plazi_pipeline.sh 2>&1 | tee /tmp/plazi_pipeline.log
```

**Steps the pipeline runs:**
1. **Fetch** — `scripts/fetch_plazi.py` queries GBIF for material citations from the Plazi publisher org for each genus, caching results to `/data/plazi/{subfamily}/{genus}.json`. Use `--skip-existing` to avoid re-fetching already-cached genera.
2. **Import** — `scripts/import_plazi_species.py` reads the cached Plazi JSONs and imports any post-2016 species new to the database.
3. **Export** — runs `export_nomenclature.py` to regenerate all nomenclature JSONs with the new Plazi annotation data included.
4. **Copy** — copies updated JSONs to the IoNA nomenclature directory.

To run for a single subfamily:
```bash
cd /media/brandon/9C33-6BBD/1_ICHofNA
python3 scripts/fetch_plazi.py --subfamily campopleginae --skip-existing
python3 scripts/fetch_plazi.py --subfamily campopleginae --genus Campoplex  # single genus
```

---

## Typical Workflow After Editing Taxonomy

After adding species, correcting synonymy, or updating authorship in the admin app:

```bash
cd /home/brandon/Projects/ichneumonidae_database
python export_nomenclature.py
```

That's it — the IoNA website will immediately reflect the changes (it reads the JSON files on page load, no build step needed).

---

## File Naming Notes

- Nomenclature files: `{subfamily}_nomenclature.json` (e.g., `campopleginae_nomenclature.json`)
- Distribution files: `{subfamily}_distribution.json` (e.g., `campopleginae_distribution.json`)
- Host files: `{subfamily}_hosts.json` (e.g., `campopleginae_hosts.json`)
- All subfamily names are lowercase in filenames
- **Exception:** There was historically a typo in the Phygadeuontinae nomenclature file (`phygadeuontinnae` with double-n). This has been corrected — the file is now `phygadeuontinae_nomenclature.json`.

---

## What Each JSON Is Used For on IoNA

| File | Used by | Purpose |
|---|---|---|
| `*_nomenclature.json` | `nomenclature.js`, `subfamily-diversity.js`, `main.js` | Species list with hover cards, diversity charts, sidebar genus list |
| `*_distribution.json` | `choropleth.js`, `subfamily-diversity.js` | Choropleth map, regional diversity stats |
| `*_hosts.json` | `nomenclature.js` | Host records shown in species hover cards |
| `*_figures.json` | `nomenclature.js` | Pensoft article figures linked to species/genera, with full CDN image URLs and captions. Merged with GBIF occurrence images in species hover cards. |
| `*_keys.json` | `keys.js` | Dichotomous identification keys with couplets, linked taxa, and source citations. Rendered as interactive key navigator. |
| `*_treatments.json` | `nomenclature.js` | Taxonomic treatments from Pensoft (new species, redescriptions) with diagnosis, type locality, distribution, biology, material examined. Shown in species detail cards. |
| `plazi/{subfamily}/{genus}.json` | `nomenclature.js` | Type specimen data in species hover cards |

---

## JSON Schemas for New Data Types

### Figures (`*_figures.json`)

Per-species/genus figure data from Pensoft articles. Keyed by taxon name (e.g. `"Peucobius fulvus"`).

```json
{
  "Peucobius fulvus": {
    "figures": [
      {
        "label": "Figures 12–17.",
        "caption": "Peucobius fulvus (Provancher) ...",
        "url": "https://binary.pensoft.net/fig/journal_of_hymenoptera_research-95-245_article-98222__-g003.jpg",
        "source": "Khalaim et al. 2023"
      }
    ]
  }
}
```

Fields: `label` (figure number), `caption` (full text), `url` (full CDN image URL), `source` (short citation).

### Identification Keys (`*_keys.json`)

Dichotomous keys with full couplet structure.

```json
{
  "subfamily": "Tersilochinae",
  "keys": [
    {
      "title": "Key to world species of Peucobius",
      "keyType": "species",
      "region": "World",
      "source": "Khalaim et al. 2023",
      "sourceUrl": "https://doi.org/10.3897/jhr.95.98222",
      "couplets": [
        {
          "number": 1,
          "label": "1",
          "text": "Fore wing with second recurrent vein ...",
          "resultType": "couplet",
          "nextCouplet": 2
        },
        {
          "number": 1,
          "label": "–",
          "text": "Fore wing without second recurrent vein ...",
          "resultType": "taxon",
          "taxonName": "P. fulvus (Provancher)",
          "resolvedSpecies": "Peucobius fulvus"
        }
      ]
    }
  ]
}
```

Couplet fields:
- `number` — couplet number (integer)
- `label` — lead label (`"1"`, `"–"`, `"a"`, `"b"`)
- `text` — character description
- `resultType` — `"couplet"` (go to next couplet) or `"taxon"` (terminal result)
- `nextCouplet` — next couplet number (when `resultType="couplet"`)
- `taxonName` — verbatim taxon name from key (when `resultType="taxon"`)
- `resolvedSpecies` — matched species name from DB (e.g. `"Peucobius fulvus"`)
- `resolvedGenus` — matched genus name from DB
- `figureRefs` — JSON array of figure references (optional)

### Treatments (`*_treatments.json`)

Taxonomic treatments extracted from Pensoft XML (new species descriptions, redescriptions, new combinations).

```json
{
  "subfamily": "Tersilochinae",
  "treatments": [
    {
      "genus": "Peucobius",
      "epithet": "bennetti",
      "author": "Khalaim & Ruíz-Cancino, 2023",
      "treatmentType": "new_species",
      "diagnosis": "This species differs from all other Peucobius ...",
      "typeLocality": "Mexico, Tlaxcala, ...",
      "distribution": "Mexico (Tlaxcala)",
      "biology": null,
      "materialExamined": "Holotype: female, Mexico, Tlaxcala ...",
      "source": "Khalaim et al. 2023",
      "sourceUrl": "https://doi.org/10.3897/jhr.95.98222",
      "pensoftArticleUrl": "https://jhr.pensoft.net/article/98222/"
    }
  ]
}
```

Fields:
- `treatmentType` — `"new_species"`, `"redescription"`, or `"new_combination"`
- `epithet` — may be `null` for genus-level redescriptions
- `diagnosis`, `typeLocality`, `distribution`, `biology`, `materialExamined` — text fields, present only when non-empty
- `sourceUrl` — DOI link to the publication
- `pensoftArticleUrl` — direct link to the Pensoft article page

### Data Provenance / Source Origins

Each data record in the database tracks which publication (`sources` table) it came from. Sources are categorized by origin:

| Origin | How identified | Typical content |
|---|---|---|
| **Taxapad** | `citation_key = 'taxapad_2016'` | Baseline nomenclature, distributions, hosts (Yu et al. 2016) |
| **ZooBank** | `doi` starts with `urn:lsid:zoobank` | Publication registrations with author/year/title |
| **Pensoft** | Linked to `pensoft_articles` table, or `citation_key` contains `_pensoft` | Auto-created from Pensoft article XML metadata (authors, year, DOI, title) |
| **Manual** | Everything else | Hand-entered from literature, including LLM-assisted extraction |

The nomenclature JSON includes per-species `bibliography` arrays showing all sources and what data types they contribute (taxonomy, distribution, hosts, synonymy), with DOI links where available.

---

## Ingesting Pensoft Data on IoNA

The export script (`export_nomenclature.py`) now produces three Pensoft-derived data types alongside the core nomenclature/distribution/hosts exports. All three are generated per-subfamily during `run_export()` and written to their respective subdirectories under the IoNA `data/` folder. No separate pipeline is needed — they export in the same pass.

### Current Data Volume

As of March 2026:
- **16 Pensoft articles** scraped (from ZooKeys, JHR, and other Pensoft journals)
- **24 figures** linked to species/genera
- **8 identification keys** with **86 couplets**
- **23 treatments** (new species descriptions, redescriptions, new combinations)

These numbers will grow as more articles are scraped via `scripts/scrape_pensoft_keys.py`.

### Loading Strategy

All three file types follow the same per-subfamily pattern as nomenclature/distribution/hosts. IoNA should load them on demand when a subfamily is selected:

```
data/figures/{subfamily}_figures.json
data/keys/{subfamily}_keys.json
data/treatments/{subfamily}_treatments.json
```

Not every subfamily will have these files — only subfamilies with Pensoft data. The frontend should handle missing files gracefully (404 = no data for that subfamily).

### Figures: Merging with GBIF Images

Pensoft figures are high-quality publication images (habitus photos, diagnostic characters, line drawings) as opposed to GBIF occurrence photos. When displaying a species image gallery:

1. Load `{subfamily}_figures.json` and look up the species key (`"Genus epithet"`)
2. Merge with any GBIF occurrence images already being fetched
3. Display Pensoft figures with their `caption` and `source` attribution
4. The `url` field is a full CDN URL pointing to Pensoft's image servers (`binary.pensoft.net`)

Pensoft figures should be displayed prominently since they are typically higher quality than GBIF occurrence photos and show diagnostic features.

### Identification Keys: Interactive Navigation

Keys are structured as dichotomous couplets that the user steps through. Each key has a `title`, `keyType` (species/genera), optional `region`, and a `source`/`sourceUrl` for citation.

Suggested display flow:
1. List available keys for the current subfamily (from `{subfamily}_keys.json`)
2. When a key is selected, render the first couplet (number 1)
3. Each couplet has two leads (same `number`, different `label` — typically `"1"` and `"–"`)
4. If `resultType` is `"couplet"`, clicking that lead advances to couplet `nextCouplet`
5. If `resultType` is `"taxon"`, the lead is terminal — display the `taxonName` and optionally link to the species via `resolvedSpecies` or `resolvedGenus`
6. `figureRefs` on couplets can be cross-referenced with the figures JSON to show relevant images inline

### Treatments: Species Detail Enrichment

Treatments provide structured text extracted from Pensoft article XML. They attach to individual species and contain publication-quality descriptions that supplement the basic nomenclature data.

When displaying a species detail card, check `{subfamily}_treatments.json` for a matching `genus` + `epithet`. If found, render the available sections:

| Field | Display as |
|---|---|
| `treatmentType` | Badge: "New Species", "Redescription", "New Combination" |
| `diagnosis` | Collapsible section — often long morphological text |
| `typeLocality` | Single line in species metadata |
| `distribution` | Merge with or supplement the distribution map data |
| `biology` | Collapsible section — ecology, phenology, host records |
| `materialExamined` | Collapsible section — specimen data |
| `source` / `sourceUrl` | Citation link to the original publication |
| `pensoftArticleUrl` | Direct "Read full article" link |

### Cross-Referencing Between Data Types

The three Pensoft data types reference each other:

- **Figures ↔ Keys**: Key couplets may have `figureRefs` that correspond to figure labels in the figures JSON. Use the `label` field to match (e.g., `"Figure 3"` in a couplet's `figureRefs` matches a figure with `"label": "Figure 3"`).
- **Figures ↔ Treatments**: Both are keyed by `"Genus epithet"`. A treatment's species will often have associated figures showing the diagnostic characters described in the `diagnosis` field.
- **Treatments ↔ Nomenclature**: The `treatmentType` field indicates whether the species is newly described (`new_species`), which corresponds to species added post-Taxapad. These species will typically have a Pensoft source in their `bibliography` array in the nomenclature JSON.
