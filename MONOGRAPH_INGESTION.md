# Monograph Treatment Ingestion

A pipeline for capturing the verbatim **descriptive prose** from older taxonomic
monographs (currently Townes & Townes 1962, *Ichneumon-Flies of America North of
Mexico, Part 3*) and surfacing it on IONA species/genus pages.

The goal is not structured data extraction — distribution and host data are
already covered by Taxapad. This pipeline exists to fill the large gap of "blank
pages" on IONA where a taxon has nothing to say about itself beyond its name.

## Pipeline overview

```
IFoNA_Cryptinae.txt  (raw OCR, 45k lines)
        │
        ▼
scripts/townes_chunker.py
        │  splits by genus/species heading patterns
        ▼
data/townes_chunks.json  (35 genus + 68 species chunks)
        │
        ▼
scripts/townes_extract.py  ──▶  CHPC LLM (gemma4:31b)
        │   • cleans OCR garbage (page headers, broken words, garbled accents)
        │   • splits each chunk into per-taxon records (catches sub-headings
        │     the regex chunker missed — e.g., one lophyri chunk yielded 9 taxa)
        │   • emits JSON: [{taxon_kind, name, author, body_md}, ...]
        ▼
/tmp/<chunk>.json  (one per chunk)
        │
        ▼
scripts/townes_insert.py
        │   • resolves names against existing genera/species/subspecies rows
        │   • inserts into monograph_treatments
        │   • unmatched names stored with linked_*_id = NULL for later review
        ▼
data/ichneumonidae.db :: monograph_treatments
        │
        ├─▶  admin_app.py  (Browse panel, "Monograph Treatments" section)
        └─▶  export_nomenclature.py  (writes per-subfamily JSON to IONA drive)
```

## What was built

### Schema
`scripts/migrate_add_monograph_treatments.py` adds:

```sql
monograph_treatments (
    id, taxon_kind ('genus'|'species'|'subspecies'),
    linked_genus_id, linked_species_id, linked_subspecies_id,
    taxon_name_raw, author_raw,
    body_md,
    source_id, source_page,
    raw_ocr, raw_line_start, raw_line_end,
    extractor_model,
    created_at, updated_at,
    UNIQUE(source_id, taxon_kind, taxon_name_raw)
)
```

Distinct from `pensoft_treatments` because the content is unstructured prose,
not typed sections. The `raw_ocr` column preserves the original chunk for audit.

### Scripts (all under `scripts/`)
- `townes_chunker.py` — heading-pattern detector, OCR-aware
- `townes_extract.py` — LLM call, JSON-mode output, per-taxon split
- `townes_insert.py` — name resolution + DB insert
- `migrate_add_monograph_treatments.py` — schema migration

### Admin app
- Genus and species detail panels render a "Monograph Treatments (N)" section
- Markdown body converted to HTML server-side (`python-markdown`)
- Subspecies treatments display under their parent species, collapsed by default

### IONA export
- New `data/monograph_treatments/{subfamily}_monograph_treatments.json` files
- Keyed by canonical taxon name (`"Agrothereutes lophyri"`)
- Each value is a list of treatment records (allows multiple monographs per
  taxon down the line)
- Each record carries `source` (short citation), `sourceKey` (citation_key),
  `sourcePage`, and — when the underlying `sources` row has a DOI —
  `sourceUrl` (`https://doi.org/<doi>`). The IoNA frontend reads those
  fields to attribute the prose block. See `IONA_CITATION_INTEGRATION.md`
  for the full schema.

### Linking a monograph source to Zotero
Source rows ingested by the Townes pipeline start sparse (citation_key +
authors/year/title only, no DOI). To enrich a monograph's `sources` row:

1. Run `python3 scripts/migrate_add_zotero_key.py` once (adds
   `sources.zotero_key`).
2. Open the admin app → `/monographs` → the Sources table now has a
   "Zotero" column and an **"Upgrade from Zotero"** button per source.
3. Search your local Zotero library (same UX as `/ingest`), pick the
   matching entry, click **Apply upgrade**. Hits
   `POST /api/source/upgrade-from-zotero` which overwrites the row's
   citation_key / authors / year / title / journal / volume / pages / doi
   and stores the Zotero item key.
4. Re-run `python3 export_nomenclature.py`. Any treatment whose source
   gained a DOI now emits `sourceUrl` automatically.

`zotero_key` is stored for internal reference (debugging, future re-sync)
but is not emitted in the IoNA JSON — DOI is the canonical public link.

## CHPC LLM endpoint

```
http://nimbus.chpc.utah.edu:44142/v1   (OpenAI-compatible, no auth, VPN required)
```

Allowed models: `gemma4`, `gemma4:31b`, `qwen2.5-coder`, `qwen3.5`, `qwen3.5:27b`,
plus embedding models. We use **gemma4:31b** — qwen3.5:27b appeared unloaded on
the server during initial testing and consistently timed out.

Free for UofU users, so cost is not a constraint.

## Current status — proof-of-concept run

Two chunks processed end-to-end (Genus Agrothereutes + Agrothereutes lophyri species block):
- **13 monograph_treatments records** inserted (1 genus, 7 species, 5 subspecies)
- All 8 genus/species records linked to existing rows; 1 subspecies fully
  resolved (`mandator americanus` → subspecies id 229)
- 1 species (`cimbicivorus`) unmatched — likely synonymized since 1962 (see
  caveats below)

## Open caveats

### Resolver behavior (updated)

`scripts/townes_insert.py::resolve_taxon` and `resolve_or_create` now handle:

- **Genus synonyms** — `genus_synonyms.synonym_name` → valid genus.
- **Species synonyms** — `species_synonyms` disambiguated by
  `original_genus` against the monograph's genus; falls back to
  unambiguous single-match on `synonym_epithet`.
- **Subspecies synonyms** — `subspecies_synonyms` + `original_genus`.
- **Autonym subspecies** (`"Genus X X"`) — inserts a `subspecies` row
  inheriting the species' author/year, `source_id` = monograph source.
- **New subspecies described in the monograph** (`author_raw`
  starts with `"new subspecies"`) — inserts a `subspecies` row with
  authorship = monograph authors/year.

Both pipeline insert and `--reresolve` paths share the same logic. DB
typos (e.g. `cimbcivorus` vs `cimbicivorus`) are **not** auto-corrected
— those are reported as unresolved and require manual fixes.

### 1. Synonym handling (the big one)

Townes 1962 uses 1962 nomenclature. Many of those genus/species names are now
synonyms of currently-valid names. Two failure modes:

- **Inserter writes orphan rows.** `cimbicivorus` matched genus Agrothereutes
  but no species — because in the modern DB it sits under whatever name it was
  later moved/synonymized to. The treatment is in the DB but unreachable from
  the valid species page.
- **Inserter writes correct-genus / wrong-species rows.** If the LLM emits
  `"Habrocryptoides nigricoxus"` and that combination is now `Trychosis
  nigricoxa`, we'd link to the wrong (or no) species.

**Fix path** — extend `resolve_taxon` in `townes_insert.py` to consult the
synonym tables (`genus_synonyms`, `species_synonyms`, `subspecies_synonyms`)
when no direct match is found. Pseudocode:

```
1. Direct match on (genus, epithet) → use it.
2. Else: look up synonym_epithet in species_synonyms → return valid_species_id.
3. Else: look up genus name in genus_synonyms, then retry epithet against the
   valid genus's species.
4. Else: store with linked_species_id = NULL and a flag for human review.
```

We should also store the **original** Townes-era name as `taxon_name_raw`
(already done) so the citation/header on the rendered page reads
*"described as Habrocryptoides nigricoxus (Townes & Townes 1962); now
Trychosis nigricoxa"* — the historical name is part of the content, not just
metadata.

### 2. Chunker recall (~30%)

The regex chunker found 35 genera + 68 species against ~235 species in the
book. The two-pass LLM compensated handsomely (one missed-heading chunk yielded
9 taxa) but a chunk that loses its leading `<n>.` heading entirely won't get
sent to the LLM at all. Mitigation:

- Loosen heading detection (tolerate `l.` for `1.`, missing periods, OCR'd
  digits like `S.` for `5.`).
- Add a "fallback" pass that sends any 5k+ char gap between detected headings
  through the LLM with a "what taxa appear here?" prompt.

### 3. Cross-chunk continuity

A treatment that wraps from end of one OCR page to the next is fine — the
chunker grabs everything between two headings. But if a heading itself was
mid-page-break and split across "U. S. NATIONAL MUSEUM BULLETIN 216 part 3"
filler, the chunker may stitch the wrong things. Currently no instances spotted,
but worth keeping an eye on.

### 4. Quality auditing

`monograph_treatments.raw_ocr` stores the original chunk so we can spot-check
LLM output against source. There's no UI for this yet — would be a useful admin
tool: "show me all monograph treatments where the LLM body length is < 20% of
raw_ocr length" (likely truncated) or "where author_raw doesn't match the
linked species' author" (mis-attribution).

## Path forward

In rough order of value-per-effort:

1. **Synonym-aware resolver** in `townes_insert.py`. Cheap, immediately
   improves linkage quality, and unblocks bulk processing.
2. **Bulk extraction** of all 103 chunks. Free (CHPC), can run unattended.
   Probably 8–15 hours of throughput. Should land 500–800 treatments.
3. **IONA front-end rendering** of `monograph_treatments/*.json`. Mirror the
   pattern used for `treatments/` (Pensoft). Add a "1962 Townes treatment"
   collapsible section to species and genus pages.
4. **Audit UI in admin app** for unresolved names and questionable extractions.
5. **Chunker recall improvements** — only worth it if step 2 reveals we're
   leaving meaningful content on the table.
6. **Generalize beyond Townes 1962.** The chunker has Townes-specific assumptions
   (heading pattern, page-header strings to strip). For each new monograph,
   we'd want a `scripts/{book}_chunker.py` and a customized cleanup prompt;
   the extractor + inserter + schema are reusable as-is.

## File map

| Path | Purpose |
|---|---|
| `IFoNA_Cryptinae.txt` | Raw OCR of Townes 1962 |
| `data/townes_chunks.json` | Chunker output |
| `scripts/townes_chunker.py` | Heading-based chunker |
| `scripts/townes_extract.py` | LLM cleanup + per-taxon split |
| `scripts/townes_insert.py` | DB inserter with name resolution |
| `scripts/migrate_add_monograph_treatments.py` | Schema migration |
| `admin_app.py` | Renders treatments in Browse panel |
| `export_nomenclature.py` | Writes per-subfamily JSON to IONA drive |
| `EXPORTING_TO_IONA.md` | Existing IONA-side export documentation |
