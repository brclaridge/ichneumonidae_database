-- Ichneumonidae Database Schema
-- Designed to hold Taxapad data + updates from recent literature

-- ============================================
-- LITERATURE / SOURCES
-- ============================================
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    citation_key TEXT UNIQUE,  -- e.g., "taxapad_2016", "Smith_2024"
    authors TEXT,
    year INTEGER,
    title TEXT,
    journal TEXT,
    volume TEXT,
    pages TEXT,
    doi TEXT,
    zotero_key TEXT,  -- Zotero item key; used to build an outbound link on IoNA
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Insert Taxapad as the base source
INSERT OR IGNORE INTO sources (citation_key, authors, year, title, notes)
VALUES ('taxapad_2016', 'Yu, D.S., van Achterberg, C. & Horstmann, K.', 2016,
        'Taxapad 2016 - World Ichneumonoidea', 'Base dataset');

-- ============================================
-- CORE TAXONOMY
-- ============================================
CREATE TABLE IF NOT EXISTS subfamilies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name)
);

CREATE TABLE IF NOT EXISTS tribes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subfamily_id INTEGER REFERENCES subfamilies(id),
    name TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name)
);

CREATE TABLE IF NOT EXISTS genera (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tribe_id INTEGER REFERENCES tribes(id),
    subfamily_id INTEGER REFERENCES subfamilies(id),  -- Direct subfamily link (always set)
    name TEXT NOT NULL,
    subgenus TEXT,  -- NULL if not a subgenus entry
    author TEXT,
    year INTEGER,
    type_species_id INTEGER,  -- Will be set after species are imported
    annotations TEXT,  -- JSON array: ["fossil", "homonym", etc.]
    status TEXT DEFAULT 'valid',  -- 'valid', 'stub'
    source_id INTEGER REFERENCES sources(id),
    notes TEXT,
    zoobank_lsid TEXT,  -- ICZN LSID: "urn:lsid:zoobank.org:act:UUID"
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, subgenus)
);

CREATE TABLE IF NOT EXISTS species (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    genus_id INTEGER NOT NULL REFERENCES genera(id),
    epithet TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    original_genus TEXT,  -- If described in different genus
    status TEXT DEFAULT 'valid',  -- valid, synonym, homonym, uncertain
    annotations TEXT,  -- JSON array: ["fossil", "nomen nudum", etc.]
    source_id INTEGER REFERENCES sources(id),
    notes TEXT,
    zoobank_lsid TEXT,  -- ICZN LSID: "urn:lsid:zoobank.org:act:UUID"
    type_institution TEXT,  -- e.g. "USNM", "BMNH" — from GBIF holotype record
    type_catalog_no  TEXT,  -- collectionCode + catalogNumber from GBIF
    type_locality    TEXT,  -- verbatim type locality string from GBIF
    phenology        TEXT,  -- JSON 12-slot count array [jan,...,dec] from GBIF occurrences
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(genus_id, epithet)
);

CREATE TABLE IF NOT EXISTS subspecies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id),
    epithet TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    original_genus TEXT,
    status TEXT DEFAULT 'valid',
    annotations TEXT,  -- JSON array: ["fossil", etc.]
    source_id INTEGER REFERENCES sources(id),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(species_id, epithet)
);

-- ============================================
-- SYNONYMY
-- ============================================
CREATE TABLE IF NOT EXISTS genus_synonyms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    valid_genus_id INTEGER NOT NULL REFERENCES genera(id),
    synonym_name TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    annotations TEXT,  -- JSON array: ["homonym", "nomen nudum", etc.]
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(valid_genus_id, synonym_name, author, year, annotations)
);

CREATE TABLE IF NOT EXISTS species_synonyms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    valid_species_id INTEGER NOT NULL REFERENCES species(id),
    synonym_epithet TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    original_genus TEXT NOT NULL DEFAULT '',
    annotations TEXT,  -- JSON array
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(valid_species_id, synonym_epithet, author, year, original_genus, annotations)
);

CREATE TABLE IF NOT EXISTS subspecies_synonyms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    valid_subspecies_id INTEGER NOT NULL REFERENCES subspecies(id),
    synonym_epithet TEXT NOT NULL,
    author TEXT,
    year INTEGER,
    original_genus TEXT NOT NULL DEFAULT '',
    annotations TEXT,
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(valid_subspecies_id, synonym_epithet, author, year, original_genus, annotations)
);

-- ============================================
-- DISTRIBUTION
-- ============================================
CREATE TABLE IF NOT EXISTS regions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    region_type TEXT,  -- country, state, province
    parent_region_id INTEGER REFERENCES regions(id),
    iso_code TEXT  -- ISO country/region codes if available
);

CREATE TABLE IF NOT EXISTS distributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id),
    region_id INTEGER NOT NULL REFERENCES regions(id),
    source_id INTEGER REFERENCES sources(id),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(species_id, region_id)
);

-- ============================================
-- BIOLOGY / HOST RECORDS
-- ============================================
CREATE TABLE IF NOT EXISTS host_taxa (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family TEXT,
    genus TEXT,
    species TEXT,
    subspecies TEXT,
    plant_host TEXT,  -- If host was on specific plant
    notes TEXT,
    UNIQUE(family, genus, species, subspecies, plant_host)
);

CREATE TABLE IF NOT EXISTS host_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    parasitoid_species_id INTEGER NOT NULL REFERENCES species(id),
    host_id INTEGER NOT NULL REFERENCES host_taxa(id),
    source_id INTEGER REFERENCES sources(id),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(parasitoid_species_id, host_id)
);

-- ============================================
-- TYPE SPECIMENS
-- ============================================
CREATE TABLE IF NOT EXISTS type_designations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    genus_id INTEGER NOT NULL REFERENCES genera(id),
    type_species_id INTEGER REFERENCES species(id),
    designation_type TEXT,  -- original designation, subsequent designation, monotypy
    source_id INTEGER REFERENCES sources(id),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(genus_id)
);

-- ============================================
-- CHANGE LOG (for tracking updates)
-- ============================================
CREATE TABLE IF NOT EXISTS change_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    change_type TEXT NOT NULL,  -- insert, update, delete
    old_values TEXT,  -- JSON
    new_values TEXT,  -- JSON
    source_id INTEGER REFERENCES sources(id),
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    notes TEXT
);

-- ============================================
-- TAXONOMIC CHANGES (semantic reclassification log)
-- ============================================
CREATE TABLE IF NOT EXISTS taxonomic_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    change_type TEXT NOT NULL,
    -- change_type values:
    --   'move_genus'       - genus moved to different tribe/subfamily
    --   'move_species'     - species transferred to different genus
    --   'promote_tribe'    - tribe elevated to subfamily rank
    --   'demote_subfamily' - subfamily reduced to tribe rank
    --   'merge_taxa'       - two taxa synonymized/merged
    --   'correction'       - Taxapad data was wrong (not a new taxonomic act)
    taxon_type TEXT NOT NULL,   -- 'subfamily', 'tribe', 'genus', 'species'
    taxon_name TEXT NOT NULL,   -- human-readable name for display/logs
    details TEXT NOT NULL,      -- JSON: change-type-specific data
    notes TEXT,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================
-- PENSOFT ARTICLE TRACKING
-- ============================================
CREATE TABLE IF NOT EXISTS pensoft_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pensoft_id INTEGER NOT NULL,
    journal TEXT NOT NULL,          -- 'zookeys', 'jhr', 'dez', 'zse'
    doi TEXT,
    title TEXT,
    authors TEXT,
    year INTEGER,
    volume TEXT,
    pages TEXT,
    has_ichneumonidae INTEGER DEFAULT 0,
    has_keys INTEGER DEFAULT 0,
    has_treatments INTEGER DEFAULT 0,
    has_figures INTEGER DEFAULT 0,
    xml_cached INTEGER DEFAULT 0,
    source_id INTEGER REFERENCES sources(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(journal, pensoft_id)
);

-- ============================================
-- IDENTIFICATION KEYS
-- ============================================
CREATE TABLE IF NOT EXISTS identification_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER REFERENCES sources(id),
    pensoft_article_id INTEGER REFERENCES pensoft_articles(id),
    title TEXT,
    key_type TEXT,                  -- 'species', 'genera', 'subfamilies'
    scope_rank TEXT,                -- 'subfamily', 'tribe', 'genus'
    scope_subfamily_id INTEGER REFERENCES subfamilies(id),
    scope_tribe_id INTEGER REFERENCES tribes(id),
    scope_genus_id INTEGER REFERENCES genera(id),
    scope_region TEXT,
    num_couplets INTEGER DEFAULT 0,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_id, title)
);

-- ============================================
-- KEY COUPLETS (one row per lead)
-- ============================================
CREATE TABLE IF NOT EXISTS key_couplets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id INTEGER NOT NULL REFERENCES identification_keys(id),
    couplet_number INTEGER NOT NULL,
    lead_label TEXT,                -- '1', '–', 'a', 'b', etc.
    character_text TEXT,
    result_type TEXT,               -- 'couplet' or 'taxon'
    result_couplet INTEGER,         -- next couplet number if result_type='couplet'
    result_taxon_name TEXT,         -- verbatim taxon name if result_type='taxon'
    result_species_id INTEGER REFERENCES species(id),
    result_genus_id INTEGER REFERENCES genera(id),
    figure_refs TEXT,               -- JSON array of figure references
    sort_order INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================
-- MULTI-SOURCE TRACKING (many-to-many)
-- ============================================
CREATE TABLE IF NOT EXISTS record_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT NOT NULL,     -- 'distributions', 'host_records', etc.
    record_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    role TEXT DEFAULT 'primary',  -- 'primary', 'confirming', 'correcting'
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(table_name, record_id, source_id)
);

-- ============================================
-- PENSOFT FIGURES
-- ============================================
CREATE TABLE IF NOT EXISTS pensoft_figures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pensoft_article_id INTEGER NOT NULL REFERENCES pensoft_articles(id),
    figure_label TEXT,
    caption TEXT,
    image_url TEXT,
    linked_species_id INTEGER REFERENCES species(id),
    linked_genus_id INTEGER REFERENCES genera(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================
-- PENSOFT TREATMENTS (structured extraction)
-- ============================================
CREATE TABLE IF NOT EXISTS pensoft_treatments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pensoft_article_id INTEGER NOT NULL REFERENCES pensoft_articles(id),
    treatment_type TEXT,          -- 'new_species', 'redescription', 'new_combination'
    genus_name TEXT,
    species_epithet TEXT,
    author TEXT,
    year INTEGER,
    linked_species_id INTEGER REFERENCES species(id),
    linked_genus_id INTEGER REFERENCES genera(id),
    diagnosis TEXT,
    type_locality TEXT,
    material_examined TEXT,
    biology_text TEXT,
    distribution_text TEXT,
    etymology TEXT,
    remarks TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(pensoft_article_id, genus_name, species_epithet)
);

-- ============================================
-- SOURCE ↔ SUBFAMILY ASSOCIATIONS
-- ============================================
CREATE TABLE IF NOT EXISTS source_subfamilies (
    source_id INTEGER REFERENCES sources(id),
    subfamily_id INTEGER REFERENCES subfamilies(id),
    origin TEXT DEFAULT 'manual',  -- 'auto', 'tag', 'manual'
    PRIMARY KEY (source_id, subfamily_id)
);

-- ============================================
-- INDEXES for performance
-- ============================================
CREATE INDEX IF NOT EXISTS idx_genera_name ON genera(name);
CREATE INDEX IF NOT EXISTS idx_genera_tribe ON genera(tribe_id);
CREATE INDEX IF NOT EXISTS idx_species_genus ON species(genus_id);
CREATE INDEX IF NOT EXISTS idx_species_epithet ON species(epithet);
CREATE INDEX IF NOT EXISTS idx_distributions_species ON distributions(species_id);
CREATE INDEX IF NOT EXISTS idx_distributions_region ON distributions(region_id);
CREATE INDEX IF NOT EXISTS idx_host_records_parasitoid ON host_records(parasitoid_species_id);
CREATE INDEX IF NOT EXISTS idx_host_records_host ON host_records(host_id);
CREATE INDEX IF NOT EXISTS idx_genera_subfamily ON genera(subfamily_id);
CREATE INDEX IF NOT EXISTS idx_taxonomic_changes_type ON taxonomic_changes(change_type);
CREATE INDEX IF NOT EXISTS idx_pensoft_articles_journal ON pensoft_articles(journal);
CREATE INDEX IF NOT EXISTS idx_pensoft_articles_ichneumonidae ON pensoft_articles(has_ichneumonidae);
CREATE INDEX IF NOT EXISTS idx_identification_keys_source ON identification_keys(source_id);
CREATE INDEX IF NOT EXISTS idx_identification_keys_genus ON identification_keys(scope_genus_id);
CREATE INDEX IF NOT EXISTS idx_identification_keys_subfamily ON identification_keys(scope_subfamily_id);
CREATE INDEX IF NOT EXISTS idx_key_couplets_key ON key_couplets(key_id);
CREATE INDEX IF NOT EXISTS idx_key_couplets_species ON key_couplets(result_species_id);
CREATE INDEX IF NOT EXISTS idx_key_couplets_genus ON key_couplets(result_genus_id);
CREATE INDEX IF NOT EXISTS idx_record_sources_table_record ON record_sources(table_name, record_id);
CREATE INDEX IF NOT EXISTS idx_record_sources_source ON record_sources(source_id);
CREATE INDEX IF NOT EXISTS idx_pensoft_figures_article ON pensoft_figures(pensoft_article_id);
CREATE INDEX IF NOT EXISTS idx_pensoft_figures_species ON pensoft_figures(linked_species_id);
CREATE INDEX IF NOT EXISTS idx_pensoft_treatments_article ON pensoft_treatments(pensoft_article_id);
CREATE INDEX IF NOT EXISTS idx_pensoft_treatments_species ON pensoft_treatments(linked_species_id);

-- ============================================
-- VIEWS for convenience
-- ============================================
CREATE VIEW IF NOT EXISTS v_full_species AS
SELECT
    s.id,
    g.name as genus,
    g.subgenus,
    s.epithet,
    s.author,
    s.year,
    s.original_genus,
    s.status,
    t.name as tribe,
    sf.name as subfamily
FROM species s
JOIN genera g ON s.genus_id = g.id
LEFT JOIN tribes t ON g.tribe_id = t.id
JOIN subfamilies sf ON g.subfamily_id = sf.id;

CREATE VIEW IF NOT EXISTS v_species_with_synonyms AS
SELECT
    s.id,
    g.name || ' ' || s.epithet as valid_name,
    s.author,
    GROUP_CONCAT(ss.synonym_epithet || ' ' || COALESCE(ss.author, ''), '; ') as synonyms
FROM species s
JOIN genera g ON s.genus_id = g.id
LEFT JOIN species_synonyms ss ON s.id = ss.valid_species_id
GROUP BY s.id;
