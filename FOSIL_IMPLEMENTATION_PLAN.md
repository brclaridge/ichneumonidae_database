# Fossil Taxa Support Implementation Plan

## Overview
This plan adds fossil support to the Ichneumonidae database, allowing specification of fossil taxa and proper filtering during export to the "Ichneumonids of NA" website.

## Key Constraints (User Selections)
- ✅ Database migration + data mapping approach
- ✅ Strict annotation mode: only species explicitly marked with `[fossil]` in Taxapad files
- ✅ Export filters out fossil species: `WHERE s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)`

## Implementation Steps

### Phase 1: Database Schema Changes

#### 1.1 Add fossil column to species table
**File:** `scripts/migrate_add_fossil_column.py` (NEW)
**Action:** Add `fossil INTEGER DEFAULT 0` column to species table

```sql
ALTER TABLE species ADD COLUMN fossil INTEGER DEFAULT 0
```

**Testing:**
```bash
python scripts/migrate_add_fossil_column.py
python -c "import sqlite3; conn = sqlite3.connect('data/ichneumonidae.db'); cur = conn.cursor(); cur.execute('PRAGMA table_info(species)'); print([r[1] for r in cur.fetchall()]); conn.close()"
```

### Phase 2: Import Nomenclature Enhancement

#### 2.1 Update import_nomenclature.py
**File:** `scripts/import_nomenclature.py`

**Changes:**
1. Modify `parse_annotations()` to extract `[fossil]` marker:
   ```python
   def parse_annotations(text, extract_fossil=True):
       annotations = re.findall(r'\[([^\]]+)\]', text)
       fossil = False
       if extract_fossil and '[fossil]' in text:
           fossil = True
       clean_text = re.sub(r'\s*\[[^\]]+\]', '', text).strip()
       return clean_text, annotations, fossil
   ```

2. Update species insertion to include fossil flag:
   ```python
   fossil = 1 if '[fossil]' in stripped else 0
   cursor.execute("""
       INSERT OR IGNORE INTO species
       (genus_id, epithet, author, year, original_genus, source_id, fossil)
       VALUES (?, ?, ?, ?, ?, ?, ?)
   """, (current_genus_id, epithet, author, year, original_genus, source_id, fossil))
   ```

3. Update stats dict:
   ```python
   stats = {
       # ... existing stats ...
       'fossil': 0
   }
   ```

4. Increment fossil count in stats:
   ```python
   if fossil:
       stats['fossil'] += 1
   ```

#### 2.2 Import nomenclature to populate fossil data
**Action:** Re-run import with updated code

```bash
python scripts/import_nomenclature.py data_taxapad/ichneumonidae_nomenclature.txt
```

**Expected output:** ~247 fossil species detected

### Phase 3: Export Filter Update

#### 3.1 Update export_nomenclature.py
**File:** `export_nomenclature.py`

**Change:** Filter fossil species from export (line ~70)

```python
cur.execute(f"""
    SELECT s.id, s.epithet, s.author, s.year, s.original_genus,
           {annot_col}, s.notes, src.doi, s.zoobank_lsid
    FROM species s
    LEFT JOIN sources src ON s.source_id = src.id
    WHERE s.genus_id = ? AND s.status = 'valid' AND (s.fossil IS NULL OR s.fossil = 0)
    ORDER BY s.epithet
""", (g_id,))
```

**Result:** Fossil species will be excluded from all JSON exports to website

### Phase 4: Post-Implementation Tasks

#### 4.1 Verify the migration
**Check column exists:**
```bash
python -c "
import sqlite3
conn = sqlite3.connect('data/ichneumonidae.db')
cur = conn.cursor()
cur.execute('PRAGMA table_info(species)')
print('Columns:', [r[1] for r in cur.fetchall()])
cur.execute('SELECT COUNT(*) FROM species WHERE fossil = 1')
print('Fossil species:', cur.fetchone()[0])
conn.close()
"
```

#### 4.2 Test export functionality
```bash
python export_nomenclature.py
```

**Verify:** Check generated JSON files don't contain fossil species

#### 4.3 Database backup before production
```bash
cp data/ichneumonidae.db data/ichneumonidae.db.backup
```

## Expected Results

### Before Implementation
- Fossil taxa marked with `[fossil]` annotation
- 247 fossil species in nomenclature file
- No distinction between fossil and extant species in database
- All species exported to website (including fossils)

### After Implementation
- `fossil INTEGER DEFAULT 0` column added to species table
- Fossil species identified and marked during import
- Export filters exclude fossil species
- Website displays only extant species

## Files Modified

1. **NEW:** `scripts/migrate_add_fossil_column.py` - Database migration
2. **MODIFIED:** `scripts/import_nomenclature.py` - Support [fossil] annotation
3. **MODIFIED:** `export_nomenclature.py` - Filter fossil from export
4. **NEW:** `scripts/migrate_mark_fossil_species.py` - Retroactively mark existing data

## Verification Checklist

- [ ] Add fossil column to species table
- [ ] Verify column has correct type (INTEGER, DEFAULT 0)
- [ ] Re-import nomenclature - verify fossil count ~247
- [ ] Run export - verify fossil species excluded
- [ ] Check database backup created
- [ ] Test web interface (if applicable)

## Rollback Plan

If issues occur:
```bash
# Remove fossil column (SQLite doesn't support DROP COLUMN, need table re-creation)
sqlite3 data/ichneumonidae.db <<'EOSQL'
CREATE TABLE species_backup AS SELECT * FROM species;
DROP TABLE species;
CREATE TABLE species (
    id INTEGER PRIMARY KEY,
    genus_id INTEGER NOT NULL,
    epithet TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    original_genus TEXT,
    status TEXT DEFAULT 'valid',
    source_id INTEGER,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    annotations TEXT DEFAULT '[]',
    zoobank_lsid TEXT,
    type_institution TEXT,
    type_catalog_no TEXT,
    type_locality TEXT,
    phenology TEXT
);
INSERT INTO species SELECT id, genus_id, epithet, author, year, original_genus, 
                         status, source_id, notes, created_at, updated_at,
                         annotations, zoobank_lsid, type_institution,
                         type_catalog_no, type_locality, phenology 
                  FROM species_backup;
DROP TABLE species_backup;
EOSQL
```

## Notes

- **Strict matching:** Only species with explicit `[fossil]` annotation will be marked
- **Export behavior:** Fossil species excluded when `(s.fossil IS NULL OR s.fossil = 0)`
- **Backwards compatible:** Default value 0 ensures existing species treated as extant
- **Taxapad compatibility:** Works with existing Taxapad nomenclature format
