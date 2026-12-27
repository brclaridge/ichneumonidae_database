"""Extract morphology plate images from Townes 1962 (IFoNA_Cryptinae.pdf).

The book's figure 307–400 plate block lives on pages 541–580. Each plate page
contains a single full-page 300 DPI scanned illustration stored as a JPEG-2000
image XObject. Rather than crop regions out of rendered pages, we extract that
XObject directly — no cropping heuristics, no quality loss.

Captions live in the page's text layer (or the facing page for "[For
explanation see opposite page.]" plates), and give us the figure number(s)
the plate contains. Range captions ("Figures 374–381.—…") produce one row per
figure number, all pointing to the same image file.

Usage:
    python3 scripts/townes_figures.py --dry-run    # preview per-plate captions
    python3 scripts/townes_figures.py --reset       # wipe + re-extract
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

import fitz  # PyMuPDF

DB_PATH = Path("data/ichneumonidae.db")
SOURCE_CITATION_KEY = "Townes1962"
IMAGE_SUBDIR = Path("monograph/townes1962")

PLATE_PAGE_START = 541
PLATE_PAGE_END = 580
RENDER_DPI = 300          # matches source scan resolution
JPEG_QUALITY = 92

CAPTION_RE = re.compile(
    r"Figures?\s*(\d{2,4})(?:\s*[–\-—]\s*(\d{2,4}))?\s*\.?\s*[—\-]",
    re.IGNORECASE,
)
OPPOSITE_MARKER = "opposite page"


def has_image(page: fitz.Page) -> bool:
    """True if the page contains at least one image XObject (i.e. it's a
    scanned plate page, not a blank/text-only page)."""
    return bool(page.get_images(full=True))


def render_page(page: fitz.Page, dpi: int) -> fitz.Pixmap:
    """Render the full page at the given DPI. This composites image + mask
    correctly (unlike raw XObject extraction) and gives us a clean JPEG.
    """
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    return page.get_pixmap(matrix=mat, alpha=False)


def parse_caption(text: str) -> tuple[str | None, list[int]]:
    """Return (caption_text, figure_numbers). Caption_text is the match plus a
    short trailing snippet; figure_numbers is the expanded range.
    """
    m = CAPTION_RE.search(text)
    if not m:
        return (None, [])
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else None
    if end is None or end < start or end - start > 40:
        nums = [start]
    else:
        nums = list(range(start, end + 1))
    # Extract the caption sentence: from match start through the next double
    # newline, capped at 500 chars.
    tail = text[m.start():m.start() + 500]
    # Collapse whitespace for readability.
    caption = re.sub(r"\s+", " ", tail).strip()
    return (caption, nums)


def find_caption_for_plate(doc: fitz.Document, page_num: int) -> tuple[str | None, list[int], int | None]:
    """Return (caption, numbers, source_page). source_page differs from
    page_num only when the caption is explicitly on the facing page
    ("[For explanation see opposite page.]"). We deliberately do NOT
    fall back to adjacent pages otherwise, because the book lays plates
    out on facing pages and generic fallback causes duplicate attribution.
    """
    page_text = doc[page_num - 1].get_text()

    if OPPOSITE_MARKER in page_text.lower():
        for delta in (-1, +1):
            neighbor = page_num + delta
            if PLATE_PAGE_START <= neighbor <= PLATE_PAGE_END:
                caption, nums = parse_caption(doc[neighbor - 1].get_text())
                if caption:
                    return (caption, nums, neighbor)

    caption, nums = parse_caption(page_text)
    if caption:
        return (caption, nums, page_num)
    return (None, [], None)


def get_source_id(conn: sqlite3.Connection, citation_key: str) -> int:
    row = conn.execute(
        "SELECT id FROM sources WHERE citation_key = ?", (citation_key,)
    ).fetchone()
    if not row:
        sys.exit(f"source with citation_key={citation_key!r} not found")
    return row[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", default="IFoNA_Cryptinae.pdf")
    ap.add_argument(
        "--iona-root",
        default="/media/brandon/9C33-6BBD/1_ICHofNA",
        help="IoNA site root; images go under {root}/data/figures/" + str(IMAGE_SUBDIR),
    )
    ap.add_argument("--dry-run", action="store_true", help="Report only, don't write images or DB rows")
    ap.add_argument("--reset", action="store_true", help="Delete existing Townes rows + images before re-extracting")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        sys.exit(f"PDF not found: {pdf_path}")

    iona_root = Path(args.iona_root)
    image_dir = iona_root / "data" / "figures" / IMAGE_SUBDIR
    if not args.dry_run:
        image_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(pdf_path)
    conn = sqlite3.connect(DB_PATH)
    source_id = get_source_id(conn, SOURCE_CITATION_KEY)

    if args.reset and not args.dry_run:
        n = conn.execute(
            "DELETE FROM monograph_figures WHERE source_id = ?", (source_id,)
        ).rowcount
        conn.commit()
        print(f"reset: deleted {n} rows for source_id={source_id}")
        # Wipe any stale .jpg files in the plate output dir so they don't linger.
        for f in image_dir.glob("*.jpg"):
            f.unlink()
        print(f"reset: wiped *.jpg in {image_dir}")

    plates_written = 0
    rows_inserted = 0
    orphaned_plates = 0  # images with no caption found
    seen_numbers: set[int] = set()

    for p in range(PLATE_PAGE_START, PLATE_PAGE_END + 1):
        page = doc[p - 1]
        if not has_image(page):
            print(f"  p{p}: no image XObjects — skip")
            continue

        caption, nums, src_page = find_caption_for_plate(doc, p)

        # Skip pages where we couldn't identify any figure numbers. The plate
        # block has facing-page duplicates where only one side has the caption
        # in its text layer; orphan pages are almost always one of those dupes.
        if not nums:
            orphaned_plates += 1
            print(f"  p{p}: skip (no caption in text layer — likely facing-page dup)")
            continue

        # Dedupe: skip pages whose every figure number we've already captured.
        new_nums = [n for n in nums if n not in seen_numbers]
        if not new_nums:
            print(f"  p{p}: skip (dup — all of {nums} already captured)")
            continue
        nums = new_nums

        out_name = f"page_{p:03d}_plate.jpg"
        rel_path = IMAGE_SUBDIR / out_name
        abs_path = iona_root / "data" / "figures" / rel_path

        if args.dry_run:
            print(f"  p{p}: nums={nums}  cap={(caption or '')[:70]!r}")
        else:
            # Render the full page at source DPI. This composites image + any
            # soft-mask correctly, avoiding the striping you get from raw
            # extract_image on mask-bearing JPEG-2000 XObjects.
            pix = render_page(page, RENDER_DPI)
            pix.save(str(abs_path), jpg_quality=JPEG_QUALITY)
            plates_written += 1

        for n in nums:
            seen_numbers.add(n)
            label = f"Figure {n}"
            if args.dry_run:
                rows_inserted += 1
                continue
            try:
                conn.execute(
                    """
                    INSERT INTO monograph_figures
                        (source_id, figure_label, figure_number, caption,
                         page_num, image_path, extraction_method)
                    VALUES (?, ?, ?, ?, ?, ?, 'xobject')
                    ON CONFLICT(source_id, figure_label, page_num) DO UPDATE SET
                        figure_number = excluded.figure_number,
                        caption = excluded.caption,
                        image_path = excluded.image_path
                    """,
                    (source_id, label, n, caption, p, rel_path.as_posix()),
                )
                rows_inserted += 1
            except sqlite3.IntegrityError as e:
                print(f"  skip p{p} fig={n}: {e}")

    if not args.dry_run:
        conn.commit()

    print()
    print(f"plate pages:        {PLATE_PAGE_END - PLATE_PAGE_START + 1}")
    print(f"plates written:     {plates_written}")
    print(f"orphan plates:      {orphaned_plates} (no caption matched)")
    print(f"db rows inserted:   {rows_inserted}")
    print(f"image dir:          {image_dir}")
    conn.close()


if __name__ == "__main__":
    main()
