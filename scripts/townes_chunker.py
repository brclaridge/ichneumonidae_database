"""Chunk the Townes 1962 Cryptinae OCR into per-genus and per-species sections.

Headings:
    "Genus Foo"  on its own line  -> genus treatment
    "<n>." then blank then "Genus species (Author)"  -> species treatment

A section runs from its heading until the next heading (genus or species).
Skip the table-of-contents region at the front of the book.
"""
import re
import json
import sys
from pathlib import Path

BODY_START_LINE = 2400  # everything before is TOC / front matter

HEADING_NUM = re.compile(r"^(\d+)\.\s*$")
SPECIES_LINE = re.compile(
    r"^([A-Z][a-z]+)\s+([a-z][a-z\-]+)\s+(\([A-Z][^)]*\)|[A-Z][a-zA-Z\-]+(?:,\s*\d{4})?)\s*$"
)
GENUS_LINE = re.compile(r"^Genus\s+([A-Z][a-z]+)\s*$")


def find_headings(lines):
    """Yield (line_idx, kind, payload) where kind is 'genus' or 'species'."""
    for i, line in enumerate(lines):
        if i + 1 < BODY_START_LINE:
            continue
        gm = GENUS_LINE.match(line)
        if gm:
            yield (i, "genus", {"genus": gm.group(1)})
            continue
        m = HEADING_NUM.match(line)
        if not m:
            continue
        for j in range(i + 1, min(i + 5, len(lines))):
            cand = lines[j].strip()
            if not cand:
                continue
            sm = SPECIES_LINE.match(cand)
            if sm and "—" not in cand and len(cand) < 60:
                genus, species, author = sm.groups()
                yield (i, "species", {
                    "number": int(m.group(1)),
                    "genus": genus,
                    "species": species,
                    "author_raw": author,
                })
            break


def chunk(text):
    lines = text.splitlines()
    headings = list(find_headings(lines))
    chunks = []
    for k, (idx, kind, payload) in enumerate(headings):
        end = headings[k + 1][0] if k + 1 < len(headings) else len(lines)
        body = "\n".join(lines[idx:end]).strip()
        chunks.append({
            "kind": kind,
            **payload,
            "start_line": idx + 1,
            "end_line": end,
            "text": body,
        })
    return chunks


if __name__ == "__main__":
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "IFoNA_Cryptinae.txt")
    chunks = chunk(path.read_text(encoding="utf-8", errors="replace"))
    n_genus = sum(1 for c in chunks if c["kind"] == "genus")
    n_species = sum(1 for c in chunks if c["kind"] == "species")
    print(f"Found {n_genus} genus + {n_species} species chunks", file=sys.stderr)
    if "--dump" in sys.argv:
        out = Path("data/townes_chunks.json")
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(chunks, indent=2))
        print(f"Wrote {out}", file=sys.stderr)
    else:
        for c in chunks[:30]:
            label = f"Genus {c['genus']}" if c["kind"] == "genus" else f"{c['number']}. {c['genus']} {c['species']}"
            print(f"L{c['start_line']:>5}  [{c['kind']:7}]  {label}")
