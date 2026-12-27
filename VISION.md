# Ichneumonids of North America (IoNA) — Vision Document

## The Problem

Ichneumonidae is one of the most species-rich families of organisms on Earth, with an estimated 100,000 species worldwide and perhaps 8,000 in North America alone — yet fewer than 5,000 North American species have been described. The taxonomic knowledge that does exist is scattered across hundreds of publications spanning two centuries, most without images, many out of print, and almost none digitally accessible in a unified way. There are fewer than a dozen active taxonomists working on the group worldwide.

This means that for most ichneumonid specimens, there is effectively no path to identification. A researcher, student, or naturalist encountering one of these wasps faces a fragmented landscape: keys buried in old monographs, species known only from original descriptions written in the 1800s, massive geographic gaps (the western U.S. is severely undercollected), and no central place to even learn what is known. The result is that one of the most ecologically important groups of insects — parasitoid wasps that regulate populations of countless other species — remains largely invisible to science and conservation.

## The Big Idea

**IoNA (ichsofna.org) exists to unify the scattered knowledge about North American ichneumonid wasps into a single, accessible, living resource.** It is an e-monograph — a comprehensive, continuously updated online treatment that combines the rigor of traditional taxonomic literature with the interactivity and reach of modern web technology.

The vision is deliberately broad: IoNA aims to be the place where anyone — from a PhD taxonomist to a curious naturalist — can go to identify, learn about, and contribute to the knowledge of ichneumonid biodiversity in North America. Every subfamily, every genus, every species should eventually have a home here, with images, distribution data, biological information, keys, and literature references all in one place.

This is not just a database. It is a curated scientific resource where expert knowledge shapes the presentation, but the data infrastructure behind it makes that knowledge discoverable, searchable, and connected.

## What IoNA Brings Together

### Manually Crafted Content (The Core)

The heart of IoNA is expert-authored content that no database import can replace. This includes:

- **Subfamily guide pages** with written introductions covering biology, taxonomy, distribution, and identification challenges. Each subfamily page is structured with tabs for a filterable gallery, introduction text, morphology guide, distribution overview, diagnosis, keys, diversity visualizations, and publications.

- **Genus pages** with original text describing the genus in the North American context — how diverse it is, where it occurs, what it can be confused with, its phylogenetic relationships, and what remains unknown. These are not auto-generated summaries; they reflect the kind of knowledge that only comes from someone who has spent time with the specimens.

- **Morphology sections** with annotated specimen photographs illustrating the characters used in identification — bristle ridges, tyloids, gastrocoelus development, thyridium shape, coxal modifications, postpetiole sculpture, and more. These images are critical because most of these characters have never been photographed and illustrated for a general audience.

- **Filterable specimen galleries** that allow users to explore specimens by filtering on chromatic characters (antennal banding, leg color, mesonotum, mesopleuron, metasomal coloration, wing color), morphological characters (areolet shape, bristle ridges, gastrocoelus, mandible type, propodeal features, tyloid development), distribution (region, state/province), taxonomy (tribe, genus), sex, and biology (host family, host species). This is a powerful identification tool unique to IoNA.

- **Interactive dichotomous keys** to tribes and genera (with species keys planned), written to be maximally useful for non-experts by emphasizing easily visible characters.

- **An AI-powered subfamily classifier** that identifies specimens from frontal head images.

### Catalog Data (The Backbone)

Behind the curated content is a database of taxonomic catalog information, primarily imported from Taxapad, the standard catalog for Ichneumonidae. This provides the structured data layer:

- **Taxonomic hierarchy**: subfamily → tribe → genus → species, with full nomenclatural history including synonymies, combinations, and type information.
- **Distribution records**: known occurrence by country, state/province, with the ability to present this as interactive choropleth maps showing species richness per region and clickable links to species lists.
- **Host associations**: recorded parasitoid-host relationships.
- **Authorship and year**: who described each taxon and when.
- **Nomenclatural changes**: tracking reclassifications, synonymies, and transfers between genera over time.

This catalog data powers features like the diversity overview tabs on subfamily pages (treemaps of taxonomic richness, choropleth maps, host association charts, species accumulation curves, author rankings, synonymy analysis) and the species lists on genus pages.

### Scraped and Harvested Data (Expanding the Network)

IoNA actively pulls information from external biodiversity and taxonomic resources to enrich and cross-reference its records:

- **ZooBank**: nomenclatural registrations and LSIDs for taxa.
- **GBIF**: occurrence records and georeferenced specimen data.
- **Pensoft journals** (e.g., ZooKeys, Journal of Hymenoptera Research): structured taxonomic treatments, keys, figures, new distribution records, and species descriptions from semantically marked-up publications.
- **Other structured sources** as they become available.

### LLM-Processed Literature (Unlocking the Backlog)

A significant amount of taxonomic information is locked in PDF publications that are not structured or machine-readable. IoNA has a pipeline for processing taxonomic PDFs through a large language model to extract structured data — species descriptions, distribution records, key couplets, host records, and nomenclatural acts. This is not a replacement for expert curation, but a way to dramatically accelerate the intake of published information that would otherwise require months of manual data entry.

## How People Use IoNA

**Researchers** use IoNA to quickly assess what is known about a genus or subfamily, find literature references, check distribution records, and access identification resources. The goal is to save them from the hours-long literature search that currently precedes any work on ichneumonids.

**Students and newcomers** use the filterable galleries and morphology guides to learn the characters, the keys to attempt identifications, and the introductory text to build context. The barrier to entry for ichneumonid taxonomy is currently enormous; IoNA aims to lower it.

**Naturalists and citizen scientists** (e.g., iNaturalist users) use the subfamily classifier and galleries to put a name — or at least a subfamily or genus — to what they've found. Even partial identification is valuable for a group where most observations go unidentified.

**Coding agents and AI tools** use this document and the associated AGENTS.md to understand the project's architecture, data model, and goals when assisting with development.

## Current State and Priorities

IoNA currently covers the subfamily **Ichneumoninae** in depth, with 300+ specimen images, genus pages for all Nearctic genera, tribal and generic keys (some still in development), morphology guides, and diversity visualizations. Other subfamilies have placeholder pages at varying levels of completeness.

The current priority is **breadth over depth for imported data**: getting as much existing published information as possible into the database across all subfamilies, so that even subfamilies without hand-crafted content have species lists, distribution records, host data, and literature references. The manually crafted content (detailed introductions, morphology photos, filterable galleries, keys) will be built out over time as each subfamily receives focused attention.

In other words: **import everything available first, then curate it.**

The long-term goal is for every species to have a curated page with images, a distribution map, host records, a diagnosis, and links to relevant literature. This is years of work, but the database and site architecture should be built with this endpoint in mind.

## Data Philosophy

### Provenance Matters

Information in IoNA comes from multiple sources of varying reliability and recency. The system tracks where each piece of data came from (Taxapad import, ZooBank scrape, GBIF harvest, LLM extraction, manual entry) so that conflicts can be identified and expert judgment can be applied. The catalog data from Taxapad serves as the nomenclatural backbone, but it is supplemented and sometimes corrected by more recent publications.

### Expert Curation Over Automation

Automated imports and LLM extraction are tools to accelerate data intake, not substitutes for expert review. The site is editorially curated — Brandon Claridge and contributors make decisions about what information is accurate, how it is presented, and what taxonomic opinions to follow. Agents working on the site should understand that the manually written content represents considered scientific judgment and should not be overwritten or "improved" without explicit direction.

### Accessible by Default

Content should be understandable to someone with a general biology background, not just to specialists. Jargon should be defined or illustrated. Images should accompany morphological descriptions whenever possible. The filterable gallery is a core feature because it lets users *see* the diversity rather than reading about it.

## Technical Landscape

The project has two main components:

### The Frontend Website (`ichneumonids_of_na/`)

A static website served from ichsofna.org. Pages are HTML with JavaScript for interactive features (filterable galleries, choropleth maps, keys, classifier). Visualization libraries include D3.js, Chart.js, and/or Plotly for the diversity overview charts. The site is designed to work without a backend server — all data needed for a page is either embedded in the HTML or loaded from local JSON/data files.

### The Backend Database (`ichneumonidae_database/`)

A Flask-based application with a SQLite database (`ichneumonidae.db`) that serves as the master data store. This is where imports land, where data is cleaned and reconciled, and where exports to the frontend website are generated. It includes a web admin interface, CLI tools, and import/scraping scripts. See `AGENTS.md` in the database repository for technical details (build commands, code style, database schema conventions, etc.).

The two are connected: the database exports data that the website consumes. The website directory is symlinked from the database project at `../ichneumonids_of_na`. After major data changes in the database, export scripts update the website's data files.

## For Coding Agents

If you are a coding agent working on this project, here is what matters most:

1. **Understand the mission**: This site exists to make ichneumonid taxonomy accessible. Every feature should serve that goal. When in doubt about a design decision, ask: "Does this help someone identify, learn about, or contribute to knowledge of ichneumonid wasps?"

2. **Respect the curated content**: The hand-written text on subfamily and genus pages, the morphology descriptions, and the keys represent expert scientific knowledge. Don't modify this content unless explicitly asked to.

3. **Data flows from database to website**: The SQLite database is the source of truth for catalog data. The website consumes exports from it. Don't create parallel data stores or embed catalog data directly in HTML that should come from the database.

4. **The filterable gallery is a signature feature**: It's one of the most powerful tools on the site. Any work on galleries should preserve and enhance the filtering functionality across chromatic, morphological, distributional, taxonomic, and biological dimensions.

5. **Geographic visualization matters**: Choropleth maps showing species diversity by state/province, with clickable regions that show species lists, are a key interactive feature. Think about how new data or pages can leverage this pattern.

6. **Think about what data to gather**: When building new features or pages, consider what information should be pulled from the database (species lists, distributions, host records, nomenclatural history) versus what needs to be manually authored (introductory text, morphological descriptions, identification tips). The database should be your first stop for structured data.

7. **Scale is part of the vision**: There are 42 subfamilies and hundreds of genera in North America. Features and page templates need to work across this scale, not just for Ichneumoninae.

8. **See AGENTS.md** in the `ichneumonidae_database/` repository for technical specifics: build commands, code style, database conventions, file structure, and testing approach.
