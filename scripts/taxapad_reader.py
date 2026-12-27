"""
Reader for the Taxapad 2016 (Yu, van Achterberg & Horstmann) binary database.

File format, as reverse-engineered from the Ichneumonoidea module (V/):

  Every module lives in a one-letter directory (A..N, P..Z).  Within it:

    taxa.lwn     32-byte cells holding all name strings
    taxa.i       uint32[]; entry N = head cell of name N   (taxa.a is a sort order,
                 NOT a lookup table -- using it, or the cell file's own head order,
                 silently misnames taxa whose index falls after a freed cell)
    taxa.tpd     70,035 x 52-byte taxon records (13 uint32 fields)
    taxrec.lwn   32-byte cells holding module-local free text
    taxrec.i     uint32[]; entry N = head cell of string N
    taxrec.ldt   2,444,268 x 20-byte data records (5 uint32 fields)  <- the catalogue
    Ztaxrec.ado  70,036 x 20-byte rows; row N field 1 = head record of taxon N
    ref.rfn      32-byte cells holding reference strings
    ref.irf      uint32[]; entry N = head cell of reference N

  A *cell file* (.lwn / .rfn) is a linked list of 32-byte cells:
      bytes  0-25  13 UTF-16LE characters
      bytes 26-27  flag
      bytes 28-31  int32 index of the next cell, 1-based; <=0 ends the chain
  A string is the concatenation of its chain, truncated at the first NUL.
  U+263C separates fields inside a reference; U+25CA toggles italics.

  A *handle* is a uint32: the low 20 bits are a payload, the high 12 bits a tag.
  Two tags carry a plain number instead of an index -- 0x280 and 0x700 -- which
  is how measurements and counts are stored (see decode()).  Otherwise the
  tag's low byte identifies the table:
      0x00 / 0x80  the shared vocabulary in the root taxrec.lwn
      0x41..0x5c   a module's taxa.tpd  (see MODULE_CODE)
      | 0x80       that module's taxrec.lwn instead

  taxrec.ldt record layout:
      f0  record kind in the low byte (see KIND_LABELS)
      f1  subject   - handle
      f2  reference - handle into this module's reference table
      f3  qualifier - handle, or 0
      f4  next record in this taxon's chain, 1-based; out of range ends it

Verified against Taxapad's own Statistics exports: host and distribution
records reproduce the published lists exactly.
"""

import functools
import struct
from pathlib import Path

import numpy as np

ROOT = Path('/home/brandon/Taxapad-2016')
MODULES = 'ABCDEFGHIJKLMNPQRSTUVWXYZ'

# Module byte -> directory letter.  Mostly ASCII, but the Lepidoptera and
# Hymenoptera modules were renamed on disk at some point and no longer line up;
# every entry below was pinned by matching the observed maximum index against
# each module's taxon count, then confirmed against the published host lists.
MODULE_CODE = {
    0x41: 'A', 0x42: 'B', 0x43: 'C', 0x44: 'D', 0x45: 'E', 0x46: 'F',
    0x48: 'H', 0x49: 'I', 0x4a: 'J', 0x4b: 'K', 0x4c: 'L', 0x4d: 'M',
    0x4e: 'N', 0x4f: 'Q', 0x50: 'P', 0x52: 'R', 0x53: 'S', 0x54: 'T',
    0x55: 'U', 0x56: 'V', 0x58: 'X', 0x59: 'Y', 0x5a: 'G', 0x5b: 'Z',
    0x5c: 'W',
}

# Record kinds.  Labels are derived from the vocabulary each kind actually
# points at; the counts in comments are for the Ichneumonoidea module.
KIND_LABELS = {
    0xf0: 'distribution',            # 450,261 - country/region + source
    0xf2: 'distribution_note',       #   3,286
    0x06: 'literature',              # 328,885 - catalogue, description, key, revision...
    0x0c: 'type_data',               # 241,065 - depository, type locality, sex, fixation
    0x0d: 'type_data',               #   2,829
    0x32: 'genus_combination',       # 180,194 - species cited in this genus by source
    0x33: 'higher_placement',        #  39,068
    0x34: 'subordinate_name',        #  52,944
    0x0e: 'genus_citation',          #   7,807
    0x21: 'species_citation',        #   3,447
    0x22: 'species_citation',        #   5,589
    0x23: 'genus_citation',          #   6,545
    0x26: 'genus_citation',          #   2,451
    0x5b: 'host',                    # 111,962 - arthropod host + source
    0x6e: 'host',                    #   2,305
    0x78: 'host_uncertain',          #     ...
    0x5a: 'associate',               #   3,737 - hyperparasitoids, competitors
    0x6a: 'associate',
    0x69: 'host_plant',              #  29,671
    0x79: 'plant_association',       #   6,298
    0x50: 'biology',                 #  13,945
    0x5c: 'biology',                 #  13,532
    0x60: 'biology',                 #   2,397
    0x0b: 'vernacular_name',         #   9,599
    0xc1: 'specimen_data',           #   6,195 - molecular markers, barcodes
}
for _k in (0xa0, 0xa1, 0xaa, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xbb, 0xbc, 0xbd):
    KIND_LABELS[_k] = 'morphology'

# taxa.tpd field 11, low byte, is the rank.  0xc8 marks a name subordinate to
# the one above it: a subspecies when the parent is a species, otherwise a
# junior synonym.  Bytes 1 and 2 hold further nomenclatural status that has not
# been worked out; they are carried through as `status_code` for later use.
RANK_CODE = {
    0x50: 'order',   0x5f: 'superfamily', 0x64: 'family',  0x69: 'subfamily',
    0x78: 'tribe',   0x7d: 'subtribe',    0x8c: 'genus',   0x91: 'subgenus',
    0xa0: 'species', 0xa5: 'infrasubspecific', 0xaa: 'infrasubspecific',
}
SPECIES_GROUP = ('species', 'subspecies', 'infrasubspecific')


class CellFile:
    """A .lwn / .rfn linked-list string file plus its index of head cells."""

    def __init__(self, path, index_path=None):
        self.data = Path(path).read_bytes()
        self.count = len(self.data) // 32
        self.next = np.frombuffer(self.data, dtype='<i4').reshape(-1, 8)[:, 7]
        self.index = (np.fromfile(index_path, dtype='<u4')
                      if index_path is not None else None)
        self._cache = {}

    def chain(self, start, limit=4000):
        if start in self._cache:
            return self._cache[start]
        parts, i, n = [], int(start), 0
        while 1 <= i <= self.count and n < limit:
            o = (i - 1) * 32
            parts.append(self.data[o:o + 26].decode('utf-16le', 'replace'))
            i = int(self.next[i - 1])
            n += 1
        s = ''.join(parts).split('\x00')[0]
        if len(self._cache) < 400_000:
            self._cache[start] = s
        return s

    def entry(self, ordinal):
        """String number `ordinal`, as referred to by a handle."""
        if self.index is None or not 1 <= ordinal < len(self.index):
            return ''
        return self.chain(int(self.index[ordinal]))


class Module:
    def __init__(self, letter):
        self.letter = letter
        self.dir = ROOT / letter

    @functools.cached_property
    def names(self):
        return CellFile(self.dir / 'taxa.lwn', self.dir / 'taxa.i')

    @functools.cached_property
    def strings(self):
        return CellFile(self.dir / 'taxrec.lwn', self.dir / 'taxrec.i')

    @functools.cached_property
    def taxa(self):
        return np.fromfile(self.dir / 'taxa.tpd', dtype='<u4').reshape(-1, 13)

    @functools.cached_property
    def records(self):
        return np.fromfile(self.dir / 'taxrec.ldt', dtype='<u4').reshape(-1, 5)

    @functools.cached_property
    def taxon_heads(self):
        return np.fromfile(self.dir / 'Ztaxrec.ado', dtype='<u4').reshape(-1, 5)[:, 1]

    @functools.cached_property
    def ref_heads(self):
        b = (self.dir / 'ref.irf').read_bytes()
        return struct.unpack('<%di' % (len(b) // 4), b)

    @functools.cached_property
    def ref_cells(self):
        return CellFile(self.dir / 'ref.rfn')

    # -- taxa ---------------------------------------------------------------

    def name(self, handle):
        i = int(handle) & 0xFFFFF
        return self.names.entry(i) if i else ''

    def row(self, tid):
        return self.taxa[tid - 1]

    def rank(self, tid):
        v = int(self.taxa[tid - 1][11]) & 0xFF
        if v != 0xc8:
            return RANK_CODE.get(v, 'unranked')
        parent = int(self.taxa[tid - 1][1]) & 0xFFFFF
        if parent and parent <= len(self.taxa):
            pv = int(self.taxa[parent - 1][11]) & 0xFF
            if RANK_CODE.get(pv) in SPECIES_GROUP or pv == 0xc8:
                return 'subspecies'
        return 'synonym'

    def status_code(self, tid):
        return (int(self.taxa[tid - 1][11]) >> 8) & 0xFFFF

    def lineage(self, tid):
        """Root-to-taxon list of names."""
        out, seen, t = [], set(), int(tid)
        while t and t not in seen and t <= len(self.taxa):
            seen.add(t)
            out.append(self.name(self.taxa[t - 1][5]))
            t = int(self.taxa[t - 1][1]) & 0xFFFFF
        return [x for x in reversed(out) if x]

    def scientific_name(self, tid):
        """Genus + epithet(s), skipping any subgenus, as Taxapad renders it.

        The epithet is stored in its original spelling; Taxapad applies Latin
        gender agreement only when it prints.  So this yields 'Bathyplectes
        anura' where a Taxapad report shows 'Bathyplectes anurus'.  Join on
        `match_key` (genus + stemmed epithet) rather than on this string.
        """
        chain, seen, t = [], set(), int(tid)
        while t and t not in seen and t <= len(self.taxa):
            seen.add(t)
            chain.append((t, self.name(self.taxa[t - 1][5])))
            t = int(self.taxa[t - 1][1]) & 0xFFFFF
        chain.reverse()
        genus_at = None
        for k, (tt, nm) in enumerate(chain):
            if self.rank(tt) == 'genus':
                genus_at = k
                break
        if genus_at is None:                      # suprageneric name
            return chain[-1][1] if chain else ''
        out = [chain[genus_at][1]]
        out += [nm for tt, nm in chain[genus_at + 1:] if self.rank(tt) != 'subgenus']
        return ' '.join(x for x in out if x)

    # -- references ---------------------------------------------------------

    def reference(self, rid):
        if not 1 <= rid < len(self.ref_heads):
            return None
        raw = self.ref_cells.chain(self.ref_heads[rid])
        f = raw.split('☼')
        pdf = ''
        if len(f) > 5 and '/RefFiles/' in f[5]:
            seg = f[5].split('/RefFiles/')[1]
            pdf = '/RefFiles/' + seg.split('\x08')[0].split('\x06')[0]
        date = f[0] if f else ''
        return {
            'ref_id': rid,
            'date': date,
            'year': int(date[:4]) if date[:4].isdigit() else None,
            'authors': clean(f[2]) if len(f) > 2 else '',
            'title': clean(f[3]) if len(f) > 3 else '',
            'source': clean(f[4]) if len(f) > 4 else '',
            'cite_key': clean(f[7].split('\x00')[0]) if len(f) > 7 else '',
            'pdf': pdf,
        }


_CONTROL = {c: None for c in range(0x20) if c not in (0x09,)}
_CONTROL[0x25CA] = ord('*')      # Taxapad's italic toggle


def clean(text):
    """Italic toggles become '*'; stray layout control codes are dropped."""
    return text.translate(_CONTROL).strip() if text else text


_MODULES = {}


def module(letter):
    if letter not in _MODULES:
        _MODULES[letter] = Module(letter)
    return _MODULES[letter]


VOCAB = CellFile(ROOT / 'taxrec.lwn', ROOT / 'taxrec.i')   # localities, record types, characters


# Tags whose low 20 bits are a number rather than an index.  Lengths are in
# tenths of a millimetre and ratios are multiplied by 100, so "body:length
# (female)" = 70 means 7.0 mm and "tergite(1):L/HW" = 150 means 1.5x.
NUMERIC_TAGS = {0x280, 0x700}


def decode(handle):
    """Handle -> (type, payload).

    type 'vocab'  : payload is the shared-vocabulary string
    type 'string' : payload is a module-local free-text string
    type 'taxon'  : payload is (module letter, taxon id)
    type 'number' : payload is an int (a measurement, ratio or count)
    type 'none'   : the field is empty
    """
    h = int(handle)
    if h == 0:
        return ('none', None)
    if (h >> 20) in NUMERIC_TAGS:
        return ('number', h & 0xFFFFF)
    mb, idx = (h >> 20) & 0xFF, h & 0xFFFFF
    if mb in (0x00, 0x80):
        return ('vocab', clean(VOCAB.entry(idx)))
    if mb & 0x80:
        letter = MODULE_CODE.get(mb & 0x7F)
        if letter:
            return ('string', clean(module(letter).strings.entry(idx)))
    letter = MODULE_CODE.get(mb)
    if letter:
        return ('taxon', (letter, idx))
    return ('unknown', h)


SUFFIXES = ('ensis', 'ense', 'um', 'us', 'is', 'os', 'on', 'a', 'e', 'i', 'o', 'u', 's')

# Comparatives whose masculine and neuter share no common ending.
IRREGULAR = {'major': 'maj', 'maior': 'maj', 'majus': 'maj', 'maius': 'maj',
             'minor': 'min', 'minus': 'min'}


def stem(word):
    """Strip a Latin gender ending so epithets join across gender agreement.

    Also folds the -er/-ra/-rum adjectives (niger/nigra, scaber/scabra), which
    a plain suffix strip misses.  Deliberately does NOT fold -or/-us: that
    would merge genuinely distinct epithets such as Lissonota pectinator and
    L. pectinata.
    """
    if word in IRREGULAR:
        return IRREGULAR[word]
    for suf in SUFFIXES:
        if len(word) > len(suf) + 2 and word.endswith(suf):
            word = word[:-len(suf)]
            break
    if len(word) > 3 and word.endswith('er'):
        word = word[:-2] + 'r'
    return word


def match_key(scientific_name):
    parts = scientific_name.split()
    if len(parts) < 2:
        return scientific_name.lower()
    return ' '.join([parts[0].lower()] + [stem(p.lower()) for p in parts[1:]])


def record_owners(letter='V'):
    """Array mapping each taxrec.ldt row (0-based) to its taxon id."""
    m = module(letter)
    rows, heads = m.records, m.taxon_heads
    n = len(rows)
    owner = np.zeros(n, dtype=np.int32)
    nxt = rows[:, 4]
    for tid in range(1, len(m.taxa) + 1):
        i = int(heads[tid])
        while 1 <= i <= n and owner[i - 1] == 0:
            owner[i - 1] = tid
            i = int(nxt[i - 1])
    return owner
