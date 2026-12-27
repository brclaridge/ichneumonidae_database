# Ichneumonidae Database - Agent Guidelines

## Overview
This is a Flask-based web application for managing Ichneumonidae (parasitoid wasp) taxonomic data stored in SQLite. The system includes import scripts for Taxapad data, a web admin interface, and CLI tools. The database serves as the central source of taxonomic information for the "Ichneumonids of NA" website (path: `../ichneumonids_of_na`).

## Build & Run Commands

### Start the web application
```bash
python admin_app.py
# Or use the launch script:
./launch.sh
```
The application runs on `http://localhost:5000`

### Import Taxapad data (initial setup)
```bash
python scripts/import_all.py
```

### Validate Python syntax
```bash
python3 -m py_compile scripts/*.py
# Or check a single file:
python3 -m py_compile scripts/import_nomenclature.py
```

### Run database migration/fix scripts
```bash
python scripts/migrate_add_subfamily_id.py
python scripts/fix_genera_schema.py
python scripts/fix_genera_duplicates.py
python scripts/fix_encoding.py
```

### Database inspection
```bash
sqlite3 data/ichneumonidae.db ".tables"
sqlite3 data/ichneumonidae.db "SELECT COUNT(*) FROM species;"
```

### CLI tools
```bash
python ichdb help
python ichdb search <query>
python ichdb species <genus> <epithet>
python ichdb stats
```

## Code Style Guidelines

### Python
- **Indentation**: 4 spaces (not tabs)
- **Imports**: Standard library first (sqlite3, json, pathlib, sys, re), then third-party (flask, requests), then local imports
- **Line length**: ~120 characters (flexible for SQL queries)
- **Types**: Type hints not used consistently; focus on clear variable names
- **SQL queries**: Uppercase keywords (`SELECT`, `FROM`, `WHERE`), lowercase table/column names
- **Error handling**: Use `try/except` for database operations; print errors to console
- **SQL queries**: Uppercase keywords, lowercase table/column names

### File structure
- `admin_app.py`: Main Flask app (single file, ~2500 lines)
- `ichdb`: CLI tool for database operations
- `scripts/`: Import/export scripts and utilities (all start with `import_` or `fix_`)
- `data/`: SQLite database (ichneumonidae.db)
- `data_taxapad/`: Raw Taxapad text files
- `../ichneumonids_of_na`: Symlinked directory for website data exports

### Naming conventions
- **Tables**: lowercase_with_underscore (species, genera, tribes, subfamilies, sources)
- **Columns**: lowercase_with_underscore (epithet, author, year, source_id, created_at)
- **Functions**: snake_case (import_nomenclature, get_db, resolve_region)
- **Constants**: UPPERCASE (DB_PATH, ZOTERO_DB_PATHS, COUNTRY_ALIASES)
- **Classes**: PascalCase (not used extensively in this codebase)

### Database conventions
- SQLite database at `data/ichneumonidae.db`
- All tables have `created_at` and `updated_at` timestamps
- Foreign keys use `_id` suffix (species_id, source_id, tribe_id, subfamily_id)
- JSON stored in TEXT columns (annotations field stores JSON array)
- Timestamp columns use `TIMESTAMP DEFAULT CURRENT_TIMESTAMP`

### Taxonomic naming
- Species epithets are always lowercase (validated: `epithet GLOB '[a-z]*'`)
- Genus names capitalized (first letter uppercase, rest lowercase)
- Full scientific names italicized in UI ( genus species )
- Original genus shown when species described in different genus

### Git conventions
- Avoid force-pushing to main
- Use descriptive commit messages: "Fix species import encoding" not "Update"
- Update the database before committing taxonomic changes

## Testing
No formal test suite exists. To test changes:
1. Import test data or use existing database
2. Run `python scripts/import_all.py` to verify imports work
3. Check web UI at `http://localhost:5000`
4. For CLI tools, run `python ichdb help` or `python ichdb stats`
5. For taxonomic changes, update and export to the website: `../ichneumonids_of_na`

## Special Notes
- **Zotero integration**: The app reads directly from Zotero's SQLite database (paths in `ZOTERO_DB_PATHS` constant)
- **Taxapad data**: Text files use custom hierarchy format with indentation (spaces indicate taxonomic rank)
- **Country aliases**: See `COUNTRY_ALIASES` in admin_app.py (e.g., "United States" → "U.S.A.")
- **Batch import**: Supports JSON batch operations with chatbot prompts for taxonomic papers
- **Reclassification system**: Track taxonomic changes (not just data corrections) via `taxonomic_changes` table
- **Website integration**: Export scripts update the "Ichneumonids of NA" website; after major changes, verify exports to `../ichneumonids_of_na`
