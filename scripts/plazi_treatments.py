"""
Turn Plazi TreatmentBank pages into treatment text for monograph_treatments.

Used when a paper is not in Zotero, or its PDF is missing. Plazi's
treatments are CC0. Its xhtml breaks lines around every italic name and adds
"View FIGURE" and "View in CoL" link labels; these are stripped and the text
rejoined, one paragraph per section label.
"""

import html
import re
from urllib.request import Request, urlopen

PLAZI = "https://tb.plazi.org/GgServer/xhtml/"


def fetch(uuid):
    req = Request(PLAZI + uuid, headers={"User-Agent": "IoNA/1.0 (ichsofna.org; taxonomic research)"})
    with urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def plazi_text(page):
    """The treatment body of a Plazi xhtml page as plain text, without the page's footer."""
    t = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", page)
    t = re.sub(r"<br\s*/?>|</p>|</div>|</h\d>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", t))
    start = t.find(" Treatment ")
    end = re.search(r"\n ?(?:References|Figures|Abbreviations|Copyright notice) ?\n", t[start:])
    return t[start:start + end.start()] if end else t[start:]


def to_markdown(text, labels, drop=()):
    """Join Plazi's fragmented lines, drop its link labels and any `drop` patterns,
    one paragraph per label with the label in bold."""
    t = re.sub(r"View (?:FIGURES?|in CoL|at ENA)[^\n]*|GoogleMaps", " ", text)
    t = re.sub(r"\s+", " ", t).strip()
    for pattern in drop:
        t = re.sub(pattern, " ", t)
    t = re.sub(r"^Treatment .*?sp\. n\.\.? (?:\([^)]*\))? ?", "", t)   # heading and figure list
    t = re.sub(r"\( ", "(", t)
    t = re.sub(r" \)", ")", t)
    t = re.sub(r" ([,.;:])", r"\1", t)
    t = re.sub(r"\s+", " ", t)
    alternation = "|".join(sorted(labels, key=len, reverse=True))
    t = re.sub(rf" (?=(?:{alternation})(?: \([^)]*\))?[.:])", "\n\n", t)
    t = re.sub(rf"^((?:{alternation})(?: \([^)]*\))?[.:])", r"**\1**", t, flags=re.M)
    return t.strip() + "\n"
