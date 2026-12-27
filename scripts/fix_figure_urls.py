#!/usr/bin/env python3
"""
Fix pensoft_figures table: remove duplicates and replace filename-based
image_url values with correct numeric Pensoft CDN URLs.

The XML <graphic> elements only have filenames (e.g. 'article-98222__-g001.jpg')
but the CDN requires numeric IDs (e.g. binary.pensoft.net/fig/815336).
The correct URLs are in the article HTML page's JSON-LD associatedMedia.
We match them by figure label extracted from the JSON-LD description.
"""

import json
import re
import sqlite3
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db, DB_PATH

JOURNALS = {
    "zookeys": "zookeys.pensoft.net",
    "jhr": "jhr.pensoft.net",
    "dez": "dez.pensoft.net",
    "zse": "zse.pensoft.net",
    "afriinvertebr": "africaninvertebrates.pensoft.net",
    "asp": "asp.pensoft.net",
}

USER_AGENT = "IoNA/1.0 (taxonomic research)"


def fetch_figure_map(journal_key, pensoft_id):
    """
    Fetch figure label -> numeric URL mapping from article HTML JSON-LD.
    Returns dict mapping normalized label to CDN URL.
    """
    host = JOURNALS.get(journal_key)
    if not host:
        return {}
    url = f"https://{host}/article/{pensoft_id}/"
    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"  Failed to fetch {url}: {e}", file=sys.stderr)
        return {}

    result = {}
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict) and "associatedMedia" in data:
            for media in data["associatedMedia"]:
                content_url = media.get("contentUrl", "")
                desc = media.get("description", "")
                if "binary.pensoft.net/fig/" not in content_url:
                    continue
                clean_url = re.sub(r'/oo/file\.\w+$', '', content_url)
                # Extract figure label from description, e.g. "Figure 1" or "Figures 1-3"
                label_match = re.match(r'"?\s*(Figures?\s+[\d\s,–—-]+)', desc)
                if label_match:
                    label_key = normalize_label(label_match.group(1))
                    result[label_key] = clean_url
    return result


def normalize_label(label):
    """Normalize a figure label for matching: lowercase, strip trailing punctuation,
    normalize dashes/whitespace."""
    s = label.strip().rstrip(".")
    # Normalize all dash types to hyphen
    s = re.sub(r'[–—]', '-', s)
    # Collapse whitespace
    s = re.sub(r'\s+', ' ', s).strip().lower()
    return s


def main():
    conn = connect_db(row_factory=sqlite3.Row)
    cur = conn.cursor()

    # Find all articles with figures
    articles = cur.execute("""
        SELECT DISTINCT pa.id, pa.pensoft_id, pa.journal
        FROM pensoft_articles pa
        JOIN pensoft_figures pf ON pf.pensoft_article_id = pa.id
    """).fetchall()

    print(f"Found {len(articles)} articles with figures to fix")

    for art in articles:
        art_id, pensoft_id, journal = art["id"], art["pensoft_id"], art["journal"]
        print(f"\nArticle {pensoft_id} (journal={journal}, row_id={art_id})")

        # Get current figures
        figs = cur.execute("""
            SELECT id, figure_label, caption, image_url
            FROM pensoft_figures WHERE pensoft_article_id=?
            ORDER BY figure_label, id
        """, (art_id,)).fetchall()
        print(f"  {len(figs)} rows in DB")

        # Deduplicate: keep first row per (label, caption prefix)
        seen = {}
        to_delete = []
        unique_figs = []
        for fig in figs:
            key = (fig["figure_label"] or "", (fig["caption"] or "")[:60])
            if key in seen:
                to_delete.append(fig["id"])
            else:
                seen[key] = fig["id"]
                unique_figs.append(fig)

        if to_delete:
            print(f"  Deleting {len(to_delete)} duplicates: IDs {to_delete}")
            cur.execute(
                f"DELETE FROM pensoft_figures WHERE id IN ({','.join('?' * len(to_delete))})",
                to_delete
            )

        # Fetch label->URL mapping from HTML
        print(f"  Fetching figure URLs from HTML...")
        label_url_map = fetch_figure_map(journal, pensoft_id)
        print(f"  Got {len(label_url_map)} label->URL mappings")

        if not label_url_map:
            print("  WARNING: No URLs found, skipping URL update")
            continue

        # Match DB figures to HTML URLs by normalized label
        updated = 0
        for fig in unique_figs:
            db_label = normalize_label(fig["figure_label"] or "")
            new_url = label_url_map.get(db_label)
            if new_url:
                cur.execute(
                    "UPDATE pensoft_figures SET image_url=? WHERE id=?",
                    (new_url, fig["id"])
                )
                old = fig["image_url"] or "(none)"
                print(f"    {fig['figure_label']}: {old[:40]}... -> {new_url}")
                updated += 1
            else:
                print(f"    {fig['figure_label']}: no matching URL (key='{db_label}')")
                # Show available keys for debugging
                if not updated:
                    print(f"      Available keys: {list(label_url_map.keys())[:5]}")

        print(f"  Updated {updated}/{len(unique_figs)} figure URLs")
        time.sleep(1)  # Rate limiting

    conn.commit()
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
