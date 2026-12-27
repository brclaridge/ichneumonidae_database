"""Clean an OCR'd Townes 1962 chunk into a JSON list of per-taxon treatments.

A "chunk" from townes_chunker may contain multiple taxa because OCR can mangle
the numbered subheadings ("6a.", "6b.") that the chunker uses. The LLM splits
the chunk into one record per taxon and cleans the OCR for each body.

Output is a JSON array of objects:
  {
    "taxon_kind": "genus" | "species" | "subspecies",
    "name":       "Agrothereutes lophyri ontariensis",
    "author":     "Townes & Townes",
    "body_md":    "## Description\\n..."
  }

Endpoint (UofU VPN required):
  http://nimbus.chpc.utah.edu:44142/v1   OpenAI-compatible, no auth
"""
import json
import sys
import urllib.request
from pathlib import Path

ENDPOINT = "http://nimbus.chpc.utah.edu:44142/v1/chat/completions"
MODEL = "gemma4:31b"

SYSTEM = """You repair OCR text from a 1962 entomological monograph
(Townes & Townes, "Ichneumon-Flies of America North of Mexico, Part 3")
and split it into one record per taxon.

Output a JSON object with a single key "taxa" whose value is an array of
records. NO prose, NO commentary, NO markdown fences around the JSON.

Each record has:
  - taxon_kind: "genus" | "species" | "subspecies"
  - name: full taxon name (e.g. "Apsilops", "Agrothereutes lophyri",
    "Agrothereutes lophyri ontariensis"). Subspecies use trinomials.
  - author: author surname(s) with year if visible (e.g. "Norton",
    "Townes & Townes, 1962", "(Cresson)"). Null if absent.
  - body_md: cleaned Markdown body for THIS taxon only

A single chunk often contains a parent species followed by several "new
subspecies" treatments — emit one record per taxon. The numbered subheadings
("6.", "6a.", "6b.", or just numerals on their own line) often delimit them
even if the OCR is garbled.

Repair rules for body_md:
- Rejoin words split across line breaks.
- Re-flow paragraphs into normal prose; one blank line between paragraphs.
- DELETE repeating running headers/footers ("U. S. NATIONAL MUSEUM BULLETIN
  216", "part 3", "ICHNEUMON-FLIES — GELINAE MESOSTENINI", bare page numbers).
- DELETE figure caption stubs like "FIGURE 327,f" that appear right after a
  heading.
- Fix obvious OCR garbles: "Sz6pligeti" -> "Szépligeti", "Brull6" -> "Brullé",
  "Miiller" -> "Müller", "moderate!}^" -> "moderately", "vfide" -> "wide",
  "wiinkling" -> "wrinkling", etc.
- PRESERVE the original wording. Do not paraphrase, summarize, or add content.
- Add Markdown subheadings (## Description, ## Specimens, ## Biology,
  ## Distribution, ## Notes, ## Synonymy) when the structure is clear.
- DO NOT include a top-level "# Taxon name" heading in body_md — the name is
  already in the "name" field.
- Normalize sex symbols: "9" or "Q" with a comma-like tail -> "♀";
  "cf" / "c?" -> "♂"."""


USER_TEMPLATE = (
    "Repair the OCR below and split it into one JSON record per taxon, per the "
    "rules. Return only the JSON object.\n\n---\n{text}\n---"
)


def extract(chunk):
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": USER_TEMPLATE.format(text=chunk["text"])},
        ],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=900) as resp:
        body = json.loads(resp.read())
    content = body["choices"][0]["message"]["content"]
    parsed = json.loads(content)
    if isinstance(parsed, list):
        return parsed
    return parsed.get("taxa") or parsed.get("records") or []


def find_chunk(chunks, target):
    if target.isdigit():
        return chunks[int(target)]
    if target.startswith("Genus "):
        gname = target.split(" ", 1)[1]
        return next(c for c in chunks if c["kind"] == "genus" and c["genus"] == gname)
    return next(
        c for c in chunks
        if c["kind"] == "species" and f"{c['genus']} {c['species']}" == target
    )


if __name__ == "__main__":
    chunks = json.loads(Path("data/townes_chunks.json").read_text())
    target = sys.argv[1] if len(sys.argv) > 1 else "Agrothereutes lophyri"
    chunk = find_chunk(chunks, target)
    label = f"Genus {chunk['genus']}" if chunk["kind"] == "genus" else f"{chunk['genus']} {chunk['species']}"
    print(f"Cleaning: {label}  ({len(chunk['text'])} chars)", file=sys.stderr)
    taxa = extract(chunk)
    print(f"Extracted {len(taxa)} taxon record(s)", file=sys.stderr)
    print(json.dumps(taxa, indent=2, ensure_ascii=False))
