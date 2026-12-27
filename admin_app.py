#!/usr/bin/env python3
"""
Ichneumonidae Database Admin - Flask Web Interface

Run with: python admin_app.py
Then open: http://localhost:5001
"""

import sqlite3
import json
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
import uuid
import requests
import markdown
from flask import Flask, render_template_string, request, jsonify, redirect, url_for, Response
from pathlib import Path

# Add scripts/ to path for shared modules
sys.path.insert(0, str(Path(__file__).parent / "scripts"))
from reclassify import (move_genus, move_species, promote_tribe,
                         demote_subfamily, merge_tribes, get_recent_changes)
from db import connect as connect_db, DB_PATH
from townes_extract import extract as townes_extract_chunk
from townes_insert import ensure_source as townes_ensure_source, insert_taxa as townes_insert_taxa

app = Flask(__name__)

# LLM config for paper ingestion (CHPC Qwen endpoint, OpenAI-compatible)
LLM_BASE_URL = os.environ.get("ICHDB_LLM_URL", "http://nimbus.chpc.utah.edu:44142/v1")
LLM_MODEL = os.environ.get("ICHDB_LLM_MODEL", "Qwen3-Coder-Next:latest")
LLM_API_KEY = os.environ.get("ICHDB_LLM_API_KEY", "not-needed")

# Tracks the currently running pipeline subprocess (only one at a time)
_running_proc = None

# Zotero database path (reads directly from Zotero's SQLite)
# Order matters - check the one with your library first!
ZOTERO_DB_PATHS = [
    Path("/home/brandon/Zotero_2022-09-25/zotero.sqlite"),  # Your main library
    Path("/home/brandon/snap/zotero-snap/common/Zotero/zotero.sqlite"),
    Path.home() / "Zotero" / "zotero.sqlite",
]


COUNTRY_ALIASES = {
    "United States": "U.S.A.", "United States of America": "U.S.A.",
    "USA": "U.S.A.", "US": "U.S.A.", "U.S.": "U.S.A.",
    "UK": "United Kingdom", "Great Britain": "United Kingdom",
    "Russian Federation": "Russia",
    "South Korea": "Korea South", "North Korea": "Korea North",
    "Czechia": "Czech Republic",
    "Ivory Coast": "Cote d'Ivoire",
}


def resolve_region(country, state=None):
    """Map (country, optional subdivision) to canonical DB region name."""
    canonical = COUNTRY_ALIASES.get(country, country)
    if not state:
        return canonical
    return f"{canonical}-{state}"


def get_db():
    return connect_db(row_factory=sqlite3.Row)


def get_zotero_db():
    """Find and connect to Zotero database."""
    for path in ZOTERO_DB_PATHS:
        if path.exists():
            # Open in immutable mode to avoid locking conflicts with running Zotero
            conn = sqlite3.connect(f"file:{path}?immutable=1", uri=True)
            conn.row_factory = sqlite3.Row
            return conn
    return None


# ============== Zotero Integration ==============

def search_zotero(query):
    """Search Zotero library directly from its SQLite database."""
    conn = get_zotero_db()
    if not conn:
        return None

    try:
        cur = conn.cursor()
        pattern = f"%{query}%"

        # Search items by title or creator
        cur.execute("""
            SELECT DISTINCT
                i.itemID,
                i.key,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'title') as title,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'date') as date,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'abstractNote') as abstract,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'publicationTitle') as journal,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'volume') as volume,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'pages') as pages,
                (SELECT value FROM itemData id
                 JOIN itemDataValues idv ON id.valueID = idv.valueID
                 JOIN fields f ON id.fieldID = f.fieldID
                 WHERE id.itemID = i.itemID AND f.fieldName = 'DOI') as doi,
                it.typeName
            FROM items i
            JOIN itemTypes it ON i.itemTypeID = it.itemTypeID
            WHERE i.itemID IN (
                SELECT id.itemID FROM itemData id
                JOIN itemDataValues idv ON id.valueID = idv.valueID
                WHERE idv.value LIKE ?
            )
            OR i.itemID IN (
                SELECT ic.itemID FROM itemCreators ic
                JOIN creators c ON ic.creatorID = c.creatorID
                WHERE c.lastName LIKE ? OR c.firstName LIKE ?
            )
        """, (pattern, pattern, pattern))

        items = cur.fetchall()
        results = []

        for item in items:
            if item['typeName'] not in ['journalArticle', 'book', 'bookSection', 'thesis', 'conferencePaper']:
                continue

            # Get creators for this item
            cur.execute("""
                SELECT c.lastName, c.firstName, ct.creatorType
                FROM itemCreators ic
                JOIN creators c ON ic.creatorID = c.creatorID
                JOIN creatorTypes ct ON ic.creatorTypeID = ct.creatorTypeID
                WHERE ic.itemID = ?
                ORDER BY ic.orderIndex
            """, (item['itemID'],))
            creators = cur.fetchall()

            authors = ", ".join(c['lastName'] for c in creators if c['lastName'])
            first_author = creators[0]['lastName'] if creators else ""

            # Extract year from date
            date_str = item['date'] or ""
            year = ""
            import re
            year_match = re.search(r'(\d{4})', date_str)
            if year_match:
                year = year_match.group(1)

            # Get tags for this item
            cur.execute("""
                SELECT t.name FROM tags t
                JOIN itemTags it ON t.tagID = it.tagID
                WHERE it.itemID = ?
            """, (item['itemID'],))
            tags = [r['name'] for r in cur.fetchall()]

            results.append({
                "key": item['key'],
                "title": item['title'] or "",
                "authors": authors,
                "year": year,
                "citation_key": f"{first_author}{year}",
                "journal": item['journal'] or "",
                "volume": item['volume'] or "",
                "pages": item['pages'] or "",
                "doi": item['doi'] or "",
                "abstract": item['abstract'] or "",
                "tags": tags,
            })

        conn.close()
        return results

    except sqlite3.OperationalError as e:
        conn.close()
        if "locked" in str(e):
            return "locked"
        return None
    except Exception as e:
        conn.close()
        return None


# ============== HTML Templates ==============

BASE_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Ichneumonidae DB Admin</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg:           #060A07;
            --surface:      #0C1210;
            --surface-2:    #111A13;
            --surface-3:    #172019;
            --border:       #182418;
            --border-hi:    #253E27;
            --text:         #D8EDD9;
            --text-muted:   #587A5E;
            --text-dim:     #324836;
            --accent:       #32F07A;
            --accent-mid:   #1C9A4C;
            --accent-pale:  #091B0E;
            --gold:         #D4A843;
            --gold-pale:    #1C1408;
            --danger:       #FF4F4F;
            --danger-pale:  #1A0808;
        }
        *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

        html { background: var(--bg); }
        body {
            font-family: 'Inter', sans-serif;
            font-weight: 400;
            max-width: 1100px;
            margin: 0 auto;
            padding: 28px 24px;
            background: var(--bg);
            color: var(--text);
            font-size: 18px;
            line-height: 1.6;
        }

        /* ─── Navigation ──────────────────────────────────── */
        nav {
            position: relative;
            background: var(--surface);
            border: 1px solid var(--border);
            margin: -28px -24px 32px;
            padding: 0 20px;
            display: flex;
            align-items: stretch;
            gap: 0;
            flex-wrap: wrap;
        }
        nav::after {
            content: '';
            position: absolute;
            top: 0; left: 0; right: 0; height: 2px;
            background: linear-gradient(90deg, var(--accent) 0%, transparent 55%);
        }
        .nav-brand {
            display: flex;
            align-items: center;
            font-family: 'Inter', sans-serif;
            font-weight: 600;
            font-size: 17px;
            color: var(--accent);
            text-transform: uppercase;
            letter-spacing: 0.16em;
            padding: 0 22px 0 4px;
            margin-right: 4px;
            border-right: 1px solid var(--border-hi);
            text-decoration: none;
            white-space: nowrap;
            flex-shrink: 0;
        }
        nav a {
            display: flex;
            align-items: center;
            color: var(--text-muted);
            text-decoration: none;
            padding: 16px 14px;
            font-family: 'Inter', sans-serif;
            font-size: 16px;
            font-weight: 500;
            letter-spacing: 0.07em;
            text-transform: uppercase;
            transition: color 0.12s;
        }
        nav a:hover { color: var(--accent); }

        /* ─── Headings ────────────────────────────────────── */
        h1 {
            font-family: 'Inter', sans-serif;
            font-weight: 600;
            font-size: 36px;
            color: var(--text);
            letter-spacing: 0.01em;
            margin-bottom: 10px;
        }
        h2 {
            font-family: 'Inter', sans-serif;
            font-weight: 600;
            font-size: 18px;
            color: var(--accent-mid);
            letter-spacing: 0.08em;
            text-transform: uppercase;
            border-bottom: 1px solid var(--border-hi);
            padding-bottom: 8px;
            margin: 26px 0 16px;
        }
        h3 {
            font-family: 'Inter', sans-serif;
            font-weight: 600;
            font-size: 20px;
            color: var(--text);
            letter-spacing: 0.02em;
        }
        code {
            font-family: 'JetBrains Mono', monospace;
            font-size: 14px;
            background: var(--surface-3);
            color: var(--accent);
            padding: 2px 6px;
            border-radius: 3px;
            border: 1px solid var(--border-hi);
        }

        /* ─── Cards ───────────────────────────────────────── */
        .card {
            background: var(--surface);
            border: 1px solid var(--border);
            padding: 20px;
            margin: 14px 0;
            border-radius: 5px;
            transition: border-color 0.2s;
        }
        .card:hover { border-color: var(--border-hi); }

        /* ─── Forms ───────────────────────────────────────── */
        label {
            display: block;
            margin: 14px 0 5px;
            font-family: 'Inter', sans-serif;
            font-weight: 500;
            font-size: 15px;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            color: var(--text-muted);
        }
         input[type=text], input[type=search], input[type=email],
         input[type=number], select, textarea {
             width: 100%;
             padding: 11px 14px;
             border: 1px solid var(--border-hi);
             border-radius: 4px;
             font-size: 17px;
             background: var(--surface-2);
             color: var(--text);
             font-family: 'Inter', sans-serif;
             transition: border-color 0.14s, box-shadow 0.14s;
             appearance: none;
         }
        input:focus, select:focus, textarea:focus {
            border-color: var(--accent-mid);
            outline: none;
            box-shadow: 0 0 0 3px rgba(50, 240, 122, 0.08);
        }
        select {
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M0 0l5 6 5-6z' fill='%23587A5E'/%3E%3C/svg%3E");
            background-repeat: no-repeat;
            background-position: right 12px center;
            padding-right: 32px;
        }
        select option { background: #0C1210; }
        textarea { resize: vertical; min-height: 90px; }

        /* ─── Buttons ─────────────────────────────────────── */
        button, .btn {
            background: var(--accent);
            color: #040A06;
            padding: 12px 26px;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            margin-top: 16px;
            font-size: 16px;
            font-family: 'Inter', sans-serif;
            font-weight: 600;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            transition: background 0.14s, box-shadow 0.14s;
        }
        button:hover {
            background: #54F799;
            box-shadow: 0 0 18px rgba(50,240,122,0.28);
        }
        button:disabled {
            background: var(--surface-3);
            color: var(--text-dim);
            cursor: not-allowed;
            box-shadow: none;
        }

        /* ─── Status messages ─────────────────────────────── */
        .success {
            background: var(--accent-pale);
            color: var(--accent);
            padding: 10px 14px;
            border-radius: 4px;
            margin: 10px 0;
            border: 1px solid var(--accent-mid);
            font-size: 15px;
        }
        .error {
            background: var(--danger-pale);
            color: var(--danger);
            padding: 10px 14px;
            border-radius: 4px;
            margin: 10px 0;
            border: 1px solid rgba(255,79,79,0.3);
            font-size: 15px;
        }

        /* ─── Zotero ──────────────────────────────────────── */
        .zotero-results { max-height: 300px; overflow-y: auto; }
        .zotero-item {
            padding: 10px 12px; border: 1px solid var(--border); margin: 5px 0;
            border-radius: 4px; cursor: pointer; background: var(--surface-2);
            transition: border-color 0.14s;
        }
        .zotero-item:hover { border-color: var(--border-hi); background: var(--surface-3); }
        .zotero-item .title { font-weight: 600; font-size: 15px; color: var(--text); }
        .zotero-item .meta { color: var(--text-muted); font-size: 14px; margin-top: 2px; }
        .zotero-item .abstract { font-size: 14px; color: var(--text-dim); margin-top: 4px; max-height: 60px; overflow: hidden; }

        /* ─── Stats grid ──────────────────────────────────── */
        .stats-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
        .stat-card {
            background: var(--surface);
            border: 1px solid var(--border);
            padding: 18px 14px;
            border-radius: 5px;
            text-align: center;
            transition: border-color 0.2s;
        }
        .stat-card:hover { border-color: var(--accent-mid); }
        .stat-card .number {
            font-family: 'Inter', sans-serif;
            font-size: 44px;
            font-weight: 500;
            color: var(--accent);
            line-height: 1;
            letter-spacing: -0.03em;
        }
        .stat-card .label {
            color: var(--text-muted);
            font-size: 15px;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            margin-top: 6px;
            font-family: 'Inter', sans-serif;
            font-weight: 500;
        }

        /* ─── Misc ────────────────────────────────────────── */
        pre {
            background: var(--surface-2);
            color: var(--text-muted);
            padding: 16px;
            border-radius: 4px;
            overflow-x: auto;
            font-size: 14px;
            border: 1px solid var(--border);
            font-family: 'JetBrains Mono', monospace;
            line-height: 1.6;
        }
        .inline-form { display: flex; gap: 12px; align-items: end; }
        .inline-form > div { flex: 1; }
        .inline-form button { margin-top: 0; }
        #batch-preview { margin-top: 16px; }
        .batch-item {
            background: var(--surface-2);
            padding: 12px 14px;
            margin: 6px 0;
            border-radius: 4px;
            border-left: 3px solid var(--accent-mid);
            font-size: 17px;
        }
        table { width: 100%; border-collapse: collapse; font-size: 17px; }
         td, th { padding: 11px 13px; border-bottom: 1px solid var(--border); text-align: left; }
         th {
             color: var(--text-muted);
             font-family: 'Inter', sans-serif;
             font-weight: 600;
             text-transform: uppercase;
             font-size: 15px;
             letter-spacing: 0.08em;
         }
         tr:hover td { background: var(--surface-2); }
        a { color: var(--accent-mid); text-decoration: none; }
        a:hover { color: var(--accent); }
        p { color: var(--text-muted); font-size: 17px; line-height: 1.6; margin-bottom: 12px; }
    </style>
</head>
<body>
    <nav>
        <a class="nav-brand" href="/">ICH&#8202;DB</a>
        <a href="/browse">Browse</a>
        <a href="/explore">Explore</a>
        <a href="/sources">Sources</a>
        <a href="/manage-regions">Regions</a>
        <a href="/batch">Batch</a>
        <a href="/ingest">Ingest</a>
        <a href="/reclassify">Reclassify</a>
        <a href="/keys">Keys</a>
        <a href="/completeness">Completeness</a>
        <a href="/monographs">Monographs</a>
        <a href="/export">Export</a>
        <a href="/pipeline">Pipeline</a>
    </nav>
    {% block content %}{% endblock %}
</body>
</html>
"""

DASHBOARD_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Ichneumonidae Database Admin</h1>

<div class="stats-grid">
    {% for stat in stats %}
    <div class="stat-card">
        <div class="number">{{ stat.count | default(0) }}</div>
        <div class="label">{{ stat.label }}</div>
    </div>
    {% endfor %}
</div>

<div class="card">
    <h2>Quick Search</h2>
    <form action="/search" method="get" class="inline-form">
        <div><input type="text" name="q" placeholder="Search genera or species..."></div>
        <button type="submit">Search</button>
    </form>
</div>

<div class="card">
    <h2>Recent Sources</h2>
    <table style="width:100%">
        {% for src in recent_sources %}
        <tr>
            <td><strong><a href="/paper/{{ src.id }}">{{ src.citation_key }}</a></strong></td>
            <td>{{ src.authors }}, {{ src.year }}</td>
            <td style="color:#666">{% if src.title %}{{ src.title[:60] }}...{% endif %}</td>
        </tr>
        {% endfor %}
    </table>
</div>
""")

BROWSE_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<style>
  body { max-width: none !important; padding: 0 !important; }
  nav { margin: 0 !important; }
  .browse-layout { display: flex; height: calc(100vh - 49px); }
  .tree-panel { width: 35%; min-width: 340px; border-right: 1px solid var(--border); overflow-y: auto; padding: 14px; display: flex; flex-direction: column; background: var(--surface); }
  .detail-panel { flex: 1; overflow-y: auto; padding: 24px 28px; background: var(--bg); }
  .tree-search { width: 100%; padding: 10px 13px; border: 1px solid var(--border-hi); border-radius: 4px; font-size: 17px; margin-bottom: 10px; background: var(--surface-2); color: var(--text); font-family: 'Inter', sans-serif; }
  .tree-search:focus { border-color: var(--accent-mid); outline: none; box-shadow: 0 0 0 3px rgba(50,240,122,0.07); }
  .tree-scroll { flex: 1; overflow-y: auto; scrollbar-width: thin; scrollbar-color: var(--border-hi) transparent; }
  .tree-list { list-style: none; margin: 0; padding: 0; }
  .tree-node { margin: 1px 0; }
  .tree-children { padding-left: 18px; list-style: none; margin: 0; }
  .tree-row { display: flex; align-items: center; gap: 6px; padding: 6px 9px; border-radius: 4px; cursor: pointer; transition: background 0.1s; }
  .tree-row:hover { background: var(--surface-2); }
  .tree-row.selected { background: var(--accent-pale); }
  .tree-toggle { width: 16px; text-align: center; font-size: 10px; color: var(--text-dim); flex-shrink: 0; }
  .tree-label { flex: 1; font-size: 16px; color: var(--text-muted); }
  .tree-label.sf { font-family: 'Inter', sans-serif; font-weight: 600; text-transform: uppercase; font-size: 15px; color: var(--accent); letter-spacing: 0.06em; }
  .tree-label.tribe { font-weight: 600; font-size: 16px; color: var(--text); font-style: italic; }
  .tree-label.genus { font-style: italic; color: var(--text); }
  .tree-label.genus-untribed { font-style: italic; color: var(--text-muted); }
  .tree-count { font-size: 15px; color: var(--text-dim); white-space: nowrap; }
  .detail-loading { color: var(--text-dim); font-style: italic; padding: 50px 0; text-align: center; font-size: 17px; }
  .detail-section { margin-bottom: 26px; }
  .detail-section h3 { font-family: 'Inter', sans-serif; font-size: 15px; font-weight: 600; color: var(--accent-mid); text-transform: uppercase; letter-spacing: 0.12em; border-bottom: 1px solid var(--border); padding-bottom: 7px; margin-bottom: 12px; }
  .detail-title { font-family: 'Inter', sans-serif; font-size: 32px; font-weight: 600; color: var(--text); margin-bottom: 5px; letter-spacing: 0.01em; }
  .status-badge { display: inline-block; padding: 3px 10px; border-radius: 10px; font-size: 14px; font-weight: 600; font-family: 'Inter', sans-serif; letter-spacing: 0.06em; text-transform: uppercase; }
  .status-valid { background: var(--accent-pale); color: var(--accent); border: 1px solid var(--accent-mid); }
  .status-synonym { background: var(--gold-pale); color: var(--gold); border: 1px solid rgba(212,168,67,0.35); }
  .taxon-path { font-size: 15px; color: var(--text-dim); margin-bottom: 14px; letter-spacing: 0.02em; }
  .taxon-path a { color: var(--accent-mid); cursor: pointer; text-decoration: underline; }
  .species-list { max-height: 360px; overflow-y: auto; border: 1px solid var(--border); border-radius: 4px; padding: 3px 0; background: var(--surface); scrollbar-width: thin; scrollbar-color: var(--border-hi) transparent; }
  .species-item { padding: 6px 13px; font-size: 16px; cursor: pointer; color: var(--text-muted); transition: background 0.1s, color 0.1s; }
  .species-item:hover { background: var(--surface-2); color: var(--accent); }
  .genus-item { padding: 6px 13px; font-size: 16px; cursor: pointer; color: var(--text-muted); transition: background 0.1s; }
  .genus-item:hover { background: var(--surface-2); }
  .info-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 24px; font-size: 17px; }
  .info-grid dt { color: var(--text-muted); font-size: 14px; font-family: 'Inter', sans-serif; font-weight: 600; text-transform: uppercase; letter-spacing: 0.07em; }
  .info-grid dd { margin: 0; font-weight: 500; color: var(--text); }
  .dist-list { font-size: 16px; columns: 2; }
  .dist-list li { margin-bottom: 4px; color: var(--text-muted); }
  .ref-list { font-size: 12px; color: var(--text-dim); }
  .ref-cite { color: var(--text-dim); text-decoration: none; }
  a.ref-cite:hover { color: var(--accent); text-decoration: underline; }
  .ref-more { cursor: help; border-bottom: 1px dotted var(--text-dim); }
  .ref-cell { font-size: 12px; }
  .dist-source { font-size: 13px; color: var(--text-dim); text-decoration: none; margin-left: 4px; }
  .dist-source:hover { color: var(--accent); text-decoration: underline; }
  .inat-link { font-size: 12px; color: var(--text-dim); text-decoration: none; margin-left: 3px; }
  .inat-link:hover { color: #74ac00; text-decoration: none; }
  .host-disclaimer { font-size: 13px; color: var(--text-dim); font-style: italic; margin-bottom: 8px; }
  .host-table { width: 100%; font-size: 16px; border-collapse: collapse; }
  .host-table td { padding: 6px 11px; border-bottom: 1px solid var(--border); color: var(--text-muted); }
  .search-section { margin-bottom: 16px; }
   .search-section-title { font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-dim); padding: 5px 8px; font-family: 'Inter', sans-serif; }
  .search-hit { padding: 6px 11px; border-radius: 4px; cursor: pointer; font-size: 16px; color: var(--text-muted); transition: background 0.1s; }
  .search-hit:hover { background: var(--surface-2); color: var(--text); }
  .search-hit-context { font-size: 14px; color: var(--text-dim); }
  .empty-detail { color: var(--text-dim); text-align: center; padding: 70px 20px; font-size: 17px; font-style: italic; }
  .gbif-image-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
  .gbif-image-grid a { position: relative; display: block; }
  .gbif-image-grid img { width: 130px; height: 130px; object-fit: cover; border-radius: 4px; border: 1px solid var(--border-hi); display: block; transition: border-color 0.14s; }
  .gbif-image-grid a:hover img { border-color: var(--accent-mid); }
  .gbif-img-badge { position: absolute; bottom: 3px; left: 3px; background: rgba(0,0,0,0.8); color: var(--accent); font-size: 11px; padding: 2px 5px; border-radius: 2px; font-family: 'JetBrains Mono', monospace; }
  .gbif-img-badge--syn { color: #f0b860; cursor: help; }
  .gbif-img-counts { font-size: 15px; color: var(--text-muted); margin-top: 5px; }
</style>

<div class="browse-layout">
  <div class="tree-panel">
    <input class="tree-search" id="tree-search" type="search" placeholder="Search taxa..." autocomplete="off">
    <div class="tree-scroll" id="tree-container">
      <ul class="tree-list" id="tree-root">
        <li style="color:#aaa;padding:8px">Loading…</li>
      </ul>
    </div>
  </div>
  <div class="detail-panel" id="detail-panel">
    <div class="empty-detail">Select a taxon from the tree to view details.</div>
  </div>
</div>

<script>
// type strings for onclick attribute use (no quoting issues)
var TYPES = {sf: 'subfamily', tr: 'tribe', g: 'genus', sp: 'species'};

// ── helpers ───────────────────────────────────────────────────────────────────
function esc(s) {
  if (s == null) return '';
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function italicName(name) {
  return '<em>' + esc(name) + '</em>';
}

// Primary literature recovered from the Taxapad catalogue.  A record can rest
// on a dozen papers, so show the first two and fold the rest behind a count.
function renderRefs(refs) {
  if (!refs || !refs.length) return '';
  const link = r => {
    const tip = [r.title, r.journal].filter(Boolean).join(' — ');
    const text = esc(r.citation);
    return r.doi
      ? '<a class="ref-cite" href="https://doi.org/' + encodeURIComponent(r.doi)
        + '" target="_blank" rel="noopener" title="' + esc(tip) + '">' + text + '</a>'
      : '<span class="ref-cite" title="' + esc(tip) + '">' + text + '</span>';
  };
  const shown = refs.slice(0, 2).map(link).join('; ');
  if (refs.length <= 2) return ' <span class="ref-list">[' + shown + ']</span>';
  const rest = refs.slice(2).map(r => r.citation).join('; ');
  return ' <span class="ref-list">[' + shown
       + ' <span class="ref-more" title="' + esc(rest) + '">+'
       + (refs.length - 2) + ' more</span>]</span>';
}

function formatSpeciesName(genus, epithet, author, year) {
  let s = '<em>' + esc(genus) + ' ' + esc(epithet) + '</em>';
  if (author) { s += ' ' + esc(author); if (year) s += ', ' + esc(year); }
  return s;
}

// ── tree state ────────────────────────────────────────────────────────────────
let selectedRow = null;

function setSelected(rowEl) {
  if (selectedRow) selectedRow.classList.remove('selected');
  selectedRow = rowEl;
  if (rowEl) rowEl.classList.add('selected');
}

// ── init tree ─────────────────────────────────────────────────────────────────
function initTree() {
  fetch('/api/browse/tree')
    .then(r => r.json())
    .then(data => {
      const ul = document.getElementById('tree-root');
      ul.innerHTML = '';
      data.forEach(sf => {
        ul.appendChild(makeSubfamilyNode(sf));
      });
    });
}

function makeSubfamilyNode(sf) {
  const li = document.createElement('li');
  li.className = 'tree-node';
  li.dataset.type = 'subfamily';
  li.dataset.id = sf.id;
  li.dataset.loaded = 'false';

  const row = document.createElement('div');
  row.className = 'tree-row';
  row.innerHTML = '<span class="tree-toggle">▶</span>'
    + '<span class="tree-label sf" data-type="subfamily" data-id="' + sf.id + '">' + esc(sf.name) + '</span>'
    + '<span class="tree-count">' + sf.genera_count + ' gen · ' + sf.species_count + ' spp</span>';
  row.addEventListener('click', function(e) {
    e.stopPropagation();
    selectTaxon('subfamily', sf.id, row);
    toggleNode(li);
  });
  li.appendChild(row);

  const children = document.createElement('ul');
  children.className = 'tree-children';
  children.style.display = 'none';
  li.appendChild(children);

  return li;
}

function toggleNode(li) {
  const children = li.querySelector('.tree-children');
  const toggle = li.querySelector('.tree-toggle');
  if (!children) return;

  if (children.style.display === 'none') {
    children.style.display = '';
    if (toggle) toggle.textContent = '▼';
    if (li.dataset.loaded === 'false') {
      li.dataset.loaded = 'loading';
      const type = li.dataset.type;
      const id = li.dataset.id;
      if (type === 'subfamily') {
        fetchSubfamilyChildren(id, children, li);
      } else if (type === 'tribe') {
        fetchTribeChildren(id, children, li);
      } else if (type === 'genus') {
        fetchGenusChildren(id, children, li);
      }
    }
  } else {
    children.style.display = 'none';
    if (toggle) toggle.textContent = '▶';
  }
}

function fetchSubfamilyChildren(sfId, ul, li) {
  ul.innerHTML = '<li style="color:#aaa;padding:4px 8px;font-size:15px">Loading…</li>';
  fetch('/api/browse/subfamily/' + sfId)
    .then(r => r.json())
    .then(data => {
      ul.innerHTML = '';
      data.tribes.forEach(t => ul.appendChild(makeTribeNode(t)));
      data.genera.forEach(g => ul.appendChild(makeGenusNode(g, true)));
      li.dataset.loaded = 'true';
    });
}

function makeTribeNode(t) {
  const li = document.createElement('li');
  li.className = 'tree-node';
  li.dataset.type = 'tribe';
  li.dataset.id = t.id;
  li.dataset.loaded = 'false';

  const row = document.createElement('div');
  row.className = 'tree-row';
  row.innerHTML = '<span class="tree-toggle">▶</span>'
    + '<span class="tree-label tribe" data-type="tribe" data-id="' + t.id + '">' + esc(t.name) + '</span>'
    + '<span class="tree-count">' + t.genera_count + ' gen · ' + t.species_count + ' spp</span>';
  row.addEventListener('click', function(e) {
    e.stopPropagation();
    selectTaxon('tribe', t.id, row);
    toggleNode(li);
  });
  li.appendChild(row);

  const children = document.createElement('ul');
  children.className = 'tree-children';
  children.style.display = 'none';
  li.appendChild(children);

  return li;
}

function fetchTribeChildren(tribeId, ul, li) {
  ul.innerHTML = '<li style="color:#aaa;padding:4px 8px;font-size:15px">Loading…</li>';
  fetch('/api/browse/tribe/' + tribeId)
    .then(r => r.json())
    .then(data => {
      ul.innerHTML = '';
      data.forEach(g => ul.appendChild(makeGenusNode(g, false)));
      li.dataset.loaded = 'true';
    });
}

function makeGenusNode(g, untribed) {
  const li = document.createElement('li');
  li.className = 'tree-node';
  li.dataset.type = 'genus';
  li.dataset.id = g.id;
  li.dataset.loaded = 'false';

  const labelClass = untribed ? 'genus-untribed' : 'genus';
  const row = document.createElement('div');
  row.className = 'tree-row';
  row.innerHTML = '<span class="tree-toggle">▶</span>'
    + '<span class="tree-label ' + labelClass + '" data-type="genus" data-id="' + g.id + '">' + esc(g.name) + '</span>'
    + '<span class="tree-count">' + g.species_count + ' spp</span>';
  row.addEventListener('click', function(e) {
    e.stopPropagation();
    selectTaxon('genus', g.id, row);
    toggleNode(li);
  });
  li.appendChild(row);

  const children = document.createElement('ul');
  children.className = 'tree-children';
  children.style.display = 'none';
  li.appendChild(children);

  return li;
}

function fetchGenusChildren(genusId, ul, li) {
  ul.innerHTML = '<li style="color:#aaa;padding:4px 8px;font-size:15px">Loading…</li>';
  fetch('/api/browse/genus/' + genusId)
    .then(r => r.json())
    .then(data => {
      ul.innerHTML = '';
      data.forEach(sp => {
        const sli = document.createElement('li');
        sli.className = 'tree-node';
        const row = document.createElement('div');
        row.className = 'tree-row';
        const annots = JSON.parse(sp.annotations || '[]');
        const icons = (annots.includes('holotype_img') ? '<span title="Holotype image on GBIF" style="margin-left:4px;font-size:13px;cursor:default">🔬</span>' : '')
                    + (annots.includes('gbif') ? '<span title="Images on GBIF" style="margin-left:2px;font-size:13px;cursor:default">📷</span>' : '');
        row.innerHTML = '<span class="tree-toggle" style="color:#ccc">•</span>'
          + '<span class="tree-label species" data-type="species" data-id="' + sp.id + '">'
          + '<em>' + esc(sp.epithet) + '</em>'
          + (sp.author ? ' <span style="color:#999;font-style:normal;font-size:15px">' + esc(sp.author) + (sp.year ? ', ' + esc(sp.year) : '') + '</span>' : '')
          + icons
          + '</span>';
        row.addEventListener('click', function(e) {
          e.stopPropagation();
          selectTaxon('species', sp.id, row);
        });
        sli.appendChild(row);
        ul.appendChild(sli);
      });
      li.dataset.loaded = 'true';
    });
}

// ── detail panel ──────────────────────────────────────────────────────────────
function selectTaxon(type, id, rowEl) {
  setSelected(rowEl);
  const panel = document.getElementById('detail-panel');
  panel.innerHTML = '<div class="detail-loading">Loading…</div>';
  fetch('/api/browse/detail/' + type + '/' + id)
    .then(r => r.json())
    .then(data => renderDetail(data))
    .catch(() => { panel.innerHTML = '<div class="detail-loading">Error loading detail.</div>'; });
}

function renderDetail(data) {
  const panel = document.getElementById('detail-panel');
  const t = data.type;
  let html = '';

  if (t === 'subfamily') {
    html += '<div class="detail-title">' + esc(data.name) + '</div>';
    html += '<div class="detail-subtitle">Subfamily' + (data.author ? ' · ' + esc(data.author) + (data.year ? ', ' + data.year : '') : '') + '</div>';
    html += '<dl class="info-grid">';
    html += '<dt>Total genera</dt><dd>' + esc(data.total_genera) + '</dd>';
    html += '<dt>Total species</dt><dd>' + esc(data.total_species) + '</dd>';
    if (data.untribed_genera > 0) html += '<dt>Untribed genera</dt><dd>' + data.untribed_genera + '</dd>';
    html += '</dl>';
    if (data.tribes && data.tribes.length) {
      html += '<div class="detail-section"><h3>Tribes (' + data.tribes.length + ')</h3><div class="species-list">';
      data.tribes.forEach(tr => {
        html += '<div class="genus-item" onclick="selectTaxonById(TYPES.tr,' + tr.id + ')">'
          + '<em>' + esc(tr.name) + '</em>'
          + ' <span style="color:#999;font-size:15px">' + tr.genera_count + ' gen · ' + tr.species_count + ' spp</span></div>';
      });
      html += '</div></div>';
    }

  } else if (t === 'tribe') {
    html += '<div class="detail-title"><em>' + esc(data.name) + '</em></div>';
    html += '<div class="detail-subtitle">Tribe' + (data.author ? ' · ' + esc(data.author) + (data.year ? ', ' + data.year : '') : '') + '</div>';
    html += '<div class="taxon-path">Subfamily: <a onclick="selectTaxonById(TYPES.sf,' + data.subfamily_id + ')">' + esc(data.subfamily) + '</a></div>';
    html += '<dl class="info-grid">';
    html += '<dt>Genera</dt><dd>' + data.genera.length + '</dd>';
    html += '<dt>Species</dt><dd>' + esc(data.total_species) + '</dd>';
    html += '</dl>';
    if (data.genera && data.genera.length) {
      html += '<div class="detail-section"><h3>Genera</h3><div class="species-list">';
      data.genera.forEach(g => {
        html += '<div class="genus-item" onclick="selectTaxonById(TYPES.g,' + g.id + ')">'
          + '<em>' + esc(g.name) + '</em>'
          + ' <span style="color:#999;font-size:15px">' + g.species_count + ' spp</span></div>';
      });
      html += '</div></div>';
    }

  } else if (t === 'genus') {
    html += '<div class="detail-title"><em>' + esc(data.name) + '</em>';
    if (data.author) html += ' <span style="font-size:17px;font-weight:normal">' + esc(data.author) + (data.year ? ', ' + data.year : '') + '</span>';
    html += '</div>';
    let path = '';
    if (data.subfamily_id) path += '<a onclick="selectTaxonById(TYPES.sf,' + data.subfamily_id + ')">' + esc(data.subfamily) + '</a>';
    if (data.tribe) path += ' › <a onclick="selectTaxonById(TYPES.tr,' + data.tribe_id + ')">' + esc(data.tribe) + '</a>';
    html += '<div class="taxon-path">' + path + '</div>';
    if (data.type_species) {
      html += '<dl class="info-grid"><dt>Type species</dt><dd><em>' + esc(data.type_species) + '</em></dd></dl>';
    }
    if (data.synonyms && data.synonyms.length) {
      html += '<div class="detail-section"><h3>Genus Synonyms</h3><ul>';
      data.synonyms.forEach(s => { html += '<li><em>' + esc(s.synonym_name) + '</em>' + (s.author ? ' ' + esc(s.author) : '') + (s.year ? ', ' + s.year : '') + '</li>'; });
      html += '</ul></div>';
    }
    html += '<div class="detail-section"><h3>Species (' + data.species_count + ')</h3>';
    html += '<div class="species-list">';
    (data.species || []).forEach(sp => {
      html += '<div class="species-item" onclick="selectTaxonById(TYPES.sp,' + sp.id + ')">'
        + '<em>' + esc(data.name) + ' ' + esc(sp.epithet) + '</em>'
        + (sp.author ? ' <span style="color:#999;font-size:15px">' + esc(sp.author) + (sp.year ? ', ' + sp.year : '') + '</span>' : '')
        + (sp.status && sp.status !== 'valid' ? ' <span class="status-badge status-synonym">' + esc(sp.status) + '</span>' : '')
        + '</div>';
    });
    html += '</div></div>';

  } else if (t === 'species') {
    const badge = data.status === 'valid'
      ? '<span class="status-badge status-valid">valid</span>'
      : '<span class="status-badge status-synonym">' + esc(data.status) + '</span>';
    html += '<div class="detail-title">';
    html += formatSpeciesName(data.genus, data.epithet, data.author, data.year);
    html += ' ' + badge + '</div>';
    let path = '';
    if (data.subfamily_id) path += '<a onclick="selectTaxonById(TYPES.sf,' + data.subfamily_id + ')">' + esc(data.subfamily) + '</a>';
    if (data.tribe) path += ' › <a onclick="selectTaxonById(TYPES.tr,' + data.tribe_id + ')">' + esc(data.tribe) + '</a>';
    if (data.genus_id) path += ' › <a onclick="selectTaxonById(TYPES.g,' + data.genus_id + ')">' + esc(data.genus) + '</a>';
    html += '<div class="taxon-path">' + path + '</div>';

    if (data.synonyms && data.synonyms.length) {
      html += '<div class="detail-section"><h3>Synonyms (' + data.synonyms.length + ')</h3><ul>';
      data.synonyms.forEach(s => {
        html += '<li><em>' + esc(s.original_genus || data.genus) + ' ' + esc(s.synonym_epithet) + '</em>';
        if (s.author) html += ' ' + esc(s.author);
        if (s.year) html += ', ' + s.year;
        html += '</li>';
      });
      html += '</ul></div>';
    }
    if (data.subspecies && data.subspecies.length) {
      html += '<div class="detail-section"><h3>Subspecies (' + data.subspecies.length + ')</h3><ul>';
      data.subspecies.forEach(ss => {
        html += '<li><em>' + esc(data.genus) + ' ' + esc(data.epithet) + ' ' + esc(ss.epithet) + '</em>';
        if (ss.author) html += ' ' + esc(ss.author);
        if (ss.year) html += ', ' + ss.year;
        html += '</li>';
      });
      html += '</ul></div>';
    }
    if (data.distribution && data.distribution.length) {
      html += '<div class="detail-section"><h3>Distribution (' + data.distribution.length + ' regions)</h3>';
      html += '<ul class="dist-list">';
      data.distribution.forEach(r => {
        html += '<li>' + esc(r.name);
        if (r.source_doi) {
          const label = r.source_year ? '↗\u202f' + r.source_year : '↗';
          const tip = r.source_title ? esc(r.source_title) + ' (' + esc(r.source_doi) + ')' : esc(r.source_doi);
          html += ' <a class="dist-source" href="https://doi.org/' + encodeURIComponent(r.source_doi)
               + '" target="_blank" rel="noopener" title="' + tip + '">' + label + '</a>';
        }
        html += renderRefs(r.refs);
        html += '</li>';
      });
      html += '</ul></div>';
    }
    if (data.hosts && data.hosts.length) {
      html += '<div class="detail-section"><h3>Host Records (' + data.hosts.length + ')</h3>';
      html += '<p class="host-disclaimer">Host taxonomy from Taxapad (pre-2016) — some names may be outdated or synonymized on iNaturalist.</p>';
      html += '<table class="host-table"><thead><tr><th>Family</th><th>Genus</th><th>Species</th><th>Plant host?</th><th>Sources</th></tr></thead><tbody>';
      const inatBase = 'https://www.inaturalist.org/search?q=';
      data.hosts.forEach(h => {
        const familyLink = h.family
          ? ' <a href="' + inatBase + encodeURIComponent(h.family) + '&source=taxa" target="_blank" rel="noopener" class="inat-link" title="Search on iNaturalist">↗</a>' : '';
        let genusSpeciesLink = '';
        if (h.genus && h.species) {
          genusSpeciesLink = ' <a href="' + inatBase + encodeURIComponent(h.genus + ' ' + h.species) + '&source=taxa" target="_blank" rel="noopener" class="inat-link" title="Search on iNaturalist">↗</a>';
        } else if (h.genus) {
          genusSpeciesLink = ' <a href="' + inatBase + encodeURIComponent(h.genus) + '&source=taxa" target="_blank" rel="noopener" class="inat-link" title="Search on iNaturalist">↗</a>';
        }
        html += '<tr>'
          + '<td>' + esc(h.family || '') + familyLink + '</td>'
          + '<td><em>' + esc(h.genus || '') + '</em></td>'
          + '<td><em>' + esc(h.species || '') + '</em>' + genusSpeciesLink + '</td>'
          + '<td>' + (h.plant_host ? 'Yes' : '') + '</td>'
          + '<td class="ref-cell">' + renderRefs(h.refs) + '</td>'
          + '</tr>';
      });
      html += '</tbody></table></div>';
    }
    if (data.identification_keys && data.identification_keys.length) {
      html += '<div class="detail-section"><h3>Identification Keys (' + data.identification_keys.length + ')</h3><ul>';
      data.identification_keys.forEach(k => {
        html += '<li>' + esc(k.title || 'Untitled key')
          + ' <span style="color:#999;font-size:14px">(' + esc(k.key_type || '') + ')</span>'
          + (k.source_citation ? ' — ' + esc(k.source_citation) : '')
          + '</li>';
      });
      html += '</ul></div>';
    }
    if (data.pensoft_treatments && data.pensoft_treatments.length) {
      html += '<div class="detail-section"><h3>Pensoft Treatments (' + data.pensoft_treatments.length + ')</h3>';
      data.pensoft_treatments.forEach(tr => {
        html += '<div style="margin-bottom:12px;padding:8px;background:#f8f9fa;border-radius:6px">';
        html += '<strong>' + esc(tr.treatment_type || '') + '</strong>';
        if (tr.paper_doi) {
          html += ' — <a href="https://doi.org/' + encodeURIComponent(tr.paper_doi)
            + '" target="_blank" rel="noopener">' + esc(tr.paper_title || tr.paper_doi) + '</a>';
        } else if (tr.paper_title) {
          html += ' — ' + esc(tr.paper_title);
        }
        if (tr.diagnosis) html += '<div style="margin-top:4px"><em>Diagnosis:</em> ' + esc(tr.diagnosis.substring(0, 300)) + (tr.diagnosis.length > 300 ? '…' : '') + '</div>';
        if (tr.type_locality) html += '<div><em>Type locality:</em> ' + esc(tr.type_locality.substring(0, 200)) + '</div>';
        if (tr.distribution_text) html += '<div><em>Distribution:</em> ' + esc(tr.distribution_text.substring(0, 200)) + '</div>';
        if (tr.etymology) html += '<div><em>Etymology:</em> ' + esc(tr.etymology.substring(0, 200)) + '</div>';
        html += '</div>';
      });
      html += '</div>';
    }
    if (data.monograph_treatments && data.monograph_treatments.length) {
      html += '<div class="detail-section"><h3>Monograph Treatments (' + data.monograph_treatments.length + ')</h3>';
      data.monograph_treatments.forEach(mt => {
        const isSub = mt.taxon_kind === 'subspecies';
        html += '<details' + (isSub ? '' : ' open') + ' style="margin-bottom:14px;border:1px solid #e1e4e8;border-radius:6px;background:#fafbfc">';
        html += '<summary style="padding:8px 12px;cursor:pointer;font-weight:600">'
              + '<em>' + esc(mt.taxon_name_raw) + '</em>'
              + (mt.author_raw ? ' ' + esc(mt.author_raw) : '')
              + ' <span style="color:#999;font-weight:400;font-size:13px">— ' + esc(mt.source_citation || '') + '</span>'
              + '</summary>';
        html += '<div class="monograph-body" style="padding:8px 16px 12px">' + (mt.body_html || '') + '</div>';
        html += '</details>';
      });
      html += '</div>';
    }
    if (data.pensoft_figures && data.pensoft_figures.length) {
      html += '<div class="detail-section"><h3>Pensoft Figures (' + data.pensoft_figures.length + ')</h3>';
      html += '<div style="display:flex;flex-wrap:wrap;gap:8px">';
      data.pensoft_figures.forEach(f => {
        html += '<div style="max-width:200px">';
        if (f.image_url) html += '<a href="' + esc(f.image_url) + '" target="_blank"><img src="' + esc(f.image_url) + '" style="max-width:200px;border-radius:4px" loading="lazy" onerror="this.hidden=true"></a>';
        html += '<div style="font-size:13px;color:#666">' + esc(f.figure_label || '') + '</div>';
        html += '</div>';
      });
      html += '</div></div>';
    }
    const annots = JSON.parse(data.annotations || '[]');
    if (annots.includes('gbif')) {
      html += '<div class="detail-section"><h3>GBIF Images</h3>'
            + '<div id="gbif-images-container" style="color:#888;font-size:15px">Loading…</div></div>';
    }
  }

  panel.innerHTML = html || '<div class="empty-detail">No data found.</div>';
  if (t === 'species' && JSON.parse(data.annotations || '[]').includes('gbif')) {
    fetchGbifImages(data.id);
  }
}

function selectTaxonById(type, id) {
  selectTaxon(type, id, null);
}

function fetchGbifImages(speciesId) {
  const container = document.getElementById('gbif-images-container');
  if (!container) return;
  fetch('/api/species/' + speciesId + '/gbif-images')
    .then(r => r.json())
    .then(d => {
      if (!d.images || !d.images.length) {
        container.textContent = 'No images found.';
        return;
      }
      let html = '<div class="gbif-image-grid">';
      d.images.forEach(img => {
        const typeWord = img.typeStatus === 'HOLOTYPE' ? 'Holotype' : 'Type';
        let label, badge = '';
        if (img.isSynonymType) {
          // Type specimen of a junior synonym, folded in by GBIF under the
          // accepted name. Not the type of the species being viewed.
          label = typeWord + ' of synonym ' + (img.scientificName || '');
          badge = '<div class="gbif-img-badge gbif-img-badge--syn" title="'
                + esc(label) + '">syn. type</div>';
        } else if (img.isType) {
          label = typeWord + (img.scientificName ? ': ' + img.scientificName : '');
          badge = '<div class="gbif-img-badge">' + typeWord.toLowerCase() + '</div>';
        } else {
          label = img.basisOfRecord === 'PRESERVED_SPECIMEN' ? 'Preserved specimen' : 'Observation';
        }
        html += '<a href="' + esc(img.url) + '" target="_blank" rel="noopener" title="' + esc(label) + (img.title ? ': ' + esc(img.title) : '') + '">'
              + '<img src="' + esc(img.url) + '" loading="lazy" onerror="this.parentNode.remove()">'
              + badge
              + '</a>';
      });
      html += '</div>';
      const parts = [];
      if (d.specimen_count > 0) parts.push(d.specimen_count + ' preserved specimen' + (d.specimen_count !== 1 ? 's' : '') + ' with images');
      if (d.observation_count > 0) parts.push(d.observation_count + ' observation' + (d.observation_count !== 1 ? 's' : '') + ' with images');
      if (parts.length) html += '<div class="gbif-img-counts">' + parts.join(' &middot; ') + '</div>';
      container.innerHTML = html;
    })
    .catch(() => { container.textContent = 'Failed to load images.'; });
}

// ── search ────────────────────────────────────────────────────────────────────
let searchTimer = null;
let inSearchMode = false;

document.getElementById('tree-search').addEventListener('input', function() {
  clearTimeout(searchTimer);
  const q = this.value.trim();
  if (!q) {
    clearSearch();
    return;
  }
  searchTimer = setTimeout(() => doSearch(q), 400);
});

function doSearch(q) {
  inSearchMode = true;
  const container = document.getElementById('tree-container');
  container.innerHTML = '<div style="color:#aaa;padding:8px;font-size:15px">Searching…</div>';
  fetch('/api/browse/search?q=' + encodeURIComponent(q))
    .then(r => r.json())
    .then(data => renderSearchResults(data));
}

function clearSearch() {
  inSearchMode = false;
  const container = document.getElementById('tree-container');
  container.innerHTML = '<ul class="tree-list" id="tree-root"></ul>';
  selectedRow = null;
  initTree();
}

function renderSearchResults(data) {
  const container = document.getElementById('tree-container');
  let html = '';
  const total = (data.subfamilies||[]).length + (data.genera||[]).length + (data.species||[]).length;
  if (!total) { container.innerHTML = '<div style="color:#aaa;padding:8px;font-size:15px">No results found.</div>'; return; }

  if (data.subfamilies && data.subfamilies.length) {
    html += '<div class="search-section"><div class="search-section-title">Subfamilies</div>';
    data.subfamilies.forEach(sf => {
      html += '<div class="search-hit" onclick="selectTaxonById(TYPES.sf,' + sf.id + ')">'
        + '<strong>' + esc(sf.name) + '</strong></div>';
    });
    html += '</div>';
  }
  if (data.genera && data.genera.length) {
    html += '<div class="search-section"><div class="search-section-title">Genera</div>';
    data.genera.forEach(g => {
      html += '<div class="search-hit" onclick="selectTaxonById(TYPES.g,' + g.id + ')">'
        + '<em>' + esc(g.name) + '</em>'
        + ' <span class="search-hit-context">' + esc(g.subfamily) + (g.tribe ? ' › ' + esc(g.tribe) : '') + ' · ' + g.species_count + ' spp</span></div>';
    });
    html += '</div>';
  }
  if (data.species && data.species.length) {
    html += '<div class="search-section"><div class="search-section-title">Species</div>';
    data.species.forEach(sp => {
      html += '<div class="search-hit" onclick="selectTaxonById(TYPES.sp,' + sp.id + ')">'
        + '<em>' + esc(sp.genus) + ' ' + esc(sp.epithet) + '</em>'
        + (sp.author ? ' <span style="font-size:15px;color:#aaa">' + esc(sp.author) + (sp.year ? ', ' + sp.year : '') + '</span>' : '')
        + '<br><span class="search-hit-context">' + esc(sp.subfamily) + '</span></div>';
    });
    html += '</div>';
  }
  container.innerHTML = html;
}

// ── boot ──────────────────────────────────────────────────────────────────────
initTree();

// Handle deep-links like /browse#species-123
(function() {
  const h = location.hash;
  if (!h) return;
  const m = h.match(/^#(subfamily|tribe|genus|species)-(\d+)$/);
  if (m) selectTaxon(m[1], parseInt(m[2]), null);
})();

</script>
""")

ADD_GENUS_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Add New Genus</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <form method="post">
        <label>Genus Name</label>
        <input type="text" name="name" required pattern="[A-Z][a-z]+" placeholder="Capitojoppa">

        <label>Subgenus (optional)</label>
        <input type="text" name="subgenus" pattern="[A-Z][a-z]*" placeholder="Leave blank if none">

        <label>Author(s)</label>
        <input type="text" name="author" required placeholder="Claridge, Kaunisto & Sääksjärvi">

        <label>Year</label>
        <input type="number" name="year" required min="1700" max="2100">

        <label>Subfamily</label>
        <select name="subfamily_id" id="subfamily_id" onchange="filterTribes()">
            <option value="">-- Select subfamily --</option>
            {% for sf in subfamilies %}
            <option value="{{ sf.id }}">{{ sf.name }}</option>
            {% endfor %}
        </select>

        <label>Tribe</label>
        <select name="tribe_id" id="tribe_id">
            <option value="">-- Unknown/Select tribe --</option>
            {% for t in tribes %}
            <option value="{{ t.id }}" data-subfamily="{{ t.subfamily_id or '' }}">{{ t.name }}</option>
            {% endfor %}
        </select>

        <script>
        function filterTribes() {
            const sfId = document.getElementById('subfamily_id').value;
            const tribeSelect = document.getElementById('tribe_id');
            const options = tribeSelect.querySelectorAll('option[data-subfamily]');
            options.forEach(opt => {
                opt.style.display = (!sfId || opt.dataset.subfamily === sfId) ? '' : 'none';
            });
            tribeSelect.value = '';
        }
        </script>

        <label>Source</label>
        <select name="source_key" required>
            <option value="">-- Select source --</option>
            {% for s in sources %}
            <option value="{{ s.citation_key }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
            {% endfor %}
        </select>

        <button type="submit">Add Genus</button>
    </form>
</div>
""")

ADD_SOURCE_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Add Literature Source</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <h2>Search Zotero</h2>
    <p style="color:#666">Make sure Zotero desktop is running to use this feature.</p>
    <div class="inline-form">
        <div><input type="text" id="zotero-query" placeholder="Search your Zotero library..."></div>
        <button type="button" onclick="searchZotero()">Search</button>
    </div>
    <div id="zotero-results" class="zotero-results"></div>
</div>

<div class="card">
    <h2>Manual Entry</h2>
    <form method="post">
        <label>Authors</label>
        <input type="text" name="authors" id="authors" required placeholder="Heinrich, G. H."
               oninput="updateCitationKey()">

        <label>Year</label>
        <input type="number" name="year" id="year" required min="1700" max="2100"
               oninput="updateCitationKey()">

        <label>Citation Key <span style="color:#666">(auto-generated, add a/b/c suffix for multiple papers same year)</span></label>
        <input type="text" name="citation_key" id="citation_key" required
               pattern="[A-Za-z]+[0-9]{4}[a-z]?" title="Format: AuthorYear or AuthorYeara">

        <label>Title</label>
        <input type="text" name="title" id="title" required>

        <label>Journal / Book title</label>
        <input type="text" name="journal" id="journal" placeholder="Zootaxa">

        <label>Volume</label>
        <input type="text" name="volume" id="volume" placeholder="4567">

        <label>Pages</label>
        <input type="text" name="pages" id="pages" placeholder="1–45">

        <label>DOI</label>
        <input type="text" name="doi" id="doi" placeholder="10.xxxx/xxxxx">

        <label>Notes / Abstract</label>
        <textarea name="notes" id="notes" rows="3"></textarea>

        <button type="submit">Add Source</button>
    </form>
</div>

<script>
function updateCitationKey() {
    const authors = document.getElementById('authors').value;
    const year = document.getElementById('year').value;
    const keyField = document.getElementById('citation_key');

    if (authors && year && year.length === 4) {
        // Extract first author's surname (before comma or space)
        let surname = authors.split(',')[0].split(' ')[0].trim();
        // Remove any non-alpha characters
        surname = surname.replace(/[^a-zA-Z]/g, '');
        // Capitalize first letter
        surname = surname.charAt(0).toUpperCase() + surname.slice(1).toLowerCase();
        keyField.value = surname + year;
    }
}
</script>

<script>
function searchZotero() {
    const query = document.getElementById('zotero-query').value;
    const resultsDiv = document.getElementById('zotero-results');
    resultsDiv.innerHTML = 'Searching...';

    fetch('/api/zotero-search?q=' + encodeURIComponent(query))
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                resultsDiv.innerHTML = '<p style="color:#666">' + data.error + '</p>';
                return;
            }
            if (data.length === 0) {
                resultsDiv.innerHTML = '<p>No results found.</p>';
                return;
            }
            resultsDiv.innerHTML = data.map(item => `
                <div class="zotero-item" onclick="selectZotero(this)"
                     data-key="${item.citation_key}"
                     data-authors="${item.authors}"
                     data-year="${item.year}"
                     data-title="${item.title.replace(/"/g, '&quot;')}"
                     data-journal="${(item.journal || '').replace(/"/g, '&quot;')}"
                     data-volume="${(item.volume || '').replace(/"/g, '&quot;')}"
                     data-pages="${(item.pages || '').replace(/"/g, '&quot;')}"
                     data-doi="${(item.doi || '').replace(/"/g, '&quot;')}"
                     data-abstract="${(item.abstract || '').replace(/"/g, '&quot;')}"
                     style="${item.ingested ? 'border-left: 3px solid var(--success, #28a745);' : ''}">
                    <div class="title">${item.ingested ? '<span style="background:#28a745;color:#fff;padding:1px 6px;border-radius:3px;font-size:11px;margin-right:6px;">INGESTED</span>' : ''}${item.title}</div>
                    <div class="meta">${item.authors}, ${item.year}${item.journal ? ' — ' + item.journal : ''}${item.volume ? ' ' + item.volume : ''}${item.pages ? ':' + item.pages : ''}</div>
                    ${item.doi ? '<div class="meta">DOI: ' + item.doi + '</div>' : ''}
                    ${item.abstract ? '<div class="abstract">' + item.abstract.substring(0, 200) + '...</div>' : ''}
                </div>
            `).join('');
        })
        .catch(err => {
            resultsDiv.innerHTML = '<p style="color:red">Error connecting to Zotero. Is it running?</p>';
        });
}

function selectZotero(el) {
    document.getElementById('citation_key').value = el.dataset.key;
    document.getElementById('authors').value = el.dataset.authors;
    document.getElementById('year').value = el.dataset.year;
    document.getElementById('title').value = el.dataset.title;
    document.getElementById('journal').value = el.dataset.journal || '';
    document.getElementById('volume').value = el.dataset.volume || '';
    document.getElementById('pages').value = el.dataset.pages || '';
    document.getElementById('doi').value = el.dataset.doi || '';
    document.getElementById('notes').value = el.dataset.abstract || '';

    // Scroll to form
    document.querySelector('form').scrollIntoView({ behavior: 'smooth' });
}

function deleteSource(id, key) {
    if (!confirm('Delete source "' + key + '"? This will fail if the source is used by any records.')) return;
    fetch('/api/admin/delete-source', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({id: id})
    })
    .then(r => r.json())
    .then(data => {
        if (data.error) {
            alert(data.error);
        } else {
            document.getElementById('source-row-' + id).remove();
        }
    })
    .catch(e => alert(e.message));
}
</script>

<div class="card">
    <h2>All Sources</h2>
    <table style="width:100%; border-collapse:collapse;">
        <thead>
            <tr>
                <th style="text-align:left; padding:6px; border-bottom:1px solid #ccc;">Key</th>
                <th style="text-align:left; padding:6px; border-bottom:1px solid #ccc;">Authors, Year</th>
                <th style="text-align:left; padding:6px; border-bottom:1px solid #ccc;">Title</th>
                <th style="text-align:right; padding:6px; border-bottom:1px solid #ccc;">Used by</th>
                <th style="padding:6px; border-bottom:1px solid #ccc;"></th>
            </tr>
        </thead>
        <tbody>
            {% for s in all_sources %}
            <tr id="source-row-{{ s.id }}">
                <td style="padding:6px; font-family:monospace;"><a href="/paper/{{ s.id }}">{{ s.citation_key }}</a></td>
                <td style="padding:6px; white-space:nowrap;">{{ s.authors }}, {{ s.year }}</td>
                <td style="padding:6px; color:#444;">{{ s.title or '' }}</td>
                <td style="padding:6px; text-align:right;">{{ s.usage_count }}</td>
                <td style="padding:6px;">
                    {% if s.usage_count == 0 %}
                    <button onclick="deleteSource({{ s.id }}, '{{ s.citation_key }}')"
                            style="background:#dc3545; color:white; border:none; padding:3px 10px; cursor:pointer; border-radius:3px;">
                        Delete
                    </button>
                    {% else %}
                    <span style="color:#999; font-size:15px;">in use</span>
                    {% endif %}
                </td>
            </tr>
            {% endfor %}
        </tbody>
    </table>
</div>
""")

PAPER_DETAIL_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<style>
  .paper-header { margin-bottom: 24px; }
  .paper-header h1 { font-size: 22px; margin-bottom: 4px; }
  .paper-meta { color: var(--text-muted); font-size: 15px; line-height: 1.6; }
  .paper-meta a { color: var(--accent-mid); }
  .section-title { font-size: 18px; margin: 24px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--border); }
  .data-table { width: 100%; border-collapse: collapse; font-size: 14px; }
  .data-table th { text-align: left; padding: 6px 10px; border-bottom: 2px solid var(--border); color: var(--text-muted); font-weight: 600; }
  .data-table td { padding: 6px 10px; border-bottom: 1px solid var(--border); }
  .data-table tr:hover { background: rgba(255,255,255,0.03); }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 600; }
  .badge-new { background: #1b5e20; color: #a5d6a7; }
  .badge-redesc { background: #0d47a1; color: #90caf9; }
  .badge-combo { background: #4a148c; color: #ce93d8; }
  .badge-other { background: #424242; color: #bdbdbd; }
  .taxon-link { color: var(--accent); cursor: pointer; text-decoration: none; }
  .taxon-link:hover { text-decoration: underline; }
  .fig-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; }
  .fig-card { border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }
  .fig-card img { width: 100%; height: 160px; object-fit: cover; background: #111; }
  .fig-card .fig-caption { padding: 6px 8px; font-size: 12px; color: var(--text-muted); }
  .empty-msg { color: var(--text-dim); font-style: italic; padding: 8px 0; }
  .key-card { border: 1px solid var(--border); border-radius: 6px; padding: 12px; margin-bottom: 10px; }
  .key-card h4 { margin: 0 0 6px; font-size: 15px; }
  .key-card .key-meta { font-size: 13px; color: var(--text-muted); }
  .tag-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: 12px; font-size: 13px; margin: 2px; }
  .tag-pill.tag { background: #0d2818; color: #6ee7a0; border: 1px solid #1a4028; }
  .tag-pill.auto { background: #0d1a2e; color: #7ab8f5; border: 1px solid #1a2e4a; }
  .tag-pill.manual { background: #2a1a0d; color: #f5c87a; border: 1px solid #4a3018; }
  .tag-pill .remove-tag { cursor: pointer; opacity: 0.6; font-size: 14px; margin-left: 2px; }
  .tag-pill .remove-tag:hover { opacity: 1; }
  .tag-add { display: inline-flex; align-items: center; gap: 4px; margin-top: 4px; }
  .tag-add select { padding: 3px 6px; font-size: 13px; background: var(--surface-2); color: var(--text); border: 1px solid var(--border); border-radius: 4px; }
  .tag-add button { padding: 3px 10px; font-size: 13px; background: var(--accent-pale); color: var(--accent); border: 1px solid var(--border-hi); border-radius: 4px; cursor: pointer; }
</style>

<div class="paper-header">
  <h1 id="paper-title">Loading...</h1>
  <div class="paper-meta" id="paper-meta"></div>
  <div id="subfamily-tags" style="margin-top: 10px;"></div>
</div>

<div class="card" id="treatments-section" style="display:none">
  <h3 class="section-title">Treatments</h3>
  <table class="data-table" id="treatments-table">
    <thead>
      <tr><th>Taxon</th><th>Type</th><th>Distribution</th><th>Type Locality</th><th>Linked</th></tr>
    </thead>
    <tbody></tbody>
  </table>
</div>

<div class="card" id="species-section" style="display:none">
  <h3 class="section-title">Species from this Source</h3>
  <table class="data-table" id="species-table">
    <thead>
      <tr><th>Species</th><th>Author</th><th>Year</th><th>Genus</th><th>Subfamily</th></tr>
    </thead>
    <tbody></tbody>
  </table>
</div>

<div class="card" id="distributions-section" style="display:none">
  <h3 class="section-title">Distributions from this Source</h3>
  <table class="data-table" id="distributions-table">
    <thead>
      <tr><th>Species</th><th>Region</th></tr>
    </thead>
    <tbody></tbody>
  </table>
</div>

<div class="card" id="keys-section" style="display:none">
  <h3 class="section-title">Identification Keys</h3>
  <div id="keys-list"></div>
</div>

<div class="card" id="figures-section" style="display:none">
  <h3 class="section-title">Figures</h3>
  <div class="fig-grid" id="figures-grid"></div>
</div>

<script>
const sourceId = {{ source_id }};

function esc(s) { const d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; }

function treatBadge(t) {
  const map = {new_species:'badge-new', redescription:'badge-redesc', new_combination:'badge-combo'};
  const label = (t||'unknown').replace('_',' ');
  return '<span class="badge '+(map[t]||'badge-other')+'">'+esc(label)+'</span>';
}

fetch('/api/paper/' + sourceId)
  .then(r => r.json())
  .then(data => {
    // Header
    document.getElementById('paper-title').textContent = data.source.title || data.source.citation_key;
    let meta = '';
    if (data.source.authors) meta += esc(data.source.authors);
    if (data.source.year) meta += ' (' + data.source.year + ')';
    if (data.source.journal) meta += '. <em>' + esc(data.source.journal) + '</em>';
    if (data.source.volume) meta += ' ' + esc(data.source.volume);
    if (data.source.pages) meta += ': ' + esc(data.source.pages);
    if (data.source.doi) meta += '. <a href="https://doi.org/' + encodeURIComponent(data.source.doi) + '" target="_blank">' + esc(data.source.doi) + '</a>';
    document.getElementById('paper-meta').innerHTML = meta;

    // Treatments
    if (data.treatments.length) {
      document.getElementById('treatments-section').style.display = '';
      const tb = document.querySelector('#treatments-table tbody');
      data.treatments.forEach(t => {
        const name = '<em>' + esc(t.genus_name) + ' ' + esc(t.species_epithet) + '</em>' +
                     (t.author ? ' ' + esc(t.author) : '') + (t.year ? ', ' + t.year : '');
        const linked = t.linked_species_id
          ? '<a class="taxon-link" href="/browse#species-' + t.linked_species_id + '">linked</a>'
          : '<span style="color:#666">—</span>';
        tb.innerHTML += '<tr><td>' + name + '</td><td>' + treatBadge(t.treatment_type) +
          '</td><td>' + esc(t.distribution_text||'').substring(0,80) +
          '</td><td>' + esc(t.type_locality||'').substring(0,60) +
          '</td><td>' + linked + '</td></tr>';
      });
    }

    // Species
    if (data.species.length) {
      document.getElementById('species-section').style.display = '';
      const sb = document.querySelector('#species-table tbody');
      data.species.forEach(s => {
        sb.innerHTML += '<tr><td><a class="taxon-link" href="/browse#species-' + s.id + '"><em>' +
          esc(s.genus) + ' ' + esc(s.epithet) + '</em></a></td><td>' +
          esc(s.author||'') + '</td><td>' + (s.year||'') + '</td><td>' +
          esc(s.genus) + '</td><td>' + esc(s.subfamily||'') + '</td></tr>';
      });
    }

    // Distributions
    if (data.distributions.length) {
      document.getElementById('distributions-section').style.display = '';
      const db = document.querySelector('#distributions-table tbody');
      data.distributions.forEach(d => {
        db.innerHTML += '<tr><td><em>' + esc(d.genus) + ' ' + esc(d.epithet) + '</em></td><td>' +
          esc(d.region) + '</td></tr>';
      });
    }

    // Keys
    if (data.keys.length) {
      document.getElementById('keys-section').style.display = '';
      const kl = document.getElementById('keys-list');
      data.keys.forEach(k => {
        kl.innerHTML += '<div class="key-card"><h4>' + esc(k.title) + '</h4>' +
          '<div class="key-meta">' + esc(k.key_type||'') + ' key &middot; ' +
          k.num_couplets + ' couplets' +
          (k.scope_region ? ' &middot; ' + esc(k.scope_region) : '') + '</div></div>';
      });
    }

    // Figures
    if (data.figures.length) {
      document.getElementById('figures-section').style.display = '';
      const fg = document.getElementById('figures-grid');
      data.figures.forEach(f => {
        let html = '<div class="fig-card">';
        if (f.image_url) html += '<a href="' + esc(f.image_url) + '" target="_blank"><img src="' + esc(f.image_url) + '" loading="lazy" onerror="this.hidden=true"></a>';
        html += '<div class="fig-caption"><strong>' + esc(f.figure_label||'') + '</strong> ' +
          esc((f.caption||'').substring(0, 120)) + '</div></div>';
        fg.innerHTML += html;
      });
    }

    // Subfamily tags
    renderSubfamilyTags(data.subfamily_tags || [], data.all_subfamilies || []);

    // Show empty message if nothing
    if (!data.treatments.length && !data.species.length && !data.distributions.length &&
        !data.keys.length && !data.figures.length) {
      document.querySelector('.paper-header').insertAdjacentHTML('afterend',
        '<div class="card"><p class="empty-msg">No linked data found for this source.</p></div>');
    }
  })
  .catch(err => {
    document.getElementById('paper-title').textContent = 'Error loading paper';
    document.getElementById('paper-meta').textContent = err.message;
  });

let allSubfamilies = [];
function renderSubfamilyTags(tags, subfamilies) {
  allSubfamilies = subfamilies;
  const container = document.getElementById('subfamily-tags');
  let html = '<strong style="font-size:14px;color:var(--text-muted)">Subfamilies:</strong> ';
  if (tags.length === 0) {
    html += '<span style="color:var(--text-dim);font-size:13px;font-style:italic">none</span> ';
  }
  tags.forEach(t => {
    html += '<span class="tag-pill ' + esc(t.origin) + '">' + esc(t.name) +
      ' <span class="remove-tag" onclick="removeTag(' + t.id + ')" title="Remove">&times;</span></span>';
  });
  // Add selector
  const tagged = new Set(tags.map(t => t.id));
  const options = subfamilies.filter(s => !tagged.has(s.id));
  if (options.length) {
    html += '<span class="tag-add"><select id="add-tag-select"><option value="">+ add...</option>';
    options.forEach(s => { html += '<option value="' + s.id + '">' + esc(s.name) + '</option>'; });
    html += '</select></span>';
  }
  container.innerHTML = html;
  const sel = document.getElementById('add-tag-select');
  if (sel) sel.addEventListener('change', function() { if (this.value) addTag(parseInt(this.value)); });
}

function addTag(subfamilyId) {
  fetch('/api/paper/' + sourceId + '/subfamily-tag', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({subfamily_id: subfamilyId})
  }).then(() => location.reload());
}

function removeTag(subfamilyId) {
  fetch('/api/paper/' + sourceId + '/subfamily-tag', {
    method: 'DELETE', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({subfamily_id: subfamilyId})
  }).then(() => location.reload());
}
</script>
""")

ADD_SPECIES_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Add New Species</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <form method="post">
        <label>Genus</label>
        <input type="text" name="genus" id="genus" list="genera-list" required placeholder="Start typing...">
        <datalist id="genera-list">
            {% for g in genera %}
            <option value="{{ g }}">
            {% endfor %}
        </datalist>

        <label>Species Epithet (lowercase)</label>
        <input type="text" name="epithet" required pattern="[a-z]+" placeholder="rubricauda">

        <label>Author</label>
        <input type="text" name="author" required placeholder="Claridge">

        <label>Year</label>
        <input type="number" name="year" required min="1700" max="2100">

        <label>Source</label>
        <select name="source_key" required>
            <option value="">-- Select source --</option>
            {% for s in sources %}
            <option value="{{ s.citation_key }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
            {% endfor %}
        </select>

        <label>Original Genus (if different, optional)</label>
        <input type="text" name="original_genus" placeholder="Leave blank if described in current genus">

        <button type="submit">Add Species</button>
    </form>
</div>
""")

ADD_SYNONYM_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Add Species Synonym</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <form method="post">
        <h3>Valid Species (the accepted name)</h3>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
            <div>
                <label>Genus</label>
                <input type="text" name="genus" list="genera-list" required>
                <datalist id="genera-list">
                    {% for g in genera %}
                    <option value="{{ g }}">
                    {% endfor %}
                </datalist>
            </div>
            <div>
                <label>Epithet</label>
                <input type="text" name="epithet" required>
            </div>
        </div>

        <h3 style="margin-top: 20px;">Synonym Details</h3>
        <label>Synonym Epithet</label>
        <input type="text" name="syn_epithet" required pattern="[a-z]+">

        <label>Synonym Author</label>
        <input type="text" name="syn_author" required>

        <label>Synonym Year</label>
        <input type="number" name="syn_year" required min="1700" max="2100">

        <label>Original Genus of Synonym</label>
        <input type="text" name="original_genus" placeholder="e.g., Ichneumon">

        <label>Source</label>
        <select name="source_key" required>
            <option value="">-- Select source --</option>
            {% for s in sources %}
            <option value="{{ s.citation_key }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
            {% endfor %}
        </select>

        <button type="submit">Add Synonym</button>
    </form>
</div>
""")

ADD_DISTRIBUTION_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Add Distribution Record</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <form method="post">
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
            <div>
                <label>Genus</label>
                <input type="text" name="genus" list="genera-list" required>
                <datalist id="genera-list">
                    {% for g in genera %}
                    <option value="{{ g }}">
                    {% endfor %}
                </datalist>
            </div>
            <div>
                <label>Epithet</label>
                <input type="text" name="epithet" required>
            </div>
        </div>

        <label>Region</label>
        <input type="text" name="region" list="regions-list" required placeholder="e.g., Mexico, California, Ontario">
        <datalist id="regions-list">
            {% for r in regions %}
            <option value="{{ r }}">
            {% endfor %}
        </datalist>

        <label>Source</label>
        <select name="source_key" required>
            <option value="">-- Select source --</option>
            {% for s in sources %}
            <option value="{{ s.citation_key }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
            {% endfor %}
        </select>

        <button type="submit">Add Distribution</button>
    </form>
</div>
""")

ADD_HOST_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Add Host Record</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <h2>Parasitoid Species</h2>
    <form method="post">
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
            <div>
                <label>Parasitoid Genus</label>
                <input type="text" name="para_genus" list="genera-list" required placeholder="e.g., Coelichneumon">
                <datalist id="genera-list">
                    {% for g in genera %}
                    <option value="{{ g }}">
                    {% endfor %}
                </datalist>
            </div>
            <div>
                <label>Parasitoid Epithet</label>
                <input type="text" name="para_epithet" required placeholder="e.g., validus">
            </div>
        </div>

        <h2 style="margin-top: 25px;">Host Information</h2>

        <label>Host Family</label>
        <input type="text" name="host_family" list="families-list" required placeholder="e.g., Noctuidae, Geometridae">
        <datalist id="families-list">
            {% for f in families %}
            <option value="{{ f }}">
            {% endfor %}
        </datalist>

        <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px;">
            <div>
                <label>Host Genus (optional)</label>
                <input type="text" name="host_genus" placeholder="e.g., Agrotis">
            </div>
            <div>
                <label>Host Species (optional)</label>
                <input type="text" name="host_species" placeholder="e.g., ipsilon">
            </div>
            <div>
                <label>Host Subspecies (optional)</label>
                <input type="text" name="host_subspecies" placeholder="e.g., emmeli">
            </div>
        </div>

        <label>Plant Host (optional - what the host feeds on)</label>
        <input type="text" name="plant_host" placeholder="e.g., Zea mays, Quercus">

        <label>Source</label>
        <select name="source_key" required>
            <option value="">-- Select source --</option>
            {% for s in sources %}
            <option value="{{ s.citation_key }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
            {% endfor %}
        </select>

        <button type="submit">Add Host Record</button>
    </form>
</div>

<div class="card">
    <h2>Recent Host Records</h2>
    <table style="width:100%; font-size: 14px;">
        <tr style="background: #f0f0f0;"><th>Parasitoid</th><th>Host</th><th>Plant</th></tr>
        {% for h in recent_hosts %}
        <tr style="border-bottom: 1px solid #eee;">
            <td><em>{{ h.para_genus }} {{ h.para_epithet }}</em></td>
            <td>{{ h.host_family }}: <em>{{ h.host_genus or '' }} {{ h.host_species or '' }}{% if h.host_subspecies %} {{ h.host_subspecies }}{% endif %}</em></td>
            <td>{{ h.plant_host or '-' }}</td>
        </tr>
        {% endfor %}
        {% if not recent_hosts %}<tr><td colspan="3">No host records yet.</td></tr>{% endif %}
    </table>
</div>
""")

BATCH_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Batch Import</h1>

<div class="card">
    <h2>Paste Structured Data</h2>
    <p>Paste JSON output from a chatbot or use the format below. This allows bulk import of taxonomic changes from a paper.</p>

    <label>Source (required for all entries)</label>
    <select name="source_key" id="source_key">
        <option value="">-- Select source --</option>
        {% for s in sources %}
        <option value="{{ s.citation_key }}">{{ s.authors }}, {{ s.year }}{% if s.title %} — {{ s.title }}{% endif %}</option>
        {% endfor %}
    </select>

    <label>JSON Data</label>
    <textarea id="batch-json" rows="20" placeholder='{
  "new_genera": [
    {"name": "Capitojoppa", "author": "Claridge, Kaunisto & Sääksjärvi", "year": 2023, "tribe": "ICHNEUMONINI", "subfamily": "ICHNEUMONINAE"}
  ],
  "new_species": [
    {"genus": "Capitojoppa", "epithet": "amazonica", "author": "Claridge, Sääksjärvi & Kaunisto", "year": 2023}
  ],
  "new_synonyms": [
    {"genus": "Jethsura", "epithet": "pyriformis", "syn_epithet": "oldname", "syn_author": "Smith", "syn_year": 1900, "original_genus": "Ichneumon"}
  ],
  "distributions": [
    {"genus": "Capitojoppa", "epithet": "amazonica", "country": "Peru"},
    {"genus": "Capitojoppa", "epithet": "amazonica", "country": "United States", "state": "Florida"}
  ],
  "host_records": [
    {"genus": "Coelichneumon", "epithet": "validus", "host_family": "Noctuidae", "host_genus": "Agrotis", "host_species": "ipsilon", "host_subspecies": ""}
  ]
}'></textarea>

    <button type="button" onclick="previewBatch()">Preview</button>
    <button type="button" onclick="importBatch()" style="background: #28a745;">Import All</button>

    <div id="batch-preview"></div>
</div>

<div class="card">
    <h2>Example Format for Chatbots</h2>
    <p>Give this prompt to a chatbot along with a paper (full text or abstract):</p>
    <button type="button" onclick="copyPrompt()" style="margin-bottom: 10px;">Copy Prompt</button>
    <pre id="chatbot-prompt">Parse this taxonomic paper and output JSON with the following structure:
{
  "new_genera": [{"name": "...", "author": "...", "year": ..., "subfamily": "...", "tribe": "..."}],
  "new_species": [{"genus": "...", "epithet": "...", "author": "...", "year": ...}],  // genus and epithet SEPARATE
  "new_synonyms": [{"genus": "...", "epithet": "...", "syn_epithet": "...", "syn_author": "...", "syn_year": ..., "original_genus": "..."}],
  "distributions": [{"genus": "...", "epithet": "...", "country": "...", "state": "..."}],
  "host_records": [{"genus": "...", "epithet": "...", "host_family": "...", "host_genus": "...", "host_species": "...", "host_subspecies": "..."}]
}

Rules:
- Only include entries explicitly stated in the paper. Do not infer ranges, hosts, or synonymies.
- Use lowercase for all species epithets.
- Genus names must be capitalized (e.g. "Anisobas", not "anisobas").
- For new genera: name (capitalized), author(s), year, subfamily (ALL CAPS), tribe (ALL CAPS if known).
- For distributions:
  - Derive ONLY from "Material examined" specimen data — not from range descriptions.
  - Always provide "country" as the full English country name (e.g. "United States", "Russia", "United Kingdom").
  - Add "state" only when the paper explicitly names a state, province, or territory. Use the full name
    (e.g. "California", "Ontario", "Bavaria", "Primorsky Krai", "New South Wales", "Jalisco").
  - Omit "state" entirely for country-level records — do not set it to null or empty.
  - Create a SEPARATE entry for each distinct country/state combination.
  - Zoogeographic terms ("Neotropical", "Palearctic", "Afrotropical") are NOT valid distribution entries.
  - Do not assume endemism; capture every locality mentioned in specimen data.
- For host records: host_family required; host_genus and host_species only if explicitly stated.
  - If the host is a subspecies/trinomial, put the species epithet in host_species and the subspecies epithet in host_subspecies.
- Include empty arrays [] for categories with no entries.

IMPORTANT: Scan the "Material examined" section once per species to ensure all localities are captured.</pre>
</div>

<script>
function copyPrompt() {
    const prompt = document.getElementById('chatbot-prompt').innerText;
    navigator.clipboard.writeText(prompt).then(() => {
        event.target.textContent = 'Copied!';
        setTimeout(() => { event.target.textContent = 'Copy Prompt'; }, 2000);
    });
}

function previewBatch() {
    const json = document.getElementById('batch-json').value;
    const source = document.getElementById('source_key').value;
    const preview = document.getElementById('batch-preview');

    try {
        const data = JSON.parse(json);
        let html = '<h3>Preview:</h3>';

        if (data.new_genera) {
            html += '<h4>New Genera (' + data.new_genera.length + ')</h4>';
            data.new_genera.forEach(g => {
                html += '<div class="batch-item"><strong>' + g.name + '</strong> ' + g.author + ', ' + g.year + '</div>';
            });
        }

        if (data.new_species) {
            html += '<h4>New Species (' + data.new_species.length + ')</h4>';
            data.new_species.forEach(sp => {
                html += '<div class="batch-item">' + sp.genus + ' ' + sp.epithet + ' ' + sp.author + ', ' + sp.year + '</div>';
            });
        }

        if (data.new_synonyms) {
            html += '<h4>New Synonyms (' + data.new_synonyms.length + ')</h4>';
            data.new_synonyms.forEach(syn => {
                html += '<div class="batch-item">' + syn.syn_epithet + ' = ' + syn.genus + ' ' + syn.epithet + '</div>';
            });
        }

        if (data.distributions) {
            html += '<h4>Distributions (' + data.distributions.length + ')</h4>';
            data.distributions.forEach(d => {
                const loc = d.country ? (d.state ? d.country + ': ' + d.state : d.country) : (d.region || '?');
                html += '<div class="batch-item">' + d.genus + ' ' + d.epithet + ' — ' + loc + '</div>';
            });
        }

        if (data.host_records) {
            html += '<h4>Host Records (' + data.host_records.length + ')</h4>';
            data.host_records.forEach(h => {
                const host = ((h.host_genus || '') + ' ' + (h.host_species || '') + ' ' + (h.host_subspecies || '')).trim() || h.host_family;
                html += '<div class="batch-item">' + h.genus + ' ' + h.epithet + ' reared from ' + h.host_family + ': ' + host + '</div>';
            });
        }

        preview.innerHTML = html;
    } catch (e) {
        preview.innerHTML = '<div class="error">Invalid JSON: ' + e.message + '</div>';
    }
}

function importBatch() {
    const json = document.getElementById('batch-json').value;
    const source = document.getElementById('source_key').value;

    if (!source) {
        alert('Please select a source first');
        return;
    }

    fetch('/api/batch-import', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({source_key: source, data: JSON.parse(json)})
    })
    .then(r => r.json())
    .then(result => {
        const preview = document.getElementById('batch-preview');
        let html = '';
        if (result.success) {
            html = '<div class="success">' + result.message + '</div>';
        } else {
            html = '<div class="error">' + result.error + '</div>';
        }
        if (result.skipped && result.skipped.length > 0) {
            html += '<div class="error" style="margin-top:10px"><strong>Skipped items:</strong><ul style="margin:5px 0">';
            result.skipped.forEach(s => {
                html += '<li>' + s + '</li>';
            });
            html += '</ul></div>';
        }
        preview.innerHTML = html;
    });
}
</script>
""")

SEARCH_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Search Results: "{{ query }}"</h1>

<div class="card">
    <h2>Genera ({{ genera | length }})</h2>
    {% for g in genera %}
    <div style="padding: 5px 0; border-bottom: 1px solid #eee;">
        <strong>{{ g.name }}</strong>{% if g.subgenus %} ({{ g.subgenus }}){% endif %}
        {{ g.author }}, {{ g.year }} - {{ g.subfamily }}: {{ g.tribe }}
    </div>
    {% endfor %}
    {% if not genera %}<p>No genera found.</p>{% endif %}
</div>

<div class="card">
    <h2>Species ({{ species | length }})</h2>
    {% for s in species %}
    <div style="padding: 5px 0; border-bottom: 1px solid #eee;">
        <strong>{{ s.genus }} {{ s.epithet }}</strong> {{ s.author }}, {{ s.year }}
        {% if s.original_genus %}<span style="color:#666">(from {{ s.original_genus }})</span>{% endif %}
    </div>
    {% endfor %}
    {% if not species %}<p>No species found.</p>{% endif %}
</div>
""")

SOURCES_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<div style="display:flex; justify-content:space-between; align-items:center;">
    <h1>Sources</h1>
    <a href="/add-source" style="padding:6px 16px; background:var(--accent); color:white; border-radius:4px; text-decoration:none; font-size:14px;">+ Add Source</a>
</div>

<div class="card">
    <div style="display: grid; grid-template-columns: 2fr 1fr 1fr 1fr auto; gap: 10px; align-items: end;">
        <div>
            <label for="q">Search (author, title, DOI, citation key)</label>
            <input type="text" id="q" placeholder="Type to search..." oninput="triggerSearch()">
        </div>
        <div>
            <label for="origin">Origin</label>
            <select id="origin" onchange="triggerSearchNow()">
                <option value="">All</option>
                <option value="taxapad">Taxapad</option>
                <option value="zoobank">ZooBank</option>
                <option value="pensoft">Pensoft</option>
                <option value="manual">Manual / Other</option>
            </select>
        </div>
        <div>
            <label for="has_data">Has data</label>
            <select id="has_data" onchange="triggerSearchNow()">
                <option value="">Any</option>
                <option value="species">Species</option>
                <option value="distributions">Distributions</option>
                <option value="keys">Keys</option>
                <option value="treatments">Treatments</option>
                <option value="hosts">Hosts</option>
            </select>
        </div>
        <div>
            <label for="sort">Sort by</label>
            <select id="sort" onchange="triggerSearchNow()">
                <option value="recent">Most recent</option>
                <option value="year_desc">Year (newest)</option>
                <option value="year_asc">Year (oldest)</option>
                <option value="author">Author A-Z</option>
                <option value="most_data">Most data</option>
            </select>
        </div>
        <div>
            <button onclick="clearFilters()" style="margin-top:0; background:#666;">Clear</button>
        </div>
    </div>
</div>

<div class="card">
    <div id="status-line" style="color: #888; margin-bottom: 12px;">Loading...</div>
    <div id="results-list"></div>
    <div id="pagination" style="display:flex; justify-content:center; align-items:center; gap:15px; margin-top:15px;"></div>
</div>

<style>
  a.src-row { display: grid; grid-template-columns: 1fr auto; gap: 12px; padding: 12px 0;
             border-bottom: 1px solid var(--border); cursor: pointer; text-decoration: none; color: inherit; }
  .src-row:hover { background: rgba(255,255,255,0.03); }
  .src-key { font-family: monospace; font-size: 13px; color: var(--accent); margin-bottom: 2px; }
  .src-citation { font-size: 14px; line-height: 1.5; }
  .src-citation em { color: var(--text-muted); }
  .src-doi { font-size: 12px; color: var(--text-dim); }
  .src-badges { display: flex; gap: 6px; flex-wrap: wrap; align-items: start; justify-content: flex-end; }
  .origin-badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px;
                  font-weight: 600; white-space: nowrap; }
  .origin-taxapad { background: #1a237e; color: #9fa8da; }
  .origin-zoobank { background: #4a148c; color: #ce93d8; }
  .origin-pensoft { background: #004d40; color: #80cbc4; }
  .origin-manual { background: #424242; color: #bdbdbd; }
  .data-badge { display: inline-block; padding: 2px 7px; border-radius: 10px; font-size: 11px;
                color: #bbb; background: rgba(255,255,255,0.06); white-space: nowrap; }
  .data-badge strong { color: var(--accent); font-weight: 600; }
</style>

<script>
let searchTimer = null;
let currentPage = 1;

function triggerSearch() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { currentPage = 1; doSearch(); }, 400);
}
function triggerSearchNow() { currentPage = 1; doSearch(); }

function doSearch() {
    const params = new URLSearchParams();
    ['q','origin','has_data','sort'].forEach(f => {
        const v = document.getElementById(f).value.trim();
        if (v) params.set(f, v);
    });
    params.set('page', currentPage);

    fetch('/api/sources?' + params.toString())
        .then(r => r.json())
        .then(renderResults)
        .catch(err => { document.getElementById('status-line').textContent = 'Error: ' + err.message; });
}

function esc(s) { const d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; }

function originBadge(origin) {
    const cls = 'origin-' + (origin || 'manual');
    const labels = {taxapad:'Taxapad', zoobank:'ZooBank', pensoft:'Pensoft', manual:'Manual'};
    return '<span class="origin-badge ' + cls + '">' + (labels[origin] || origin || 'Manual') + '</span>';
}

function dataBadges(s) {
    let html = '';
    if (s.species_count) html += '<span class="data-badge"><strong>' + s.species_count + '</strong> spp</span>';
    if (s.distribution_count) html += '<span class="data-badge"><strong>' + s.distribution_count + '</strong> dist</span>';
    if (s.host_count) html += '<span class="data-badge"><strong>' + s.host_count + '</strong> hosts</span>';
    if (s.key_count) html += '<span class="data-badge"><strong>' + s.key_count + '</strong> keys</span>';
    if (s.treatment_count) html += '<span class="data-badge"><strong>' + s.treatment_count + '</strong> treat</span>';
    if (s.synonym_count) html += '<span class="data-badge"><strong>' + s.synonym_count + '</strong> syn</span>';
    return html;
}

function renderResults(data) {
    const start = (data.page - 1) * data.per_page + 1;
    const end = Math.min(data.page * data.per_page, data.total);
    document.getElementById('status-line').textContent = data.total === 0
        ? 'No sources found'
        : 'Showing ' + start + '\\u2013' + end + ' of ' + data.total.toLocaleString() + ' sources';

    const list = document.getElementById('results-list');
    list.innerHTML = '';
    data.results.forEach(s => {
        let citation = '';
        if (s.authors) citation += esc(s.authors);
        if (s.year) citation += ' (' + s.year + ')';
        if (s.title) citation += '. ' + esc(s.title);
        if (s.journal) citation += '. <em>' + esc(s.journal) + '</em>';
        if (s.volume) citation += ' ' + esc(s.volume);
        if (s.pages) citation += ': ' + esc(s.pages);

        let doi = '';
        if (s.doi && s.doi.startsWith('10.'))
            doi = '<div class="src-doi"><a href="https://doi.org/' + encodeURIComponent(s.doi) + '" target="_blank" onclick="event.stopPropagation()">' + esc(s.doi) + '</a></div>';
        else if (s.doi && s.doi.startsWith('urn:'))
            doi = '<div class="src-doi">' + esc(s.doi) + '</div>';

        const div = document.createElement('a');
        div.className = 'src-row';
        div.href = '/paper/' + s.id;
        div.innerHTML = '<div>'
            + '<div class="src-key">' + esc(s.citation_key) + '</div>'
            + '<div class="src-citation">' + (citation || '<em>No citation data</em>') + '</div>'
            + doi
            + '</div>'
            + '<div class="src-badges">' + originBadge(s.origin) + dataBadges(s) + '</div>';
        list.appendChild(div);
    });

    const pag = document.getElementById('pagination');
    if (data.pages <= 1) { pag.innerHTML = ''; return; }
    pag.innerHTML = '<button onclick="goPage(' + (data.page-1) + ')"' + (data.page<=1?' disabled':'') + ' style="margin:0">Prev</button>'
        + '<span>Page ' + data.page + ' of ' + data.pages + '</span>'
        + '<button onclick="goPage(' + (data.page+1) + ')"' + (data.page>=data.pages?' disabled':'') + ' style="margin:0">Next</button>';
}

function clearFilters() {
    document.getElementById('q').value = '';
    ['origin','has_data','sort'].forEach(f => document.getElementById(f).value = f==='sort'?'recent':'');
    currentPage = 1;
    doSearch();
}

function goPage(n) { currentPage = n; doSearch(); }

doSearch();
</script>
""")

EXPLORE_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Explore Species</h1>

<div class="card">
    <div style="margin-bottom: 10px;">
        <label for="q">Search (genus, species, or synonym names)</label>
        <input type="text" id="q" placeholder="Type to search..." oninput="triggerSearch()">
    </div>
    <div style="display: grid; grid-template-columns: 1fr 1fr 1fr 1fr; gap: 10px; margin-bottom: 10px;">
        <div>
            <label for="subfamily_id">Subfamily</label>
            <select id="subfamily_id" onchange="filterTribes(); triggerSearchNow()">
                <option value="">All</option>
                {% for sf in subfamilies %}
                <option value="{{ sf.id }}">{{ sf.name }}</option>
                {% endfor %}
            </select>
        </div>
        <div>
            <label for="tribe_id">Tribe</label>
            <select id="tribe_id" onchange="triggerSearchNow()">
                <option value="">All</option>
                {% for t in tribes %}
                <option value="{{ t.id }}" data-sf="{{ t.subfamily_id }}">{{ t.name }}</option>
                {% endfor %}
            </select>
        </div>
        <div>
            <label for="genus">Genus</label>
            <input type="text" id="genus" placeholder="Genus name..." oninput="triggerSearch()">
        </div>
        <div>
            <label for="species">Species epithet</label>
            <input type="text" id="species" placeholder="Epithet..." oninput="triggerSearch()">
        </div>
    </div>
    <div style="display: grid; grid-template-columns: 1fr 1fr 1fr 1fr; gap: 10px;">
        <div>
            <label for="region_id">Region</label>
            <select id="region_id" onchange="triggerSearchNow()">
                <option value="">All</option>
                {% for r in regions %}
                <option value="{{ r.id }}">{{ r.name }}</option>
                {% endfor %}
            </select>
        </div>
        <div>
            <label for="host">Host taxon</label>
            <input type="text" id="host" placeholder="Host family/genus/species..." oninput="triggerSearch()">
        </div>
        <div>
            <label for="status">Status</label>
            <select id="status" onchange="triggerSearchNow()">
                <option value="">All</option>
                <option value="valid">Valid</option>
                <option value="synonym">Synonym</option>
                <option value="homonym">Homonym</option>
                <option value="uncertain">Uncertain</option>
            </select>
        </div>
        <div style="display: flex; align-items: end;">
            <button onclick="clearFilters()" style="margin-top: 0; background: #666;">Clear Filters</button>
        </div>
    </div>
</div>

<div class="card">
    <div id="status-line" style="color: #666; margin-bottom: 10px;">Loading...</div>
    <table style="width: 100%; border-collapse: collapse;">
        <thead>
            <tr style="border-bottom: 2px solid #3d7344; text-align: left;">
                <th style="padding: 8px;">Subfamily</th>
                <th style="padding: 8px;">Tribe</th>
                <th style="padding: 8px;">Genus</th>
                <th style="padding: 8px;">Species</th>
                <th style="padding: 8px;">Author</th>
                <th style="padding: 8px;">Year</th>
                <th style="padding: 8px;">Status</th>
            </tr>
        </thead>
        <tbody id="results-body">
        </tbody>
    </table>
    <div id="pagination" style="display: flex; justify-content: center; align-items: center; gap: 15px; margin-top: 15px;">
    </div>
</div>

<script>
let searchTimer = null;
let currentPage = 1;
const allTribes = document.querySelectorAll('#tribe_id option[data-sf]');

function triggerSearch() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(doSearch, 400);
}

function triggerSearchNow() {
    clearTimeout(searchTimer);
    currentPage = 1;
    doSearch();
}

function doSearch() {
    currentPage = Math.max(1, currentPage);
    const params = new URLSearchParams();
    const fields = ['q', 'subfamily_id', 'tribe_id', 'genus', 'species', 'region_id', 'host', 'status'];
    fields.forEach(f => {
        const val = document.getElementById(f).value.trim();
        if (val) params.set(f, val);
    });
    params.set('page', currentPage);

    fetch('/api/explore?' + params.toString())
        .then(r => r.json())
        .then(renderResults)
        .catch(err => {
            document.getElementById('status-line').textContent = 'Error: ' + err.message;
        });
}

function renderResults(data) {
    const start = (data.page - 1) * data.per_page + 1;
    const end = Math.min(data.page * data.per_page, data.total);
    document.getElementById('status-line').textContent = data.total === 0
        ? 'No species found'
        : 'Showing ' + start + '\\u2013' + end + ' of ' + data.total.toLocaleString() + ' species';

    const tbody = document.getElementById('results-body');
    tbody.innerHTML = '';
    data.results.forEach(r => {
        const tr = document.createElement('tr');
        tr.style.borderBottom = '1px solid #eee';
        tr.style.cursor = 'default';
        tr.onmouseenter = () => tr.style.background = '#f0f8f0';
        tr.onmouseleave = () => tr.style.background = '';
        tr.innerHTML = '<td style="padding:6px 8px">' + esc(r.subfamily || '') + '</td>'
            + '<td style="padding:6px 8px">' + esc(r.tribe || '') + '</td>'
            + '<td style="padding:6px 8px"><i>' + esc(r.genus) + '</i></td>'
            + '<td style="padding:6px 8px"><i>' + esc(r.epithet) + '</i></td>'
            + '<td style="padding:6px 8px">' + esc(r.author || '') + '</td>'
            + '<td style="padding:6px 8px">' + (r.year || '') + '</td>'
            + '<td style="padding:6px 8px">' + esc(r.status || '') + '</td>';
        tbody.appendChild(tr);
    });

    const pag = document.getElementById('pagination');
    if (data.pages <= 1) { pag.innerHTML = ''; return; }
    pag.innerHTML = '<button onclick="goPage(' + (data.page - 1) + ')"' + (data.page <= 1 ? ' disabled' : '') + ' style="margin:0">Prev</button>'
        + '<span>Page ' + data.page + ' of ' + data.pages + '</span>'
        + '<button onclick="goPage(' + (data.page + 1) + ')"' + (data.page >= data.pages ? ' disabled' : '') + ' style="margin:0">Next</button>';
}

function esc(s) {
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

function filterTribes() {
    const sfId = document.getElementById('subfamily_id').value;
    const tribeSelect = document.getElementById('tribe_id');
    tribeSelect.value = '';
    allTribes.forEach(opt => {
        opt.style.display = (!sfId || opt.dataset.sf === sfId) ? '' : 'none';
    });
}

function clearFilters() {
    ['q', 'genus', 'species', 'host'].forEach(f => document.getElementById(f).value = '');
    ['subfamily_id', 'tribe_id', 'region_id', 'status'].forEach(f => document.getElementById(f).value = '');
    filterTribes();
    currentPage = 1;
    doSearch();
}

function goPage(n) {
    currentPage = n;
    doSearch();
}

// Initial load
doSearch();
</script>
""")

RECLASSIFY_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Taxonomic Reclassification</h1>

{% if message %}
<div class="{{ 'success' if success else 'error' }}">{{ message }}</div>
{% endif %}

<div class="card">
    <label>Operation Type</label>
    <select id="op-type" onchange="showOperation()">
        <option value="">-- Select operation --</option>
        <option value="move_genus">Move Genus (to different tribe/subfamily)</option>
        <option value="move_species">Move Species (to different genus)</option>
        <option value="promote_tribe">Promote Tribe to Subfamily</option>
        <option value="demote_subfamily">Demote Subfamily to Tribe</option>
        <option value="merge_tribes">Merge Tribes</option>
    </select>

    <div style="margin-top: 10px;">
        <label><input type="checkbox" id="is-correction"> This is a Taxapad correction (not a new taxonomic act)</label>
    </div>
</div>

<!-- Move Genus -->
<div class="card op-section" id="op-move_genus" style="display:none">
    <h2>Move Genus</h2>
    <label>Genus</label>
    <input type="text" id="mg-genus" list="genera-list" placeholder="Start typing..." onchange="lookupGenus()">
    <datalist id="genera-list">
        {% for g in genera %}
        <option value="{{ g.name }}" data-id="{{ g.id }}">
        {% endfor %}
    </datalist>
    <div id="mg-current" style="padding: 10px; margin: 10px 0; background: #f8f8f8; border-radius: 4px; display: none;">
        Current placement: <strong id="mg-current-text"></strong>
    </div>

    <label>New Subfamily</label>
    <select id="mg-subfamily" onchange="filterMgTribes()">
        <option value="">-- Select subfamily --</option>
        {% for sf in subfamilies %}
        <option value="{{ sf.id }}">{{ sf.name }}</option>
        {% endfor %}
    </select>

    <label>New Tribe</label>
    <select id="mg-tribe">
        <option value="">-- No tribe (tribeless placement) --</option>
        {% for t in tribes %}
        <option value="{{ t.id }}" data-subfamily="{{ t.subfamily_id or '' }}">{{ t.name }}</option>
        {% endfor %}
    </select>

    <label>Source</label>
    <select id="mg-source">
        <option value="">-- Select source --</option>
        {% for s in sources %}
        <option value="{{ s.id }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
        {% endfor %}
    </select>

    <label>Notes</label>
    <textarea id="mg-notes" rows="2" placeholder="Reason for reclassification..."></textarea>

    <button type="button" onclick="previewChange('move_genus')">Preview</button>
    <button type="button" onclick="executeChange('move_genus')" style="background: #28a745;">Apply Change</button>
    <div id="mg-preview" style="margin-top: 10px;"></div>
</div>

<!-- Move Species -->
<div class="card op-section" id="op-move_species" style="display:none">
    <h2>Move Species to Different Genus</h2>
    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
        <div>
            <label>Current Genus</label>
            <input type="text" id="ms-genus" list="genera-list" placeholder="Start typing...">
        </div>
        <div>
            <label>Epithet</label>
            <input type="text" id="ms-epithet" placeholder="e.g., rubricauda">
        </div>
    </div>

    <label>New Genus</label>
    <input type="text" id="ms-new-genus" list="genera-list" placeholder="Start typing...">

    <label>Source</label>
    <select id="ms-source">
        <option value="">-- Select source --</option>
        {% for s in sources %}
        <option value="{{ s.id }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
        {% endfor %}
    </select>

    <label>Notes</label>
    <textarea id="ms-notes" rows="2" placeholder="Reason for transfer..."></textarea>

    <button type="button" onclick="executeChange('move_species')" style="background: #28a745;">Apply Change</button>
    <div id="ms-preview" style="margin-top: 10px;"></div>
</div>

<!-- Promote Tribe -->
<div class="card op-section" id="op-promote_tribe" style="display:none">
    <h2>Promote Tribe to Subfamily</h2>
    <label>Tribe to Promote</label>
    <select id="pt-tribe" onchange="previewPromote()">
        <option value="">-- Select tribe --</option>
        {% for t in tribes %}
        <option value="{{ t.id }}">{{ t.name }} (in {{ t.subfamily_name }})</option>
        {% endfor %}
    </select>

    <div id="pt-preview-info" style="padding: 10px; margin: 10px 0; background: #f8f8f8; border-radius: 4px; display: none;"></div>

    <label>New Subfamily Author</label>
    <input type="text" id="pt-author" placeholder="Author(s) of the new subfamily">

    <label>New Subfamily Year</label>
    <input type="number" id="pt-year" min="1700" max="2100">

    <label>Source</label>
    <input type="hidden" id="pt-source">
    <input type="text" id="pt-source-filter" placeholder="Type keywords (author, year, title, key)..." oninput="filterSourceList('pt-source-filter', 'pt-source-list')" autocomplete="off">
    <div id="pt-source-list" style="max-height:220px; overflow-y:auto; border:1px solid #444; border-radius:4px; margin-top:4px;">
        {% for s in sources %}
        <div class="src-opt" data-id="{{ s.id }}" data-search="{{ ((s.citation_key or '') + ' ' + (s.authors or '') + ' ' + (s.year|string) + ' ' + (s.title or ''))|lower }}" onclick="pickSource('pt-source', 'pt-source-filter', 'pt-source-list', this)" style="padding:6px 8px; cursor:pointer; border-bottom:1px solid #2a2a2a;">
            <strong>{{ s.citation_key }}</strong> &mdash; {{ s.authors }}, {{ s.year }}{% if s.title %}<br><span style="color:#888; font-size:0.9em;">{{ s.title[:120] }}</span>{% endif %}
        </div>
        {% endfor %}
    </div>

    <label>Notes</label>
    <textarea id="pt-notes" rows="2" placeholder="Reason for promotion..."></textarea>

    <button type="button" onclick="executeChange('promote_tribe')" style="background: #28a745;">Apply Change</button>
    <div id="pt-result" style="margin-top: 10px;"></div>
</div>

<!-- Demote Subfamily -->
<div class="card op-section" id="op-demote_subfamily" style="display:none">
    <h2>Demote Subfamily to Tribe</h2>
    <label>Subfamily to Demote</label>
    <select id="ds-subfamily" onchange="previewDemote()">
        <option value="">-- Select subfamily --</option>
        {% for sf in subfamilies %}
        <option value="{{ sf.id }}">{{ sf.name }}</option>
        {% endfor %}
    </select>

    <div id="ds-preview-info" style="padding: 10px; margin: 10px 0; background: #f8f8f8; border-radius: 4px; display: none;"></div>

    <label>Target Subfamily (where the new tribe will go)</label>
    <select id="ds-target">
        <option value="">-- Select target subfamily --</option>
        {% for sf in subfamilies %}
        <option value="{{ sf.id }}">{{ sf.name }}</option>
        {% endfor %}
    </select>

    <label>New Tribe Author</label>
    <input type="text" id="ds-author" placeholder="Author(s)">

    <label>New Tribe Year</label>
    <input type="number" id="ds-year" min="1700" max="2100">

    <label>Source</label>
    <select id="ds-source">
        <option value="">-- Select source --</option>
        {% for s in sources %}
        <option value="{{ s.id }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
        {% endfor %}
    </select>

    <label>Notes</label>
    <textarea id="ds-notes" rows="2"></textarea>

    <button type="button" onclick="executeChange('demote_subfamily')" style="background: #28a745;">Apply Change</button>
    <div id="ds-result" style="margin-top: 10px;"></div>
</div>

<!-- Merge Tribes -->
<div class="card op-section" id="op-merge_tribes" style="display:none">
    <h2>Merge Tribes</h2>
    <label>Tribe to Absorb (will be deleted)</label>
    <select id="mt-source-tribe" onchange="previewMerge()">
        <option value="">-- Select tribe --</option>
        {% for t in tribes %}
        <option value="{{ t.id }}">{{ t.name }} (in {{ t.subfamily_name }})</option>
        {% endfor %}
    </select>

    <div id="mt-preview-info" style="padding: 10px; margin: 10px 0; background: #f8f8f8; border-radius: 4px; display: none;"></div>

    <label>Surviving Tribe (genera will move here)</label>
    <select id="mt-surviving-tribe">
        <option value="">-- Select tribe --</option>
        {% for t in tribes %}
        <option value="{{ t.id }}">{{ t.name }} (in {{ t.subfamily_name }})</option>
        {% endfor %}
    </select>

    <label>Source</label>
    <select id="mt-source">
        <option value="">-- Select source --</option>
        {% for s in sources %}
        <option value="{{ s.id }}">{{ s.citation_key }} - {{ s.authors }}, {{ s.year }}</option>
        {% endfor %}
    </select>

    <label>Notes</label>
    <textarea id="mt-notes" rows="2"></textarea>

    <button type="button" onclick="executeChange('merge_tribes')" style="background: #28a745;">Apply Change</button>
    <div id="mt-result" style="margin-top: 10px;"></div>
</div>

<!-- Change History -->
<div class="card">
    <h2>Recent Taxonomic Changes</h2>
    <table style="width:100%; font-size: 14px;">
        <tr style="background: #f0f0f0;">
            <th style="padding:5px">Date</th>
            <th style="padding:5px">Type</th>
            <th style="padding:5px">Taxon</th>
            <th style="padding:5px">Source</th>
            <th style="padding:5px">Notes</th>
        </tr>
        {% for c in changes %}
        <tr style="border-bottom: 1px solid var(--border);">
            <td style="padding:5px; white-space:nowrap;">{{ c.applied_at[:10] }}</td>
            <td style="padding:5px;"><span style="background:var(--accent-pale); color:var(--accent); padding:2px 6px; border-radius:3px; font-size:15px;">{{ c.change_type }}</span></td>
            <td style="padding:5px;"><strong>{{ c.taxon_name }}</strong> <span style="color:var(--text-muted)">({{ c.taxon_type }})</span></td>
            <td style="padding:5px;">{{ c.citation_key }}</td>
            <td style="padding:5px; color:var(--text-muted);">{{ c.notes or '' }}</td>
        </tr>
        {% endfor %}
        {% if not changes %}<tr><td colspan="5" style="padding:10px; color:var(--text-muted);">No taxonomic changes recorded yet.</td></tr>{% endif %}
    </table>
</div>

<script>
function showOperation() {
    document.querySelectorAll('.op-section').forEach(el => el.style.display = 'none');
    const op = document.getElementById('op-type').value;
    if (op) {
        document.getElementById('op-' + op).style.display = 'block';
    }
}

function filterMgTribes() {
    const sfId = document.getElementById('mg-subfamily').value;
    const tribeSelect = document.getElementById('mg-tribe');
    const options = tribeSelect.querySelectorAll('option[data-subfamily]');
    options.forEach(opt => {
        opt.style.display = (!sfId || opt.dataset.subfamily === sfId) ? '' : 'none';
    });
    tribeSelect.value = '';
}

function lookupGenus() {
    const name = document.getElementById('mg-genus').value;
    if (!name) return;
    fetch('/api/taxon-info?type=genus&name=' + encodeURIComponent(name))
        .then(r => r.json())
        .then(data => {
            if (data.error) return;
            const el = document.getElementById('mg-current');
            el.style.display = 'block';
            document.getElementById('mg-current-text').textContent =
                (data.subfamily || 'Unknown subfamily') + ' > ' + (data.tribe || 'No tribe') +
                ' (genus id: ' + data.id + ')';
            el.dataset.genusId = data.id;
        });
}

function filterSourceList(inputId, listId) {
    const q = document.getElementById(inputId).value.toLowerCase().trim();
    const terms = q.split(/\s+/).filter(Boolean);
    const list = document.getElementById(listId);
    for (const opt of list.querySelectorAll('.src-opt')) {
        const hay = opt.dataset.search || '';
        opt.style.display = terms.every(t => hay.includes(t)) ? '' : 'none';
    }
}

function pickSource(hiddenId, filterId, listId, el) {
    document.getElementById(hiddenId).value = el.dataset.id;
    const key = el.querySelector('strong').textContent;
    const rest = el.querySelector('strong').nextSibling ? el.querySelector('strong').nextSibling.textContent : '';
    document.getElementById(filterId).value = key + ' ' + rest.replace(/^[^A-Za-z0-9]+/, '').trim();
    const list = document.getElementById(listId);
    for (const o of list.querySelectorAll('.src-opt')) o.style.background = '';
    el.style.background = '#1e4620';
}

function previewPromote() {
    const tribeId = document.getElementById('pt-tribe').value;
    if (!tribeId) return;
    fetch('/api/reclassify-preview?op=promote_tribe&tribe_id=' + tribeId)
        .then(r => r.json())
        .then(data => {
            const el = document.getElementById('pt-preview-info');
            el.style.display = 'block';
            el.innerHTML = '<strong>' + data.genera_count + ' genera</strong> will be moved to the new subfamily:<br>' +
                data.genera_names.map(n => '<span style="margin-right:8px;">' + n + '</span>').join('');
            const aEl = document.getElementById('pt-author');
            const yEl = document.getElementById('pt-year');
            if (data.tribe_author && !aEl.value) aEl.value = data.tribe_author;
            if (data.tribe_year && !yEl.value) yEl.value = data.tribe_year;
            aEl.placeholder = data.tribe_author ? 'Inherited from tribe: ' + data.tribe_author : 'Author(s) of the new subfamily';
            if (data.tribe_year) yEl.placeholder = 'Inherited from tribe: ' + data.tribe_year;
        });
}

function previewDemote() {
    const sfId = document.getElementById('ds-subfamily').value;
    if (!sfId) return;
    fetch('/api/reclassify-preview?op=demote_subfamily&subfamily_id=' + sfId)
        .then(r => r.json())
        .then(data => {
            const el = document.getElementById('ds-preview-info');
            el.style.display = 'block';
            el.innerHTML = '<strong>' + data.genera_count + ' genera</strong> will be placed in the new tribe:<br>' +
                data.genera_names.map(n => '<span style="margin-right:8px;">' + n + '</span>').join('');
        });
}

function previewMerge() {
    const tribeId = document.getElementById('mt-source-tribe').value;
    if (!tribeId) return;
    fetch('/api/reclassify-preview?op=merge_tribes&tribe_id=' + tribeId)
        .then(r => r.json())
        .then(data => {
            const el = document.getElementById('mt-preview-info');
            el.style.display = 'block';
            el.innerHTML = '<strong>' + data.genera_count + ' genera</strong> will be moved:<br>' +
                data.genera_names.map(n => '<span style="margin-right:8px;">' + n + '</span>').join('');
        });
}

function executeChange(op) {
    const isCorrection = document.getElementById('is-correction').checked;
    let payload = {operation: op, is_correction: isCorrection};
    let resultDiv;

    if (op === 'move_genus') {
        const genusEl = document.getElementById('mg-current');
        payload.genus_id = parseInt(genusEl.dataset.genusId);
        payload.new_tribe_id = document.getElementById('mg-tribe').value || null;
        payload.new_subfamily_id = document.getElementById('mg-subfamily').value;
        payload.source_id = document.getElementById('mg-source').value;
        payload.notes = document.getElementById('mg-notes').value;
        resultDiv = document.getElementById('mg-preview');
        if (!payload.genus_id || !payload.new_subfamily_id || !payload.source_id) {
            resultDiv.innerHTML = '<div class="error">Please fill in genus, subfamily, and source.</div>';
            return;
        }
    } else if (op === 'move_species') {
        payload.genus = document.getElementById('ms-genus').value;
        payload.epithet = document.getElementById('ms-epithet').value;
        payload.new_genus = document.getElementById('ms-new-genus').value;
        payload.source_id = document.getElementById('ms-source').value;
        payload.notes = document.getElementById('ms-notes').value;
        resultDiv = document.getElementById('ms-preview');
        if (!payload.genus || !payload.epithet || !payload.new_genus || !payload.source_id) {
            resultDiv.innerHTML = '<div class="error">Please fill in all fields.</div>';
            return;
        }
    } else if (op === 'promote_tribe') {
        payload.tribe_id = document.getElementById('pt-tribe').value;
        payload.author = document.getElementById('pt-author').value;
        payload.year = document.getElementById('pt-year').value;
        payload.source_id = document.getElementById('pt-source').value;
        payload.notes = document.getElementById('pt-notes').value;
        resultDiv = document.getElementById('pt-result');
        if (!payload.tribe_id || !payload.source_id) {
            resultDiv.innerHTML = '<div class="error">Please select a tribe and source.</div>';
            return;
        }
    } else if (op === 'demote_subfamily') {
        payload.subfamily_id = document.getElementById('ds-subfamily').value;
        payload.target_subfamily_id = document.getElementById('ds-target').value;
        payload.author = document.getElementById('ds-author').value;
        payload.year = document.getElementById('ds-year').value;
        payload.source_id = document.getElementById('ds-source').value;
        payload.notes = document.getElementById('ds-notes').value;
        resultDiv = document.getElementById('ds-result');
        if (!payload.subfamily_id || !payload.target_subfamily_id || !payload.source_id) {
            resultDiv.innerHTML = '<div class="error">Please fill in all required fields.</div>';
            return;
        }
    } else if (op === 'merge_tribes') {
        payload.source_tribe_id = document.getElementById('mt-source-tribe').value;
        payload.surviving_tribe_id = document.getElementById('mt-surviving-tribe').value;
        payload.source_id = document.getElementById('mt-source').value;
        payload.notes = document.getElementById('mt-notes').value;
        resultDiv = document.getElementById('mt-result');
        if (!payload.source_tribe_id || !payload.surviving_tribe_id || !payload.source_id) {
            resultDiv.innerHTML = '<div class="error">Please fill in both tribes and source.</div>';
            return;
        }
    }

    if (payload.new_tribe_id) payload.new_tribe_id = parseInt(payload.new_tribe_id);
    if (payload.new_subfamily_id) payload.new_subfamily_id = parseInt(payload.new_subfamily_id);
    if (payload.source_id) payload.source_id = parseInt(payload.source_id);
    if (payload.tribe_id) payload.tribe_id = parseInt(payload.tribe_id);
    if (payload.subfamily_id) payload.subfamily_id = parseInt(payload.subfamily_id);
    if (payload.target_subfamily_id) payload.target_subfamily_id = parseInt(payload.target_subfamily_id);
    if (payload.source_tribe_id) payload.source_tribe_id = parseInt(payload.source_tribe_id);
    if (payload.surviving_tribe_id) payload.surviving_tribe_id = parseInt(payload.surviving_tribe_id);
    if (payload.year) payload.year = parseInt(payload.year);

    fetch('/api/reclassify', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
    })
    .then(r => r.json())
    .then(result => {
        if (result.success) {
            resultDiv.innerHTML = '<div class="success">' + result.message + '</div>';
            // Reload page after a short delay to refresh dropdowns and history
            setTimeout(() => location.reload(), 1500);
        } else {
            resultDiv.innerHTML = '<div class="error">' + result.error + '</div>';
        }
    })
    .catch(err => {
        resultDiv.innerHTML = '<div class="error">Request failed: ' + err.message + '</div>';
    });
}
</script>
""")


MANAGE_REGIONS_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Manage Regions</h1>

<div class="card" id="stats-card">
    <h2>Region Statistics</h2>
    <div id="stats-loading">Loading...</div>
</div>

<div class="card">
    <h2>Fix Hierarchy</h2>
    <p>Sets <code>parent_region_id</code> and <code>region_type</code> for all regions based on their names.
    Regions containing <code>-</code> are treated as subdivisions of the part before the dash.
    Regions with no parent and no dash are marked as countries.</p>
    <button type="button" onclick="fixHierarchy()">Fix Hierarchy</button>
    <div id="fix-result"></div>
</div>

<div class="card">
    <h2>Orphan Regions</h2>
    <p>These bare-name regions (e.g. "Florida", "Ontario") match subdivisions of canonical prefixed regions
    (e.g. "U.S.A.-Florida", "Canada-Ontario"). They can be merged into the canonical region.</p>
    <div id="orphan-loading">Loading...</div>
    <table id="orphan-table" style="display:none; width:100%; border-collapse:collapse;">
        <thead>
            <tr>
                <th style="text-align:left; padding:6px; border-bottom:1px solid #ccc;">Orphan Name</th>
                <th style="text-align:right; padding:6px; border-bottom:1px solid #ccc;">Dist.</th>
                <th style="text-align:left; padding:6px; border-bottom:1px solid #ccc;">Suggested Canonical</th>
                <th style="text-align:left; padding:6px; border-bottom:1px solid #ccc;">Action</th>
            </tr>
        </thead>
        <tbody id="orphan-tbody"></tbody>
    </table>
    <div id="orphan-empty" style="display:none; color:#666;">No orphan regions found.</div>
</div>

<script>
// Load stats on page load
fetch('/api/admin/region-stats')
    .then(r => r.json())
    .then(data => {
        let html = '<table style="border-collapse:collapse;">';
        html += '<tr><td style="padding:4px 12px 4px 0">Total regions:</td><td><strong>' + data.total + '</strong></td></tr>';
        html += '<tr><td style="padding:4px 12px 4px 0">Countries:</td><td>' + data.by_type.country + '</td></tr>';
        html += '<tr><td style="padding:4px 12px 4px 0">Subdivisions:</td><td>' + data.by_type.subdivision + '</td></tr>';
        html += '<tr><td style="padding:4px 12px 4px 0">Unknown type:</td><td>' + data.by_type.unknown + '</td></tr>';
        html += '<tr><td style="padding:4px 12px 4px 0">Have parent set:</td><td>' + data.with_parent + '</td></tr>';
        html += '</table>';
        document.getElementById('stats-loading').innerHTML = html;
    })
    .catch(e => { document.getElementById('stats-loading').innerHTML = '<div class="error">' + e.message + '</div>'; });

// Load orphans on page load
loadOrphans();

function loadOrphans() {
    document.getElementById('orphan-loading').style.display = '';
    document.getElementById('orphan-table').style.display = 'none';
    document.getElementById('orphan-empty').style.display = 'none';
    fetch('/api/admin/orphan-regions')
        .then(r => r.json())
        .then(data => {
            document.getElementById('orphan-loading').style.display = 'none';
            if (!data.orphans || data.orphans.length === 0) {
                document.getElementById('orphan-empty').style.display = '';
                return;
            }
            const tbody = document.getElementById('orphan-tbody');
            tbody.innerHTML = '';
            data.orphans.forEach(o => {
                const canonicalOptions = o.canonical.map(c =>
                    '<button onclick="mergeRegion(' + o.orphan_id + ',' + c.id + ',this)" style="margin-right:4px;margin-bottom:4px;">' + c.name + '</button>'
                ).join('');
                const tr = document.createElement('tr');
                tr.id = 'orphan-row-' + o.orphan_id;
                tr.innerHTML = '<td style="padding:6px;">' + o.name + '</td>' +
                    '<td style="padding:6px; text-align:right;">' + o.dist_count + '</td>' +
                    '<td style="padding:6px;">' + (canonicalOptions || '<em>none</em>') + '</td>' +
                    '<td style="padding:6px;"><span id="merge-status-' + o.orphan_id + '"></span></td>';
                tbody.appendChild(tr);
            });
            document.getElementById('orphan-table').style.display = '';
        })
        .catch(e => { document.getElementById('orphan-loading').innerHTML = '<div class="error">' + e.message + '</div>'; });
}

function mergeRegion(orphanId, canonicalId, btn) {
    const status = document.getElementById('merge-status-' + orphanId);
    status.textContent = 'Merging...';
    fetch('/api/admin/merge-region', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({orphan_id: orphanId, canonical_id: canonicalId})
    })
    .then(r => r.json())
    .then(data => {
        if (data.error) {
            status.innerHTML = '<span style="color:red">' + data.error + '</span>';
        } else {
            const row = document.getElementById('orphan-row-' + orphanId);
            if (row) row.remove();
            const remaining = document.getElementById('orphan-tbody').children.length;
            if (remaining === 0) {
                document.getElementById('orphan-table').style.display = 'none';
                document.getElementById('orphan-empty').style.display = '';
            }
        }
    })
    .catch(e => { status.innerHTML = '<span style="color:red">' + e.message + '</span>'; });
}

function fixHierarchy() {
    const resultDiv = document.getElementById('fix-result');
    resultDiv.textContent = 'Working...';
    fetch('/api/admin/fix-region-hierarchy', {method: 'POST'})
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                resultDiv.innerHTML = '<div class="error">' + data.error + '</div>';
            } else {
                resultDiv.innerHTML = '<div class="success">Updated ' + data.updated + ' regions. Reload to see updated stats.</div>';
                loadOrphans();
            }
        })
        .catch(e => { resultDiv.innerHTML = '<div class="error">' + e.message + '</div>'; });
}
</script>
""")


# ============== Routes ==============

@app.route("/")
def dashboard():
    conn = get_db()
    cur = conn.cursor()

    stats = []
    for table, label in [("subfamilies", "Subfamilies"), ("sources", "Sources"), ("genera", "Genera"), ("species", "Species"),
                         ("species_synonyms", "Synonyms"), ("distributions", "Distributions"),
                         ("host_records", "Host Records")]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        stats.append({"label": label, "count": cur.fetchone()[0]})

    cur.execute("SELECT id, citation_key, authors, year, title FROM sources ORDER BY id DESC LIMIT 5")
    recent_sources = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(DASHBOARD_TEMPLATE, stats=stats, recent_sources=recent_sources)


@app.route("/add-source", methods=["GET", "POST"])
def add_source():
    message = None
    success = False

    if request.method == "POST":
        conn = get_db()
        cur = conn.cursor()
        try:
            citation_key = request.form["citation_key"]
            cur.execute("""
                INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (citation_key, request.form["authors"],
                  int(request.form["year"]), request.form["title"],
                  request.form.get("journal") or None,
                  request.form.get("volume") or None,
                  request.form.get("pages") or None,
                  request.form.get("doi") or None,
                  request.form.get("notes") or None))
            conn.commit()
            message = f"Added source: {citation_key}"
            success = True
        except sqlite3.IntegrityError:
            # Find next available suffix
            base_key = request.form["citation_key"].rstrip('abcdefghij')
            cur.execute("SELECT citation_key FROM sources WHERE citation_key LIKE ?", (base_key + '%',))
            existing = [r[0] for r in cur.fetchall()]
            for suffix in ['', 'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j']:
                candidate = base_key + suffix
                if candidate not in existing:
                    message = f"Source '{request.form['citation_key']}' already exists. Try: {candidate}"
                    break
            else:
                message = f"Source '{request.form['citation_key']}' already exists"
        except Exception as e:
            message = str(e)
        conn.close()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.id, s.citation_key, s.authors, s.year, s.title,
            (SELECT COUNT(*) FROM subfamilies WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM tribes WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM genera WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM species WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM subspecies WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM genus_synonyms WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM species_synonyms WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM distributions WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM host_records WHERE source_id = s.id) +
            (SELECT COUNT(*) FROM taxonomic_changes WHERE source_id = s.id) AS usage_count
        FROM sources s
        ORDER BY s.year DESC, s.citation_key
    """)
    all_sources = [dict(r) for r in cur.fetchall()]
    conn.close()

    return render_template_string(ADD_SOURCE_TEMPLATE, message=message, success=success,
                                  all_sources=all_sources)


@app.route("/api/admin/delete-source", methods=["POST"])
def api_delete_source():
    source_id = request.json.get("id")
    if not source_id:
        return jsonify({"error": "id required"}), 400

    conn = get_db()
    cur = conn.cursor()

    # Check usage across all referencing tables
    cur.execute("""
        SELECT
            (SELECT COUNT(*) FROM subfamilies WHERE source_id = ?) +
            (SELECT COUNT(*) FROM tribes WHERE source_id = ?) +
            (SELECT COUNT(*) FROM genera WHERE source_id = ?) +
            (SELECT COUNT(*) FROM species WHERE source_id = ?) +
            (SELECT COUNT(*) FROM subspecies WHERE source_id = ?) +
            (SELECT COUNT(*) FROM genus_synonyms WHERE source_id = ?) +
            (SELECT COUNT(*) FROM species_synonyms WHERE source_id = ?) +
            (SELECT COUNT(*) FROM distributions WHERE source_id = ?) +
            (SELECT COUNT(*) FROM host_records WHERE source_id = ?) +
            (SELECT COUNT(*) FROM taxonomic_changes WHERE source_id = ?)
    """, (source_id,) * 10)
    usage = cur.fetchone()[0]

    if usage > 0:
        conn.close()
        return jsonify({"error": f"Cannot delete: source is referenced by {usage} record(s)."})

    cur.execute("DELETE FROM sources WHERE id = ?", (source_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": source_id})


@app.route("/paper/<int:source_id>")
def paper_detail(source_id):
    return render_template_string(PAPER_DETAIL_TEMPLATE, source_id=source_id)


@app.route("/api/paper/<int:source_id>")
def api_paper_detail(source_id):
    """Return all data linked to a source/paper."""
    conn = get_db()
    cur = conn.cursor()

    # Source info
    source = cur.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not source:
        conn.close()
        return jsonify({"error": "Source not found"}), 404

    result = {"source": dict(source)}

    # Pensoft article info (if linked)
    pa = cur.execute(
        "SELECT id, pensoft_id, journal FROM pensoft_articles WHERE source_id=?",
        (source_id,)
    ).fetchone()
    article_id = pa["id"] if pa else None
    
    # If no source_id linked, try to get pensoft article by DOI
    if not article_id and source["doi"]:
        pa = cur.execute(
            "SELECT id, pensoft_id, journal FROM pensoft_articles WHERE doi=?",
            (source["doi"],)
        ).fetchone()
        article_id = pa["id"] if pa else None

    # Treatments from pensoft
    treatments = []
    if article_id:
        treatments = [dict(r) for r in cur.execute("""
            SELECT id, treatment_type, genus_name, species_epithet, author, year,
                   linked_species_id, type_locality, distribution_text
            FROM pensoft_treatments WHERE pensoft_article_id=?
            ORDER BY genus_name, species_epithet
        """, (article_id,)).fetchall()]
    result["treatments"] = treatments

    # Species created from this source
    species = [dict(r) for r in cur.execute("""
        SELECT s.id, s.epithet, s.author, s.year, g.name AS genus,
               sf.name AS subfamily
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE s.source_id = ?
        ORDER BY g.name, s.epithet
    """, (source_id,)).fetchall()]
    result["species"] = species

    # Distributions from this source
    distributions = [dict(r) for r in cur.execute("""
        SELECT s.id AS species_id, g.name AS genus, s.epithet, r.name AS region
        FROM distributions d
        JOIN species s ON d.species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN regions r ON d.region_id = r.id
        WHERE d.source_id = ?
        ORDER BY g.name, s.epithet, r.name
    """, (source_id,)).fetchall()]
    result["distributions"] = distributions

    # Identification keys
    keys = [dict(r) for r in cur.execute("""
        SELECT id, title, key_type, scope_region, num_couplets
        FROM identification_keys WHERE source_id=?
        ORDER BY title
    """, (source_id,)).fetchall()]
    result["keys"] = keys

    # Figures from pensoft
    figures = []
    if article_id:
        for r in cur.execute("""
            SELECT figure_label, caption, image_url
            FROM pensoft_figures WHERE pensoft_article_id=?
            ORDER BY figure_label
        """, (article_id,)).fetchall():
            fig = dict(r)
            # Resolve relative filenames to full Pensoft CDN URLs
            url = fig.get("image_url") or ""
            if url and not url.startswith("http"):
                fig["image_url"] = f"https://binary.pensoft.net/fig/{url}"
            figures.append(fig)
    result["figures"] = figures

    # Subfamily tags from source_subfamilies
    try:
        subfamily_tags = [dict(r) for r in cur.execute("""
            SELECT sf.id, sf.name, ss.origin
            FROM source_subfamilies ss
            JOIN subfamilies sf ON ss.subfamily_id = sf.id
            WHERE ss.source_id = ?
            ORDER BY sf.name
        """, (source_id,)).fetchall()]
    except sqlite3.OperationalError:
        subfamily_tags = []
    result["subfamily_tags"] = subfamily_tags

    # All subfamilies for the tag selector
    all_subfamilies = [dict(r) for r in cur.execute(
        "SELECT id, name FROM subfamilies ORDER BY name"
    ).fetchall()]
    result["all_subfamilies"] = all_subfamilies

    conn.close()
    return jsonify(result)


@app.route("/api/paper/<int:source_id>/subfamily-tag", methods=["POST"])
def api_add_subfamily_tag(source_id):
    """Add a subfamily tag to a source."""
    payload = request.json
    subfamily_id = payload.get("subfamily_id")
    if not subfamily_id:
        return jsonify({"error": "subfamily_id required"}), 400
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'manual')",
            (source_id, subfamily_id),
        )
        conn.commit()
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e)}), 500
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/paper/<int:source_id>/subfamily-tag", methods=["DELETE"])
def api_remove_subfamily_tag(source_id):
    """Remove a subfamily tag from a source."""
    payload = request.json
    subfamily_id = payload.get("subfamily_id")
    if not subfamily_id:
        return jsonify({"error": "subfamily_id required"}), 400
    conn = get_db()
    conn.execute(
        "DELETE FROM source_subfamilies WHERE source_id = ? AND subfamily_id = ?",
        (source_id, subfamily_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/sources")
def sources_page():
    return render_template_string(SOURCES_TEMPLATE)


@app.route("/api/sources")
def api_sources():
    """Search and list sources with data counts and provenance."""
    conn = get_db()
    cur = conn.cursor()

    q = request.args.get("q", "").strip()
    origin = request.args.get("origin", "")
    has_data = request.args.get("has_data", "")
    sort = request.args.get("sort", "recent")
    page = int(request.args.get("page", 1))
    per_page = 30

    # Build the query with data counts
    base = """
        SELECT s.*,
            (SELECT COUNT(*) FROM species WHERE source_id = s.id) AS species_count,
            (SELECT COUNT(*) FROM distributions WHERE source_id = s.id) AS distribution_count,
            (SELECT COUNT(*) FROM host_records WHERE source_id = s.id) AS host_count,
            (SELECT COUNT(*) FROM identification_keys WHERE source_id = s.id) AS key_count,
            (SELECT COUNT(*) FROM species_synonyms WHERE source_id = s.id)
              + (SELECT COUNT(*) FROM genus_synonyms WHERE source_id = s.id) AS synonym_count,
            (SELECT COUNT(*) FROM pensoft_treatments pt
             JOIN pensoft_articles pa ON pt.pensoft_article_id = pa.id
             WHERE pa.source_id = s.id) AS treatment_count,
            CASE
                WHEN s.citation_key = 'taxapad_2016' THEN 'taxapad'
                WHEN s.doi LIKE 'urn:lsid:zoobank%' THEN 'zoobank'
                WHEN s.citation_key LIKE '%pensoft%'
                     OR EXISTS (SELECT 1 FROM pensoft_articles pa WHERE pa.source_id = s.id)
                     THEN 'pensoft'
                ELSE 'manual'
            END AS origin
        FROM sources s
    """

    where_clauses = []
    params = []

    if q:
        where_clauses.append(
            "(s.authors LIKE ? OR s.title LIKE ? OR s.doi LIKE ? OR s.citation_key LIKE ?)"
        )
        pat = f"%{q}%"
        params.extend([pat, pat, pat, pat])

    if origin:
        if origin == "taxapad":
            where_clauses.append("s.citation_key = 'taxapad_2016'")
        elif origin == "zoobank":
            where_clauses.append("s.doi LIKE 'urn:lsid:zoobank%'")
        elif origin == "pensoft":
            where_clauses.append(
                "(s.citation_key LIKE '%pensoft%' "
                "OR EXISTS (SELECT 1 FROM pensoft_articles pa WHERE pa.source_id = s.id))"
            )
        elif origin == "manual":
            where_clauses.append(
                "s.citation_key != 'taxapad_2016' "
                "AND (s.doi IS NULL OR s.doi NOT LIKE 'urn:lsid:zoobank%') "
                "AND s.citation_key NOT LIKE '%pensoft%' "
                "AND NOT EXISTS (SELECT 1 FROM pensoft_articles pa WHERE pa.source_id = s.id)"
            )

    if has_data:
        data_map = {
            "species": "(SELECT COUNT(*) FROM species WHERE source_id = s.id) > 0",
            "distributions": "(SELECT COUNT(*) FROM distributions WHERE source_id = s.id) > 0",
            "keys": "(SELECT COUNT(*) FROM identification_keys WHERE source_id = s.id) > 0",
            "treatments": "EXISTS (SELECT 1 FROM pensoft_treatments pt JOIN pensoft_articles pa ON pt.pensoft_article_id = pa.id WHERE pa.source_id = s.id)",
            "hosts": "(SELECT COUNT(*) FROM host_records WHERE source_id = s.id) > 0",
        }
        if has_data in data_map:
            where_clauses.append(data_map[has_data])

    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    # Count
    cur.execute(f"SELECT COUNT(*) FROM sources s {where_sql}", params)
    total = cur.fetchone()[0]

    # Sort
    order_map = {
        "recent": "s.id DESC",
        "year_desc": "s.year DESC NULLS LAST, s.id DESC",
        "year_asc": "s.year ASC NULLS LAST, s.id ASC",
        "author": "s.authors ASC NULLS LAST, s.year ASC",
        "most_data": "(SELECT COUNT(*) FROM species WHERE source_id=s.id) + (SELECT COUNT(*) FROM distributions WHERE source_id=s.id) DESC, s.id DESC",
    }
    order_sql = order_map.get(sort, "s.id DESC")

    offset = (page - 1) * per_page
    full_query = f"{base} {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?"
    cur.execute(full_query, params + [per_page, offset])
    results = [dict(r) for r in cur.fetchall()]

    conn.close()
    return jsonify({
        "results": results,
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": max(1, (total + per_page - 1) // per_page),
    })


@app.route("/add-genus", methods=["GET", "POST"])
def add_genus():
    conn = get_db()
    cur = conn.cursor()
    message = None
    success = False

    if request.method == "POST":
        try:
            # Get source_id
            cur.execute("SELECT id FROM sources WHERE citation_key = ?", (request.form["source_key"],))
            source = cur.fetchone()
            if not source:
                raise ValueError("Source not found")

            # Get tribe_id if provided
            tribe_id = request.form.get("tribe_id") or None

            # Determine subfamily_id
            subfamily_id = None
            if tribe_id:
                cur.execute("SELECT subfamily_id FROM tribes WHERE id = ?", (tribe_id,))
                tribe_row = cur.fetchone()
                if tribe_row:
                    subfamily_id = tribe_row[0]
            if not subfamily_id:
                subfamily_id = request.form.get("subfamily_id") or None

            subgenus = request.form.get("subgenus") or None

            # Check if genus already exists
            cur.execute("SELECT id FROM genera WHERE name = ?", (request.form["name"],))
            if cur.fetchone():
                raise ValueError(f"Genus '{request.form['name']}' already exists")

            cur.execute("""
                INSERT INTO genera (tribe_id, subfamily_id, name, subgenus, author, year, source_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (tribe_id, subfamily_id, request.form["name"], subgenus, request.form["author"],
                  int(request.form["year"]), source[0]))
            conn.commit()
            message = f"Added genus: {request.form['name']} {request.form['author']}, {request.form['year']}"
            success = True
        except Exception as e:
            message = str(e)

    cur.execute("SELECT id, name FROM subfamilies ORDER BY name")
    subfamilies = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, name, subfamily_id FROM tribes ORDER BY name")
    tribes = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT citation_key, authors, year FROM sources ORDER BY year DESC, citation_key")
    sources = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(ADD_GENUS_TEMPLATE, subfamilies=subfamilies, tribes=tribes,
                                  sources=sources, message=message, success=success)


@app.route("/add-species", methods=["GET", "POST"])
def add_species():
    conn = get_db()
    cur = conn.cursor()
    message = None
    success = False

    if request.method == "POST":
        try:
            # Get genus_id
            cur.execute("SELECT id FROM genera WHERE name = ?", (request.form["genus"],))
            genus = cur.fetchone()
            if not genus:
                raise ValueError(f"Genus '{request.form['genus']}' not found")

            # Get source_id
            cur.execute("SELECT id FROM sources WHERE citation_key = ?", (request.form["source_key"],))
            source = cur.fetchone()
            if not source:
                raise ValueError(f"Source not found")

            original_genus = request.form.get("original_genus") or None

            cur.execute("""
                INSERT INTO species (genus_id, epithet, author, year, original_genus, source_id)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (genus[0], request.form["epithet"], request.form["author"],
                  int(request.form["year"]), original_genus, source[0]))
            conn.commit()
            message = f"Added: {request.form['genus']} {request.form['epithet']}"
            success = True
        except Exception as e:
            message = str(e)

    cur.execute("SELECT DISTINCT name FROM genera ORDER BY name")
    genera = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT citation_key, authors, year FROM sources ORDER BY year DESC, citation_key")
    sources = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(ADD_SPECIES_TEMPLATE, genera=genera, sources=sources,
                                  message=message, success=success)


@app.route("/add-synonym", methods=["GET", "POST"])
def add_synonym():
    conn = get_db()
    cur = conn.cursor()
    message = None
    success = False

    if request.method == "POST":
        try:
            # Find valid species
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (request.form["genus"], request.form["epithet"]))
            species = cur.fetchone()
            if not species:
                raise ValueError(f"Species '{request.form['genus']} {request.form['epithet']}' not found")

            # Get source_id
            cur.execute("SELECT id FROM sources WHERE citation_key = ?", (request.form["source_key"],))
            source = cur.fetchone()
            if not source:
                raise ValueError("Source not found")

            original_genus = request.form.get("original_genus") or None

            cur.execute("""
                INSERT INTO species_synonyms
                (valid_species_id, synonym_epithet, author, year, original_genus, source_id)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (species[0], request.form["syn_epithet"], request.form["syn_author"],
                  int(request.form["syn_year"]), original_genus, source[0]))
            conn.commit()
            message = f"Added synonym: {request.form['syn_epithet']} = {request.form['genus']} {request.form['epithet']}"
            success = True
        except Exception as e:
            message = str(e)

    cur.execute("SELECT DISTINCT name FROM genera ORDER BY name")
    genera = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT citation_key, authors, year FROM sources ORDER BY year DESC")
    sources = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(ADD_SYNONYM_TEMPLATE, genera=genera, sources=sources,
                                  message=message, success=success)


@app.route("/add-distribution", methods=["GET", "POST"])
def add_distribution():
    conn = get_db()
    cur = conn.cursor()
    message = None
    success = False

    if request.method == "POST":
        try:
            # Find species
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (request.form["genus"], request.form["epithet"]))
            species = cur.fetchone()
            if not species:
                raise ValueError(f"Species not found")

            # Get or create region
            cur.execute("SELECT id FROM regions WHERE name = ?", (request.form["region"],))
            region = cur.fetchone()
            if not region:
                cur.execute("INSERT INTO regions (name, region_type) VALUES (?, 'unknown')",
                           (request.form["region"],))
                region_id = cur.lastrowid
            else:
                region_id = region[0]

            # Get source_id
            cur.execute("SELECT id FROM sources WHERE citation_key = ?", (request.form["source_key"],))
            source = cur.fetchone()
            if not source:
                raise ValueError("Source not found")

            cur.execute("""
                INSERT OR IGNORE INTO distributions (species_id, region_id, source_id)
                VALUES (?, ?, ?)
            """, (species[0], region_id, source[0]))
            conn.commit()
            message = f"Added: {request.form['genus']} {request.form['epithet']} in {request.form['region']}"
            success = True
        except Exception as e:
            message = str(e)

    cur.execute("SELECT DISTINCT name FROM genera ORDER BY name")
    genera = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT DISTINCT name FROM regions ORDER BY name")
    regions = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT citation_key, authors, year FROM sources ORDER BY year DESC")
    sources = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(ADD_DISTRIBUTION_TEMPLATE, genera=genera, regions=regions,
                                  sources=sources, message=message, success=success)


@app.route("/add-host", methods=["GET", "POST"])
def add_host():
    conn = get_db()
    cur = conn.cursor()
    message = None
    success = False

    if request.method == "POST":
        try:
            # Find parasitoid species
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (request.form["para_genus"], request.form["para_epithet"]))
            parasitoid = cur.fetchone()
            if not parasitoid:
                raise ValueError(f"Parasitoid species '{request.form['para_genus']} {request.form['para_epithet']}' not found")

            # Get source_id
            cur.execute("SELECT id FROM sources WHERE citation_key = ?", (request.form["source_key"],))
            source = cur.fetchone()
            if not source:
                raise ValueError("Source not found")

            # Get or create host taxon
            host_family = request.form["host_family"]
            host_genus = request.form.get("host_genus") or None
            host_species = request.form.get("host_species") or None
            host_subspecies = request.form.get("host_subspecies") or None
            plant_host = request.form.get("plant_host") or None

            cur.execute("""
                SELECT id FROM host_taxa
                WHERE family = ? AND (genus = ? OR (genus IS NULL AND ? IS NULL))
                AND (species = ? OR (species IS NULL AND ? IS NULL))
                AND (subspecies = ? OR (subspecies IS NULL AND ? IS NULL))
                AND (plant_host = ? OR (plant_host IS NULL AND ? IS NULL))
            """, (host_family, host_genus, host_genus, host_species, host_species, host_subspecies, host_subspecies, plant_host, plant_host))
            host = cur.fetchone()

            if host:
                host_id = host[0]
            else:
                cur.execute("""
                    INSERT INTO host_taxa (family, genus, species, subspecies, plant_host)
                    VALUES (?, ?, ?, ?, ?)
                """, (host_family, host_genus, host_species, host_subspecies, plant_host))
                host_id = cur.lastrowid

            # Insert host record
            cur.execute("""
                INSERT OR IGNORE INTO host_records (parasitoid_species_id, host_id, source_id)
                VALUES (?, ?, ?)
            """, (parasitoid[0], host_id, source[0]))

            conn.commit()
            host_name = f"{host_genus or ''} {host_species or ''} {host_subspecies or ''}".strip() or host_family
            message = f"Added: {request.form['para_genus']} {request.form['para_epithet']} reared from {host_name}"
            success = True
        except Exception as e:
            message = str(e)

    # Get data for dropdowns
    cur.execute("SELECT DISTINCT name FROM genera ORDER BY name")
    genera = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT DISTINCT family FROM host_taxa WHERE family IS NOT NULL ORDER BY family")
    families = [r[0] for r in cur.fetchall()]

    cur.execute("SELECT citation_key, authors, year FROM sources ORDER BY year DESC")
    sources = [dict(r) for r in cur.fetchall()]

    # Get recent host records
    cur.execute("""
        SELECT g.name as para_genus, s.epithet as para_epithet,
               h.family as host_family, h.genus as host_genus, h.species as host_species, h.subspecies as host_subspecies, h.plant_host
        FROM host_records hr
        JOIN species s ON hr.parasitoid_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN host_taxa h ON hr.host_id = h.id
        ORDER BY hr.id DESC
        LIMIT 10
    """)
    recent_hosts = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(ADD_HOST_TEMPLATE, genera=genera, families=families,
                                  sources=sources, recent_hosts=recent_hosts,
                                  message=message, success=success)


@app.route("/batch")
def batch():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT citation_key, authors, year, title FROM sources ORDER BY year DESC")
    sources = [dict(r) for r in cur.fetchall()]
    conn.close()
    return render_template_string(BATCH_TEMPLATE, sources=sources)


@app.route("/search")
def search():
    query = request.args.get("q", "")
    conn = get_db()
    cur = conn.cursor()

    pattern = f"%{query}%"

    cur.execute("""
        SELECT g.name, g.subgenus, g.author, g.year, t.name as tribe, sf.name as subfamily
        FROM genera g
        LEFT JOIN tribes t ON g.tribe_id = t.id
        LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE g.name LIKE ? OR g.subgenus LIKE ?
        LIMIT 20
    """, (pattern, pattern))
    genera = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT g.name as genus, s.epithet, s.author, s.year, s.original_genus
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        WHERE s.epithet LIKE ? OR g.name LIKE ?
        LIMIT 20
    """, (pattern, pattern))
    species = [dict(r) for r in cur.fetchall()]

    conn.close()
    return render_template_string(SEARCH_TEMPLATE, query=query, genera=genera, species=species)


@app.route("/browse")
def browse():
    return render_template_string(BROWSE_TEMPLATE)


# ── Browse API endpoints ───────────────────────────────────────────────────────

@app.route("/api/browse/tree")
def api_browse_tree():
    conn = get_db()
    rows = conn.execute("""
        SELECT sf.id, sf.name,
               COUNT(DISTINCT g.id) AS genera_count,
               COUNT(DISTINCT s.id) AS species_count
        FROM subfamilies sf
        LEFT JOIN genera g ON g.subfamily_id = sf.id
        LEFT JOIN species s ON s.genus_id = g.id
        GROUP BY sf.id
        ORDER BY sf.name
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/browse/subfamily/<int:sf_id>")
def api_browse_subfamily(sf_id):
    conn = get_db()
    tribes = conn.execute("""
        SELECT t.id, t.name,
               COUNT(DISTINCT g.id) AS genera_count,
               COUNT(DISTINCT s.id) AS species_count
        FROM tribes t
        JOIN genera g ON g.tribe_id = t.id
        LEFT JOIN species s ON s.genus_id = g.id
        WHERE t.subfamily_id = ?
        GROUP BY t.id
        ORDER BY t.name
    """, (sf_id,)).fetchall()
    genera = conn.execute("""
        SELECT g.id, g.name, COUNT(s.id) AS species_count
        FROM genera g
        LEFT JOIN species s ON s.genus_id = g.id
        WHERE g.subfamily_id = ? AND g.tribe_id IS NULL
        GROUP BY g.id
        ORDER BY g.name
    """, (sf_id,)).fetchall()
    conn.close()
    return jsonify({"tribes": [dict(t) for t in tribes], "genera": [dict(g) for g in genera]})


@app.route("/api/browse/tribe/<int:tribe_id>")
def api_browse_tribe(tribe_id):
    conn = get_db()
    rows = conn.execute("""
        SELECT g.id, g.name, COUNT(s.id) AS species_count
        FROM genera g
        LEFT JOIN species s ON s.genus_id = g.id
        WHERE g.tribe_id = ?
        GROUP BY g.id
        ORDER BY g.name
    """, (tribe_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/browse/genus/<int:genus_id>")
def api_browse_genus(genus_id):
    conn = get_db()
    rows = conn.execute("""
        SELECT id, epithet, author, year, COALESCE(annotations, '[]') AS annotations
        FROM species
        WHERE genus_id = ?
        ORDER BY epithet
    """, (genus_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/browse/search")
def api_browse_search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"subfamilies": [], "genera": [], "species": []})
    pattern = "%" + q + "%"
    conn = get_db()

    subfamilies = conn.execute("""
        SELECT id, name FROM subfamilies WHERE name LIKE ? ORDER BY name LIMIT 5
    """, (pattern,)).fetchall()

    genera = conn.execute("""
        SELECT DISTINCT g.id, g.name,
               sf.name AS subfamily,
               t.name AS tribe,
               COUNT(DISTINCT s.id) AS species_count
        FROM genera g
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        LEFT JOIN tribes t ON g.tribe_id = t.id
        LEFT JOIN species s ON s.genus_id = g.id
        WHERE g.name LIKE ?
           OR g.id IN (SELECT valid_genus_id FROM genus_synonyms WHERE synonym_name LIKE ?)
        GROUP BY g.id
        ORDER BY g.name
        LIMIT 20
    """, (pattern, pattern)).fetchall()

    species = conn.execute("""
        SELECT DISTINCT s.id, g.name AS genus, s.epithet, s.author, s.year,
               sf.name AS subfamily
        FROM species s
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        WHERE s.epithet LIKE ?
           OR s.id IN (SELECT valid_species_id FROM species_synonyms WHERE epithet LIKE ?)
        ORDER BY s.epithet, g.name
        LIMIT 100
    """, (pattern, pattern)).fetchall()

    conn.close()
    return jsonify({
        "subfamilies": [dict(r) for r in subfamilies],
        "genera": [dict(r) for r in genera],
        "species": [dict(r) for r in species],
    })


PRIMARY_ROLE = "taxapad_primary"


def _primary_refs_for(conn, table_name, record_ids):
    """record_id -> primary-literature citations, oldest first.

    Taxapad attributes every distribution and host record to the catalogue
    itself; `record_sources` rows with role 'taxapad_primary' hold the papers
    the record actually rests on.
    """
    if not record_ids:
        return {}
    placeholders = ",".join("?" * len(record_ids))
    rows = conn.execute(f"""
        SELECT rs.record_id, src.id, src.citation_key, src.authors, src.year,
               src.title, src.journal, src.doi
        FROM record_sources rs
        JOIN sources src ON rs.source_id = src.id
        WHERE rs.table_name = ? AND rs.role = ?
          AND rs.record_id IN ({placeholders})
        ORDER BY rs.record_id, src.year, src.citation_key
    """, [table_name, PRIMARY_ROLE, *record_ids]).fetchall()

    refs = {}
    for r in rows:
        surname = (r["authors"] or "").split(";")[0].split(",")[0].strip()
        refs.setdefault(r["record_id"], []).append({
            "source_id": r["id"],
            "citation_key": r["citation_key"],
            "citation": f"{surname} {r['year']}".strip() if surname else r["citation_key"],
            "title": r["title"],
            "journal": r["journal"],
            "doi": r["doi"],
        })
    return refs


@app.route("/api/browse/detail/<string:taxon_type>/<int:taxon_id>")
def api_browse_detail(taxon_type, taxon_id):
    conn = get_db()
    result = {}

    if taxon_type == "subfamily":
        sf = conn.execute("SELECT * FROM subfamilies WHERE id=?", (taxon_id,)).fetchone()
        if not sf:
            conn.close()
            return jsonify({"error": "not found"}), 404
        tribes = conn.execute("""
            SELECT t.id, t.name,
                   COUNT(DISTINCT g.id) AS genera_count,
                   COUNT(DISTINCT s.id) AS species_count
            FROM tribes t
            JOIN genera g ON g.tribe_id = t.id
            LEFT JOIN species s ON s.genus_id = g.id
            WHERE t.subfamily_id = ?
            GROUP BY t.id ORDER BY t.name
        """, (taxon_id,)).fetchall()
        totals = conn.execute("""
            SELECT COUNT(DISTINCT g.id) AS total_genera,
                   COUNT(DISTINCT s.id) AS total_species
            FROM genera g
            LEFT JOIN species s ON s.genus_id = g.id
            WHERE g.subfamily_id = ?
        """, (taxon_id,)).fetchone()
        untribed = conn.execute("""
            SELECT COUNT(*) FROM genera WHERE subfamily_id=? AND tribe_id IS NULL
        """, (taxon_id,)).fetchone()[0]
        result = dict(sf)
        result["type"] = "subfamily"
        result["tribes"] = [dict(t) for t in tribes]
        result["total_genera"] = totals["total_genera"]
        result["total_species"] = totals["total_species"]
        result["untribed_genera"] = untribed

    elif taxon_type == "tribe":
        t = conn.execute("""
            SELECT t.*, sf.name AS subfamily, sf.id AS subfamily_id
            FROM tribes t JOIN subfamilies sf ON t.subfamily_id = sf.id
            WHERE t.id=?
        """, (taxon_id,)).fetchone()
        if not t:
            conn.close()
            return jsonify({"error": "not found"}), 404
        genera = conn.execute("""
            SELECT g.id, g.name, COUNT(s.id) AS species_count
            FROM genera g LEFT JOIN species s ON s.genus_id = g.id
            WHERE g.tribe_id = ?
            GROUP BY g.id ORDER BY g.name
        """, (taxon_id,)).fetchall()
        total_sp = conn.execute("""
            SELECT COUNT(s.id) FROM genera g
            LEFT JOIN species s ON s.genus_id = g.id
            WHERE g.tribe_id = ?
        """, (taxon_id,)).fetchone()[0]
        result = dict(t)
        result["type"] = "tribe"
        result["genera"] = [dict(g) for g in genera]
        result["total_species"] = total_sp

    elif taxon_type == "genus":
        g = conn.execute("""
            SELECT g.*, t.name AS tribe, t.id AS tribe_id,
                   sf.name AS subfamily, sf.id AS subfamily_id
            FROM genera g
            LEFT JOIN tribes t ON g.tribe_id = t.id
            JOIN subfamilies sf ON g.subfamily_id = sf.id
            WHERE g.id=?
        """, (taxon_id,)).fetchone()
        if not g:
            conn.close()
            return jsonify({"error": "not found"}), 404
        synonyms = conn.execute(
            "SELECT * FROM genus_synonyms WHERE valid_genus_id=? ORDER BY year", (taxon_id,)
        ).fetchall()
        type_sp = conn.execute("""
            SELECT s.epithet FROM type_designations td
            JOIN species s ON td.type_species_id = s.id
            WHERE td.genus_id = ?
            LIMIT 1
        """, (taxon_id,)).fetchone()
        species_list = conn.execute("""
            SELECT id, epithet, author, year, status
            FROM species WHERE genus_id=? ORDER BY epithet
        """, (taxon_id,)).fetchall()
        result = dict(g)
        result["type"] = "genus"
        result["synonyms"] = [dict(s) for s in synonyms]
        result["type_species"] = type_sp["epithet"] if type_sp else None
        result["species"] = [dict(s) for s in species_list]
        result["species_count"] = len(species_list)

        monograph = conn.execute("""
            SELECT mt.id, mt.taxon_name_raw, mt.author_raw, mt.body_md,
                   mt.source_page,
                   COALESCE(src.authors || ' (' || src.year || ')', src.citation_key, '') AS source_citation,
                   src.id AS source_id
            FROM monograph_treatments mt
            LEFT JOIN sources src ON mt.source_id = src.id
            WHERE mt.taxon_kind = 'genus' AND mt.linked_genus_id = ?
            ORDER BY src.year, mt.id
        """, (taxon_id,)).fetchall()
        result["monograph_treatments"] = [
            {**dict(r), "body_html": markdown.markdown(r["body_md"] or "", extensions=["extra"])}
            for r in monograph
        ]

    elif taxon_type == "species":
        s = conn.execute("""
            SELECT s.*, g.name AS genus, g.id AS genus_id,
                   t.name AS tribe, t.id AS tribe_id,
                   sf.name AS subfamily, sf.id AS subfamily_id
            FROM species s
            JOIN genera g ON s.genus_id = g.id
            LEFT JOIN tribes t ON g.tribe_id = t.id
            JOIN subfamilies sf ON g.subfamily_id = sf.id
            WHERE s.id=?
        """, (taxon_id,)).fetchone()
        if not s:
            conn.close()
            return jsonify({"error": "not found"}), 404
        synonyms = conn.execute(
            "SELECT * FROM species_synonyms WHERE valid_species_id=? ORDER BY year", (taxon_id,)
        ).fetchall()
        subspecies = conn.execute(
            "SELECT * FROM subspecies WHERE species_id=? ORDER BY epithet", (taxon_id,)
        ).fetchall()
        distribution = conn.execute("""
            SELECT d.id, r.name, src.title, src.doi, src.year
            FROM distributions d
            JOIN regions r ON d.region_id = r.id
            LEFT JOIN sources src ON d.source_id = src.id
            WHERE d.species_id=? ORDER BY r.name
        """, (taxon_id,)).fetchall()
        hosts = conn.execute("""
            SELECT hr.id, ht.family, ht.genus, ht.species, ht.plant_host
            FROM host_records hr
            JOIN host_taxa ht ON hr.host_id = ht.id
            WHERE hr.parasitoid_species_id=?
        """, (taxon_id,)).fetchall()
        # Primary literature behind each fact, recovered from the Taxapad
        # catalogue.  Without this every record reads "Yu et al. 2016".
        dist_refs = _primary_refs_for(conn, "distributions",
                                      [r["id"] for r in distribution])
        host_refs = _primary_refs_for(conn, "host_records",
                                      [r["id"] for r in hosts])
        result = dict(s)
        result["type"] = "species"
        result["synonyms"] = [dict(syn) for syn in synonyms]
        result["subspecies"] = [dict(ss) for ss in subspecies]
        result["distribution"] = [
            {"name": r["name"], "source_title": r["title"],
             "source_doi": r["doi"], "source_year": r["year"],
             "refs": dist_refs.get(r["id"], [])}
            for r in distribution
        ]
        result["hosts"] = [
            {**{k: h[k] for k in ("family", "genus", "species", "plant_host")},
             "refs": host_refs.get(h["id"], [])}
            for h in hosts
        ]

        # Identification keys referencing this species
        key_refs = conn.execute("""
            SELECT DISTINCT k.id, k.title, k.key_type,
                   COALESCE(src.authors || ' (' || src.year || ')', src.citation_key, '') AS source_citation
            FROM key_couplets kc
            JOIN identification_keys k ON kc.key_id = k.id
            LEFT JOIN sources src ON k.source_id = src.id
            WHERE kc.result_species_id = ?
        """, (taxon_id,)).fetchall()
        result["identification_keys"] = [
            {"key_id": r["id"], "title": r["title"], "key_type": r["key_type"],
             "source_citation": r["source_citation"]}
            for r in key_refs
        ]

        # Pensoft treatments linked to this species
        pensoft_treatments = conn.execute("""
            SELECT pt.id, pt.treatment_type, pt.genus_name, pt.species_epithet,
                   pt.author, pt.year, pt.diagnosis, pt.type_locality,
                   pt.distribution_text, pt.etymology, pt.remarks,
                   pa.title AS paper_title, pa.doi AS paper_doi,
                   pa.pensoft_id, pa.journal
            FROM pensoft_treatments pt
            JOIN pensoft_articles pa ON pt.pensoft_article_id = pa.id
            WHERE pt.linked_species_id = ?
        """, (taxon_id,)).fetchall()
        result["pensoft_treatments"] = [dict(r) for r in pensoft_treatments]

        # Pensoft figures linked to this species
        pensoft_figures = conn.execute("""
            SELECT pf.id, pf.figure_label, pf.caption, pf.image_url,
                   pa.title AS paper_title, pa.doi AS paper_doi
            FROM pensoft_figures pf
            JOIN pensoft_articles pa ON pf.pensoft_article_id = pa.id
            WHERE pf.linked_species_id = ?
        """, (taxon_id,)).fetchall()
        result["pensoft_figures"] = [dict(r) for r in pensoft_figures]

        monograph = conn.execute("""
            SELECT mt.id, mt.taxon_kind, mt.taxon_name_raw, mt.author_raw,
                   mt.body_md, mt.source_page,
                   COALESCE(src.authors || ' (' || src.year || ')', src.citation_key, '') AS source_citation,
                   src.id AS source_id
            FROM monograph_treatments mt
            LEFT JOIN sources src ON mt.source_id = src.id
            WHERE (mt.taxon_kind = 'species'    AND mt.linked_species_id = ?)
               OR (mt.taxon_kind = 'subspecies' AND mt.linked_species_id = ?)
            ORDER BY mt.taxon_kind DESC, src.year, mt.id
        """, (taxon_id, taxon_id)).fetchall()
        result["monograph_treatments"] = [
            {**dict(r), "body_html": markdown.markdown(r["body_md"] or "", extensions=["extra"])}
            for r in monograph
        ]

    conn.close()
    return jsonify(result)


GBIF_OCC_URL = "https://api.gbif.org/v1/occurrence/search"
GBIF_FAMILY_KEY = 3512
GBIF_USER_AGENT = "IoNA/1.0 (ichneumonidaeofna.org; taxonomic research)"


@app.route("/api/species/<int:species_id>/gbif-images")
def api_gbif_images(species_id):
    """Fetch GBIF image URLs for a species, preserved specimens first."""
    conn = get_db()
    row = conn.execute(
        "SELECT g.name || ' ' || s.epithet AS sci_name, COALESCE(s.annotations, '[]') AS annotations "
        "FROM species s JOIN genera g ON s.genus_id = g.id WHERE s.id = ?",
        (species_id,)
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "not found"}), 404

    sci_name = row["sci_name"]
    if "gbif" not in json.loads(row["annotations"]):
        return jsonify({"images": [], "specimen_count": 0, "observation_count": 0})

    hdrs = {"User-Agent": GBIF_USER_AGENT}
    base_params = {"scientificName": sci_name, "familyKey": GBIF_FAMILY_KEY, "mediaType": "StillImage"}

    def gbif_get(extra):
        try:
            resp = requests.get(GBIF_OCC_URL, params={**base_params, **extra},
                                headers=hdrs, timeout=15)
            return resp.json() if resp.ok else None
        except Exception:
            return None

    # Fetch images and counts in parallel via sequential calls (single-threaded Flask)
    data = gbif_get({"limit": 20})
    spec_data = gbif_get({"basisOfRecord": "PRESERVED_SPECIMEN", "limit": 1})
    obs_data = gbif_get({"basisOfRecord": "HUMAN_OBSERVATION", "limit": 1})

    # Epithet of the species we asked GBIF about, for synonym detection. We
    # compare epithets (not the full binomial) so that a type recorded under
    # its original genus combination — the basionym, e.g. "Ichneumon gagates"
    # for Stilpnus gagates — is still recognised as this species' own type.
    sci_tokens = sci_name.split()
    queried_epithet = sci_tokens[1].lower() if len(sci_tokens) > 1 else ""

    images = []
    if data:
        for rec in data.get("results", []):
            basis = rec.get("basisOfRecord", "")
            type_status = (rec.get("typeStatus") or "").upper()
            # Verbatim name on the specimen. GBIF folds the types of junior
            # synonyms under the accepted name, so this can differ from the
            # species being viewed — e.g. the holotype of a synonymized species.
            verbatim = rec.get("scientificName") or ""
            v_tokens = verbatim.split()
            verbatim_epithet = v_tokens[1].lower() if len(v_tokens) > 1 else ""
            is_type = bool(type_status)
            is_synonym_type = (
                is_type and verbatim_epithet and verbatim_epithet != queried_epithet
            )
            for m in rec.get("media", []):
                if m.get("type") == "StillImage" and m.get("identifier"):
                    images.append({
                        "url": m["identifier"],
                        "basisOfRecord": basis,
                        "typeStatus": type_status,
                        "title": m.get("title") or "",
                        "scientificName": verbatim,
                        "isType": is_type,
                        "isSynonymType": is_synonym_type,
                    })
                    break  # one image per occurrence

    # Sort: type of this species first, then types of synonyms, then preserved
    # specimens, then everything else.
    def sort_key(img):
        if img["isType"] and not img["isSynonymType"]:
            return 0
        if img["isSynonymType"]:
            return 1
        if img["basisOfRecord"] == "PRESERVED_SPECIMEN":
            return 2
        if img["basisOfRecord"] in ("FOSSIL_SPECIMEN", "LIVING_SPECIMEN"):
            return 3
        return 4

    images.sort(key=sort_key)

    return jsonify({
        "images": images[:6],
        "specimen_count": (spec_data or {}).get("count", 0),
        "observation_count": (obs_data or {}).get("count", 0),
    })


@app.route("/explore")
def explore():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM subfamilies ORDER BY name")
    subfamilies = [dict(r) for r in cur.fetchall()]
    cur.execute("SELECT id, name, subfamily_id FROM tribes ORDER BY name")
    tribes = [dict(r) for r in cur.fetchall()]
    cur.execute("SELECT id, name FROM regions ORDER BY name")
    regions = [dict(r) for r in cur.fetchall()]
    conn.close()
    return render_template_string(EXPLORE_TEMPLATE, subfamilies=subfamilies, tribes=tribes, regions=regions)


# ============== API Routes ==============

@app.route("/api/explore")
def api_explore():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)
    per_page = min(per_page, 200)

    q = request.args.get("q", "").strip()
    subfamily_id = request.args.get("subfamily_id", "", type=str)
    tribe_id = request.args.get("tribe_id", "", type=str)
    genus = request.args.get("genus", "").strip()
    species = request.args.get("species", "").strip()
    region_id = request.args.get("region_id", "", type=str)
    host = request.args.get("host", "").strip()
    status = request.args.get("status", "").strip()

    base_from = "FROM species s JOIN genera g ON s.genus_id = g.id LEFT JOIN tribes t ON g.tribe_id = t.id LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id"
    joins = []
    where = ["g.subfamily_id IS NOT NULL"]
    params = []

    if q:
        joins.append("LEFT JOIN genus_synonyms gs ON gs.valid_genus_id = g.id")
        joins.append("LEFT JOIN species_synonyms ss ON ss.valid_species_id = s.id")
        like_q = f"%{q}%"
        where.append("(g.name LIKE ? OR s.epithet LIKE ? OR gs.synonym_name LIKE ? OR ss.synonym_epithet LIKE ?)")
        params.extend([like_q, like_q, like_q, like_q])

    if subfamily_id:
        where.append("g.subfamily_id = ?")
        params.append(int(subfamily_id))

    if tribe_id:
        where.append("g.tribe_id = ?")
        params.append(int(tribe_id))

    if genus:
        where.append("g.name LIKE ?")
        params.append(f"{genus}%")

    if species:
        where.append("s.epithet LIKE ?")
        params.append(f"{species}%")

    if region_id:
        joins.append("JOIN distributions d ON d.species_id = s.id")
        where.append("d.region_id = ?")
        params.append(int(region_id))

    if host:
        joins.append("JOIN host_records hr ON hr.parasitoid_species_id = s.id")
        joins.append("JOIN host_taxa ht ON hr.host_id = ht.id")
        like_host = f"%{host}%"
        where.append("(ht.family LIKE ? OR ht.genus LIKE ? OR ht.species LIKE ?)")
        params.extend([like_host, like_host, like_host])

    if status:
        where.append("s.status = ?")
        params.append(status)

    join_clause = " ".join(joins)
    where_clause = " AND ".join(where)

    conn = get_db()
    cur = conn.cursor()

    count_sql = f"SELECT COUNT(DISTINCT s.id) {base_from} {join_clause} WHERE {where_clause}"
    cur.execute(count_sql, params)
    total = cur.fetchone()[0]

    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    offset = (page - 1) * per_page

    results_sql = f"""SELECT DISTINCT s.id, sf.name as subfamily, t.name as tribe,
        g.name as genus, s.epithet, s.author, s.year, s.status
        {base_from} {join_clause}
        WHERE {where_clause}
        ORDER BY sf.name, t.name, g.name, s.epithet
        LIMIT ? OFFSET ?"""
    cur.execute(results_sql, params + [per_page, offset])
    results = [dict(r) for r in cur.fetchall()]

    conn.close()
    return jsonify({"results": results, "total": total, "page": page, "per_page": per_page, "pages": pages})


@app.route("/api/zotero-search")
def api_zotero_search():
    query = request.args.get("q", "")
    results = search_zotero(query)
    if results == "locked":
        return jsonify({"error": "Zotero database is locked. Close Zotero desktop and try again, or add the source manually."})
    if results is None:
        return jsonify({"error": "Could not find Zotero database. Check ZOTERO_DB_PATHS in admin_app.py"})
    if len(results) == 0:
        return jsonify({"error": f"No results found for '{query}'"})

    # Check which results are already ingested (have a matching source in the DB)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT citation_key, doi FROM sources")
    existing = cur.fetchall()
    conn.close()
    ingested_keys = {r[0].lower() for r in existing if r[0]}
    ingested_dois = {r[1].lower() for r in existing if r[1]}
    for item in results:
        key_match = item.get("citation_key", "").lower() in ingested_keys
        doi_match = item.get("doi", "").lower() in ingested_dois if item.get("doi") else False
        item["ingested"] = key_match or doi_match

    return jsonify(results)


@app.route("/reclassify")
def reclassify():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT id, name FROM subfamilies ORDER BY name")
    subfamilies = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT t.id, t.name, t.subfamily_id, sf.name as subfamily_name
        FROM tribes t
        LEFT JOIN subfamilies sf ON t.subfamily_id = sf.id
        ORDER BY t.name
    """)
    tribes = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, name FROM genera ORDER BY name")
    genera = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT id, citation_key, authors, year, title FROM sources ORDER BY year DESC, citation_key")
    sources = [dict(r) for r in cur.fetchall()]

    changes = get_recent_changes(conn)

    conn.close()
    return render_template_string(RECLASSIFY_TEMPLATE,
                                  subfamilies=subfamilies, tribes=tribes, genera=genera,
                                  sources=sources, changes=changes, message=None, success=False)


@app.route("/api/taxon-info")
def api_taxon_info():
    taxon_type = request.args.get("type", "")
    name = request.args.get("name", "")

    conn = get_db()
    cur = conn.cursor()

    if taxon_type == "genus":
        cur.execute("""
            SELECT g.id, g.name, g.tribe_id, g.subfamily_id,
                   t.name as tribe, sf.name as subfamily
            FROM genera g
            LEFT JOIN tribes t ON g.tribe_id = t.id
            LEFT JOIN subfamilies sf ON g.subfamily_id = sf.id
            WHERE g.name = ?
        """, (name,))
        row = cur.fetchone()
        conn.close()
        if not row:
            return jsonify({"error": "Not found"})
        return jsonify({
            "id": row[0], "name": row[1], "tribe_id": row[2], "subfamily_id": row[3],
            "tribe": row[4], "subfamily": row[5]
        })

    conn.close()
    return jsonify({"error": "Unknown type"})


@app.route("/api/reclassify-preview")
def api_reclassify_preview():
    op = request.args.get("op", "")
    conn = get_db()
    cur = conn.cursor()

    if op == "promote_tribe":
        tribe_id = request.args.get("tribe_id")
        cur.execute("SELECT id, name FROM genera WHERE tribe_id = ? ORDER BY name", (tribe_id,))
        genera = cur.fetchall()
        cur.execute("SELECT author, year FROM tribes WHERE id = ?", (tribe_id,))
        trow = cur.fetchone()
        conn.close()
        return jsonify({
            "genera_count": len(genera),
            "genera_names": [g[1] for g in genera],
            "tribe_author": trow[0] if trow else None,
            "tribe_year": trow[1] if trow else None,
        })

    elif op == "demote_subfamily":
        sf_id = request.args.get("subfamily_id")
        cur.execute("SELECT id, name FROM genera WHERE subfamily_id = ? ORDER BY name", (sf_id,))
        genera = cur.fetchall()
        conn.close()
        return jsonify({
            "genera_count": len(genera),
            "genera_names": [g[1] for g in genera]
        })

    elif op == "merge_tribes":
        tribe_id = request.args.get("tribe_id")
        cur.execute("SELECT id, name FROM genera WHERE tribe_id = ? ORDER BY name", (tribe_id,))
        genera = cur.fetchall()
        conn.close()
        return jsonify({
            "genera_count": len(genera),
            "genera_names": [g[1] for g in genera]
        })

    conn.close()
    return jsonify({"error": "Unknown operation"})


@app.route("/api/reclassify", methods=["POST"])
def api_reclassify():
    try:
        payload = request.json
        op = payload["operation"]
        is_correction = payload.get("is_correction", False)

        conn = get_db()
        cur = conn.cursor()

        if op == "move_genus":
            result = move_genus(
                conn,
                genus_id=payload["genus_id"],
                new_tribe_id=payload.get("new_tribe_id"),
                new_subfamily_id=payload["new_subfamily_id"],
                source_id=payload["source_id"],
                notes=payload.get("notes"),
                is_correction=is_correction,
            )
            msg = f"Moved genus {result['genus']} ({result['change_type']})"

        elif op == "move_species":
            # Look up species and genus IDs from names
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (payload["genus"], payload["epithet"]))
            sp = cur.fetchone()
            if not sp:
                return jsonify({"success": False, "error": f"Species '{payload['genus']} {payload['epithet']}' not found"})

            cur.execute("SELECT id FROM genera WHERE name = ?", (payload["new_genus"],))
            ng = cur.fetchone()
            if not ng:
                return jsonify({"success": False, "error": f"Genus '{payload['new_genus']}' not found"})

            result = move_species(
                conn,
                species_id=sp[0],
                new_genus_id=ng[0],
                source_id=payload["source_id"],
                notes=payload.get("notes"),
                is_correction=is_correction,
            )
            msg = f"Transferred {result['species']} ({result['change_type']})"

        elif op == "promote_tribe":
            author = payload.get("author") or ""
            year = payload.get("year")
            if not author or not year:
                trow = conn.execute(
                    "SELECT author, year FROM tribes WHERE id = ?",
                    (payload["tribe_id"],),
                ).fetchone()
                if trow:
                    if not author:
                        author = trow[0] or ""
                    if not year:
                        year = trow[1]
            result = promote_tribe(
                conn,
                tribe_id=payload["tribe_id"],
                sf_author=author,
                sf_year=int(year) if year else None,
                source_id=payload["source_id"],
                notes=payload.get("notes"),
            )
            msg = f"Promoted {result['tribe']} to {result['new_subfamily']} ({result['genera_moved']} genera moved)"

        elif op == "demote_subfamily":
            result = demote_subfamily(
                conn,
                subfamily_id=payload["subfamily_id"],
                target_subfamily_id=payload["target_subfamily_id"],
                tribe_author=payload.get("author", ""),
                tribe_year=int(payload["year"]) if payload.get("year") else None,
                source_id=payload["source_id"],
                notes=payload.get("notes"),
            )
            msg = f"Demoted {result['subfamily']} to {result['new_tribe']} under {result['target_subfamily']} ({result['genera_moved']} genera moved)"

        elif op == "merge_tribes":
            result = merge_tribes(
                conn,
                source_tribe_id=payload["source_tribe_id"],
                surviving_tribe_id=payload["surviving_tribe_id"],
                source_id=payload["source_id"],
                notes=payload.get("notes"),
            )
            msg = f"Merged {result['merged']} into {result['into']} ({result['genera_moved']} genera moved)"

        else:
            return jsonify({"success": False, "error": f"Unknown operation: {op}"})

        return jsonify({"success": True, "message": msg})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/batch-import", methods=["POST"])
def api_batch_import():
    try:
        payload = request.json
        source_key = payload["source_key"]
        data = payload["data"]

        conn = get_db()
        cur = conn.cursor()

        # Get source_id
        cur.execute("SELECT id FROM sources WHERE citation_key = ?", (source_key,))
        source = cur.fetchone()
        if not source:
            return jsonify({"success": False, "error": "Source not found"})
        source_id = source[0]

        counts = {"genera": 0, "species": 0, "synonyms": 0, "distributions": 0, "hosts": 0}
        stubs = []
        skipped = []

        # Import new genera first (so species can reference them)
        for g in data.get("new_genera", []):
            cur.execute("SELECT id FROM genera WHERE name = ?", (g["name"],))
            if cur.fetchone():
                skipped.append(f"Genus '{g['name']}' already exists")
                continue
            try:
                # Get tribe_id if provided, auto-link to subfamily
                tribe_id = None
                subfamily_id = None
                if g.get("tribe"):
                    cur.execute("SELECT id, subfamily_id FROM tribes WHERE name = ?", (g["tribe"],))
                    tribe = cur.fetchone()
                    if tribe:
                        tribe_id = tribe[0]
                        subfamily_id = tribe[1]
                    elif g.get("subfamily"):
                        # Create tribe under the given subfamily
                        cur.execute("SELECT id FROM subfamilies WHERE name = ?", (g["subfamily"].upper(),))
                        sf = cur.fetchone()
                        sf_id = sf[0] if sf else None
                        subfamily_id = sf_id
                        cur.execute("INSERT OR IGNORE INTO tribes (subfamily_id, name, source_id) VALUES (?, ?, ?)",
                                    (sf_id, g["tribe"], source_id))
                        cur.execute("SELECT id FROM tribes WHERE name = ?", (g["tribe"],))
                        tribe_id = cur.fetchone()[0]
                if not subfamily_id and g.get("subfamily"):
                    cur.execute("SELECT id FROM subfamilies WHERE name = ?", (g["subfamily"].upper(),))
                    sf = cur.fetchone()
                    if sf:
                        subfamily_id = sf[0]

                cur.execute("""
                    INSERT INTO genera (tribe_id, subfamily_id, name, subgenus, author, year, source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (tribe_id, subfamily_id, g["name"], g.get("subgenus"), g["author"], g["year"], source_id))
                counts["genera"] += 1
            except sqlite3.IntegrityError as e:
                skipped.append(f"Genus '{g['name']}': {e}")

        # Import new species (auto-stub genus if missing)
        for sp in data.get("new_species", []):
            cur.execute("SELECT id FROM genera WHERE name = ?", (sp["genus"],))
            genus = cur.fetchone()
            if not genus:
                # Auto-create stub genus instead of skipping
                # Try to infer subfamily from other genera in this batch or paper
                stub_subfamily_id = None
                for g in data.get("new_genera", []):
                    if g.get("subfamily"):
                        cur.execute("SELECT id FROM subfamilies WHERE name = ?", (g["subfamily"].upper(),))
                        sf = cur.fetchone()
                        if sf:
                            stub_subfamily_id = sf[0]
                            break
                try:
                    cur.execute("""
                        INSERT INTO genera (name, status, subfamily_id, source_id)
                        VALUES (?, 'stub', ?, ?)
                    """, (sp["genus"], stub_subfamily_id, source_id))
                    stub_genus_id = cur.lastrowid
                    genus = (stub_genus_id,)
                    stubs.append(f"{sp['genus']} (needs completion)")
                except sqlite3.IntegrityError:
                    # Race condition or already exists — re-fetch
                    cur.execute("SELECT id FROM genera WHERE name = ?", (sp["genus"],))
                    genus = cur.fetchone()
                    if not genus:
                        skipped.append(f"Species '{sp['genus']} {sp['epithet']}': genus '{sp['genus']}' not found")
                        continue
            try:
                cur.execute("""
                    INSERT INTO species (genus_id, epithet, author, year, source_id)
                    VALUES (?, ?, ?, ?, ?)
                """, (genus[0], sp["epithet"], sp["author"], sp["year"], source_id))
                counts["species"] += 1
            except sqlite3.IntegrityError:
                skipped.append(f"Species '{sp['genus']} {sp['epithet']}' already exists")

        # Import synonyms
        for syn in data.get("new_synonyms", []):
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (syn["genus"], syn["epithet"]))
            species = cur.fetchone()
            if not species:
                skipped.append(f"Synonym for '{syn['genus']} {syn['epithet']}': valid species not found")
                continue
            try:
                cur.execute("""
                    INSERT INTO species_synonyms
                    (valid_species_id, synonym_epithet, author, year, original_genus, source_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (species[0], syn["syn_epithet"], syn["syn_author"],
                      syn["syn_year"], syn.get("original_genus"), source_id))
                counts["synonyms"] += 1
                # Check if the synonym species has distributions that will transfer
                cur.execute("""
                    SELECT COUNT(*) FROM distributions d
                    JOIN species s ON d.species_id = s.id
                    JOIN genera g ON s.genus_id = g.id
                    WHERE g.name = ? AND s.epithet = ?
                """, (syn["genus"], syn["syn_epithet"]))
                dist_count = cur.fetchone()[0]
                if dist_count > 0:
                    skipped.append(f"Note: {syn['syn_epithet']} has {dist_count} distribution records that will transfer to {syn['genus']} {syn['epithet']} on export")
            except sqlite3.IntegrityError:
                skipped.append(f"Synonym '{syn['syn_epithet']}' for '{syn['genus']} {syn['epithet']}' already exists")

        # Import distributions
        for d in data.get("distributions", []):
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (d["genus"], d["epithet"]))
            species = cur.fetchone()
            if not species:
                skipped.append(f"Distribution for '{d['genus']} {d['epithet']}': species not found")
                continue

            if d.get("country"):
                region_name = resolve_region(d["country"], d.get("state"))
                country_canonical = resolve_region(d["country"])
                rtype = "subdivision" if d.get("state") else "country"
            elif d.get("region"):
                region_name = d["region"]
                country_canonical = None
                rtype = "unknown"
            else:
                skipped.append(f"Distribution for '{d['genus']} {d['epithet']}': no region/country field")
                continue

            cur.execute("SELECT id FROM regions WHERE name = ?", (region_name,))
            row = cur.fetchone()
            if not row:
                cur.execute("INSERT INTO regions (name, region_type) VALUES (?, ?)", (region_name, rtype))
                region_id = cur.lastrowid
                if country_canonical and d.get("state"):
                    cur.execute("SELECT id FROM regions WHERE name = ?", (country_canonical,))
                    parent = cur.fetchone()
                    if not parent:
                        cur.execute("INSERT INTO regions (name, region_type) VALUES (?, 'country')", (country_canonical,))
                        parent_id = cur.lastrowid
                    else:
                        parent_id = parent[0]
                    cur.execute("UPDATE regions SET parent_region_id=? WHERE id=?", (parent_id, region_id))
            else:
                region_id = row[0]

            cur.execute("INSERT OR IGNORE INTO distributions (species_id, region_id, source_id) VALUES (?,?,?)",
                        (species[0], region_id, source_id))
            counts["distributions"] += 1

        # Import host records
        for h in data.get("host_records", []):
            cur.execute("""
                SELECT s.id FROM species s
                JOIN genera g ON s.genus_id = g.id
                WHERE g.name = ? AND s.epithet = ?
            """, (h["genus"], h["epithet"]))
            parasitoid = cur.fetchone()
            if not parasitoid:
                skipped.append(f"Host record for '{h['genus']} {h['epithet']}': parasitoid not found")
                continue

            # Get or create host taxon
            host_family = h.get("host_family", "Unknown")
            host_genus = h.get("host_genus")
            host_species = h.get("host_species")
            host_subspecies = h.get("host_subspecies")
            plant_host = h.get("plant_host")

            cur.execute("""
                SELECT id FROM host_taxa
                WHERE family = ? AND (genus = ? OR (genus IS NULL AND ? IS NULL))
                AND (species = ? OR (species IS NULL AND ? IS NULL))
                AND (subspecies = ? OR (subspecies IS NULL AND ? IS NULL))
            """, (host_family, host_genus, host_genus, host_species, host_species, host_subspecies, host_subspecies))
            host = cur.fetchone()

            if host:
                host_id = host[0]
            else:
                cur.execute("""
                    INSERT INTO host_taxa (family, genus, species, subspecies, plant_host)
                    VALUES (?, ?, ?, ?, ?)
                """, (host_family, host_genus, host_species, host_subspecies, plant_host))
                host_id = cur.lastrowid

            cur.execute("""
                INSERT OR IGNORE INTO host_records (parasitoid_species_id, host_id, source_id)
                VALUES (?, ?, ?)
            """, (parasitoid[0], host_id, source_id))
            counts["hosts"] += 1

        conn.commit()
        conn.close()

        result = {
            "success": True,
            "message": f"Imported {counts['genera']} genera, {counts['species']} species, {counts['synonyms']} synonyms, {counts['distributions']} distributions, {counts['hosts']} host records",
            "skipped": skipped,
        }
        if stubs:
            result["stubs"] = stubs
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


EXPORT_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Export Data</h1>
<p>Export data as JSON for website integration (maps, species popups, host records, etc.).</p>

<div class="card">
    <h2>Export All to IoNA</h2>
    <p>Write all data (nomenclature, distributions, hosts, figures, keys, treatments) for all subfamilies to the IoNA data directory.</p>
    <button type="button" onclick="runExportAll()" id="export-all-btn" style="background: #28a745;">Run Full Export</button>
    <div id="export-all-status" style="margin-top: 12px;"></div>
    <pre id="export-all-log" style="max-height: 400px; overflow-y: auto; display: none; font-size: 12px;"></pre>
</div>

<div class="card">
    <h2>Preview / Download Single Subfamily</h2>
    <form class="inline-form">
        <label>Subfamily:
            <select id="subfamily-select">
                {% for s in subfamilies %}
                <option value="{{ s.name }}">{{ s.name }}</option>
                {% endfor %}
            </select>
        </label>
        <label>Export type:
            <select id="export-type">
                <option value="nomenclature">Nomenclature</option>
                <option value="distributions">Distributions</option>
                <option value="hosts">Host Records</option>
            </select>
        </label>
        <button type="button" onclick="previewExport()">Preview</button>
        <button type="button" onclick="downloadExport()">Download JSON</button>
    </form>

    <div id="export-stats" style="margin-top: 15px;"></div>
    <pre id="export-preview" style="max-height: 500px; overflow-y: auto; display: none;"></pre>
</div>

<script>
function runExportAll() {
    const btn = document.getElementById('export-all-btn');
    const status = document.getElementById('export-all-status');
    const log = document.getElementById('export-all-log');
    btn.disabled = true;
    btn.textContent = 'Exporting...';
    status.innerHTML = '<em>Running full export for all subfamilies...</em>';
    log.style.display = 'none';
    fetch('/api/export-all', {method: 'POST'})
        .then(r => r.json())
        .then(data => {
            btn.disabled = false;
            btn.textContent = 'Run Full Export';
            if (data.error) {
                status.innerHTML = '<span style="color:red;">Error: ' + data.error + '</span>';
                return;
            }
            const d = data.details || [];
            let totalGen = 0, totalSp = 0, totalDist = 0, totalHosts = 0;
            let totalFigs = 0, totalKeys = 0, totalTreats = 0;
            let lines = [];
            d.forEach(r => {
                totalGen += r.nomenclature.genera;
                totalSp += r.nomenclature.species;
                totalDist += r.distributions.records;
                totalHosts += r.hosts.records;
                if (r.figures) totalFigs += r.figures.figures;
                if (r.keys) totalKeys += r.keys.keys;
                if (r.treatments) totalTreats += r.treatments.treatments;
                let line = r.subfamily + ': ' + r.nomenclature.genera + ' genera, ' +
                    r.nomenclature.species + ' spp, ' +
                    r.distributions.records + ' dist, ' +
                    r.hosts.records + ' hosts';
                if (r.keys) line += ', ' + r.keys.keys + ' keys';
                if (r.figures) line += ', ' + r.figures.figures + ' figs';
                if (r.treatments) line += ', ' + r.treatments.treatments + ' treats';
                lines.push(line);
            });
            let summary = totalGen + ' genera, ' + totalSp + ' species, ' +
                totalDist + ' distributions, ' + totalHosts + ' host records';
            if (totalKeys) summary += ', ' + totalKeys + ' keys';
            if (totalFigs) summary += ', ' + totalFigs + ' figures';
            if (totalTreats) summary += ', ' + totalTreats + ' treatments';
            status.innerHTML = '<strong>Exported ' + data.subfamilies + ' subfamilies to ' +
                data.output_dir + '</strong><br>' + summary;
            log.textContent = lines.join('\\n');
            log.style.display = 'block';
        })
        .catch(e => {
            btn.disabled = false;
            btn.textContent = 'Run Export';
            status.innerHTML = '<span style="color:red;">Error: ' + e + '</span>';
        });
}
function getExportUrl() {
    const subfamily = document.getElementById('subfamily-select').value;
    const type = document.getElementById('export-type').value;
    return '/api/export-' + type + '?subfamily=' + encodeURIComponent(subfamily);
}
function previewExport() {
    const preview = document.getElementById('export-preview');
    const stats = document.getElementById('export-stats');
    stats.textContent = 'Loading...';
    preview.style.display = 'none';
    fetch(getExportUrl())
        .then(r => r.json())
        .then(data => {
            const type = document.getElementById('export-type').value;
            if (type === 'hosts')
                stats.innerHTML = '<strong>' + data.species_count + ' species, ' + data.total_host_records + ' host records</strong>';
            else if (type === 'nomenclature')
                stats.innerHTML = '<strong>' + Object.keys(data.genera).length + ' genera</strong>';
            else
                stats.innerHTML = '<strong>' + Object.keys(data).length + ' genera with distributions</strong>';
            preview.textContent = JSON.stringify(data, null, 2);
            preview.style.display = 'block';
        })
        .catch(e => { stats.textContent = 'Error: ' + e; });
}
function downloadExport() {
    const subfamily = document.getElementById('subfamily-select').value;
    const type = document.getElementById('export-type').value;
    fetch(getExportUrl())
        .then(r => r.json())
        .then(data => {
            const blob = new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'});
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = subfamily.toLowerCase() + '_' + type + '.json';
            a.click();
        });
}
</script>
""")


@app.route("/export")
def export_page():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT name FROM subfamilies ORDER BY name")
    subfamilies = [{"name": r[0]} for r in cur.fetchall()]
    conn.close()
    return render_template_string(EXPORT_TEMPLATE, subfamilies=subfamilies)


@app.route("/api/export-all", methods=["POST"])
def api_export_all():
    """Run full export of nomenclature, distributions, and hosts for all subfamilies."""
    from export_nomenclature import run_export
    try:
        summary = run_export(db_path=DB_PATH)
        return jsonify(summary)
    except Exception as e:
        return jsonify({"error": str(e)})


@app.route("/api/export-hosts")
def api_export_hosts():
    from collections import defaultdict
    subfamily = request.args.get("subfamily", "")
    if not subfamily:
        return jsonify({"error": "subfamily parameter required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT g.name, s.epithet, s.author, s.year,
               ht.family, ht.genus, ht.species, ht.subspecies, ht.plant_host
        FROM host_records hr
        JOIN species s ON hr.parasitoid_species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies subfam ON g.subfamily_id = subfam.id
        JOIN host_taxa ht ON hr.host_id = ht.id
        WHERE UPPER(subfam.name) = UPPER(?)
        ORDER BY g.name, s.epithet, ht.family, ht.genus, ht.species
    """, (subfamily,))

    rows = cur.fetchall()
    conn.close()

    by_species = defaultdict(lambda: {"author": "", "year": None, "hosts": []})
    for r in rows:
        key = f"{r[0]} {r[1]}"
        by_species[key]["author"] = r[2]
        by_species[key]["year"] = r[3]
        host = {"family": r[4]}
        if r[5]:
            host["genus"] = r[5]
        if r[6]:
            host["species"] = r[6]
        if r[7]:
            host["subspecies"] = r[7]
        if r[8]:
            host["plant_host"] = r[8]
        by_species[key]["hosts"].append(host)

    output = {
        "subfamily": subfamily,
        "species_count": len(by_species),
        "total_host_records": len(rows),
        "species": {sp: by_species[sp] for sp in sorted(by_species)}
    }
    return jsonify(output)


@app.route("/api/export-nomenclature")
def api_export_nomenclature():
    from collections import OrderedDict
    subfamily = request.args.get("subfamily", "")
    if not subfamily:
        return jsonify({"error": "subfamily parameter required"}), 400

    conn = get_db()
    cur = conn.cursor()

    # Get subfamily info
    cur.execute("SELECT name, author, year FROM subfamilies WHERE UPPER(name) = UPPER(?)", (subfamily,))
    subfam_row = cur.fetchone()
    if not subfam_row:
        conn.close()
        return jsonify({"error": f"Subfamily '{subfamily}' not found"}), 404
    subfam_author = f"{subfam_row[1]},{subfam_row[2]}" if subfam_row[1] else None

    # Get all genera in this subfamily with tribe info
    cur.execute("""
        SELECT g.id, g.name, g.subgenus, g.author, g.year, t.name as tribe_name
        FROM genera g
        LEFT JOIN tribes t ON g.tribe_id = t.id
        WHERE g.subfamily_id = (SELECT id FROM subfamilies WHERE UPPER(name) = UPPER(?))
        ORDER BY g.name
    """, (subfamily,))
    genera_rows = cur.fetchall()

    genera = OrderedDict()
    for g_id, g_name, g_subgenus, g_author, g_year, tribe_name in genera_rows:
        g_author_str = f"{g_author},{g_year}" if g_author else None

        # Genus synonyms
        cur.execute("""
            SELECT synonym_name, author, year, annotations
            FROM genus_synonyms WHERE valid_genus_id = ? ORDER BY synonym_name
        """, (g_id,))
        genus_syns = []
        for syn_name, syn_author, syn_year, syn_annot in cur.fetchall():
            syn = {"name": syn_name, "author": f"{syn_author},{syn_year}" if syn_author else None}
            syn["annotations"] = json.loads(syn_annot) if syn_annot else []
            genus_syns.append(syn)

        # Species in this genus
        cur.execute("""
            SELECT id, epithet, author, year, original_genus
            FROM species WHERE genus_id = ? AND status = 'valid'
            ORDER BY epithet
        """, (g_id,))
        species_rows = cur.fetchall()

        species_dict = OrderedDict()
        for s_id, s_epithet, s_author, s_year, s_orig_genus in species_rows:
            s_author_str = f"{s_author},{s_year}" if s_author else None

            # Species synonyms
            cur.execute("""
                SELECT synonym_epithet, author, year, original_genus, annotations
                FROM species_synonyms WHERE valid_species_id = ? ORDER BY synonym_epithet
            """, (s_id,))
            sp_syns = []
            for syn_ep, syn_a, syn_y, syn_og, syn_ann in cur.fetchall():
                sp_syn = {"epithet": syn_ep, "author": f"{syn_a},{syn_y}" if syn_a else None}
                if syn_og:
                    sp_syn["originalGenus"] = syn_og
                sp_syn["annotations"] = json.loads(syn_ann) if syn_ann else []
                sp_syns.append(sp_syn)

            # Subspecies
            cur.execute("""
                SELECT id, epithet, author, year, original_genus
                FROM subspecies WHERE species_id = ? AND status = 'valid'
                ORDER BY epithet
            """, (s_id,))
            subspp_dict = OrderedDict()
            for ss_id, ss_ep, ss_a, ss_y, ss_og in cur.fetchall():
                ss_author_str = f"{ss_a},{ss_y}" if ss_a else None

                # Subspecies synonyms
                cur.execute("""
                    SELECT synonym_epithet, author, year, original_genus, annotations
                    FROM subspecies_synonyms WHERE valid_subspecies_id = ? ORDER BY synonym_epithet
                """, (ss_id,))
                ss_syns = []
                for ssyn_ep, ssyn_a, ssyn_y, ssyn_og, ssyn_ann in cur.fetchall():
                    ss_syn = {"epithet": ssyn_ep, "author": f"{ssyn_a},{ssyn_y}" if ssyn_a else None}
                    if ssyn_og:
                        ss_syn["originalGenus"] = ssyn_og
                    ss_syn["annotations"] = json.loads(ssyn_ann) if ssyn_ann else []
                    ss_syns.append(ss_syn)

                subspp_dict[ss_ep] = {
                    "epithet": ss_ep,
                    "author": ss_author_str,
                    "originalGenus": ss_og,
                    "annotations": [],
                    "synonyms": ss_syns
                }

            species_dict[s_epithet] = {
                "epithet": s_epithet,
                "author": s_author_str,
                "originalGenus": s_orig_genus,
                "annotations": [],
                "synonyms": sp_syns,
                "subspecies": subspp_dict
            }

        g_key = f"{g_name} ({g_subgenus})" if g_subgenus else g_name
        genera[g_key] = {
            "name": g_name,
            "subgenus": g_subgenus,
            "author": g_author_str,
            "tribe": tribe_name,
            "annotations": [],
            "synonyms": genus_syns,
            "species": species_dict
        }

    conn.close()

    output = {
        "subfamily": subfam_row[0],
        "subfamilyAuthor": subfam_author,
        "genera": genera
    }
    return jsonify(output)


@app.route("/api/export-distributions")
def api_export_distributions():
    from collections import OrderedDict, defaultdict
    subfamily = request.args.get("subfamily", "")
    if not subfamily:
        return jsonify({"error": "subfamily parameter required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT g.name, s.epithet, s.author, s.year, s.original_genus, r.name as region
        FROM distributions d
        JOIN species s ON d.species_id = s.id
        JOIN genera g ON s.genus_id = g.id
        JOIN subfamilies subfam ON g.subfamily_id = subfam.id
        JOIN regions r ON d.region_id = r.id
        WHERE UPPER(subfam.name) = UPPER(?)
        ORDER BY g.name, r.name, s.epithet
    """, (subfamily,))

    rows = cur.fetchall()
    conn.close()

    # Group by genus -> region -> species list
    by_genus = defaultdict(lambda: defaultdict(list))
    for g_name, s_ep, s_author, s_year, s_orig, region in rows:
        if s_orig:
            sp_str = f"{g_name} {s_ep} ({s_author},{s_year}) ({s_orig})"
        else:
            sp_str = f"{g_name} {s_ep} {s_author},{s_year}"
        by_genus[g_name][region].append(sp_str)

    output = OrderedDict()
    for g_name in sorted(by_genus):
        regions = by_genus[g_name]
        state_diversity = []
        for region in sorted(regions):
            sp_list = sorted(set(regions[region]))
            state_diversity.append({
                "name": region,
                "density": len(sp_list),
                "species": sp_list
            })
        output[g_name] = {
            "genus": g_name,
            "stateDiversity": state_diversity
        }

    return jsonify(output)


@app.route("/api/export-keys")
def api_export_keys():
    """Export identification keys as JSON, grouped by subfamily."""
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT k.id, k.title, k.key_type, k.scope_region, k.num_couplets,
               sf.name AS subfamily,
               COALESCE(src.authors || ' (' || src.year || ')', '') AS citation,
               src.doi
        FROM identification_keys k
        LEFT JOIN sources src ON k.source_id = src.id
        LEFT JOIN subfamilies sf ON k.scope_subfamily_id = sf.id
        LEFT JOIN genera g ON k.scope_genus_id = g.id
        ORDER BY sf.name, k.title
    """)
    keys = cur.fetchall()

    result = {}
    for k in keys:
        sf_name = k[5] or "Unassigned"
        if sf_name not in result:
            result[sf_name] = []

        # Fetch couplets for this key
        cur.execute("""
            SELECT couplet_number, lead_label, character_text,
                   result_type, result_couplet, result_taxon_name,
                   result_species_id, result_genus_id
            FROM key_couplets WHERE key_id=? ORDER BY sort_order
        """, (k[0],))
        couplets = [{
            "couplet_number": c[0], "lead_label": c[1], "character_text": c[2],
            "result_type": c[3], "result_couplet": c[4],
            "result_taxon_name": c[5], "has_species_link": c[6] is not None,
            "has_genus_link": c[7] is not None,
        } for c in cur.fetchall()]

        result[sf_name].append({
            "title": k[1], "key_type": k[2], "region": k[3],
            "num_couplets": k[4], "citation": k[6], "doi": k[7],
            "couplets": couplets,
        })

    conn.close()
    return jsonify(result)


# ============== Region Management Routes ==============

@app.route("/manage-regions")
def manage_regions():
    return render_template_string(MANAGE_REGIONS_TEMPLATE)


@app.route("/api/admin/region-stats")
def api_region_stats():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM regions")
    total = cur.fetchone()[0]
    cur.execute("SELECT region_type, COUNT(*) FROM regions GROUP BY region_type")
    by_type_raw = cur.fetchall()
    by_type = {"country": 0, "subdivision": 0, "unknown": 0}
    for row in by_type_raw:
        rtype = row[0] or "unknown"
        by_type[rtype] = by_type.get(rtype, 0) + row[1]
    cur.execute("SELECT COUNT(*) FROM regions WHERE parent_region_id IS NOT NULL")
    with_parent = cur.fetchone()[0]
    conn.close()
    return jsonify({"total": total, "by_type": by_type, "with_parent": with_parent})


@app.route("/api/admin/fix-region-hierarchy", methods=["POST"])
def api_fix_region_hierarchy():
    conn = get_db()
    cur = conn.cursor()
    updated = 0

    # Load all region names -> id for lookup
    cur.execute("SELECT id, name FROM regions")
    all_regions = {row[1]: row[0] for row in cur.fetchall()}

    for name, region_id in all_regions.items():
        if "-" in name:
            # Split on first dash only
            left, _ = name.split("-", 1)
            parent_id = all_regions.get(left)
            if parent_id:
                cur.execute(
                    "UPDATE regions SET parent_region_id=?, region_type='subdivision' WHERE id=?",
                    (parent_id, region_id)
                )
                updated += 1
            else:
                # Parent country not in DB — still mark as subdivision
                cur.execute(
                    "UPDATE regions SET region_type='subdivision' WHERE id=? AND (region_type IS NULL OR region_type='unknown')",
                    (region_id,)
                )
        else:
            # No dash — mark as country if type not already set
            cur.execute(
                "UPDATE regions SET region_type='country' WHERE id=? AND (region_type IS NULL OR region_type='unknown')",
                (region_id,)
            )

    conn.commit()
    conn.close()
    return jsonify({"updated": updated})


@app.route("/api/admin/orphan-regions")
def api_orphan_regions():
    conn = get_db()
    cur = conn.cursor()

    # Fetch all regions
    cur.execute("SELECT id, name FROM regions")
    all_regions = cur.fetchall()

    # Build a mapping: subdivision_part (the Y in X-Y) -> list of (id, full_name) for canonical regions
    subdivision_map = {}
    for row in all_regions:
        name = row[1]
        if "-" in name:
            _, part = name.split("-", 1)
            if part not in subdivision_map:
                subdivision_map[part] = []
            subdivision_map[part].append({"id": row[0], "name": name})

    # Find orphans: regions whose full name appears as a subdivision part
    orphans = []
    for row in all_regions:
        region_id = row[0]
        name = row[1]
        if "-" not in name and name in subdivision_map:
            cur.execute("SELECT COUNT(*) FROM distributions WHERE region_id=?", (region_id,))
            dist_count = cur.fetchone()[0]
            orphans.append({
                "orphan_id": region_id,
                "name": name,
                "dist_count": dist_count,
                "canonical": subdivision_map[name]
            })

    conn.close()
    return jsonify({"orphans": orphans})


@app.route("/api/admin/merge-region", methods=["POST"])
def api_merge_region():
    data = request.json
    orphan_id = data.get("orphan_id")
    canonical_id = data.get("canonical_id")
    if not orphan_id or not canonical_id:
        return jsonify({"error": "orphan_id and canonical_id required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE distributions SET region_id=? WHERE region_id=?", (canonical_id, orphan_id))
    moved = cur.rowcount
    cur.execute("DELETE FROM regions WHERE id=?", (orphan_id,))
    conn.commit()
    conn.close()
    return jsonify({"moved": moved, "deleted": orphan_id})


# ============== Identification Keys ==============

KEYS_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Identification Keys</h1>
<p style="margin-bottom:14px">Browse dichotomous identification keys extracted from Pensoft journals.</p>

<style>
.keys-filters {
    display: flex; gap: 10px; align-items: center; margin-bottom: 18px; flex-wrap: wrap;
}
.keys-filters select, .keys-filters input {
    font-size: 15px; padding: 7px 12px;
}
.keys-filters input[type=text] { flex: 1; min-width: 200px; }
.keys-table { width: 100%; border-collapse: collapse; }
.keys-table th {
    text-align: left; padding: 10px 12px; font-size: 13px;
    text-transform: uppercase; letter-spacing: 0.08em;
    color: var(--text-dim); border-bottom: 1px solid var(--border);
}
.keys-table td {
    padding: 10px 12px; border-bottom: 1px solid var(--border);
    font-size: 15px; color: var(--text-muted);
}
.keys-table tr { cursor: pointer; transition: background 0.12s; }
.keys-table tbody tr:hover { background: var(--surface-2); }
.key-type-badge {
    display: inline-block; padding: 2px 8px; border-radius: 3px;
    font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em;
    font-weight: 600;
}
.key-type-badge.species { background: rgba(50,240,122,0.15); color: var(--accent); }
.key-type-badge.genera { background: rgba(91,184,212,0.15); color: #5BB8D4; }
.key-type-badge.subfamilies { background: rgba(212,168,67,0.15); color: var(--gold); }
.key-type-badge.tribes { background: rgba(178,130,210,0.15); color: #B282D2; }

/* Expanded key detail */
.key-detail {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 5px; padding: 20px; margin: 12px 0;
}
.key-detail h3 { margin: 0 0 14px; color: var(--text); font-size: 18px; }
.couplet-table { width: 100%; border-collapse: collapse; font-size: 14px; }
.couplet-table th {
    text-align: left; padding: 6px 10px; font-size: 12px;
    text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--text-dim); border-bottom: 1px solid var(--border);
    background: var(--surface-2);
}
.couplet-table td {
    padding: 6px 10px; border-bottom: 1px solid rgba(255,255,255,0.04);
    vertical-align: top; color: var(--text-muted);
}
.couplet-table td.character { width: 100%; }
.couplet-table td.result { white-space: nowrap; width: 220px; }
.couplet-table td.result a { color: var(--accent); text-decoration: none; }
.couplet-table td.result a:hover { text-decoration: underline; }
.couplet-table tr.alt { background: rgba(255,255,255,0.015); }
.lead-marker {
    display: block;
    margin-bottom: 2px;
    color: var(--text);
    font-weight: 600;
    white-space: nowrap;
}
.lead-text {
    display: block;
}
.no-keys { color: var(--text-dim); font-style: italic; padding: 40px; text-align: center; }
.key-meta { font-size: 13px; color: var(--text-dim); margin-bottom: 12px; }
.key-meta span { margin-right: 16px; }
</style>

<div class="keys-filters">
    <select id="filter-subfamily" onchange="loadKeys()">
        <option value="">All subfamilies</option>
        {% for s in subfamilies %}
        <option value="{{ s.id }}">{{ s.name }}</option>
        {% endfor %}
    </select>
    <select id="filter-genus" onchange="loadKeys()">
        <option value="">All genera</option>
    </select>
    <select id="filter-type" onchange="loadKeys()">
        <option value="">All types</option>
        <option value="species">Species keys</option>
        <option value="genera">Genera keys</option>
        <option value="subfamilies">Subfamily keys</option>
    </select>
    <input type="text" id="filter-search" placeholder="Search key titles..."
           onkeyup="if(event.key==='Enter')loadKeys()">
    <button class="run-btn" onclick="loadKeys()" style="margin:0;padding:8px 18px">Search</button>
</div>

<div id="keys-container">
    <table class="keys-table">
        <thead>
            <tr>
                <th>Title</th>
                <th>Type</th>
                <th>Scope</th>
                <th>Region</th>
                <th>Couplets</th>
                <th>Source</th>
            </tr>
        </thead>
        <tbody id="keys-body"></tbody>
    </table>
    <div id="no-keys" class="no-keys" style="display:none">No identification keys found.</div>
</div>

<div id="key-detail-container"></div>

<script>
let expandedKeyId = null;

// When subfamily changes, refresh the genus dropdown
document.getElementById('filter-subfamily').addEventListener('change', function() {
    const sfId = this.value;
    const genSel = document.getElementById('filter-genus');
    genSel.innerHTML = '<option value="">All genera</option>';
    if (!sfId) return;
    fetch('/api/keys/genera-for-subfamily?subfamily_id=' + sfId)
        .then(r => r.json())
        .then(genera => {
            genera.forEach(g => {
                const opt = document.createElement('option');
                opt.value = g.id;
                opt.textContent = g.name;
                genSel.appendChild(opt);
            });
        });
});

function loadKeys() {
    const sf = document.getElementById('filter-subfamily').value;
    const genus = document.getElementById('filter-genus').value;
    const type = document.getElementById('filter-type').value;
    const q = document.getElementById('filter-search').value.trim();

    let url = '/api/keys?';
    if (sf) url += 'subfamily_id=' + sf + '&';
    if (genus) url += 'genus_id=' + genus + '&';
    if (type) url += 'key_type=' + type + '&';
    if (q) url += 'q=' + encodeURIComponent(q) + '&';

    fetch(url).then(r => r.json()).then(data => {
        const body = document.getElementById('keys-body');
        const noKeys = document.getElementById('no-keys');
        body.innerHTML = '';
        expandedKeyId = null;
        document.getElementById('key-detail-container').innerHTML = '';

        if (!data.keys || data.keys.length === 0) {
            noKeys.style.display = 'block';
            return;
        }
        noKeys.style.display = 'none';

        data.keys.forEach(k => {
            const tr = document.createElement('tr');
            tr.onclick = () => toggleKey(k.id);
            tr.innerHTML = `
                <td>${esc(k.title || 'Untitled key')}</td>
                <td><span class="key-type-badge ${k.key_type || ''}">${k.key_type || '?'}</span></td>
                <td>${esc(k.scope_name || '')}</td>
                <td>${esc(k.scope_region || '')}</td>
                <td>${k.num_couplets || 0}</td>
                <td style="font-size:13px;max-width:250px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
                    title="${esc(k.source_citation || '')}">${esc(k.source_citation || '')}</td>
            `;
            body.appendChild(tr);
        });
    });
}

function toggleKey(keyId) {
    const container = document.getElementById('key-detail-container');
    if (expandedKeyId === keyId) {
        container.innerHTML = '';
        expandedKeyId = null;
        return;
    }
    expandedKeyId = keyId;
    container.innerHTML = '<div class="key-detail"><p style="color:var(--text-dim)">Loading...</p></div>';

    fetch('/api/keys/' + keyId).then(r => r.json()).then(data => {
        if (data.error) {
            container.innerHTML = '<div class="key-detail"><p style="color:var(--danger)">Error loading key.</p></div>';
            return;
        }

        let html = '<div class="key-detail">';
        html += '<h3>' + esc(data.title || 'Key') + '</h3>';
        html += '<div class="key-meta">';
        if (data.source_citation) html += '<span>Source: ' + esc(data.source_citation) + '</span>';
        if (data.scope_region) html += '<span>Region: ' + esc(data.scope_region) + '</span>';
        html += '</div>';

        html += '<table class="couplet-table"><thead><tr>';
        html += '<th>Lead</th><th>Result</th>';
        html += '</tr></thead><tbody>';

        (data.couplets || []).forEach((c, i) => {
            const isAlt = i % 2 === 1;

            let result = '';
            if (c.result_type === 'couplet' && c.result_couplet != null) {
                result = '&rarr; ' + c.result_couplet;
            } else if (c.result_type === 'taxon') {
                if (c.result_species_id) {
                    result = '<a href="#" onclick="event.stopPropagation();showSpecies(' + c.result_species_id + ')">'
                           + esc(c.result_taxon_name || '?') + '</a>';
                } else if (c.result_genus_id) {
                    result = '<a href="#" onclick="event.stopPropagation();showGenus(' + c.result_genus_id + ')">'
                           + esc(c.result_taxon_name || '?') + '</a>';
                } else {
                    result = '<i>' + esc(c.result_taxon_name || '?') + '</i>';
                }
            }

            html += '<tr class="' + (isAlt ? 'alt' : '') + '">';
            html += '<td class="character">';
            if (c.lead_label) html += '<span class="lead-marker">' + esc(c.lead_label) + '</span>';
            html += '<span class="lead-text">' + esc(c.character_text || '') + '</span>';
            html += '</td>';
            html += '<td class="result">' + result + '</td>';
            html += '</tr>';
        });

        html += '</tbody></table></div>';
        container.innerHTML = html;
    });
}

function showSpecies(id) {
    // Navigate to browse page and show species detail
    window.location.href = '/browse#species-' + id;
}

function showGenus(id) {
    window.location.href = '/browse#genus-' + id;
}

function esc(s) {
    if (!s) return '';
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

// Initial load
loadKeys();
</script>
""")


@app.route("/keys")
def keys_page():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM subfamilies ORDER BY name")
    subfamilies = [dict(r) for r in cur.fetchall()]
    conn.close()
    return render_template_string(KEYS_TEMPLATE, subfamilies=subfamilies)


@app.route("/api/keys")
def api_keys_list():
    """List identification keys with optional filters."""
    conn = get_db()
    cur = conn.cursor()

    sf_id = request.args.get("subfamily_id", "")
    genus_id = request.args.get("genus_id", "")
    key_type = request.args.get("key_type", "")
    q = request.args.get("q", "").strip()

    sql = """
        SELECT k.id, k.title, k.key_type, k.scope_rank, k.scope_region,
               k.num_couplets, k.scope_subfamily_id, k.scope_tribe_id, k.scope_genus_id,
               COALESCE(sf.name, '') AS sf_name,
               COALESCE(t.name, '') AS tribe_name,
               COALESCE(g.name, '') AS genus_name,
               COALESCE(src.authors || ' (' || src.year || ')', src.citation_key, '') AS source_citation
        FROM identification_keys k
        LEFT JOIN sources src ON k.source_id = src.id
        LEFT JOIN subfamilies sf ON k.scope_subfamily_id = sf.id
        LEFT JOIN tribes t ON k.scope_tribe_id = t.id
        LEFT JOIN genera g ON k.scope_genus_id = g.id
        WHERE 1=1
    """
    params = []

    if sf_id:
        sql += " AND (k.scope_subfamily_id = ? OR g.subfamily_id = ?)"
        params += [sf_id, sf_id]
    if genus_id:
        sql += " AND k.scope_genus_id = ?"
        params.append(genus_id)
    if key_type:
        sql += " AND k.key_type = ?"
        params.append(key_type)
    if q:
        sql += " AND k.title LIKE ?"
        params.append(f"%{q}%")

    sql += " ORDER BY k.id DESC LIMIT 200"

    cur.execute(sql, params)
    rows = cur.fetchall()

    keys = []
    for r in rows:
        scope_name = r[11] or r[10] or r[9]  # genus, tribe, subfamily
        keys.append({
            "id": r[0], "title": r[1], "key_type": r[2],
            "scope_rank": r[3], "scope_region": r[4],
            "num_couplets": r[5], "scope_name": scope_name,
            "source_citation": r[12],
        })

    conn.close()
    return jsonify({"keys": keys})


@app.route("/api/keys/<int:key_id>")
def api_key_detail(key_id):
    """Return a full key with couplets."""
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT k.id, k.title, k.key_type, k.scope_region, k.num_couplets,
               COALESCE(src.authors || ' (' || src.year || ')', src.citation_key, '') AS source_citation,
               src.doi
        FROM identification_keys k
        LEFT JOIN sources src ON k.source_id = src.id
        WHERE k.id = ?
    """, (key_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "not found"}), 404

    result = {
        "id": row[0], "title": row[1], "key_type": row[2],
        "scope_region": row[3], "num_couplets": row[4],
        "source_citation": row[5], "doi": row[6],
    }

    cur.execute("""
        SELECT couplet_number, lead_label, character_text,
               result_type, result_couplet, result_taxon_name,
               result_species_id, result_genus_id, figure_refs
        FROM key_couplets
        WHERE key_id = ?
        ORDER BY sort_order, couplet_number
    """, (key_id,))

    result["couplets"] = [
        {
            "couplet_number": c[0], "lead_label": c[1], "character_text": c[2],
            "result_type": c[3], "result_couplet": c[4], "result_taxon_name": c[5],
            "result_species_id": c[6], "result_genus_id": c[7],
            "figure_refs": json.loads(c[8]) if c[8] else None,
        }
        for c in cur.fetchall()
    ]

    conn.close()
    return jsonify(result)


@app.route("/api/keys/genera-for-subfamily")
def api_keys_genera_for_subfamily():
    """Return genera for a subfamily (for the key filter dropdown)."""
    sf_id = request.args.get("subfamily_id", "")
    if not sf_id:
        return jsonify([])
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT DISTINCT g.id, g.name FROM genera g "
        "JOIN identification_keys k ON k.scope_genus_id = g.id "
        "WHERE g.subfamily_id = ? ORDER BY g.name",
        (sf_id,)
    )
    genera = [{"id": r[0], "name": r[1]} for r in cur.fetchall()]
    conn.close()
    return jsonify(genera)


# ============== Pipeline ==============

PIPELINE_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Pipeline</h1>
<p style="margin-bottom:20px">Stream maintenance scripts live. One script at a time.</p>

<style>
/* ── Grid ─────────────────────────────────────────── */
.pipeline-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    margin-bottom: 12px;
}

/* ── Cards ────────────────────────────────────────── */
.pipeline-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 3px solid var(--accent-mid);
    padding: 18px 18px 16px;
    border-radius: 5px;
    transition: border-color 0.18s;
    position: relative;
}
.pipeline-card:hover { border-color: var(--border-hi); border-left-color: var(--accent); }
.pipeline-card h3 {
    margin: 0 0 8px;
    font-family: 'Inter', sans-serif;
    font-size: 20px;
    font-weight: 600;
    color: var(--text);
    letter-spacing: 0.03em;
}
.pipeline-card > p { margin: 0 0 16px; color: var(--text-muted); font-size: 16px; line-height: 1.55; }
.pipeline-card > label {
    font-family: 'Inter', sans-serif;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-dim);
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin: 0 0 5px;
}
.pipeline-card select { margin-bottom: 2px; }

/* ── Option checkboxes ────────────────────────────── */
.opts {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 12px 0 16px;
}
.opts label {
     display: flex;
     align-items: center;
     gap: 10px;
     font-family: 'Inter', sans-serif;
     font-size: 16px;
     font-weight: 400;
     color: var(--text-muted);
     text-transform: none;
     letter-spacing: 0;
     cursor: pointer;
    transition: color 0.12s;
    padding: 4px 0;
}
.opts label:hover { color: var(--text); }
.opts input[type=checkbox] {
    appearance: none;
    width: 19px;
    height: 19px;
    border: 1px solid var(--border-hi);
    border-radius: 3px;
    background: var(--surface-2);
    cursor: pointer;
    flex-shrink: 0;
    position: relative;
    transition: border-color 0.12s, background 0.12s;
}
.opts input[type=checkbox]:hover { border-color: var(--accent-mid); }
.opts input[type=checkbox]:checked {
    background: var(--accent-mid);
    border-color: var(--accent-mid);
}
.opts input[type=checkbox]:checked::after {
    content: '';
    position: absolute;
    left: 5px; top: 1px;
    width: 7px; height: 10px;
    border: 2px solid #060A07;
    border-top: none;
    border-left: none;
    transform: rotate(45deg);
}
.opts code { font-size: 14px; }

/* ── Run buttons ──────────────────────────────────── */
.run-btn {
    background: transparent;
    color: var(--accent);
    border: 1px solid var(--accent-mid);
    border-radius: 4px;
    padding: 10px 22px;
    cursor: pointer;
    font-size: 15px;
    font-family: 'Inter', sans-serif;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-top: 0;
    transition: all 0.14s;
}
.run-btn:hover {
    background: var(--accent);
    color: #040A06;
    box-shadow: 0 0 16px rgba(50,240,122,0.22);
}
.run-btn:disabled {
    color: var(--text-dim);
    border-color: var(--border);
    background: transparent;
    box-shadow: none;
    cursor: not-allowed;
}
.full-pipeline-btn {
    background: transparent;
    color: var(--gold);
    border: 1px solid rgba(212,168,67,0.45);
    border-radius: 4px;
    padding: 11px 28px;
    cursor: pointer;
    font-size: 15px;
    font-family: 'Inter', sans-serif;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-right: 10px;
    margin-top: 0;
    transition: all 0.14s;
}
.full-pipeline-btn:hover {
    background: var(--gold);
    color: #040A06;
    box-shadow: 0 0 16px rgba(212,168,67,0.22);
}
.full-pipeline-btn:disabled {
    color: var(--text-dim);
    border-color: var(--border);
    background: transparent;
    cursor: not-allowed;
}
.cancel-btn {
    background: transparent;
    color: var(--danger);
    border: 1px solid rgba(255,79,79,0.4);
     border-radius: 4px;
     padding: 11px 22px;
     cursor: pointer;
     font-size: 15px;
     font-family: 'Inter', sans-serif;
     font-weight: 600;
     letter-spacing: 0.08em;
     text-transform: uppercase;
     display: none;
     margin-top: 0;
     transition: all 0.14s;
}
.cancel-btn:hover { background: var(--danger); color: #fff; }

/* ── Terminal output ──────────────────────────────── */
#output-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 5px;
    overflow: hidden;
    margin-top: 12px;
}
.term-header {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 11px 18px;
    background: var(--surface-2);
    border-bottom: 1px solid var(--border);
}
.term-dots { display: flex; gap: 6px; }
.term-dot {
    width: 13px; height: 13px;
    border-radius: 50%;
    background: var(--text-dim);
    transition: background 0.3s, box-shadow 0.3s;
}
.term-dot.live {
    background: var(--accent);
    box-shadow: 0 0 8px var(--accent);
    animation: blink-dot 1.6s ease-in-out infinite;
}
@keyframes blink-dot { 0%,100%{opacity:1} 50%{opacity:.35} }
.term-label {
    font-family: 'JetBrains Mono', monospace;
    font-size: 15px;
    color: var(--text-dim);
    flex: 1;
    letter-spacing: 0.04em;
}
#status-bar {
    font-family: 'Inter', sans-serif;
    font-size: 15px;
    font-weight: 500;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
    min-width: 60px;
    text-align: right;
}
#output {
    background: #030605;
    color: #7EA882;
    font-family: 'JetBrains Mono', monospace;
    font-size: 15px;
    padding: 20px 22px;
    height: 540px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-all;
    line-height: 1.8;
    scrollbar-width: thin;
    scrollbar-color: var(--border-hi) transparent;
}
#output::-webkit-scrollbar { width: 4px; }
#output::-webkit-scrollbar-track { background: transparent; }
#output::-webkit-scrollbar-thumb { background: var(--border-hi); border-radius: 2px; }
.out-line-ok   { color: #6A9E6E; }
.out-line-add  { color: #32F07A; }
.out-line-rem  { color: #FF7A5A; }
.out-line-fail { color: #FF4F4F; }
.out-line-done { color: #D4A843; font-weight: 500; }
.out-line-info { color: #5BB8D4; }
</style>

<div class="pipeline-grid">

  <!-- ZooBank Import -->
  <div class="pipeline-card">
    <h3>ZooBank Import</h3>
    <p>Queries ZooBank for newly registered species names and adds any not yet in the database with <code>annotations=["zoobank"]</code>.</p>
    <label>Subfamily
      <select id="zoobank-subfamily">
        <option value="">All subfamilies (~slow)</option>
        {% for s in subfamilies %}
        <option value="{{ s.name }}">{{ s.name }}</option>
        {% endfor %}
      </select>
    </label>
    <div class="opts">
      <label><input type="checkbox" id="zoobank-dryrun"> Dry run</label>
    </div>
    <button class="run-btn" onclick="runScript('zoobank')">Run ZooBank Import</button>
  </div>

  <!-- GBIF Scrapper -->
  <div class="pipeline-card">
    <h3>GBIF Scrapper</h3>
    <p>Queries GBIF for species data. By default runs Phase 1 (images) only; enable additional phases below.</p>
    <label>Subfamily
      <select id="gbif-subfamily">
        <option value="">All subfamilies (~32 min)</option>
        {% for s in subfamilies %}
        <option value="{{ s.name }}">{{ s.name }}</option>
        {% endfor %}
      </select>
    </label>
    <div class="opts">
      <label><input type="checkbox" id="gbif-phase1" checked> Phase 1 — images (<code>gbif</code> / <code>holotype_img</code> annotations)</label>
      <label><input type="checkbox" id="gbif-distributions"> Phase 2 — distributions + phenology</label>
      <label><input type="checkbox" id="gbif-typedata"> Phase 3 — type specimen data</label>
      <label><input type="checkbox" id="gbif-resume"> Resume (skip already-processed)</label>
      <label><input type="checkbox" id="gbif-dryrun"> Dry run</label>
    </div>
    <button class="run-btn" onclick="runScript('gbif')">Run GBIF Scrapper</button>
  </div>

  <!-- Export Nomenclature -->
  <div class="pipeline-card">
    <h3>Export Nomenclature</h3>
    <p>Regenerates all <code>*_nomenclature.json</code> files directly into the IoNA website directory.</p>
    <p>Exports all subfamilies (~5–10 sec).</p>
    <br>
    <button class="run-btn" onclick="runScript('export')">Run Export</button>
  </div>

  <!-- Pensoft Keys -->
  <div class="pipeline-card">
    <h3>Pensoft Scraper</h3>
    <p>Scrape Pensoft journals for identification keys, figures, and taxonomic treatments.</p>
    <label>Journal
      <select id="pensoft-journal">
        <option value="">All journals</option>
        <option value="zookeys">ZooKeys</option>
        <option value="jhr">JHR</option>
        <option value="dez">DEZ</option>
        <option value="zse">ZSE</option>
        <option value="afriinvertebr">African Invertebrates</option>
        <option value="asp">Arthropod Systematics & Phylogeny</option>
      </select>
    </label>
    <label>Subfamily
      <select id="pensoft-subfamily">
        <option value="">All subfamilies</option>
        {% for s in subfamilies %}
        <option value="{{ s }}">{{ s }}</option>
        {% endfor %}
      </select>
    </label>
    <label style="margin-top:8px;">Article ID(s)
      <input type="text" id="pensoft-article-id" placeholder="e.g. 163690 or 163690,172251 (leave blank for discovery)">
    </label>
    <div class="opts">
      <label><input type="checkbox" id="pensoft-skip-discovery"> Skip discovery</label>
      <label><input type="checkbox" id="pensoft-skip-download"> Skip download</label>
      <label><input type="checkbox" id="pensoft-resume"> Resume (skip already-processed)</label>
      <label><input type="checkbox" id="pensoft-dryrun"> Dry run</label>
      <label><input type="checkbox" id="pensoft-figures"> Extract figures</label>
      <label><input type="checkbox" id="pensoft-treatments"> Extract treatments</label>
      <label><input type="checkbox" id="pensoft-import-treatments"> Import treatments</label>
      <label><input type="checkbox" id="pensoft-all-phases" onchange="toggleAllPensoft(this)"> All phases</label>
    </div>
    <button class="run-btn" onclick="runScript('pensoft')">Run Pensoft Scraper</button>
    <a href="/keys" target="_blank" style="margin-left:12px;font-size:0.95em;">View Keys &rarr;</a>
  </div>

</div>

<div style="display:flex;gap:8px;align-items:center;margin-bottom:12px;">
  <button class="full-pipeline-btn" onclick="runScript('full')">&#9654;&ensp;Full Pipeline</button>
  <button class="cancel-btn" id="cancel-btn" onclick="cancelScript()">&#9632;&ensp;Cancel</button>
</div>

<div id="output-card">
  <div class="term-header">
    <div class="term-dots"><div class="term-dot" id="term-dot"></div></div>
    <div class="term-label" id="term-label">pipeline output — idle</div>
    <div id="status-bar">Idle</div>
  </div>
  <div id="output"></div>
</div>

<script>
let es = null;

function toggleAllPensoft(cb) {
  const ids = ['pensoft-figures', 'pensoft-treatments', 'pensoft-import-treatments'];
  ids.forEach(id => { document.getElementById(id).checked = cb.checked; });
}

function allRunBtns() {
  return document.querySelectorAll('.run-btn, .full-pipeline-btn');
}

function setRunning(running, label) {
  allRunBtns().forEach(b => b.disabled = running);
  document.getElementById('cancel-btn').style.display = running ? 'inline-block' : 'none';
  document.getElementById('status-bar').textContent = running ? 'Running' : 'Idle';
  const dot = document.getElementById('term-dot');
  if (dot) dot.classList.toggle('live', running);
  const lbl = document.getElementById('term-label');
  if (lbl) lbl.textContent = running ? 'pipeline output — ' + (label || '…').toLowerCase() : 'pipeline output — idle';
}

function appendLine(text) {
  const out = document.getElementById('output');
  const div = document.createElement('div');
  // Colour-code based on content
  if (/ADDED gbif|would added gbif/i.test(text)) div.className = 'out-line-add';
  else if (/REMOVED gbif|would.*remov/i.test(text)) div.className = 'out-line-rem';
  else if (/^\s*INSERTED\s*$/i.test(text)) div.className = 'out-line-add';
  else if (/combination detected|comb.*needs review/i.test(text)) div.className = 'out-line-rem';
  else if (/FETCH FAILED|Fetch error:|ERROR|error/i.test(text)) div.className = 'out-line-fail';
  else if (/Done\.|Summary|Next step/i.test(text)) div.className = 'out-line-done';
  else if (/^(GBIF scrub|Exporting|Species to check|Scope:|Genera:)/i.test(text)) div.className = 'out-line-info';
  else div.className = 'out-line-ok';
  div.textContent = text;
  out.appendChild(div);
  out.scrollTop = out.scrollHeight;
}

function runScript(type) {
  if (es) { es.close(); es = null; }

  const out = document.getElementById('output');
  out.innerHTML = '';

  let url = '/api/pipeline-run?script=' + type;
  if (type === 'zoobank' || type === 'full') {
    const sf = document.getElementById('zoobank-subfamily').value;
    const dryrun = document.getElementById('zoobank-dryrun').checked;
    if (sf) url += '&zoobank_subfamily=' + encodeURIComponent(sf);
    if (dryrun) url += '&zoobank_dryrun=1';
  }
  if (type === 'gbif' || type === 'full') {
    const sf = document.getElementById('gbif-subfamily').value;
    const phase1 = document.getElementById('gbif-phase1').checked;
    const distributions = document.getElementById('gbif-distributions').checked;
    const typedata = document.getElementById('gbif-typedata').checked;
    const resume = document.getElementById('gbif-resume').checked;
    const dryrun = document.getElementById('gbif-dryrun').checked;
    if (!phase1 && !distributions && !typedata) {
      alert('Select at least one phase to run.');
      return;
    }
    if (sf) url += '&subfamily=' + encodeURIComponent(sf);
    if (!phase1) url += '&skip_images=1';
    if (distributions) url += '&import_distributions=1';
    if (typedata) url += '&import_type_data=1';
    if (resume) url += '&resume=1';
    if (dryrun) url += '&dryrun=1';
  }

  if (type === 'pensoft') {
    const journal = document.getElementById('pensoft-journal').value;
    const sf = document.getElementById('pensoft-subfamily').value;
    const articleId = document.getElementById('pensoft-article-id').value.trim();
    const skipDisc = document.getElementById('pensoft-skip-discovery').checked;
    const skipDl = document.getElementById('pensoft-skip-download').checked;
    const resume = document.getElementById('pensoft-resume').checked;
    const dryrun = document.getElementById('pensoft-dryrun').checked;
    if (journal) url += '&pensoft_journal=' + encodeURIComponent(journal);
    if (sf) url += '&pensoft_subfamily=' + encodeURIComponent(sf);
    if (articleId) url += '&pensoft_article_id=' + encodeURIComponent(articleId);
    const figures = document.getElementById('pensoft-figures').checked;
    const treatments = document.getElementById('pensoft-treatments').checked;
    const importTreatments = document.getElementById('pensoft-import-treatments').checked;
    if (skipDisc) url += '&pensoft_skip_discovery=1';
    if (skipDl) url += '&pensoft_skip_download=1';
    if (resume) url += '&pensoft_resume=1';
    if (dryrun) url += '&pensoft_dryrun=1';
    if (figures) url += '&pensoft_figures=1';
    if (treatments) url += '&pensoft_treatments=1';
    if (importTreatments) url += '&pensoft_import_treatments=1';
  }

  const labels = { zoobank: 'Running ZooBank import…', gbif: 'Running GBIF scrapper…', export: 'Running export…', full: 'Running full pipeline…', pensoft: 'Running Pensoft scraper…' };
  setRunning(true, labels[type] || 'Running…');

  es = new EventSource(url);

  es.addEventListener('line', e => appendLine(e.data));

  es.addEventListener('done', e => {
    es.close(); es = null;
    setRunning(false);
    document.getElementById('status-bar').textContent = 'Finished. ' + (e.data || '');
  });

  es.addEventListener('error', e => {
    appendLine('[Connection error or script crashed]');
    es.close(); es = null;
    setRunning(false);
    document.getElementById('status-bar').textContent = 'Error — see output above.';
  });
}

function cancelScript() {
  if (es) { es.close(); es = null; }
  fetch('/api/pipeline-cancel', {method: 'POST'})
    .then(r => r.json())
    .then(d => {
      appendLine('[Cancelled by user]');
      setRunning(false);
      document.getElementById('status-bar').textContent = 'Cancelled.';
    });
}
</script>
""")


@app.route("/pipeline")
def pipeline():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT name FROM subfamilies ORDER BY name")
    subfamilies = [{"name": r[0]} for r in cur.fetchall()]
    conn.close()
    return render_template_string(PIPELINE_TEMPLATE, subfamilies=subfamilies)


@app.route("/api/pipeline-run")
def api_pipeline_run():
    global _running_proc

    script = request.args.get("script", "")
    subfamily = request.args.get("subfamily", "")
    skip_images = request.args.get("skip_images") == "1"
    import_distributions = request.args.get("import_distributions") == "1"
    import_type_data = request.args.get("import_type_data") == "1"
    resume = request.args.get("resume") == "1"
    dryrun = request.args.get("dryrun") == "1"
    pensoft_article_id = request.args.get("pensoft_article_id", "")
    zoobank_subfamily = request.args.get("zoobank_subfamily", "")
    zoobank_dryrun = request.args.get("zoobank_dryrun") == "1"

    BASE = Path(__file__).parent

    def build_zoobank_cmd():
        cmd = [sys.executable, "-u", str(BASE / "scripts" / "import_zoobank_species.py")]
        if zoobank_subfamily:
            cmd += ["--subfamily", zoobank_subfamily]
        else:
            cmd.append("--all")
        if zoobank_dryrun:
            cmd.append("--dry-run")
        return cmd

    def build_gbif_cmd():
        cmd = [sys.executable, "-u", str(BASE / "scripts" / "gbif_scrapper.py")]
        if subfamily:
            cmd += ["--subfamily", subfamily]
        if skip_images:
            cmd.append("--skip-images")
        if import_distributions:
            cmd.append("--import-distributions")
        if import_type_data:
            cmd.append("--import-type-data")
        if resume:
            cmd.append("--resume")
        if dryrun:
            cmd.append("--dry-run")
        return cmd

    def build_export_cmd():
        return [sys.executable, "-u", str(BASE / "export_nomenclature.py")]

    def build_pensoft_cmd():
        cmd = [sys.executable, "-u", str(BASE / "scripts" / "scrape_pensoft_keys.py")]
        pensoft_journal = request.args.get("pensoft_journal", "")
        if pensoft_journal:
            cmd += ["--journal", pensoft_journal]
        pensoft_subfamily = request.args.get("pensoft_subfamily", "")
        if pensoft_subfamily:
            cmd += ["--subfamily", pensoft_subfamily]
        if pensoft_article_id:
            cmd += ["--article-id", pensoft_article_id]
        if request.args.get("pensoft_skip_discovery") == "1":
            cmd.append("--skip-discovery")
        if request.args.get("pensoft_skip_download") == "1":
            cmd.append("--skip-download")
        if request.args.get("pensoft_resume") == "1":
            cmd.append("--resume")
        if request.args.get("pensoft_dryrun") == "1":
            cmd.append("--dry-run")
        if request.args.get("pensoft_figures") == "1":
            cmd.append("--figures")
        if request.args.get("pensoft_treatments") == "1":
            cmd.append("--treatments")
        if request.args.get("pensoft_import_treatments") == "1":
            cmd.append("--import-treatments")
        return cmd

    if script == "zoobank":
        commands = [build_zoobank_cmd()]
    elif script == "gbif":
        commands = [build_gbif_cmd()]
    elif script == "export":
        commands = [build_export_cmd()]
    elif script == "pensoft":
        commands = [build_pensoft_cmd()]
    elif script == "full":
        commands = [build_zoobank_cmd(), build_gbif_cmd(), build_export_cmd()]
    else:
        return Response("data: unknown script\n\n", mimetype="text/event-stream")

    def generate():
        global _running_proc
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}

        for cmd in commands:
            label = " ".join(cmd[2:3])  # script name only
            yield f"event: line\ndata: \u25b6 {' '.join(cmd[2:])}\n\n"

            try:
                proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1, env=env, cwd=str(BASE)
                )
                _running_proc = proc
            except Exception as e:
                yield f"event: line\ndata: ERROR starting process: {e}\n\n"
                yield f"event: done\ndata: \n\n"
                return

            for line in proc.stdout:
                yield f"event: line\ndata: {line.rstrip()}\n\n"

            proc.wait()
            _running_proc = None

            if proc.returncode not in (0, -signal.SIGTERM):
                yield f"event: line\ndata: [exited with code {proc.returncode}]\n\n"
                yield f"event: done\ndata: Script exited with errors.\n\n"
                return

            if proc.returncode == -signal.SIGTERM:
                return  # cancelled — client already knows

        yield f"event: done\ndata: All done.\n\n"

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/pipeline-cancel", methods=["POST"])
def api_pipeline_cancel():
    global _running_proc
    if _running_proc and _running_proc.poll() is None:
        _running_proc.terminate()
        _running_proc = None
        return jsonify({"cancelled": True})
    return jsonify({"cancelled": False})


# ============== Paper Ingestion ==============

EXTRACTION_PROMPT = """Parse this taxonomic paper and output JSON with the following structure:
{
  "new_genera": [{"name": "...", "author": "...", "year": ..., "subfamily": "...", "tribe": "..."}],
  "new_species": [{"genus": "...", "epithet": "...", "author": "...", "year": ...}],  // genus and epithet SEPARATE
  "new_synonyms": [{"genus": "...", "epithet": "...", "syn_epithet": "...", "syn_author": "...", "syn_year": ..., "original_genus": "..."}],
  "distributions": [{"genus": "...", "epithet": "...", "country": "...", "state": "..."}],
  "host_records": [{"genus": "...", "epithet": "...", "host_family": "...", "host_genus": "...", "host_species": "...", "host_subspecies": "..."}]
}

Rules:
- Only include entries explicitly stated in the paper. Do not infer ranges, hosts, or synonymies.
- Use lowercase for all species epithets.
- Genus names must be capitalized (e.g. "Anisobas", not "anisobas").
- For new genera: name (capitalized), author(s), year, subfamily (ALL CAPS), tribe (ALL CAPS if known).
- For distributions:
  - Derive ONLY from "Material examined" specimen data — not from range descriptions.
  - Always provide "country" as the full English country name (e.g. "United States", "Russia", "United Kingdom").
  - Add "state" only when the paper explicitly names a state, province, or territory. Use the full name
    (e.g. "California", "Ontario", "Bavaria", "Primorsky Krai", "New South Wales", "Jalisco").
  - Omit "state" entirely for country-level records — do not set it to null or empty.
  - Create a SEPARATE entry for each distinct country/state combination.
  - Zoogeographic terms ("Neotropical", "Palearctic", "Afrotropical") are NOT valid distribution entries.
  - Do not assume endemism; capture every locality mentioned in specimen data.
- For host records: host_family required; host_genus and host_species only if explicitly stated.
  - If the host is a subspecies/trinomial, put the species epithet in host_species and the subspecies epithet in host_subspecies.
- Include empty arrays [] for categories with no entries.

IMPORTANT: Scan the "Material examined" section once per species to ensure all localities are captured.

Return ONLY the JSON object — no markdown fences, no commentary."""


INGEST_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Ingest Paper</h1>

<div class="card">
    <h2>1. Search Zotero</h2>
    <div class="inline-form">
        <div><input type="text" id="zotero-query" placeholder="Author, title, or keyword..." onkeydown="if(event.key==='Enter'){event.preventDefault();searchIngestZotero();}"></div>
        <button type="button" onclick="searchIngestZotero()" style="margin-top:0">Search</button>
    </div>
    <div id="zotero-results" class="zotero-results" style="margin-top:12px;"></div>
</div>

<div class="card" id="source-card" style="display:none;">
    <h2>2. Source Metadata</h2>
    <p>Auto-filled from Zotero. Edit if needed.</p>
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:0 16px;">
        <div>
            <label>Citation Key</label>
            <input type="text" id="ing-citation-key">
        </div>
        <div>
            <label>Authors</label>
            <input type="text" id="ing-authors">
        </div>
        <div>
            <label>Year</label>
            <input type="text" id="ing-year">
        </div>
        <div>
            <label>Journal</label>
            <input type="text" id="ing-journal">
        </div>
        <div>
            <label>Title</label>
            <input type="text" id="ing-title" style="grid-column:span 2">
        </div>
        <div>
            <label>Volume</label>
            <input type="text" id="ing-volume">
        </div>
        <div>
            <label>Pages</label>
            <input type="text" id="ing-pages">
        </div>
        <div>
            <label>DOI</label>
            <input type="text" id="ing-doi">
        </div>
    </div>
    <input type="hidden" id="ing-zotero-item-id">
    <div id="pdf-status" style="margin-top:12px;"></div>
    <button type="button" onclick="extractData()" id="extract-btn" style="background:var(--gold); color:#000;">Extract Taxonomic Data</button>
</div>

<div class="card" id="extract-card" style="display:none;">
    <h2>3. Extracted Data</h2>
    <div id="extract-status"></div>
    <textarea id="extract-json" rows="20" style="font-family:'JetBrains Mono',monospace; font-size:14px;"></textarea>
    <div style="display:flex; gap:12px;">
        <button type="button" onclick="previewIngest()">Preview</button>
        <button type="button" onclick="importIngest()" style="background:#28a745;">Import All</button>
    </div>
    <div id="ingest-preview" style="margin-top:16px;"></div>
</div>

<script>
let selectedItemId = null;

function searchIngestZotero() {
    const query = document.getElementById('zotero-query').value.trim();
    if (!query) return;
    const resultsDiv = document.getElementById('zotero-results');
    resultsDiv.innerHTML = '<p style="color:var(--text-muted)">Searching...</p>';

    fetch('/api/zotero-search?q=' + encodeURIComponent(query))
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                resultsDiv.innerHTML = '<p style="color:var(--text-muted)">' + data.error + '</p>';
                return;
            }
            if (data.length === 0) {
                resultsDiv.innerHTML = '<p>No results found.</p>';
                return;
            }
            resultsDiv.innerHTML = data.map(item => `
                <div class="zotero-item" onclick="selectIngestPaper(this)"
                     data-key="${item.citation_key}"
                     data-item-key="${item.key}"
                     data-authors="${item.authors}"
                     data-year="${item.year}"
                     data-title="${(item.title || '').replace(/"/g, '&quot;')}"
                     data-journal="${(item.journal || '').replace(/"/g, '&quot;')}"
                     data-volume="${(item.volume || '').replace(/"/g, '&quot;')}"
                     data-pages="${(item.pages || '').replace(/"/g, '&quot;')}"
                     data-doi="${(item.doi || '').replace(/"/g, '&quot;')}"
                     data-tags="${(item.tags || []).join('|').replace(/"/g, '&quot;')}"
                     style="${item.ingested ? 'border-left: 3px solid var(--success, #28a745);' : ''}">
                    <div class="title">${item.ingested ? '<span style="background:#28a745;color:#fff;padding:1px 6px;border-radius:3px;font-size:11px;margin-right:6px;">INGESTED</span>' : ''}${item.title}</div>
                    <div class="meta">${item.authors}, ${item.year}${item.journal ? ' — ' + item.journal : ''}${item.volume ? ' ' + item.volume : ''}${item.pages ? ':' + item.pages : ''}</div>
                    ${item.doi ? '<div class="meta">DOI: ' + item.doi + '</div>' : ''}
                    ${item.tags && item.tags.length ? '<div class="meta" style="color:var(--accent-mid)">Tags: ' + item.tags.join(', ') + '</div>' : ''}
                </div>
            `).join('');
        })
        .catch(err => {
            resultsDiv.innerHTML = '<p style="color:var(--danger)">Error searching Zotero.</p>';
        });
}

var selectedZoteroTags = [];
function selectIngestPaper(el) {
    document.getElementById('ing-citation-key').value = el.dataset.key;
    document.getElementById('ing-authors').value = el.dataset.authors;
    document.getElementById('ing-year').value = el.dataset.year;
    document.getElementById('ing-title').value = el.dataset.title;
    document.getElementById('ing-journal').value = el.dataset.journal || '';
    document.getElementById('ing-volume').value = el.dataset.volume || '';
    document.getElementById('ing-pages').value = el.dataset.pages || '';
    document.getElementById('ing-doi').value = el.dataset.doi || '';
    document.getElementById('ing-zotero-item-id').value = el.dataset.itemKey;
    selectedItemId = el.dataset.itemKey;
    selectedZoteroTags = (el.dataset.tags || '').split('|').filter(t => t);

    document.getElementById('source-card').style.display = '';
    document.getElementById('extract-card').style.display = 'none';
    document.getElementById('pdf-status').innerHTML = '<p style="color:var(--text-muted)">PDF will be located when you click Extract.</p>';
    document.getElementById('source-card').scrollIntoView({ behavior: 'smooth' });

    // Highlight selected
    document.querySelectorAll('.zotero-item').forEach(i => i.style.borderColor = '');
    el.style.borderColor = 'var(--accent)';
}

function extractData() {
    if (!selectedItemId) { alert('Select a paper first'); return; }
    const btn = document.getElementById('extract-btn');
    const statusDiv = document.getElementById('extract-status');
    btn.disabled = true;
    btn.textContent = 'EXTRACTING...';
    document.getElementById('extract-card').style.display = '';
    statusDiv.innerHTML = '<p style="color:var(--gold)">Locating PDF and sending to LLM... this may take a minute.</p>';
    document.getElementById('extract-json').value = '';
    document.getElementById('ingest-preview').innerHTML = '';

    fetch('/api/ingest/extract', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ item_key: selectedItemId })
    })
    .then(r => {
        if (!r.ok && r.status >= 500) {
            throw new Error('Server error (HTTP ' + r.status + '). Is the admin app healthy?');
        }
        return r.json();
    })
    .then(result => {
        btn.disabled = false;
        btn.textContent = 'EXTRACT TAXONOMIC DATA';
        if (result.error) {
            statusDiv.innerHTML = '<div class="error" style="white-space:pre-wrap;">' + result.error.replace(/</g, '&lt;') + '</div>';
            if (result.raw_response) {
                document.getElementById('extract-json').value = result.raw_response;
            }
            return;
        }
        if (result.pdf_path) {
            document.getElementById('pdf-status').innerHTML = '<p style="color:var(--accent)">PDF: ' + result.pdf_path + '</p>';
        }
        statusDiv.innerHTML = '<div class="success">Extraction complete. Review and edit the JSON below.</div>';
        document.getElementById('extract-json').value = JSON.stringify(result.data, null, 2);
        document.getElementById('extract-card').scrollIntoView({ behavior: 'smooth' });
    })
    .catch(err => {
        btn.disabled = false;
        btn.textContent = 'EXTRACT TAXONOMIC DATA';
        let msg = err.message || String(err);
        if (msg.includes('Failed to fetch') || msg.includes('NetworkError')) {
            msg = 'Network error — the admin app may have crashed or the request timed out. Check the terminal running admin_app.py for details.';
        }
        statusDiv.innerHTML = '<div class="error" style="white-space:pre-wrap;">' + msg + '</div>';
    });
}

function previewIngest() {
    const json = document.getElementById('extract-json').value;
    const preview = document.getElementById('ingest-preview');
    try {
        const data = JSON.parse(json);
        let html = '<h3>Preview:</h3>';
        if (data.new_genera && data.new_genera.length) {
            html += '<h4>New Genera (' + data.new_genera.length + ')</h4>';
            data.new_genera.forEach(g => {
                html += '<div class="batch-item"><strong>' + g.name + '</strong> ' + g.author + ', ' + g.year + '</div>';
            });
        }
        if (data.new_species && data.new_species.length) {
            html += '<h4>New Species (' + data.new_species.length + ')</h4>';
            data.new_species.forEach(sp => {
                html += '<div class="batch-item">' + sp.genus + ' ' + sp.epithet + ' ' + sp.author + ', ' + sp.year + '</div>';
            });
        }
        if (data.new_synonyms && data.new_synonyms.length) {
            html += '<h4>New Synonyms (' + data.new_synonyms.length + ')</h4>';
            data.new_synonyms.forEach(syn => {
                html += '<div class="batch-item">' + syn.syn_epithet + ' = ' + syn.genus + ' ' + syn.epithet + '</div>';
            });
        }
        if (data.distributions && data.distributions.length) {
            html += '<h4>Distributions (' + data.distributions.length + ')</h4>';
            data.distributions.forEach(d => {
                const loc = d.country ? (d.state ? d.country + ': ' + d.state : d.country) : (d.region || '?');
                html += '<div class="batch-item">' + d.genus + ' ' + d.epithet + ' — ' + loc + '</div>';
            });
        }
        if (data.host_records && data.host_records.length) {
            html += '<h4>Host Records (' + data.host_records.length + ')</h4>';
            data.host_records.forEach(h => {
                const host = ((h.host_genus || '') + ' ' + (h.host_species || '') + ' ' + (h.host_subspecies || '')).trim() || h.host_family;
                html += '<div class="batch-item">' + h.genus + ' ' + h.epithet + ' reared from ' + h.host_family + ': ' + host + '</div>';
            });
        }
        if (!html.includes('batch-item')) {
            html += '<p style="color:var(--text-muted)">No taxonomic data found in JSON.</p>';
        }
        preview.innerHTML = html;
    } catch (e) {
        preview.innerHTML = '<div class="error">Invalid JSON: ' + e.message + '</div>';
    }
}

function importIngest() {
    const json = document.getElementById('extract-json').value;
    const citationKey = document.getElementById('ing-citation-key').value;
    const preview = document.getElementById('ingest-preview');

    if (!citationKey) { alert('Citation key is required'); return; }

    let data;
    try { data = JSON.parse(json); } catch (e) { alert('Invalid JSON: ' + e.message); return; }

    // Step 1: ensure source exists
    const sourcePayload = {
        citation_key: citationKey,
        authors: document.getElementById('ing-authors').value,
        year: document.getElementById('ing-year').value,
        title: document.getElementById('ing-title').value,
        journal: document.getElementById('ing-journal').value,
        volume: document.getElementById('ing-volume').value,
        pages: document.getElementById('ing-pages').value,
        doi: document.getElementById('ing-doi').value,
        tags: selectedZoteroTags,
    };

    preview.innerHTML = '<p style="color:var(--gold)">Creating source and importing...</p>';

    fetch('/api/ingest/ensure-source', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(sourcePayload)
    })
    .then(r => r.json())
    .then(srcResult => {
        if (srcResult.error) {
            preview.innerHTML = '<div class="error">Source error: ' + srcResult.error + '</div>';
            return;
        }
        let info = srcResult.created ? 'Created new source: ' + srcResult.citation_key : 'Using existing source: ' + srcResult.citation_key;

        // Step 2: batch import
        return fetch('/api/batch-import', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ source_key: srcResult.citation_key, data: data })
        })
        .then(r => r.json())
        .then(result => {
            let html = '<div class="success">' + info + '</div>';
            if (result.success) {
                html += '<div class="success">' + result.message + '</div>';
            } else {
                html += '<div class="error">' + result.error + '</div>';
            }
            if (result.skipped && result.skipped.length > 0) {
                html += '<div class="error" style="margin-top:10px"><strong>Skipped:</strong><ul style="margin:5px 0">';
                result.skipped.forEach(s => { html += '<li>' + s + '</li>'; });
                html += '</ul></div>';
            }
            preview.innerHTML = html;
        });
    })
    .catch(err => {
        preview.innerHTML = '<div class="error">Import failed: ' + err.message + '</div>';
    });
}
</script>
""")


@app.route("/ingest")
def ingest():
    return render_template_string(INGEST_TEMPLATE)


@app.route("/api/ingest/extract", methods=["POST"])
def api_ingest_extract():
    """Locate PDF from Zotero, extract text, send to LLM, return structured JSON."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return jsonify({"error": "PyMuPDF not installed. Run: pip install PyMuPDF"})

    try:
        from openai import OpenAI
    except ImportError:
        return jsonify({"error": "openai package not installed. Run: pip install openai"})

    payload = request.json
    item_key = payload.get("item_key")
    if not item_key:
        return jsonify({"error": "No item_key provided"})

    # Step 1: Find PDF in Zotero
    conn = get_zotero_db()
    if not conn:
        return jsonify({"error": "Step 1 — Find PDF: Zotero database not found. Checked paths:\n" +
                        "\n".join(f"  {p}" for p in ZOTERO_DB_PATHS)})

    try:
        cur = conn.cursor()
        # Find the item by key
        cur.execute("SELECT itemID FROM items WHERE key = ?", (item_key,))
        row = cur.fetchone()
        if not row:
            conn.close()
            return jsonify({"error": f"Step 1 — Find PDF: Zotero item not found for key '{item_key}'. "
                           "The item may have been deleted from Zotero since the search."})
        parent_item_id = row[0]

        # Find PDF attachment
        cur.execute("""
            SELECT ia.path, i.key as attachment_key
            FROM itemAttachments ia
            JOIN items i ON ia.itemID = i.itemID
            WHERE ia.parentItemID = ? AND ia.contentType = 'application/pdf'
            LIMIT 1
        """, (parent_item_id,))
        attachment = cur.fetchone()
        conn.close()

        if not attachment:
            return jsonify({"error": "Step 1 — Find PDF: No PDF attachment found for this item in Zotero. "
                           "Make sure the paper has a PDF file attached (not just a link)."})

        # Resolve PDF path - Zotero stores as "storage:<filename>" relative to data dir
        att_path = attachment['path']
        att_key = attachment['attachment_key']

        # Find Zotero data directory (parent of the sqlite file)
        zotero_data_dir = None
        for db_path in ZOTERO_DB_PATHS:
            if db_path.exists():
                zotero_data_dir = db_path.parent
                break

        if att_path and att_path.startswith("storage:"):
            filename = att_path[len("storage:"):]
            pdf_path = zotero_data_dir / "storage" / att_key / filename
        else:
            pdf_path = Path(att_path) if att_path else None

        if not pdf_path or not pdf_path.exists():
            return jsonify({"error": f"Step 1 — Find PDF: File not found on disk at:\n  {pdf_path}\n\n"
                           "The PDF may have been moved or deleted. Try re-downloading it in Zotero."})

    except sqlite3.OperationalError as e:
        conn.close()
        if "locked" in str(e):
            return jsonify({"error": "Step 1 — Find PDF: Zotero database is locked. Close Zotero desktop and retry."})
        return jsonify({"error": f"Step 1 — Find PDF: Zotero DB error: {e}"})

    # Step 2: Extract text from PDF
    try:
        doc = fitz.open(str(pdf_path))
        page_count = len(doc)
        text_pages = []
        for page in doc:
            text_pages.append(page.get_text())
        doc.close()
        paper_text = "\n\n".join(text_pages)
    except Exception as e:
        return jsonify({"error": f"Step 2 — Read PDF: Failed to extract text from {pdf_path.name} ({e}). "
                       "The file may be corrupted — try re-downloading it in Zotero."})

    char_count = len(paper_text.strip())
    if char_count < 100:
        return jsonify({"error": f"Step 2 — Read PDF: Only extracted {char_count} characters from {page_count} pages. "
                       "This PDF is likely scanned/image-only. You need a text-based PDF (try Unpaywall or Sci-Hub)."})

    # Truncate very long papers to avoid token limits
    max_chars = 80000
    truncated = False
    if len(paper_text) > max_chars:
        paper_text = paper_text[:max_chars] + "\n\n[TRUNCATED — paper exceeded character limit]"
        truncated = True

    # Step 3: Send to LLM
    try:
        client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": EXTRACTION_PROMPT},
                {"role": "user", "content": paper_text},
            ],
            temperature=0.1,
            timeout=120,
        )
        raw_response = response.choices[0].message.content
    except Exception as e:
        err_msg = str(e)
        # Connection refused / unreachable
        if "Connection" in err_msg or "connect" in err_msg.lower():
            return jsonify({"error": f"Step 3 — LLM call: Cannot reach {LLM_BASE_URL}\n\n"
                           f"Are you on VPN or campus network? Is the Ollama server running?\n\n"
                           f"Technical details: {err_msg}"})
        # Timeout
        if "timed out" in err_msg.lower() or "timeout" in err_msg.lower():
            return jsonify({"error": f"Step 3 — LLM call: Request timed out after 120 seconds.\n\n"
                           f"The paper has {char_count:,} characters ({page_count} pages)"
                           f"{' (truncated to 80k chars)' if truncated else ''}. "
                           f"The model ({LLM_MODEL}) may be overloaded or the paper may be too long. "
                           f"Try again in a minute."})
        # Model not found
        if "404" in err_msg or "not found" in err_msg.lower():
            return jsonify({"error": f"Step 3 — LLM call: Model '{LLM_MODEL}' not found at {LLM_BASE_URL}.\n\n"
                           f"Check that the model is pulled on the Ollama server. "
                           f"You can override with ICHDB_LLM_MODEL env var."})
        # Out of memory / resource errors
        if "500" in err_msg or "internal server error" in err_msg.lower() or "resource" in err_msg.lower():
            return jsonify({"error": f"Step 3 — LLM call: Server error from {LLM_BASE_URL}.\n\n"
                           f"The model may have run out of memory or crashed. Paper is {char_count:,} chars. "
                           f"Check the Ollama server logs.\n\nDetails: {err_msg}"})
        return jsonify({"error": f"Step 3 — LLM call: {err_msg}"})

    if not raw_response or not raw_response.strip():
        return jsonify({"error": f"Step 3 — LLM call: Model returned an empty response. "
                       f"This sometimes happens when the model runs out of context. "
                       f"Paper was {char_count:,} chars ({page_count} pages). Try again."})

    # Step 4: Parse the JSON response
    # Strip markdown fences if present
    cleaned = raw_response.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        lines = lines[1:]  # remove opening fence
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines)

    try:
        extracted_data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        # Show a helpful snippet of what the LLM actually returned
        preview = raw_response[:500] + ("..." if len(raw_response) > 500 else "")
        return jsonify({
            "error": f"Step 4 — Parse response: LLM did not return valid JSON.\n\n"
                    f"Parse error: {e}\n\n"
                    f"Response started with:\n{preview}",
            "raw_response": raw_response,
        })

    # Normalize LLM output to match batch import schema
    for g in extracted_data.get("new_genera", []):
        if g.get("name"):
            g["name"] = g["name"][0].upper() + g["name"][1:]

    # Fix new_species: LLMs sometimes return {"name": "Genus epithet"} instead of separate genus/epithet
    for sp in extracted_data.get("new_species", []):
        if "name" in sp and "genus" not in sp:
            parts = sp.pop("name").split(None, 1)
            sp["genus"] = parts[0]
            sp["epithet"] = parts[1] if len(parts) > 1 else ""
        # Strip subfamily/tribe from species (they belong on genera, not species)
        sp.pop("subfamily", None)
        sp.pop("tribe", None)

    for key in ("new_species", "new_synonyms", "distributions", "host_records"):
        for entry in extracted_data.get(key, []):
            if entry.get("genus"):
                entry["genus"] = entry["genus"][0].upper() + entry["genus"][1:]

    # Split trinomial host_species into host_species + host_subspecies
    for h in extracted_data.get("host_records", []):
        hs = h.get("host_species") or ""
        if " " in hs.strip():
            parts = hs.strip().split(None, 1)
            h["host_species"] = parts[0]
            h["host_subspecies"] = parts[1]

    return jsonify({
        "data": extracted_data,
        "pdf_path": str(pdf_path),
    })


def _sync_zotero_tags_to_source(cur, conn, source_id, tags):
    """Insert source_subfamilies rows for any Zotero tags that match subfamily names."""
    if not tags:
        return
    # Build subfamily lookup
    cur.execute("SELECT id, LOWER(name) FROM subfamilies")
    subfam_lookup = {row[1]: row[0] for row in cur.fetchall()}
    for tag in tags:
        tag_lower = tag.lower().strip()
        if tag_lower.startswith("iona_"):
            tag_lower = tag_lower[5:]
        if tag_lower in subfam_lookup:
            cur.execute(
                "INSERT OR IGNORE INTO source_subfamilies (source_id, subfamily_id, origin) VALUES (?, ?, 'tag')",
                (source_id, subfam_lookup[tag_lower]),
            )
    conn.commit()


@app.route("/api/ingest/ensure-source", methods=["POST"])
def api_ingest_ensure_source():
    """Create a source if it doesn't already exist. Returns the citation_key."""
    payload = request.json
    citation_key = payload.get("citation_key", "").strip()
    if not citation_key:
        return jsonify({"error": "Citation key is required"})

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT id, citation_key FROM sources WHERE citation_key = ?", (citation_key,))
    existing = cur.fetchone()
    if existing:
        source_id = existing["id"]
        # Still sync tags for existing sources
        _sync_zotero_tags_to_source(cur, conn, source_id, payload.get("tags", []))
        conn.close()
        return jsonify({"created": False, "citation_key": citation_key})

    try:
        year = int(payload.get("year", 0)) if payload.get("year") else None
    except (ValueError, TypeError):
        year = None

    try:
        cur.execute("""
            INSERT INTO sources (citation_key, authors, year, title, journal, volume, pages, doi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            citation_key,
            payload.get("authors") or None,
            year,
            payload.get("title") or None,
            payload.get("journal") or None,
            payload.get("volume") or None,
            payload.get("pages") or None,
            payload.get("doi") or None,
        ))
        source_id = cur.lastrowid
        _sync_zotero_tags_to_source(cur, conn, source_id, payload.get("tags", []))
        conn.commit()
        conn.close()
        return jsonify({"created": True, "citation_key": citation_key})
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e)})


@app.route("/api/source/upgrade-from-zotero", methods=["POST"])
def api_source_upgrade_from_zotero():
    """Overwrite an existing sources row with metadata from a Zotero entry.

    Expects JSON: {source_id, zotero_key, citation_key, authors, year, title,
                   journal, volume, pages, doi, tags}
    """
    payload = request.json or {}
    try:
        source_id = int(payload.get("source_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "source_id is required"}), 400

    citation_key = (payload.get("citation_key") or "").strip()
    zotero_key = (payload.get("zotero_key") or "").strip() or None
    if not citation_key:
        return jsonify({"error": "citation_key is required"}), 400

    try:
        year = int(payload.get("year")) if payload.get("year") else None
    except (ValueError, TypeError):
        year = None

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT id FROM sources WHERE id = ?", (source_id,))
    if not cur.fetchone():
        conn.close()
        return jsonify({"error": f"source_id {source_id} not found"}), 404

    cur.execute(
        "SELECT id FROM sources WHERE citation_key = ? AND id != ?",
        (citation_key, source_id),
    )
    collision = cur.fetchone()
    if collision:
        conn.close()
        return jsonify({
            "error": (
                f"citation_key '{citation_key}' already used by source id "
                f"{collision['id']}. Resolve the collision before upgrading."
            )
        }), 409

    try:
        cur.execute("""
            UPDATE sources
               SET citation_key = ?,
                   authors      = ?,
                   year         = ?,
                   title        = ?,
                   journal      = ?,
                   volume       = ?,
                   pages        = ?,
                   doi          = ?,
                   zotero_key   = ?
             WHERE id = ?
        """, (
            citation_key,
            payload.get("authors") or None,
            year,
            payload.get("title") or None,
            payload.get("journal") or None,
            payload.get("volume") or None,
            payload.get("pages") or None,
            payload.get("doi") or None,
            zotero_key,
            source_id,
        ))
        _sync_zotero_tags_to_source(cur, conn, source_id, payload.get("tags", []))
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({"error": str(e)}), 500

    conn.close()
    return jsonify({
        "ok": True,
        "source_id": source_id,
        "citation_key": citation_key,
        "zotero_key": zotero_key,
    })


# ============== Completeness Dashboard ==============

COMPLETENESS_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Data Completeness Dashboard</h1>

<div class="card">
    <div style="display:flex; gap:12px; margin-bottom:16px; flex-wrap:wrap; align-items:center;">
        <select id="subfamFilter" onchange="loadData()" style="padding:8px; min-width:200px;">
            <option value="">All subfamilies</option>
        </select>
        <label style="display:flex; align-items:center; gap:4px;">
            <input type="checkbox" id="stubOnly" onchange="loadData()"> Stubs only
        </label>
        <span id="statusText" style="color:var(--text-muted); margin-left:auto;"></span>
    </div>

    <div style="overflow-x:auto;">
        <table id="compTable" style="width:100%; font-size:14px;">
            <thead>
                <tr>
                    <th style="cursor:pointer" onclick="sortBy('genus')">Genus</th>
                    <th style="cursor:pointer" onclick="sortBy('subfamily')">Subfamily</th>
                    <th style="cursor:pointer;text-align:right" onclick="sortBy('species_count')">Species</th>
                    <th style="cursor:pointer;text-align:right" onclick="sortBy('distribution_regions')">Regions</th>
                    <th style="cursor:pointer;text-align:right" onclick="sortBy('host_count')">Hosts</th>
                    <th style="cursor:pointer;text-align:right" onclick="sortBy('key_count')">Keys</th>
                    <th style="cursor:pointer;text-align:right" onclick="sortBy('figure_count')">Figures</th>
                    <th style="cursor:pointer" onclick="sortBy('status')">Status</th>
                    <th style="cursor:pointer;text-align:right" onclick="sortBy('score')">Score</th>
                </tr>
            </thead>
            <tbody id="compBody"></tbody>
        </table>
    </div>
</div>

<style>
    .cell-green { background: #1a3a1a; }
    .cell-yellow { background: #3a3a1a; }
    .cell-red { background: #3a1a1a; }
    .stub-badge { background: #b8860b; color: #000; padding: 2px 8px; border-radius: 4px; font-size: 12px; }
    .valid-badge { background: #2a6; color: #fff; padding: 2px 8px; border-radius: 4px; font-size: 12px; }
    #compTable th { position: sticky; top: 0; background: var(--card-bg); padding: 8px; text-align: left; border-bottom: 2px solid var(--border); }
    #compTable td { padding: 6px 8px; border-bottom: 1px solid var(--border); }
    #compTable tr:hover { background: rgba(255,255,255,0.05); }
</style>

<script>
let allData = [];
let currentSort = {key: 'genus', asc: true};

async function loadSubfamilies() {
    const resp = await fetch('/api/completeness/subfamilies');
    const sfs = await resp.json();
    const sel = document.getElementById('subfamFilter');
    sfs.forEach(sf => {
        const opt = document.createElement('option');
        opt.value = sf; opt.textContent = sf;
        sel.appendChild(opt);
    });
}

async function loadData() {
    const sf = document.getElementById('subfamFilter').value;
    const stubOnly = document.getElementById('stubOnly').checked;
    let url = '/api/completeness?';
    if (sf) url += 'subfamily=' + encodeURIComponent(sf) + '&';
    if (stubOnly) url += 'stub_only=1&';
    document.getElementById('statusText').textContent = 'Loading...';
    const resp = await fetch(url);
    allData = await resp.json();
    document.getElementById('statusText').textContent = allData.length + ' genera';
    renderTable();
}

function sortBy(key) {
    if (currentSort.key === key) currentSort.asc = !currentSort.asc;
    else { currentSort.key = key; currentSort.asc = true; }
    renderTable();
}

function cellClass(val, thresholds) {
    if (val >= thresholds[1]) return 'cell-green';
    if (val >= thresholds[0]) return 'cell-yellow';
    return 'cell-red';
}

function renderTable() {
    const data = [...allData];
    const k = currentSort.key, asc = currentSort.asc;
    data.sort((a, b) => {
        let va = a[k], vb = b[k];
        if (typeof va === 'string') { va = va.toLowerCase(); vb = (vb||'').toLowerCase(); }
        if (va < vb) return asc ? -1 : 1;
        if (va > vb) return asc ? 1 : -1;
        return 0;
    });
    const tbody = document.getElementById('compBody');
    tbody.innerHTML = data.map(g => {
        const score = g.score;
        const scoreClass = score >= 60 ? 'cell-green' : score >= 30 ? 'cell-yellow' : 'cell-red';
        const statusBadge = g.status === 'stub'
            ? '<span class="stub-badge">stub</span>'
            : '<span class="valid-badge">valid</span>';
        return '<tr>' +
            '<td><a href="/browse?genus=' + encodeURIComponent(g.genus) + '">' + g.genus + '</a></td>' +
            '<td>' + (g.subfamily || '') + '</td>' +
            '<td class="' + cellClass(g.species_count, [1, 5]) + '" style="text-align:right">' + g.species_count + '</td>' +
            '<td class="' + cellClass(g.distribution_regions, [1, 3]) + '" style="text-align:right">' + g.distribution_regions + '</td>' +
            '<td class="' + cellClass(g.host_count, [1, 3]) + '" style="text-align:right">' + g.host_count + '</td>' +
            '<td class="' + cellClass(g.key_count, [1, 1]) + '" style="text-align:right">' + g.key_count + '</td>' +
            '<td class="' + cellClass(g.figure_count, [1, 3]) + '" style="text-align:right">' + g.figure_count + '</td>' +
            '<td>' + statusBadge + '</td>' +
            '<td class="' + scoreClass + '" style="text-align:right">' + score + '</td>' +
            '</tr>';
    }).join('');
}

loadSubfamilies();
loadData();
</script>
""")


@app.route("/completeness")
def completeness():
    return render_template_string(COMPLETENESS_TEMPLATE)


@app.route("/api/completeness/subfamilies")
def api_completeness_subfamilies():
    conn = get_db()
    rows = conn.execute("SELECT name FROM subfamilies ORDER BY name").fetchall()
    conn.close()
    return jsonify([r["name"] for r in rows])


@app.route("/api/completeness")
def api_completeness():
    subfamily = request.args.get("subfamily", "").strip()
    stub_only = request.args.get("stub_only", "0") == "1"

    conn = get_db()
    cur = conn.cursor()

    # Check which tables exist
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = {r[0] for r in cur.fetchall()}
    has_figures = "pensoft_figures" in tables
    has_status = False
    cur.execute("PRAGMA table_info(genera)")
    for row in cur.fetchall():
        if row[1] == "status":
            has_status = True

    where_clauses = ["g.subfamily_id IS NOT NULL"]
    params = []
    if subfamily:
        where_clauses.append("sf.name = ?")
        params.append(subfamily)
    if stub_only and has_status:
        where_clauses.append("g.status = 'stub'")

    status_col = "g.status" if has_status else "'valid'"
    fig_join = ""
    fig_col = "0"
    if has_figures:
        fig_join = "LEFT JOIN pensoft_figures pf ON pf.linked_genus_id = g.id"
        fig_col = "COUNT(DISTINCT pf.id)"

    where = " AND ".join(where_clauses)

    query = f"""
        SELECT g.id, g.name as genus, sf.name as subfamily,
               {status_col} as status,
               COUNT(DISTINCT sp.id) as species_count,
               COUNT(DISTINCT d.region_id) as distribution_regions,
               COUNT(DISTINCT hr.id) as host_count,
               COUNT(DISTINCT ik.id) as key_count,
               {fig_col} as figure_count,
               CASE WHEN g.zoobank_lsid IS NOT NULL THEN 1 ELSE 0 END as has_zoobank,
               CASE WHEN g.type_species_id IS NOT NULL THEN 1 ELSE 0 END as has_type_species
        FROM genera g
        JOIN subfamilies sf ON g.subfamily_id = sf.id
        LEFT JOIN species sp ON sp.genus_id = g.id AND sp.status = 'valid'
        LEFT JOIN distributions d ON d.species_id = sp.id
        LEFT JOIN host_records hr ON hr.parasitoid_species_id = sp.id
        LEFT JOIN identification_keys ik ON ik.scope_genus_id = g.id
        {fig_join}
        WHERE {where}
        GROUP BY g.id
        ORDER BY g.name
    """
    cur.execute(query, params)
    rows = cur.fetchall()
    cols = [desc[0] for desc in cur.description]

    result = []
    for row in rows:
        d = dict(zip(cols, row))
        # Compute completeness score (0-100)
        score = 0
        if d["species_count"] > 0:
            score += 20
        if d["distribution_regions"] > 0:
            score += 20
        if d["host_count"] > 0:
            score += 20
        if d["key_count"] > 0:
            score += 15
        if d["figure_count"] > 0:
            score += 10
        if d["has_zoobank"]:
            score += 5
        if d["has_type_species"]:
            score += 10
        d["score"] = score
        result.append(d)

    conn.close()
    return jsonify(result)


# ============== Monograph progress ==============

# Maps each source citation_key to the chunker output JSON, when one exists.
MONOGRAPH_CHUNK_FILES = {
    "townes_townes_1962_p3": Path("data/townes_chunks.json"),
}


def _table_exists(cur, name):
    return cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


@app.route("/monographs")
def monographs_progress():
    conn = get_db()
    cur = conn.cursor()

    if not _table_exists(cur, "monograph_treatments"):
        conn.close()
        return render_template_string(MONOGRAPH_PROGRESS_TEMPLATE,
            totals={}, sources=[], chunks_by_source={}, orphans=[],
            missing_table=True)

    totals_row = cur.execute("""
        SELECT
          COUNT(*) AS total,
          SUM(CASE WHEN taxon_kind='genus'      THEN 1 ELSE 0 END) AS n_genus,
          SUM(CASE WHEN taxon_kind='species'    THEN 1 ELSE 0 END) AS n_species,
          SUM(CASE WHEN taxon_kind='subspecies' THEN 1 ELSE 0 END) AS n_subspecies,
          SUM(CASE WHEN
            (taxon_kind='genus'      AND linked_genus_id      IS NOT NULL) OR
            (taxon_kind='species'    AND linked_species_id    IS NOT NULL) OR
            (taxon_kind='subspecies' AND linked_subspecies_id IS NOT NULL)
            THEN 1 ELSE 0 END) AS n_full,
          SUM(CASE WHEN
            (taxon_kind='genus'      AND linked_genus_id      IS NULL) OR
            (taxon_kind='species'    AND linked_species_id    IS NULL) OR
            (taxon_kind='subspecies' AND linked_subspecies_id IS NULL)
            THEN 1 ELSE 0 END) AS n_unresolved
        FROM monograph_treatments
    """).fetchone()
    totals = dict(totals_row) if totals_row and totals_row["total"] else {}

    source_rows = cur.execute("""
        SELECT s.id, s.citation_key, s.zotero_key, s.doi,
               COALESCE(s.authors || ' (' || s.year || ')', s.citation_key, '(unknown)') AS citation,
               s.title,
               COUNT(mt.id) AS n_treatments,
               SUM(CASE WHEN mt.taxon_kind='genus'      THEN 1 ELSE 0 END) AS n_genus,
               SUM(CASE WHEN mt.taxon_kind='species'    THEN 1 ELSE 0 END) AS n_species,
               SUM(CASE WHEN mt.taxon_kind='subspecies' THEN 1 ELSE 0 END) AS n_subspecies,
               SUM(CASE WHEN
                  (mt.taxon_kind='genus'      AND mt.linked_genus_id      IS NOT NULL) OR
                  (mt.taxon_kind='species'    AND mt.linked_species_id    IS NOT NULL) OR
                  (mt.taxon_kind='subspecies' AND mt.linked_subspecies_id IS NOT NULL)
                  THEN 1 ELSE 0 END) AS n_full,
               MAX(mt.updated_at) AS last_update
        FROM sources s
        JOIN monograph_treatments mt ON mt.source_id = s.id
        GROUP BY s.id
        ORDER BY s.year DESC, s.citation_key
    """).fetchall()
    sources = [dict(r) for r in source_rows]

    chunks_by_source = {}
    for src in sources:
        chunk_path = MONOGRAPH_CHUNK_FILES.get(src["citation_key"])
        if not chunk_path or not chunk_path.exists():
            continue
        chunks = json.loads(chunk_path.read_text())
        # For each chunk, find any monograph_treatment whose raw_line_start matches.
        rows = cur.execute(
            "SELECT raw_line_start, COUNT(*) AS n FROM monograph_treatments "
            "WHERE source_id = ? GROUP BY raw_line_start",
            (src["id"],)
        ).fetchall()
        done_starts = {r["raw_line_start"]: r["n"] for r in rows}
        annotated = []
        for c in chunks:
            n = done_starts.get(c["start_line"], 0)
            label = (f"Genus {c['genus']}" if c["kind"] == "genus"
                     else f"{c['number']}. {c['genus']} {c['species']}")
            annotated.append({
                "kind": c["kind"],
                "genus": c.get("genus"),
                "species": c.get("species"),
                "label": label,
                "start_line": c["start_line"], "end_line": c["end_line"],
                "chars": len(c["text"]),
                "status": "done" if n else "pending",
                "extracted_count": n,
            })
        n_done = sum(1 for a in annotated if a["status"] == "done")
        chunks_by_source[src["id"]] = {
            "chunks": annotated,
            "total": len(annotated),
            "done": n_done,
            "pct": (100.0 * n_done / len(annotated)) if annotated else 0,
        }

    orphan_rows = cur.execute("""
        SELECT mt.id, mt.taxon_kind, mt.taxon_name_raw, mt.author_raw,
               mt.linked_genus_id, mt.linked_species_id, mt.linked_subspecies_id,
               length(mt.body_md) AS chars,
               COALESCE(s.authors || ' (' || s.year || ')', s.citation_key) AS source_citation
        FROM monograph_treatments mt
        LEFT JOIN sources s ON mt.source_id = s.id
        WHERE
          (mt.taxon_kind = 'genus'      AND mt.linked_genus_id      IS NULL) OR
          (mt.taxon_kind = 'species'    AND mt.linked_species_id    IS NULL) OR
          (mt.taxon_kind = 'subspecies' AND mt.linked_subspecies_id IS NULL)
        ORDER BY mt.taxon_kind, mt.taxon_name_raw
    """).fetchall()
    orphans = [dict(r) for r in orphan_rows]

    conn.close()
    return render_template_string(MONOGRAPH_PROGRESS_TEMPLATE,
        totals=totals, sources=sources, chunks_by_source=chunks_by_source,
        orphans=orphans, missing_table=False)


# ============== Monograph background extraction jobs ==============
#
# One LLM extraction takes 2-5 minutes, so requests run in a background
# thread and the /monographs page polls for status. State is in-memory:
# restart the admin app and jobs are lost (they don't carry DB state
# beyond what insert_taxa already committed before the crash).

MONOGRAPH_JOBS = {}
MONOGRAPH_JOBS_LOCK = threading.Lock()
MONOGRAPH_EXTRACT_MODEL = "gemma4:31b"
MONOGRAPH_EXTRACT_LOCK = threading.Lock()  # serialize LLM calls across jobs


def _chunk_identity(c):
    return (c["kind"], c.get("genus"), c.get("species"))


def _load_chunks(citation_key):
    """Look up the chunker JSON for a given monograph citation_key."""
    chunk_path = MONOGRAPH_CHUNK_FILES.get(citation_key)
    if not chunk_path or not chunk_path.exists():
        return None
    return json.loads(chunk_path.read_text())


def _find_chunk(chunks, kind, genus, species):
    for c in chunks:
        if c["kind"] != kind:
            continue
        if c.get("genus") != genus:
            continue
        if (c.get("species") or None) != (species or None):
            continue
        return c
    return None


def _job_running_for(start_line):
    """True if there's already a running job for this chunk."""
    with MONOGRAPH_JOBS_LOCK:
        for job in MONOGRAPH_JOBS.values():
            if job["state"] == "running" and start_line in job.get("chunks_in_flight", set()):
                return True
    return False


def _mk_job(kind_label, chunks):
    """chunks: list[dict] of chunk entries about to be processed (sequential)."""
    job_id = uuid.uuid4().hex[:12]
    with MONOGRAPH_JOBS_LOCK:
        MONOGRAPH_JOBS[job_id] = {
            "id": job_id,
            "kind_label": kind_label,
            "state": "running",
            "started_at": time.time(),
            "finished_at": None,
            "total": len(chunks),
            "done": 0,
            "inserted": 0,
            "skipped": 0,
            "taxa_count": 0,
            "current": None,
            "chunks_in_flight": {c["start_line"] for c in chunks},
            "finished_lines": [],
            "error": None,
        }
    return job_id


def _update_job(job_id, **changes):
    with MONOGRAPH_JOBS_LOCK:
        job = MONOGRAPH_JOBS.get(job_id)
        if not job:
            return
        job.update(changes)


def _finish_job_chunk(job_id, chunk, inserted, skipped, taxa_count):
    with MONOGRAPH_JOBS_LOCK:
        job = MONOGRAPH_JOBS.get(job_id)
        if not job:
            return
        job["done"] += 1
        job["inserted"] += inserted
        job["skipped"] += skipped
        job["taxa_count"] += taxa_count
        job["finished_lines"].append({
            "start_line": chunk["start_line"],
            "inserted": inserted,
            "skipped": skipped,
            "taxa_count": taxa_count,
        })
        job["chunks_in_flight"].discard(chunk["start_line"])


def _mark_done(job_id):
    with MONOGRAPH_JOBS_LOCK:
        job = MONOGRAPH_JOBS.get(job_id)
        if not job:
            return
        job["state"] = "done"
        job["finished_at"] = time.time()
        job["current"] = None


def _mark_error(job_id, err):
    with MONOGRAPH_JOBS_LOCK:
        job = MONOGRAPH_JOBS.get(job_id)
        if not job:
            return
        job["state"] = "error"
        job["finished_at"] = time.time()
        job["error"] = err
        job["current"] = None


def _run_chunks_worker(job_id, citation_key, chunks_to_run):
    """Serialized per-chunk extract+insert. Runs in a daemon thread."""
    try:
        for chunk in chunks_to_run:
            label = (f"Genus {chunk['genus']}" if chunk["kind"] == "genus"
                     else f"{chunk['genus']} {chunk.get('species') or ''}".strip())
            _update_job(job_id, current=label)

            with MONOGRAPH_EXTRACT_LOCK:
                taxa = townes_extract_chunk(chunk)

            conn = sqlite3.connect(DB_PATH)
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                source_id = townes_ensure_source(conn)
                inserted, skipped = townes_insert_taxa(
                    conn, source_id, chunk, taxa, MONOGRAPH_EXTRACT_MODEL
                )
                conn.commit()
            finally:
                conn.close()

            _finish_job_chunk(job_id, chunk, inserted, skipped, len(taxa))
        _mark_done(job_id)
    except Exception as e:
        traceback.print_exc()
        _mark_error(job_id, f"{type(e).__name__}: {e}")


def _job_view(job):
    """JSON-safe snapshot of a job."""
    now = time.time()
    elapsed = (job.get("finished_at") or now) - job["started_at"]
    return {
        "id": job["id"],
        "state": job["state"],
        "kind_label": job["kind_label"],
        "total": job["total"],
        "done": job["done"],
        "inserted": job["inserted"],
        "skipped": job["skipped"],
        "taxa_count": job["taxa_count"],
        "current": job["current"],
        "chunks_in_flight": sorted(job["chunks_in_flight"]),
        "finished_lines": job["finished_lines"],
        "elapsed_s": int(elapsed),
        "error": job["error"],
    }


@app.route("/api/monograph/extract-chunk", methods=["POST"])
def api_monograph_extract_chunk():
    payload = request.json or {}
    citation_key = (payload.get("citation_key") or "").strip()
    kind = payload.get("kind")
    genus = payload.get("genus")
    species = payload.get("species") or None
    if not citation_key or not kind or not genus:
        return jsonify({"error": "citation_key, kind, and genus are required"}), 400

    chunks = _load_chunks(citation_key)
    if chunks is None:
        return jsonify({"error": f"No chunk file registered for {citation_key}"}), 404

    chunk = _find_chunk(chunks, kind, genus, species)
    if chunk is None:
        return jsonify({"error": f"Chunk not found: {kind} {genus} {species or ''}"}), 404

    if _job_running_for(chunk["start_line"]):
        return jsonify({"error": "A job for this chunk is already running"}), 409

    label = (f"Genus {genus}" if kind == "genus" else f"{genus} {species}")
    job_id = _mk_job(label, [chunk])
    threading.Thread(
        target=_run_chunks_worker,
        args=(job_id, citation_key, [chunk]),
        daemon=True,
    ).start()
    return jsonify({"job_id": job_id})


@app.route("/api/monograph/extract-all", methods=["POST"])
def api_monograph_extract_all():
    payload = request.json or {}
    citation_key = (payload.get("citation_key") or "").strip()
    if not citation_key:
        return jsonify({"error": "citation_key is required"}), 400

    chunks = _load_chunks(citation_key)
    if chunks is None:
        return jsonify({"error": f"No chunk file registered for {citation_key}"}), 404

    conn = get_db()
    cur = conn.cursor()
    src = cur.execute(
        "SELECT id FROM sources WHERE citation_key = ?", (citation_key,)
    ).fetchone()
    source_id = src["id"] if src else None
    done_starts = set()
    if source_id is not None:
        done_starts = {
            r[0] for r in cur.execute(
                "SELECT DISTINCT raw_line_start FROM monograph_treatments "
                "WHERE source_id = ?", (source_id,)
            )
        }
    conn.close()

    pending = [c for c in chunks if c["start_line"] not in done_starts]
    if not pending:
        return jsonify({"error": "No pending chunks for this source"}), 400

    for c in pending:
        if _job_running_for(c["start_line"]):
            return jsonify({
                "error": f"A job is already running for chunk at line {c['start_line']}"
            }), 409

    job_id = _mk_job(f"All pending ({len(pending)} chunks)", pending)
    threading.Thread(
        target=_run_chunks_worker,
        args=(job_id, citation_key, pending),
        daemon=True,
    ).start()
    return jsonify({"job_id": job_id, "total": len(pending)})


@app.route("/api/monograph/job/<job_id>")
def api_monograph_job(job_id):
    with MONOGRAPH_JOBS_LOCK:
        job = MONOGRAPH_JOBS.get(job_id)
        snap = _job_view(job) if job else None
    if snap is None:
        return jsonify({"error": "unknown job_id"}), 404
    return jsonify(snap)


@app.route("/api/monograph/jobs")
def api_monograph_jobs():
    with MONOGRAPH_JOBS_LOCK:
        snaps = [_job_view(j) for j in MONOGRAPH_JOBS.values()]
    snaps.sort(key=lambda s: s["id"])
    return jsonify(snaps)


MONOGRAPH_PROGRESS_TEMPLATE = BASE_TEMPLATE.replace("{% block content %}{% endblock %}", """
<h1>Monograph Ingestion Progress</h1>
<p>Verbatim treatments captured from older monographs (e.g., Townes &amp; Townes 1962),
   stored in <code>monograph_treatments</code> and surfaced on each taxon's Browse page.</p>

{% if missing_table %}
  <div style="padding:16px;background:#fff4e5;border:1px solid #f0c36d;border-radius:6px">
    The <code>monograph_treatments</code> table doesn't exist yet. Run
    <code>python3 scripts/migrate_add_monograph_treatments.py</code> first.
  </div>
{% elif not totals %}
  <p style="color:var(--text-muted)">No monograph treatments inserted yet.</p>
{% else %}
  <div class="stats-grid">
    <div class="stat-card"><div class="number">{{ totals.total }}</div><div class="label">Total treatments</div></div>
    <div class="stat-card"><div class="number">{{ totals.n_genus }}</div><div class="label">Genus</div></div>
    <div class="stat-card"><div class="number">{{ totals.n_species }}</div><div class="label">Species</div></div>
    <div class="stat-card"><div class="number">{{ totals.n_subspecies }}</div><div class="label">Subspecies</div></div>
    <div class="stat-card"><div class="number">{{ totals.n_full }}</div><div class="label">Fully linked</div></div>
    <div class="stat-card"><div class="number">{{ totals.n_unresolved }}</div><div class="label">Need review</div></div>
  </div>

  <h2 style="margin-top:32px">Sources</h2>
  <table>
    <thead><tr>
      <th>Citation</th><th>Treatments</th>
      <th>Genus / Sp / Subsp</th><th>Linked</th>
      <th>Zotero</th><th>Last update</th>
    </tr></thead>
    <tbody>
    {% for s in sources %}
      <tr>
        <td><strong>{{ s.citation }}</strong>
            <div style="color:var(--text-muted);font-size:13px">{{ s.title or '' }}</div>
            <div style="color:var(--text-muted);font-size:12px">
              citation_key: <code>{{ s.citation_key }}</code>
              {% if s.doi %} · DOI: <code>{{ s.doi }}</code>{% endif %}
            </div></td>
        <td>{{ s.n_treatments }}</td>
        <td>{{ s.n_genus }} / {{ s.n_species }} / {{ s.n_subspecies }}</td>
        <td>{{ s.n_full }} / {{ s.n_treatments }}
            ({{ '%.0f' % (100.0 * s.n_full / s.n_treatments) if s.n_treatments else 0 }}%)</td>
        <td style="font-size:13px">
          {% if s.zotero_key %}
            <span style="color:#2ea043">✓</span>
            <code>{{ s.zotero_key }}</code>
          {% else %}
            <span style="color:var(--text-muted)">— not linked —</span>
          {% endif %}
          <div><button type="button" class="btn" style="margin-top:4px;padding:2px 8px;font-size:12px"
               onclick="toggleZoteroUpgrade({{ s.id }})">Upgrade from Zotero</button></div>
        </td>
        <td style="color:var(--text-muted);font-size:13px">{{ s.last_update }}</td>
      </tr>
      <tr id="zu-row-{{ s.id }}" style="display:none">
        <td colspan="6" style="background:var(--surface-2);padding:12px">
          <h3 style="margin:0 0 8px 0;font-size:14px">Upgrade source {{ s.id }} ({{ s.citation_key }}) from Zotero</h3>
          <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">
            <input type="text" id="zu-query-{{ s.id }}" placeholder="Search Zotero (author / title / year)"
                   style="flex:1;padding:6px" onkeydown="if(event.key==='Enter'){event.preventDefault();searchZoteroForSource({{ s.id }});}">
            <button type="button" class="btn" onclick="searchZoteroForSource({{ s.id }})">Search</button>
          </div>
          <div id="zu-results-{{ s.id }}" style="max-height:280px;overflow-y:auto"></div>
          <div id="zu-selected-{{ s.id }}" style="margin-top:8px"></div>
          <div id="zu-status-{{ s.id }}" style="margin-top:8px;font-size:13px"></div>
        </td>
      </tr>
    {% endfor %}
    </tbody>
  </table>

  <script>
  function toggleZoteroUpgrade(sid) {
      var row = document.getElementById('zu-row-' + sid);
      row.style.display = (row.style.display === 'none') ? '' : 'none';
  }

  function searchZoteroForSource(sid) {
      var q = document.getElementById('zu-query-' + sid).value.trim();
      if (!q) return;
      var out = document.getElementById('zu-results-' + sid);
      out.innerHTML = '<p style="color:var(--text-muted)">Searching...</p>';
      fetch('/api/zotero-search?q=' + encodeURIComponent(q))
          .then(function(r){ return r.json(); })
          .then(function(data){
              if (data.error) { out.innerHTML = '<p style="color:var(--text-muted)">' + data.error + '</p>'; return; }
              if (!data.length) { out.innerHTML = '<p>No results.</p>'; return; }
              out.innerHTML = data.map(function(item){
                  var esc = function(s){ return (s||'').toString().replace(/"/g,'&quot;'); };
                  return '<div class="zotero-item" style="padding:6px;border:1px solid var(--border);margin-bottom:4px;cursor:pointer"' +
                         ' data-sid="' + sid + '"' +
                         ' data-key="' + esc(item.citation_key) + '"' +
                         ' data-item-key="' + esc(item.key) + '"' +
                         ' data-authors="' + esc(item.authors) + '"' +
                         ' data-year="' + esc(item.year) + '"' +
                         ' data-title="' + esc(item.title) + '"' +
                         ' data-journal="' + esc(item.journal) + '"' +
                         ' data-volume="' + esc(item.volume) + '"' +
                         ' data-pages="' + esc(item.pages) + '"' +
                         ' data-doi="' + esc(item.doi) + '"' +
                         ' data-tags="' + esc((item.tags||[]).join('|')) + '"' +
                         ' onclick="selectZoteroForSource(this)">' +
                         '<div><strong>' + (item.title||'') + '</strong></div>' +
                         '<div style="color:var(--text-muted);font-size:12px">' +
                            (item.authors||'') + ', ' + (item.year||'') +
                            (item.journal ? ' — ' + item.journal : '') +
                            (item.volume ? ' ' + item.volume : '') +
                            (item.pages ? ':' + item.pages : '') + '</div>' +
                         (item.doi ? '<div style="color:var(--text-muted);font-size:12px">DOI: ' + item.doi + '</div>' : '') +
                         '<div style="color:var(--text-muted);font-size:12px">citation_key: <code>' + (item.citation_key||'') + '</code> · zotero_key: <code>' + (item.key||'') + '</code></div>' +
                         '</div>';
              }).join('');
          })
          .catch(function(){ out.innerHTML = '<p style="color:var(--danger)">Error searching Zotero.</p>'; });
  }

  function selectZoteroForSource(el) {
      var sid = el.dataset.sid;
      var sel = document.getElementById('zu-selected-' + sid);
      sel.dataset.key = el.dataset.key;
      sel.dataset.itemKey = el.dataset['itemKey'];
      sel.dataset.authors = el.dataset.authors;
      sel.dataset.year = el.dataset.year;
      sel.dataset.title = el.dataset.title;
      sel.dataset.journal = el.dataset.journal;
      sel.dataset.volume = el.dataset.volume;
      sel.dataset.pages = el.dataset.pages;
      sel.dataset.doi = el.dataset.doi;
      sel.dataset.tags = el.dataset.tags;
      sel.innerHTML = '<div style="padding:8px;border:1px solid var(--accent);border-radius:4px">' +
          '<div><strong>Selected:</strong> ' + el.dataset.title + '</div>' +
          '<div style="font-size:12px;color:var(--text-muted)">' +
             el.dataset.authors + ', ' + el.dataset.year +
             ' · citation_key <code>' + el.dataset.key + '</code>' +
             ' · zotero_key <code>' + el.dataset['itemKey'] + '</code></div>' +
          '<button type="button" class="btn" style="margin-top:6px" onclick="applyZoteroUpgrade(' + sid + ')">Apply upgrade</button>' +
          '</div>';
  }

  function applyZoteroUpgrade(sid) {
      var sel = document.getElementById('zu-selected-' + sid);
      var status = document.getElementById('zu-status-' + sid);
      if (!sel.dataset.key) { status.innerHTML = '<span style="color:var(--danger)">Pick a result first.</span>'; return; }
      var tags = (sel.dataset.tags || '').split('|').filter(function(t){ return t; });
      var payload = {
          source_id: sid,
          citation_key: sel.dataset.key,
          zotero_key: sel.dataset.itemKey,
          authors: sel.dataset.authors,
          year: sel.dataset.year,
          title: sel.dataset.title,
          journal: sel.dataset.journal,
          volume: sel.dataset.volume,
          pages: sel.dataset.pages,
          doi: sel.dataset.doi,
          tags: tags,
      };
      status.innerHTML = '<span style="color:var(--gold)">Applying...</span>';
      fetch('/api/source/upgrade-from-zotero', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
      })
      .then(function(r){ return r.json().then(function(j){ return {ok:r.ok, j:j}; }); })
      .then(function(res){
          if (!res.ok || res.j.error) {
              status.innerHTML = '<span style="color:var(--danger)">' + (res.j.error || 'Upgrade failed') + '</span>';
              return;
          }
          status.innerHTML = '<span style="color:#2ea043">Source ' + res.j.source_id + ' upgraded. Reloading...</span>';
          setTimeout(function(){ window.location.reload(); }, 700);
      })
      .catch(function(err){
          status.innerHTML = '<span style="color:var(--danger)">Request failed: ' + err.message + '</span>';
      });
  }
  </script>

  {% for s in sources %}
    {% if chunks_by_source.get(s.id) %}
      {% set cb = chunks_by_source[s.id] %}
      <h2 style="margin-top:32px">{{ s.citation }} — chunk progress</h2>
      <p>{{ cb.done }} / {{ cb.total }} chunks processed
         ({{ '%.0f' % cb.pct }}%).
         A chunk is "done" once the LLM extractor has produced at least one
         treatment row from it.</p>
      <div style="background:var(--surface-2);border-radius:8px;height:14px;overflow:hidden;margin-bottom:18px">
        <div style="background:var(--accent);height:100%;width:{{ cb.pct }}%"></div>
      </div>
      <div style="margin-bottom:10px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <button type="button" class="btn"
                onclick="extractAllPending('{{ s.citation_key }}', {{ cb.total - cb.done }})">
          Extract all pending ({{ cb.total - cb.done }})
        </button>
        <span id="ma-status-{{ s.id }}" style="font-size:13px;color:var(--text-muted)"></span>
      </div>
      <table>
        <thead><tr>
          <th>Status</th><th>Kind</th><th>Label</th>
          <th>Lines</th><th>Chars</th><th>Extracted taxa</th>
          <th>Action</th>
        </tr></thead>
        <tbody>
        {% for c in cb.chunks %}
          <tr>
            <td>{% if c.status == 'done' %}<span style="color:#2ea043">✓ done</span>
                {% else %}<span style="color:var(--text-muted)">⏳ pending</span>{% endif %}</td>
            <td style="color:var(--text-muted);font-size:13px">{{ c.kind }}</td>
            <td>{{ c.label }}</td>
            <td style="color:var(--text-muted);font-size:13px">{{ c.start_line }}–{{ c.end_line }}</td>
            <td style="color:var(--text-muted);font-size:13px">{{ c.chars }}</td>
            <td>{{ c.extracted_count or '' }}</td>
            <td>
              {% if c.status != 'done' %}
                <button type="button" class="btn" style="padding:2px 10px;font-size:12px"
                        data-citkey="{{ s.citation_key }}"
                        data-kind="{{ c.kind }}"
                        data-genus="{{ c.genus or '' }}"
                        data-species="{{ c.species or '' }}"
                        data-start-line="{{ c.start_line }}"
                        onclick="extractChunk(this)">Extract</button>
                <span id="mjob-{{ c.start_line }}" style="font-size:12px;margin-left:6px"></span>
              {% endif %}
            </td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    {% endif %}
  {% endfor %}

  <script>
  function extractChunk(btn) {
      var d = btn.dataset;
      var status = document.getElementById('mjob-' + d.startLine);
      btn.disabled = true;
      status.innerHTML = '<span style="color:var(--gold)">queued...</span>';
      fetch('/api/monograph/extract-chunk', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
              citation_key: d.citkey, kind: d.kind,
              genus: d.genus, species: d.species || null
          })
      }).then(function(r){ return r.json().then(function(j){ return {ok:r.ok,j:j}; }); })
        .then(function(res){
            if (!res.ok || res.j.error) {
                status.innerHTML = '<span style="color:var(--danger)">' + (res.j.error || 'error') + '</span>';
                btn.disabled = false;
                return;
            }
            pollJob(res.j.job_id, status, btn);
        })
        .catch(function(err){
            status.innerHTML = '<span style="color:var(--danger)">Request failed: ' + err.message + '</span>';
            btn.disabled = false;
        });
  }

  function extractAllPending(citkey, total) {
      if (total <= 0) return;
      var mins = Math.round(total * 2.5);
      if (!confirm('Extract ' + total + ' pending chunks? Rough estimate: ~' + mins + ' minutes.')) return;
      var status = document.querySelector('[id^="ma-status-"]');
      // Pick the one whose citkey matches by re-querying all and matching.
      var buttons = document.querySelectorAll('button[onclick^="extractAllPending"]');
      fetch('/api/monograph/extract-all', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({citation_key: citkey})
      }).then(function(r){ return r.json().then(function(j){ return {ok:r.ok,j:j}; }); })
        .then(function(res){
            if (!res.ok || res.j.error) {
                alert('Extract-all failed: ' + (res.j.error || 'error'));
                return;
            }
            pollBulkJob(res.j.job_id, citkey);
        });
  }

  function pollJob(jobId, status, btn) {
      fetch('/api/monograph/job/' + jobId)
          .then(function(r){ return r.json(); })
          .then(function(j){
              if (j.state === 'running') {
                  var label = j.current ? (' "' + j.current + '"') : '';
                  status.innerHTML = '<span style="color:var(--gold)">running' + label + ' — ' + j.elapsed_s + 's</span>';
                  setTimeout(function(){ pollJob(jobId, status, btn); }, 5000);
                  return;
              }
              if (j.state === 'error') {
                  status.innerHTML = '<span style="color:var(--danger)">error: ' + (j.error || 'unknown') + '</span>';
                  if (btn) btn.disabled = false;
                  return;
              }
              status.innerHTML = '<span style="color:#2ea043">✓ done — ' + j.inserted + ' inserted' +
                  (j.skipped ? ' (' + j.skipped + ' skipped)' : '') + '</span>';
              setTimeout(function(){ window.location.reload(); }, 1500);
          });
  }

  function pollBulkJob(jobId, citkey) {
      fetch('/api/monograph/job/' + jobId)
          .then(function(r){ return r.json(); })
          .then(function(j){
              // Find the citkey-matching status span.
              var spans = document.querySelectorAll('[id^="ma-status-"]');
              var status = spans.length ? spans[0] : null;
              // Attach per-row spinners for chunks still in flight.
              (j.chunks_in_flight || []).forEach(function(sl){
                  var s = document.getElementById('mjob-' + sl);
                  if (s && (!s.innerHTML || s.innerHTML.indexOf('running') === -1)) {
                      s.innerHTML = '<span style="color:var(--gold)">running...</span>';
                  }
              });
              // Mark finished rows.
              (j.finished_lines || []).forEach(function(fl){
                  var s = document.getElementById('mjob-' + fl.start_line);
                  if (s) s.innerHTML = '<span style="color:#2ea043">✓ ' + fl.inserted + ' inserted</span>';
              });
              if (status) {
                  if (j.state === 'running') {
                      var curr = j.current ? (' — ' + j.current) : '';
                      status.innerHTML = 'Bulk job: ' + j.done + ' / ' + j.total + curr + ' (' + j.elapsed_s + 's)';
                  } else if (j.state === 'error') {
                      status.innerHTML = '<span style="color:var(--danger)">bulk error at ' + j.done + '/' + j.total + ': ' + j.error + '</span>';
                  } else {
                      status.innerHTML = '<span style="color:#2ea043">Bulk done — ' + j.inserted + ' inserted across ' + j.done + ' chunks.</span>';
                  }
              }
              if (j.state === 'running') {
                  setTimeout(function(){ pollBulkJob(jobId, citkey); }, 5000);
              } else if (j.state === 'done') {
                  setTimeout(function(){ window.location.reload(); }, 2000);
              }
          });
  }

  // Rehydrate spinners on page load for any jobs still running.
  (function rehydrateJobs(){
      fetch('/api/monograph/jobs')
          .then(function(r){ return r.json(); })
          .then(function(jobs){
              (jobs || []).forEach(function(j){
                  if (j.state !== 'running') return;
                  if (j.total > 1) {
                      pollBulkJob(j.id, null);
                      return;
                  }
                  var sl = (j.chunks_in_flight && j.chunks_in_flight[0]);
                  if (!sl) return;
                  var status = document.getElementById('mjob-' + sl);
                  var btn = status && status.previousElementSibling;
                  if (btn && btn.tagName === 'BUTTON') btn.disabled = true;
                  if (status) pollJob(j.id, status, btn);
              });
          });
  })();
  </script>

  {% if orphans %}
    <h2 style="margin-top:32px">Unresolved treatments ({{ orphans|length }})</h2>
    <p>Rows with no FK link to <code>genera</code> / <code>species</code> /
       <code>subspecies</code>. Usually means the original name is now a
       synonym, or the taxon hasn't been entered into the DB yet.</p>
    <table>
      <thead><tr>
        <th>Kind</th><th>Name (as written)</th><th>Author</th>
        <th>Source</th><th>Body length</th>
        <th>Partial link</th>
      </tr></thead>
      <tbody>
      {% for o in orphans %}
        <tr>
          <td style="color:var(--text-muted);font-size:13px">{{ o.taxon_kind }}</td>
          <td><em>{{ o.taxon_name_raw }}</em></td>
          <td style="color:var(--text-muted);font-size:13px">{{ o.author_raw or '' }}</td>
          <td style="color:var(--text-muted);font-size:13px">{{ o.source_citation }}</td>
          <td style="color:var(--text-muted);font-size:13px">{{ o.chars }} chars</td>
          <td style="color:var(--text-muted);font-size:13px">
            {% if o.linked_species_id %}species ✓
            {% elif o.linked_genus_id %}genus ✓
            {% else %}none{% endif %}
          </td>
        </tr>
      {% endfor %}
      </tbody>
    </table>
  {% endif %}
{% endif %}
""")


if __name__ == "__main__":
    print("Starting Ichneumonidae DB Admin...")
    print(f"Database: {DB_PATH}")
    print("Open http://localhost:5000 in your browser")
    app.run(debug=True, port=5001)
