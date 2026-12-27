"""Rewrite monograph_treatments.body_md to turn "Fig. N" mentions into
machine-parseable markdown links, and populate monograph_treatments.figure_refs
with the JSON array of referenced figure numbers.

Input body_md:    "... as in figure 327."
Output body_md:   "... as in [Fig. 327](#fig-327)."
figure_refs:       [327]

This lets the IoNA frontend render hover tooltips on figure references
without re-parsing prose at render time.

Idempotent: already-wrapped markdown links are detected and skipped on
re-runs.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

DB_PATH = Path("data/ichneumonidae.db")

# Match "fig. 3", "figure 12", "figs 4-7", "Fig. 327,e" (subfigure letter is
# preserved in display text but not part of the key number).
#
# Skip matches already inside a markdown link (i.e. preceded by '[' or
# followed by '](#fig-' — the idempotency guard).
FIG_RE = re.compile(
    r"""
    (?<!\[)                        # not already inside a markdown link
    \b(?P<kind>fig(?:ure|s)?)\.?\s*
    (?P<start>\d+)
    (?P<letter>[a-z])?
    (?:\s*[-–]\s*(?P<end>\d+))?
    """,
    re.IGNORECASE | re.VERBOSE,
)


def expand(start: int, end: int | None) -> list[int]:
    if end is None or end <= start or end - start > 40:
        return [start]
    return list(range(start, end + 1))


def rewrite(body: str) -> tuple[str, list[int]]:
    """Return (rewritten body, sorted unique figure numbers)."""
    refs: set[int] = set()

    def repl(m: re.Match) -> str:
        start = int(m.group("start"))
        end = int(m.group("end")) if m.group("end") else None
        letter = m.group("letter") or ""
        nums = expand(start, end)
        refs.update(nums)
        # Display text preserves the original range/letter for reading.
        if end and end > start:
            display = f"Figs {start}–{end}"
            anchor = f"#fig-{start}"  # link to the first number; frontend can multi-resolve via refs
        else:
            display = f"Fig. {start}{letter}"
            anchor = f"#fig-{start}"
        return f"[{display}]({anchor})"

    new_body = FIG_RE.sub(repl, body)
    return new_body, sorted(refs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="Write changes (default: dry-run)")
    ap.add_argument("--id", type=int, help="Process only one treatment id (debug)")
    args = ap.parse_args()

    conn = sqlite3.connect(DB_PATH)
    where = "WHERE id = ?" if args.id else ""
    params = (args.id,) if args.id else ()
    rows = conn.execute(
        f"SELECT id, taxon_name_raw, body_md FROM monograph_treatments {where}",
        params,
    ).fetchall()

    updated = 0
    total_refs = 0
    for tid, name, body in rows:
        new_body, refs = rewrite(body or "")
        if not refs and body == new_body:
            continue
        updated += 1
        total_refs += len(refs)
        if not args.apply:
            print(f"[{tid}] {name}: refs={refs}")
            # Show one diff snippet for visual sanity
            if new_body != body:
                # First 200 chars around the first match
                idx = new_body.find("](#fig-")
                if idx > 0:
                    start = max(0, idx - 80)
                    print(f"   …{new_body[start:idx+40]}…")
        else:
            conn.execute(
                "UPDATE monograph_treatments SET body_md = ?, figure_refs = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_body, json.dumps(refs), tid),
            )

    if args.apply:
        conn.commit()

    print()
    print(f"treatments processed:  {len(rows)}")
    print(f"treatments updated:    {updated}")
    print(f"figure refs wired:     {total_refs}")
    if not args.apply:
        print("(dry-run — pass --apply to write)")
    conn.close()


if __name__ == "__main__":
    main()
