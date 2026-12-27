# Fossil Taxa Support - Implementation Summary

## Overview
Successfully implemented fossil support for the Ichneumonidae database, allowing specification of fossil taxa and filtering them from website exports.

## Changes Made

### 1. Database Schema (migration_add_fossil_column.py)
- **Added:** `fossil INTEGER DEFAULT 0` column to `species` table
- **Location:** `/home/brandon/Projects/ichneumonidae_database/scripts/migrate_add_fossil_column.py`

### 2. Import Nomenclature Enhancement (import_nomenclature.py)
- **Modified:** `parse_annotations()` to extract `[fossil]` marker
- **Modified:** Species insertion to include `fossil` flag
- **Modified:** Stats tracking to count fossil species
- **Location:** `/home/brandon/Projects/ichneumonidae_database/scripts/import_nomenclature.py`

### 3. Export Filter Update (export_nomenclature.py)
- **Modified:** SQL query filters out fossil species
- **Filter:** `WHERE s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)`
- **Location:** `/home/brandon/Projects/ichneumonidae_database/scripts/export_nomenclature.py`

### 4. Fossil Detection Script (migrate_mark_fossil_species.py)
- **Created:** Script to retroactively mark fossil taxa from Taxapad files
- **Location:** `/home/brandon/Projects/ichneumonidae_database/scripts/migrate_mark_fossil_species.py`

## Test Results

### Before Implementation
- Fossil species in Taxapad files: 247
- Fossil species in database: 0
- Total species: 24,968

### After Implementation
- Fossil species detected: 244 (some were duplicates/reclasses)
- Fossil species in database: 244
- Total species: 27,161 (includes synonyms)

### Export Verification
- Extant species in ACAENITINAE export: 276
- Fossil species excluded: defunctus, lividus, arvernus, gurnetensis
- Export correctly filters fossil species from JSON output

## Key Features

### Strict Annotation Mode
- Only species with explicit `[fossil]` annotation are marked
- No automatic detection or inference

### Export Filtering
- Fossil species excluded when `s.fossil IS NULL OR s.fossil = 0`
- Website only receives extant species

### Backwards Compatible
- Default value 0 ensures existing species treated as extant
- No breaking changes to existing data

## Usage

### Add fossil column (one-time)
```bash
python scripts/migrate_add_fossil_column.py
```

### Import nomenclature with fossil detection
```bash
python scripts/import_nomenclature.py data_taxapad/ichneumonidae_nomenclature.txt
```

### Retroactively mark existing species
```bash
python scripts/migrate_mark_fossil_species.py
```

### Export (fossil filtering automatic)
```bash
python export_nomenclature.py
```

### Verify fossil count
```bash
python -c "
import sqlite3
conn = sqlite3.connect('data/ichneumonidae.db')
cur = conn.cursor()
cur.execute('SELECT COUNT(*) FROM species WHERE fossil = 1')
print(f'Fossil species: {cur.fetchone()[0]}')
conn.close()
"
```

## Files Modified

1. `/home/brandon/Projects/ichneumonidae_database/scripts/migrate_add_fossil_column.py` (NEW)
2. `/home/brandon/Projects/ichneumonidae_database/scripts/import_nomenclature.py` (MODIFIED)
3. `/home/brandon/Projects/ichneumonidae_database/scripts/migrate_mark_fossil_species.py` (NEW)
4. `/home/brandon/Projects/ichneumonidae_database/export_nomenclature.py` (MODIFIED)

## Database Status

```bash
# Column added:
fossil INTEGER DEFAULT 0

# Counts:
- Total species: 27,161
- Fossil species: 244
- Extant valid species: 26,917
```

## Verification

All tests passed:
- ✅ Fossil column added successfully
- ✅ Import detects and marks [fossil] taxa
- ✅ Export excludes fossil species
- ✅ Strict annotation mode working (only [fossil] marked)
- ✅ Backwards compatible (existing species unaffected)
