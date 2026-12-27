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


def pdf_text(pdf, layout=False, columns=None):
    """The text layer. `columns` is the x (in points) between the two columns of a
    two-column paper; flow mode otherwise interleaves the two. Each page is then
    cut into horizontal bands at every block that crosses the gutter (running
    heads, the abstract, figure captions): those are read whole, and the
    stretches between them left column first."""
    pdf = Path(pdf)
    if pdf.is_dir():
        pdf = next(pdf.glob("*.pdf"))
    mode = ["-layout"] if layout else []
    if not columns:
        return subprocess.run(["pdftotext"] + mode + [str(pdf), "-"], capture_output=True, text=True,
                              check=True).stdout

    def run(*args):
        return subprocess.run(["pdftotext"] + list(args) + [str(pdf), "-"], capture_output=True, text=True,
                              check=True).stdout

    bbox = run("-bbox-layout")
    out = []
    for number, page in enumerate(re.findall(r"<page width=.*?</page>", bbox, re.S), 1):
        width, height = map(float, re.search(r'<page width="([\d.]+)" height="([\d.]+)"', page).groups())
        spans = []
        for x0, y0, x1, y1 in re.findall(r'<block xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" '
                                         r'yMax="([\d.]+)"', page):
            if float(x0) < columns - 5 and float(x1) > columns + 5:
                spans.append([float(y0), float(y1)])
        bands = []
        for y0, y1 in sorted(spans):
            if bands and y0 <= bands[-1][1] + 1:
                bands[-1][1] = max(bands[-1][1], y1)
            else:
                bands.append([y0, y1])
        one = ["-f", str(number), "-l", str(number)]
        top = 0.0
        for y0, y1 in bands + [[height + 1, height + 1]]:
            if y0 - top > 1:
                for x, w in ((0, columns), (columns, width - columns)):
                    out.append(run(*mode, *one, "-x", str(int(x)), "-y", str(int(top)), "-W", str(int(w) + 1),
                                   "-H", str(int(y0 - top))).rstrip("\f"))
            if y1 <= height:
                out.append(run(*mode, *one, "-x", "0", "-y", str(int(y0)), "-W", str(int(width) + 1),
                               "-H", str(int(y1 - y0) + 1)).rstrip("\f"))
            top = y1 + 1
    return "\n".join(out)


def restore_hyphens(text, layout):
    for a, b in set(re.findall(r"([A-Za-z]+)-[ \t]*\n\s*([a-z]+)", layout)):
        # A paper that prints both spellings mid-line ("lateromedian", "latero-median") leaves no way to tell
        # which one a line break hid, and rewriting would also change the unbroken ones; leave those joined.
        if re.search(rf"\b{a}-{b}\b", layout) and not re.search(rf"\b{a}{b}\b", layout):
            text = re.sub(rf"\b{a}{b}\b", f"{a}-{b}", text)
    for a, b in set(re.findall(r"(\d[\d.]*) -[ \t]*\n\s*(\d[\d.]*)", layout)):
        text = text.replace(f"{a} {b}", f"{a} -{b}")
    return text


def clean_lines(lines, running_head, lead=None, caption=r"(FIGURE|Figure) \d+\.", skip=()):
    """Drop running heads, folios and figure captions, and lines matching `lead`
    before the first line of text (figure lists, ZooBank acts under a heading).
    `skip` lists (start, end) patterns for blocks to drop whole, both lines
    included, such as a table that flow mode has turned into loose cells."""
    out, in_caption, in_skip = [], False, None
    for line in lines:
        s = line.strip()
        if in_skip:
            if re.search(in_skip, s):
                in_skip = None
            continue
        block = next((end for start, end in skip if re.search(start, s)), None)
        if block:
            in_skip = block
            continue
        if in_caption:
            in_caption = bool(s)
            continue
        if re.match(caption, s):
            in_caption = True
            continue
        if not s or re.search(running_head, s) or (lead and not out and re.search(lead, s)):
            continue
        out.append(s)
    return out


def to_markdown(lines, labels, strict=False, bare=()):
    """Rejoin wrapped lines into paragraphs, a new one at each label, the label in bold.

    By default any line starting with a label opens a paragraph. With strict=True
    the label must be followed by punctuation or stand alone on its line, so a
    wrapped line that happens to begin "Metasoma mostly yellow" stays put; `bare`
    lists the paragraph openings that carry no punctuation in that paper."""
    alternation = "|".join(re.escape(l) for l in sorted(labels, key=len, reverse=True))
    label_re = re.compile(rf"^((?:{alternation})(?: \([^)]*\))?(?:\.-?|:)?)")
    strict_re = re.compile(rf"^(?:{alternation})(?: ?[.:(]|$)")

    def opens(s):
        if strict:
            return bool(strict_re.match(s)) or s.startswith(tuple(bare))
        return s.startswith(tuple(labels))

    paras = []
    for s in lines:
        if opens(s) or not paras:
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


def sections(pdf, headings, running_head, labels, lead=None, strict=False, bare=(),
             caption=r"(FIGURE|Figure) \d+\.", skip=(), columns=None, from_page=1):
    """{heading: markdown} for each heading, running to the next heading in `headings`.
    Headings with no text of their own (end markers) are left out. `from_page` passes over
    earlier PDF pages, for a paper whose tables print the headings before the treatments."""
    layout = pdf_text(pdf, layout=True, columns=columns)
    text = "\f".join(pdf_text(pdf, columns=columns).split("\f")[from_page - 1:])
    lines = restore_hyphens(text, layout).splitlines()
    starts = {}
    for i, l in enumerate(lines):   # first occurrence: a heading may recur in a closing checklist
        if l.strip() in headings:
            starts.setdefault(l.strip(), i)
    order = sorted(starts.items(), key=lambda kv: kv[1])
    out = {}
    for (heading, start), (_, end) in zip(order, order[1:]):
        out[heading] = to_markdown(clean_lines(lines[start + 1:end], running_head, lead, caption, skip),
                                   labels, strict, bare)
    return out
