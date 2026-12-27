# Future Improvements

## Pensoft Pipeline

### Auto-link treatments on import when species already exists

Currently `import_treatments()` (Phase 7) only creates new species from `new_species` treatments. As of 2026-03-16, it also links the treatment to the existing species if it was already imported via Taxapad or other means (previously it silently skipped without linking).

However, treatments with type `redescription` or `new_combination` only get their distribution data added if they were linked at scrape time (Phase 6). If the species didn't exist in the database when the treatment was scraped, the treatment stays unlinked and its distribution/biology/material data are never associated with the species.

**Current workaround**: Run `--relink` (Phase 8) after any data import to retroactively match unlinked treatments and figures to species now in the DB.

**Ideal behavior**: Phase 7 should also process `redescription` and `new_combination` treatments that are unlinked — match them to existing species, link them, and import their distributions/hosts. This would make a single `--all` run fully self-healing regardless of import order.

### Automatic figure re-linking after species import

Figures are linked to species by regex-matching taxon names in captions at scrape time (Phase 5). If the species doesn't exist yet, figures get `linked_species_id = NULL` and `linked_genus_id = NULL`, and they're excluded from the figures JSON export.

**Current workaround**: The `--relink` flag (Phase 8, added 2026-03-16) retries the caption matching for all unlinked figures against the current database state. This fixed 79 orphaned figures on first run, including all 6 Heinrichiellus nambui figures.

**Ideal behavior**: Phase 7 (`--import-treatments`) should automatically trigger a targeted re-link of figures from the same article after importing a new species, so that figures and treatments from the same paper are linked in a single pass.

### Scrape figures from article 158760

Article 84 (pensoft_id 158760, "First report of the genus Heinrichiellus from the Oriental region with the description of three new species") has `has_figures = 0` — its figures haven't been extracted yet. This article likely contains additional Heinrichiellus figures.
