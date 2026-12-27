#!/usr/bin/env python3
"""
Import host (rearing) records from the Biology sections of Pensoft treatments.

Rearing records are the highest-value thing in a treatment and the easiest to
get wrong, because a Biology paragraph names plenty of organisms that are not
the host:

  * the food plant — "Reared from logs of Eucalyptus nitens (Myrtales,
    Myrtaceae), heavily infested with Coryphodema tristis"; the moth is the
    host, the tree is not
  * the parasitoid itself, abbreviated — "C. purpuratus is of economic
    importance"
  * bycatch — "Many specimens of Carcilia sp. were also reared from these twigs"
  * an explicit non-host — "Reared from an oak marble gall, A. kollari, with
    the assumption that the host had entered the gall after being parasitized"

So this reads conservatively. A binomial becomes a host record only when it
sits in a clause that names an insect family, the clause carries no hedge or
negation, and the name is not the parasitoid or a plant. Everything rejected is
reported with its reason so the misses can be reviewed rather than guessed at.

Usage:
    python3 scripts/import_pensoft_hosts.py --dry-run
    python3 scripts/import_pensoft_hosts.py --dry-run --show-rejects
    python3 scripts/import_pensoft_hosts.py --apply
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from db import connect as connect_db

INSECT_ORDERS = {
    "lepidoptera", "coleoptera", "hymenoptera", "diptera", "hemiptera",
    "trichoptera", "neuroptera", "orthoptera", "psocoptera", "thysanoptera",
    "blattodea", "mantodea", "dermaptera", "megaloptera", "raphidioptera",
    "siphonaptera", "strepsiptera", "plecoptera", "ephemeroptera", "odonata",
    "phasmatodea", "embioptera", "zoraptera", "mecoptera", "araneae",
    "tenthredinoidea", "pyraloidea", "arachnida",
}

# A clause carrying any of these is speculation, negation or bycatch.
HEDGE = re.compile(
    r"\b(unknown|not\s+established|not\s+known|assum\w+|possib\w+|probabl\w+|"
    r"presum\w+|suspect\w+|unable|likely|may\s+be|might|appears?\s+to|"
    r"seems?|uncertain|doubtful|question\w+|if\s+confirmed|need\w*\s+to\s+be|"
    r"also\s+(?:were\s+)?reared|no\s+specific|cf\.|would\s+be)\b", re.I)

FAMILY = re.compile(r'\b([A-Z][a-z]{2,}idae)\b')
PLANT_FAMILY = re.compile(r'\b[A-Z][a-z]{2,}(?:aceae|ales)\b')
BINOMIAL = re.compile(r'\b([A-Z][a-z]{2,})\s+([a-z]{3,})\b')

# Words that look like a species epithet but start an ordinary phrase
NOT_EPITHET = {
    "species", "specimens", "sp", "spp", "larvae", "adults", "which", "were",
    "was", "from", "and", "with", "have", "been", "are", "is", "the", "this",
    "that", "these", "those", "also", "collected", "reared", "recorded",
    "known", "used", "region", "regions", "trees", "crops", "pest", "pests",
    "female", "females", "male", "males", "records", "record", "list", "lists",
    "corn", "most", "confirmed", "examined", "parasitoid", "parasitoids",
    "family", "families", "moths", "moth", "wasps", "wasp", "host", "hosts",
    "material", "study", "series", "individuals", "specimen", "borer",
}

# An English word starting a sentence is not a genus. A genus is only accepted
# when the database already knows it or an authority follows it, so this list
# only needs to catch the common openers.
NOT_GENUS = {
    "the", "one", "two", "three", "four", "five", "both", "all", "many",
    "some", "several", "further", "but", "also", "in", "at", "on", "from",
    "reared", "host", "hosts", "adults", "adult", "larvae", "larval", "our",
    "we", "its", "it", "this", "these", "those", "european", "lepidopteran",
    "unidentified", "other", "another", "known", "new", "first", "only",
    "most", "more", "recorded", "collected", "specimens", "specimen", "no",
    "there", "they", "she", "he", "when", "while", "although", "however",
    "commonly", "unlike", "based", "given", "yu", "table",
}

AUTHORITY = re.compile(
    r'\s*(?:\(?[A-Z][\w.\-\'\u2019]+(?:\s+(?:and|&|et\s+al\.?)\s+[A-Z][\w.\-\'\u2019]+)*,?\s*\d{4}\)?'
    r'|\(?[A-Z][\w.\-\'\u2019]{2,}\)?)')


def sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.;])\s+', text) if s.strip()]


ANY_FAMILY = re.compile(r'\b([A-Z][a-z]{2,}(?:idae|aceae))\b')


def nearest_family(sent, pos):
    """The family that belongs to the binomial ending at `pos`, or None.

    A Biology sentence often lists several host/family pairs —
    "Neodiprion huizeensis (Hymenoptera: Diprionidae), Pristiphora erichsonii
    (Hymenoptera: Tenthredinidae)" — so the sentence's first family would be
    attached to every host after the first.

    Only a family that directly follows the name is trusted: it must appear
    within a short window and with no other binomial in between, which is what
    "Bazaria turensis (Lepidoptera, Pyralidae)" looks like and what a prose
    list such as "...including various species of the genera Archips ...
    The list reports also Plutellidae" does not. A family we cannot attribute
    this confidently is left unset, and an unknown host without a family is
    skipped rather than filed under a guess.
    """
    window = sent[pos:pos + 70]
    m = ANY_FAMILY.search(window)
    if not m:
        return None
    intervening = BINOMIAL.search(window[:m.start()])
    if intervening:
        return None
    return m.group(1)


def clause_order(clause):
    for word in re.findall(r'\b([A-Z][a-z]{3,})\b', clause):
        if word.lower() in INSECT_ORDERS:
            return word
    return None


_KNOWN_GENERA = set()


def load_known_genera(cur):
    cur.execute("SELECT DISTINCT genus FROM host_taxa WHERE genus IS NOT NULL")
    _KNOWN_GENERA.update(r[0] for r in cur.fetchall())


def known_genus(name):
    return name in _KNOWN_GENERA


def extract(text, parasitoid_genus, parasitoid_epithet):
    """Yield (host_genus, host_species, family, clause) plus rejection reasons."""
    hits, rejects = [], []
    for sent in sentences(" ".join((text or "").split())):
        if HEDGE.search(sent):
            rejects.append(("hedged or negated", sent))
            continue
        if not FAMILY.search(sent) and not clause_order(sent):
            rejects.append(("no insect family or order named", sent))
            continue

        for m in BINOMIAL.finditer(sent):
            gen, epi = m.group(1), m.group(2)
            if epi in NOT_EPITHET or gen.lower() in NOT_GENUS:
                continue
            if gen.lower() in INSECT_ORDERS or gen.endswith("idae") or gen.endswith("aceae"):
                continue
            if gen == parasitoid_genus or (parasitoid_epithet and epi == parasitoid_epithet):
                rejects.append(("names the parasitoid itself", f"{gen} {epi}"))
                continue

            fam = nearest_family(sent, m.end())
            if fam and fam.endswith("aceae"):
                rejects.append(("plant host", f"{gen} {epi} ({fam})"))
                continue
            # Accept the name only if the database already knows the genus or
            # a taxonomic authority follows it — otherwise it is ordinary prose.
            tail = sent[m.end():m.end() + 40]
            known = known_genus(gen)
            if not known and not AUTHORITY.match(tail):
                rejects.append(("no authority and unknown genus", f"{gen} {epi}"))
                continue
            hits.append((gen, epi, fam, sent))
    return hits, rejects


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--show-rejects", action="store_true")
    args = ap.parse_args()

    conn = connect_db()
    cur = conn.cursor()
    load_known_genera(cur)

    cur.execute("""
        SELECT t.id, t.genus_name, t.species_epithet, t.linked_species_id,
               t.biology_text, pa.source_id
        FROM pensoft_treatments t
        JOIN pensoft_articles pa ON pa.id = t.pensoft_article_id
        WHERE t.biology_text IS NOT NULL AND TRIM(t.biology_text) <> ''
          AND t.linked_species_id IS NOT NULL
    """)
    rows = cur.fetchall()

    stats = Counter()
    reject_reasons = Counter()
    inserted = 0
    for tid, gen, epi, sp_id, text, source_id in rows:
        hits, rejects = extract(text, gen, epi)
        for reason, _ in rejects:
            reject_reasons[reason] += 1
        if not hits:
            stats["no host extracted"] += 1
            continue
        stats["treatments yielding a host"] += 1

        seen = set()
        for hg, he, fam, clause in hits:
            if (hg, he) in seen:
                continue
            seen.add((hg, he))

            cur.execute(
                "SELECT id, family FROM host_taxa WHERE genus=? AND species=?", (hg, he))
            row = cur.fetchone()
            if row:
                host_id, known_fam = row
                stats["host already in host_taxa"] += 1
            else:
                if not fam:
                    stats["skipped: new host with no family"] += 1
                    continue
                stats["new host_taxa row"] += 1
                host_id = None
                if args.apply:
                    cur.execute(
                        "INSERT INTO host_taxa (family, genus, species) VALUES (?, ?, ?)",
                        (fam, hg, he))
                    host_id = cur.lastrowid

            print(f"  {gen} {epi}  <-  {hg} {he}"
                  f"{' (' + fam + ')' if fam else ''}")

            if host_id is None and not args.apply:
                inserted += 1
                continue
            cur.execute(
                "SELECT 1 FROM host_records WHERE parasitoid_species_id=? AND host_id=?",
                (sp_id, host_id))
            if cur.fetchone():
                stats["host record already present"] += 1
                continue
            inserted += 1
            if args.apply:
                cur.execute(
                    "INSERT INTO host_records (parasitoid_species_id, host_id, source_id, notes) "
                    "VALUES (?, ?, ?, 'Pensoft treatment')",
                    (sp_id, host_id, source_id))

    if args.apply:
        conn.commit()

    print(f"\n{len(rows)} biology texts on a linked species")
    for k in sorted(stats):
        print(f"  {k:34} {stats[k]}")
    print(f"\n{'Inserted' if args.apply else 'Would insert'} {inserted} host records.")

    print("\nrejections by reason:")
    for r, n in reject_reasons.most_common():
        print(f"  {n:>4}  {r}")

    conn.close()


if __name__ == "__main__":
    main()
