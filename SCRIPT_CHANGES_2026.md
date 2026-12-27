# Script Changes 2026

## Database Schema Updates

### UNIQUE Constraints for Synonym Tables

The following UNIQUE constraints were added to prevent duplicate synonym records:

1. **genus_synonyms**: `UNIQUE(valid_genus_id, synonym_name, author, year, annotations)`
2. **species_synonyms**: `UNIQUE(valid_species_id, synonym_epithet, author, year, original_genus, annotations)`
3. **subspecies_synonyms**: `UNIQUE(valid_subspecies_id, synonym_epithet, author, year, original_genus, annotations)`

### NULL Handling

- original_genus column: Changed from TEXT to TEXT NOT NULL DEFAULT ''
- Empty string "" used instead of NULL to ensure proper unique constraint enforcement

### Column Additions

- species.zoobank_lsid: ICZN LSID for taxon name registration
- species.type_institution: e.g. "USNM", "BMNH" from GBIF
- species.type_catalog_no: collectionCode + catalogNumber from GBIF
- species.type_locality: verbatim type locality string from GBIF
- species.phenology: JSON 12-slot count array from GBIF
- host_taxa.subspecies: Added for more precise host taxonomy

## Import Script Fixes

### scripts/import_nomenclature.py

1. **Author name parsing**: Fixed regex to handle commas in author names
2. **Encoding**: Changed from utf-8 to latin-1 for better Legacy Taxapad data handling
3. **Subfamily lookup**: Read-only lookup to prevent ghost entries

## Export Verification

Run python export_nomenclature.py to verify data integrity
