"""
Pull species treatments out of a PDF's text layer for monograph_treatments.

Shared by the per-paper ingest scripts. pdftotext's flow mode keeps sentences
in reading order but drops every hyphen at a line break, so the layout-mode
text is used to put back the ones that belong: hyphens in compounds the paper
also prints mid-line ("species-group"), and minus signs before numbers
("[29.6062 -82.3027]").
"""

import re
import subprocess
from pathlib import Path


def pdf_text(pdf, layout=False):
    pdf = Path(pdf)
    if pdf.is_dir():
        pdf = next(pdf.glob("*.pdf"))
    return subprocess.run(["pdftotext"] + (["-layout"] if layout else []) + [str(pdf), "-"],
                          capture_output=True, text=True, check=True).stdout


def restore_hyphens(text, layout):
    for a, b in set(re.findall(r"([A-Za-z]+)-[ \t]*\n\s*([a-z]+)", layout)):
        if re.search(rf"\b{a}-{b}\b", layout):
            text = re.sub(rf"\b{a}{b}\b", f"{a}-{b}", text)
    for a, b in set(re.findall(r"(\d[\d.]*) -[ \t]*\n\s*(\d[\d.]*)", layout)):
        text = text.replace(f"{a} {b}", f"{a} -{b}")
    return text


def clean_lines(lines, running_head, lead=None):
    """Drop running heads, folios and figure captions, and lines matching `lead`
    before the first line of text (figure lists, ZooBank acts under a heading)."""
    out, in_caption = [], False
    for line in lines:
        s = line.strip()
        if in_caption:
            in_caption = bool(s)
            continue
        if re.match(r"(FIGURE|Figure) \d+\.", s):
            in_caption = True
            continue
        if not s or re.search(running_head, s) or (lead and not out and re.search(lead, s)):
            continue
        out.append(s)
    return out


def to_markdown(lines, labels):
    """Rejoin wrapped lines into paragraphs, a new one at each label, the label in bold."""
    starts = tuple(labels)
    label_re = re.compile("^((?:" + "|".join(re.escape(l) for l in labels) + r")(?: \([^)]*\))?(?:\.-?|:)?)")
    paras = []
    for s in lines:
        if s.startswith(starts) or not paras:
            paras.append(s)
        elif paras[-1].endswith(("–", "-")) and not paras[-1].endswith(" -"):
            paras[-1] += s
        else:
            paras[-1] += " " + s
    md = []
    for p in paras:
        m = label_re.match(p)
        md.append(f"**{m.group(1)}**{p[m.end():]}" if m else p)
    return "\n\n".join(md) + "\n"


def sections(pdf, headings, running_head, labels, lead=None):
    """{heading: markdown} for each heading, running to the next heading in `headings`.
    Headings with no text of their own (end markers) are left out."""
    layout = pdf_text(pdf, layout=True)
    lines = restore_hyphens(pdf_text(pdf), layout).splitlines()
    starts = {h: i for i, l in enumerate(lines) for h in headings if l.strip() == h}
    order = sorted(starts.items(), key=lambda kv: kv[1])
    out = {}
    for (heading, start), (_, end) in zip(order, order[1:]):
        out[heading] = to_markdown(clean_lines(lines[start + 1:end], running_head, lead), labels)
    return out
