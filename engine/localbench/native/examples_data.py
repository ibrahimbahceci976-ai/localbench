"""Deterministic, synthetic example datasets for the native tools (no database content).

* ``helix_a``  idealised 30-residue alpha-helix backbone (N, CA, C, O), chain A
* ``helix_b``  the same helix moved by a rigid transform, 0.15 A Gaussian noise, and the last six residues
               displaced 3-6 A (a "flexible terminus": outliers for the rejection loop)
* ``dimer``    two-chain file: chain B is a rigid, noisy copy of chain A (superpose B onto A)
* ``alignment`` a small protein alignment with conserved, property-conserved, variable and gapped columns

The helix uses textbook cylindrical parameters (3.6 residues/turn, 1.5 A rise) only to look protein-like;
it is not a refined structure. Regenerate with ``python -m localbench.native.examples_data <dir>``.
"""
from __future__ import annotations

import base64
import functools
import math
import pathlib
import random
import struct
import sys

SEQ = "AEELLKKAEELLKRAEELLKKAEELAKRLG"   # 30 residues
THREE = {"A": "ALA", "E": "GLU", "L": "LEU", "K": "LYS", "R": "ARG", "G": "GLY"}
# (radius A, phase deg, z offset A) per backbone atom, relative to the CA of the same residue
HELIX = {"N": (1.55, -28.0, -0.84), "CA": (2.30, 0.0, 0.0), "C": (1.61, 28.0, 0.73), "O": (1.76, 41.0, 2.00)}


def _rot(axis, ang):
    n = math.sqrt(sum(x * x for x in axis))
    x, y, z = (a / n for a in axis)
    c, s = math.cos(ang), math.sin(ang)
    C = 1 - c
    return [[c+x*x*C, x*y*C-z*s, x*z*C+y*s], [y*x*C+z*s, c+y*y*C, y*z*C-x*s], [z*x*C-y*s, z*y*C+x*s, c+z*z*C]]


def _move(R, t, p):
    return tuple(sum(R[a][b] * p[b] for b in range(3)) + t[a] for a in range(3))


def helix_atoms(seq=SEQ):
    atoms = []
    for i, aa in enumerate(seq):
        for name, (r, ph, dz) in HELIX.items():
            a = math.radians(100.0 * i + ph)
            atoms.append((i + 1, THREE[aa], name, (r * math.cos(a), r * math.sin(a), 1.5 * i + dz)))
    return atoms


def pdb_text(chains: dict, title: str) -> str:
    lines = ["HEADER    DE NOVO PROTEIN                         06-DEC-26   XSYN",
             f"TITLE     {title}", "EXPDTA    THEORETICAL MODEL"]
    serial = 1
    for ch, atoms in chains.items():
        for resi, resn, name, (x, y, z) in atoms:
            lines.append(f"ATOM  {serial:5d}  {name:<3s} {resn} {ch}{resi:4d}    {x:8.3f}{y:8.3f}{z:8.3f}"
                         f"  1.00 20.00           {name[0]}")
            serial += 1
        lines.append(f"TER   {serial:5d}      {atoms[-1][1]} {ch}{atoms[-1][0]:4d}")
        serial += 1
    lines.append("END")
    return "\n".join(lines) + "\n"


def structure_examples() -> dict:
    rnd = random.Random(1206)
    base = helix_atoms()
    R, t = _rot((0.3, -0.5, 0.8), 0.9), (12.0, -4.0, 7.5)
    moved = []
    for resi, resn, name, p in base:
        q = [x + rnd.gauss(0, 0.15) for x in _move(R, t, p)]
        if resi > 24:                                   # flexible terminus
            shift = 0.5 * (resi - 24) + 3.0
            q = [q[0] + shift, q[1] - 0.5 * shift, q[2]]
        moved.append((resi, resn, name, tuple(q)))
    R2, t2 = _rot((1.0, 0.2, -0.4), 2.4), (-15.0, 6.0, 3.0)
    chain_b = [(resi, resn, name, tuple(x + rnd.gauss(0, 0.25) for x in _move(R2, t2, p)))
               for resi, resn, name, p in base[:80]]
    return {"helix_a": pdb_text({"A": base}, "SYNTHETIC IDEAL ALPHA-HELIX (NOT A REAL STRUCTURE)"),
            "helix_b": pdb_text({"A": moved}, "SYNTHETIC HELIX, MOVED, NOISY, DISPLACED TERMINUS (NOT REAL)"),
            "dimer": pdb_text({"A": base[:80], "B": chain_b}, "SYNTHETIC TWO-CHAIN MODEL (NOT A REAL STRUCTURE)")}


ALIGNMENT = """>seq1 synthetic
MKVLAAGIDEHW-LPS
>seq2 synthetic
MKILASGLDERW-LPT
>seq3 synthetic
MRVIAAGVEEKWALPS
>seq4 synthetic
MKVLGAGIDEHF--PA
>seq5 synthetic
MKLLAAGIDQHW-LPS
"""


PLASMID_NAME = "sentetik-ornek-plazmit"
PLASMID_LENGTH = 3000
# (position 1-based, site) planted so a digest has something to show; the rest of the sequence is pseudo-random
PLASMID_SITES = [(401, "GAATTC"), (1201, "GGATCC"), (1601, "GAATTC"), (2101, "AAGCTT"), (2601, "CTGCAG")]


def plasmid_sequence() -> str:
    """Deterministic synthetic plasmid sequence (same Lehmer generator as the map view's drawing example).

    Pseudo-random bases with a few planted restriction sites. It is an example for drawing and digesting,
    not a real plasmid and not a biological claim."""
    x, out = 20261222, []
    while len(out) < PLASMID_LENGTH:
        x = (x * 48271) % 2147483647
        out.append("ACGT"[x % 4])
    for pos, site in PLASMID_SITES:
        out[pos - 1: pos - 1 + len(site)] = list(site)
    return "".join(out)


# --- cloning example (native.ligation) ------------------------------------------------------------------
# The digest example above is deliberately a "messy" plasmid: its pseudo-random body carries extra sites.
# A cloning example needs the opposite, a vector that each example enzyme cuts at most where it was planted,
# so the body here is generated with a rejection rule: a base that would complete one of the recognition
# sites below (or its reverse complement) is replaced by the next base. The result is still deterministic.
CLEAN_ENZYMES = ("EcoRI", "HindIII", "BamHI", "BglII", "PstI", "SalI", "XhoI", "XbaI", "NheI", "SpeI", "AvrII",
                 "KpnI", "NotI", "EcoRV", "SmaI", "SacI", "SphI", "NcoI", "NdeI", "ClaI", "MfeI", "BclI",
                 "ApaI", "BsaI", "BsmBI")
INSERT_NAME = "sentetik-ornek-insert"
INSERT_LENGTH = 720
INSERT_SITES = ((11, "GAATTC"), (701, "AAGCTT"))        # 1-based; leaves a 690 bp insert after the digest
VECTOR_NAME = "sentetik-ornek-vektor"
VECTOR_LENGTH = 2400
VECTOR_MCS = 1201                                       # 1-based start of GAATTC ... 60 bp linker ... AAGCTT


def _forbidden_sites() -> tuple:
    from . import restriction as rx
    out = set()
    for name in CLEAN_ENZYMES:
        e = rx.ENZYMES.get(name)
        if e and set(e["site"]) <= set("ACGT"):         # unambiguous sites only; IUPAC codes are checked in tests
            out.add(e["site"])
            out.add(rx.revcomp(e["site"]))
    return tuple(sorted(out))


def _clean_body(length: int, seed: int) -> str:
    """Deterministic pseudo-random DNA that contains none of ``_forbidden_sites()``."""
    forbidden = _forbidden_sites()
    longest = max(len(f) for f in forbidden)
    x, out = seed, []
    while len(out) < length:
        x = (x * 48271) % 2147483647
        for k in range(4):
            tail = "".join(out[-(longest - 1):]) + "ACGT"[(x + k) % 4]
            if not any(tail.endswith(f) for f in forbidden):
                out.append(tail[-1])
                break
        else:                                            # pragma: no cover - four bases cannot all be forbidden
            raise RuntimeError("no allowed base at this position")
    return "".join(out)


def _only_intended_sites(build, seeds, circular: bool, intended=("EcoRI", "HindIII")) -> str:
    """First assembly whose only recognition sites are the intended ones, counted the way the tool will count.

    ``_clean_body`` keeps one block clean, but a site can still appear where two blocks meet, where a site is
    written over the body, or - on a circular molecule - across the origin. The sequence is therefore rebuilt
    with the next seed until a full circular (or linear) scan over every enzyme in ``CLEAN_ENZYMES`` finds
    exactly the intended sites and nothing else."""
    from . import restriction as rx
    want = {name: (1 if name in intended else 0) for name in CLEAN_ENZYMES}
    for seed in seeds:
        seq = build(seed)
        if {name: len(rx.find_sites(seq, name, circular)) for name in CLEAN_ENZYMES} == want:
            return seq
    raise RuntimeError("no clean example sequence in the seed range")   # pragma: no cover - 100 seeds suffice


@functools.lru_cache(maxsize=1)
def insert_sequence() -> str:
    """Deterministic synthetic insert: clean body with one EcoRI site near the 5' end and one HindIII near the 3'.

    An example for the cloning planner, not a real gene and not a biological claim."""
    def build(seed: int) -> str:
        out = list(_clean_body(INSERT_LENGTH, seed))
        for pos, site in INSERT_SITES:
            out[pos - 1: pos - 1 + len(site)] = list(site)
        return "".join(out)
    return _only_intended_sites(build, range(20261223, 20261323), circular=False)


@functools.lru_cache(maxsize=1)
def cloning_vector_sequence() -> str:
    """Deterministic synthetic cloning vector: one EcoRI and one HindIII site with a 60 bp stuffer between them.

    A double digest therefore leaves one 2334 bp backbone (HindIII ... EcoRI) and one 66 bp stuffer, which is
    the textbook directional-cloning case. Synthetic data: no origin, no resistance marker, no real vector."""
    a = _clean_body(VECTOR_MCS - 1, 20261224)
    linker = _clean_body(60, 20261225)
    tail = VECTOR_LENGTH - (VECTOR_MCS - 1) - 72

    def build(seed: int) -> str:
        return a + "GAATTC" + linker + "AAGCTT" + _clean_body(tail, seed)
    return _only_intended_sites(build, range(20261226, 20261326), circular=True)


def insert_fasta() -> str:
    seq = insert_sequence()
    lines = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return f">{INSERT_NAME} sentetik örnek ({INSERT_LENGTH} bp, doğrusal, EcoRI + HindIII uçlu)\n{lines}\n"


def cloning_vector_fasta() -> str:
    seq = cloning_vector_sequence()
    lines = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return (f">{VECTOR_NAME} sentetik örnek ({len(seq)} bp, dairesel, tek EcoRI + tek HindIII)\n{lines}\n")


_ORF_DEMO = pathlib.Path(__file__).resolve().parents[3] / "examples" / "dna" / "01_demo_orf_yapay.fasta"


_PRIMER_DEMO = (("ornek_fwd", "GATCGATCGATGCATGCAGC"), ("ornek_rev", "TATCGCGCTCTCGATATCGC"))


def primer_demo_fasta() -> str:
    """Two synthetic 20-mer primers (yapay veri; not a validated PCR assay). Tm near 54.3 C at 50 mM Na+."""
    return "".join(f">{name}\n{seq}\n" for name, seq in _PRIMER_DEMO)


# Deliberately problematic synthetic pair for native.primerqc. Each defect is planted on purpose:
#   * ornek_qc_fwd carries a 5 bp GC stem (GGCGC / GCGCC) around a TTTT tetraloop -> a flagged hairpin;
#   * its 3' end CTGCAGC is the reverse complement of ornek_qc_rev's 3' end GCTGCAG -> a flagged 3'-end
#     cross-dimer, the kind that gives a primer-dimer band instead of a product;
#   * the 3' GC clamp of the forward primer (4 of the last 5 bases) and the Tm gap between the two primers
#     are outside the advisory bands as well.
# Synthetic data: no template, no gene, not a validated PCR assay.
_PRIMERQC_DEMO = (("ornek_qc_fwd", "GGCGCTTTTGCGCCATTATCTGCAGC"),
                  ("ornek_qc_rev", "ACGTTAGCATAAGCTGCAG"))


def primerqc_demo_fasta() -> str:
    """Synthetic primer pair with a planted hairpin and a planted 3'-end cross-dimer (yapay veri)."""
    return "".join(f">{name}\n{seq}\n" for name, seq in _PRIMERQC_DEMO)


# Synthetic 210 nt CDS (69 aa + stop) with rare E. coli codons (AGA/AGG/CTA/ATA/CCC),
# EcoRI (GAATTC), BamHI (GGATCC), HindIII (AAGCTT), BsaI (GGTCTC) and a 9xA homopolymer.
_CODON_DEMO_SEQ = (
    "ATG" "AGA" "CTA" "ATA" "CCC" "GGG" "AAT" "TCC" "CTA" "AGG"
    "ATA" "ACA" "GGA" "TCC" "AGA" "CTA" "GTC" "CTA" "CCC" "AAA"
    "AAA" "AAA" "GCT" "TCT" "AGA" "ATA" "CTA" "GGT" "CTC" "AGA"
    "AGG" "CTA" "ATA" "CCC" "ACA" "GGA" "TCA" "AGA" "CTA" "ATA"
    "CCC" "GGA" "AGA" "AGG" "CTA" "ATA" "TCC" "ACA" "GGA" "CTA"
    "ATA" "AGA" "CCC" "ACA" "GGA" "CTA" "ATA" "AGG" "TCC" "CCC"
    "AGA" "CTA" "ATA" "GGA" "ACA" "CTA" "AGA" "CCC" "ATA" "TAG"
)


def codon_demo_fasta() -> str:
    """Synthetic 210 nt CDS with rare E. coli codons, EcoRI/BamHI/HindIII/BsaI sites and 9xA run (yapay veri)."""
    lines = "\n".join(_CODON_DEMO_SEQ[i: i + 70] for i in range(0, len(_CODON_DEMO_SEQ), 70))
    return f">ornek_cds_210nt sentetik CDS (yapay veri; EcoRI/BamHI/HindIII/BsaI + nadir kodonlar)\n{lines}\n" 


# Synthetic 297 nt CDS (98 aa + stop) for native.mutagenesis: GC 50.8 %, no stop codon inside the frame, no
# 5-base homopolymer, and codon 42 is AAG (lysine) so the demo can make the textbook K42A alanine substitution
# (c.124_126delAAGinsGCA) with GC-balanced flanks on both sides. Built once with a seeded generator over the
# sense codons and then frozen here; it is not a real gene and encodes no known protein (yapay veri).
_MUTAGENESIS_DEMO_SEQ = (
    "ATGCACTCGGAGGAAAAGCAGATGTGGGAGACGCGACTGAGTTGCACTGTTTGCACAGCA"
    "TTCGATAACACAAGGTGGTGCCAAGTTCTGACTTTCATGGAACTGCCAGTTCCTGAGCTA"
    "CGAAAGTGCACCCTTGCTCTGCAGTGGCTAGTTTCAAGGGAGCGTGTAGATTGCGGAGAC"
    "GAGCACGAAATCACATACATCCATATGCGAACTGACATCACCCCACCTGACCGTGATGAA"
    "TGGTGTGTTAACGAAGCTCCACGTCTTAGGACCTGCCTGCTTGTATCGCACAGGTAA"
)
MUTAGENESIS_DEMO_NAME = "ornek_mut_cds_297nt"
MUTAGENESIS_DEMO_CODON = 42          # AAG (Lys); the demo replaces it with GCA (Ala)
MUTAGENESIS_DEMO_POSITION = 124      # 1-based first base of that codon


def mutagenesis_demo_fasta() -> str:
    """Synthetic 297 nt CDS whose codon 42 is AAG, for the K42A mutagenesis demo (yapay veri)."""
    lines = "\n".join(_MUTAGENESIS_DEMO_SEQ[i: i + 70] for i in range(0, len(_MUTAGENESIS_DEMO_SEQ), 70))
    return (f">{MUTAGENESIS_DEMO_NAME} sentetik CDS (yapay veri; kodon {MUTAGENESIS_DEMO_CODON} = AAG)\n"
            f"{lines}\n")


# --- synthetic Sanger trace (native.sanger) -------------------------------------------------------------
# A real instrument file cannot ship as an example: the two .ab1 files in tests/data/abi come from the
# Biopython test suite (they stay there, for the oracle), and a 222 kB vendor file does not belong in an
# example payload anyway. So the demo trace is *written* here: a valid ABIF v1.01 file whose base calls,
# qualities, peak positions and four colour channels are generated from a seeded RNG. It is deterministic,
# it is not real data, and localbench.abif reads it with the same code path as a vendor file (yapay veri).
SANGER_DEMO_NAME = "ornek_sanger_okuma"
SANGER_REFERENCE_NAME = "ornek_sanger_referans"
SANGER_DEMO_SEED = 20261225
SANGER_REFERENCE_LENGTH = 520        # nt of synthetic "plasmid region" the read is compared against
SANGER_READ_START = 60               # 0-based offset of the read inside that reference
SANGER_READ_LENGTH = 410             # good bases copied from the reference
SANGER_LEADER_NT = 22                # noisy 5' lead-in the quality trim must remove
SANGER_TAIL_NT = 30                  # decayed 3' tail the quality trim must remove
SANGER_VARIANT_OFFSET = 180          # 0-based position inside the copied window that carries the change
SANGER_MIXED_OFFSET = 265            # 0-based position that gets a 40 % secondary peak (no call change)
SANGER_PEAK_SPACING = 12             # data points between two called bases
SANGER_PEAK_WIDTH = 3.1              # Gaussian sigma of one peak, in data points


def _abif_items(sequence: str, qualities: list, peaks: list, channels: dict, order: str) -> list:
    """The directory items of the demo file: (name, number, element type, element size, count, payload)."""
    def shorts(vals):
        return struct.pack(f">{len(vals)}h", *vals)

    def pstring(s):
        b = s.encode("latin-1")[:255]
        return bytes([len(b)]) + b

    items = [("PBAS", 1, 2, 1, len(sequence), sequence.encode("latin-1")),
             ("PBAS", 2, 2, 1, len(sequence), sequence.encode("latin-1")),
             ("PCON", 1, 2, 1, len(qualities), bytes(qualities)),
             ("PCON", 2, 2, 1, len(qualities), bytes(qualities)),
             ("PLOC", 1, 4, 2, len(peaks), shorts(peaks)),
             ("PLOC", 2, 4, 2, len(peaks), shorts(peaks)),
             ("FWO_", 1, 2, 1, 4, order.encode("ascii"))]
    for i, base in enumerate(order):                     # DATA9-12: the analysed channels, in FWO_1 order
        items.append(("DATA", 9 + i, 4, 2, len(channels[base]), shorts(channels[base])))
    items += [("SMPL", 1, 18, 1, 0, pstring(SANGER_DEMO_NAME)),
              ("MODL", 1, 2, 1, 4, b"SYNT"),
              ("MCHN", 1, 18, 1, 0, pstring("LocalBench ornek ureteci")),
              ("DySN", 1, 18, 1, 0, pstring("Sentetik (yapay veri)")),
              ("CMNT", 1, 18, 1, 0, pstring("sentetik iz: gercek cihaz verisi degildir")),
              ("SVER", 1, 18, 1, 0, pstring("localbench.native.examples_data")),
              ("LANE", 1, 4, 2, 1, struct.pack(">h", 1)),
              ("TUBE", 1, 18, 1, 0, pstring("A01")),
              ("RUND", 1, 10, 4, 1, struct.pack(">hBB", 2026, 12, 25)),
              ("RUNT", 1, 11, 4, 1, struct.pack(">4B", 9, 30, 0, 0))]
    # a pString's element count includes its own length byte, so it is filled in from the payload
    return [(n, num, t, es, (len(p) if t == 18 else c), p) for (n, num, t, es, c, p) in items]


def _abif_bytes(items: list) -> bytes:
    """Pack directory items into an ABIF v1.01 file (128-byte header, payloads, then the directory)."""
    header = 128
    body, entries = bytearray(), []
    for name, number, etype, esize, count, payload in items:
        if len(payload) <= 4:                            # four bytes or fewer live in the dataoffset field
            off = int.from_bytes(payload.ljust(4, b"\x00"), "big")
        else:
            off = header + len(body)
            body += payload
            if len(body) % 2:
                body += b"\x00"                          # keep the next payload 2-byte aligned
        entries.append((name, number, etype, esize, count, len(payload), off))
    out = bytearray(b"ABIF" + struct.pack(">H", 101))
    out += struct.pack(">4sIHHIIIi", b"tdir", 1, 1023, 28, len(entries), 28 * len(entries),
                       header + len(body), 0)
    out += b"\x00" * (header - len(out))
    out += body
    for name, number, etype, esize, count, size, off in entries:
        out += struct.pack(">4sIHHIIIi", name.encode("ascii"), number, etype, esize, count, size, off, 0)
    return bytes(out)


@functools.lru_cache(maxsize=1)
def sanger_reference_sequence() -> str:
    """Synthetic 520 nt reference region the demo read is aligned to (yapay veri)."""
    rng = random.Random(SANGER_DEMO_SEED)
    return "".join(rng.choice("ACGT") for _ in range(SANGER_REFERENCE_LENGTH))


def sanger_reference_fasta() -> str:
    seq = sanger_reference_sequence()
    lines = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return (f">{SANGER_REFERENCE_NAME} sentetik referans bolgesi "
            f"({SANGER_REFERENCE_LENGTH} nt, yapay veri)\n{lines}\n")


@functools.lru_cache(maxsize=1)
def sanger_demo_trace() -> bytes:
    """A deterministic, synthetic ABIF (.ab1) file: 462 calls, one planted substitution, decayed ends.

    The read covers reference bases 61-470 (1-based). Base ``SANGER_VARIANT_OFFSET`` inside that window is
    swapped for another base, so a reference comparison reports exactly one high-quality substitution;
    ``SANGER_MIXED_OFFSET`` keeps its call but gets a 40 % secondary peak, so the panel has something to show
    in the mixed-base list. The 5' lead-in and the 3' tail are random bases at low quality, which is what the
    Mott trim is there to remove (yapay veri).
    """
    rng = random.Random(SANGER_DEMO_SEED + 1)
    ref = sanger_reference_sequence()
    window = list(ref[SANGER_READ_START: SANGER_READ_START + SANGER_READ_LENGTH])
    window[SANGER_VARIANT_OFFSET] = {"A": "T", "T": "A", "C": "G", "G": "C"}[window[SANGER_VARIANT_OFFSET]]

    leader = [rng.choice("ACGT") for _ in range(SANGER_LEADER_NT)]
    tail = [rng.choice("ACGTN") for _ in range(SANGER_TAIL_NT)]
    sequence = "".join(leader + window + tail)

    qualities = []
    for i in range(len(sequence)):
        if i < SANGER_LEADER_NT:                                     # lead-in: unusable
            q = 4 + rng.randrange(0, 9)
        elif i < SANGER_LEADER_NT + 12:                              # quality climbs over ~12 bases
            q = 14 + 3 * (i - SANGER_LEADER_NT) + rng.randrange(0, 4)
        elif i < SANGER_LEADER_NT + SANGER_READ_LENGTH - 60:         # plateau
            q = 48 + rng.randrange(0, 8)
        elif i < SANGER_LEADER_NT + SANGER_READ_LENGTH:              # the usual slow 3' decay
            left = SANGER_LEADER_NT + SANGER_READ_LENGTH - i
            q = max(18, 16 + left // 2 + rng.randrange(0, 5))
        else:                                                        # tail: below the trim threshold
            q = 2 + rng.randrange(0, 9)
        qualities.append(max(0, min(62, q)))

    peaks = [50 + SANGER_PEAK_SPACING * i for i in range(len(sequence))]
    points = peaks[-1] + 60
    order = "GATC"
    channels = {b: [40 + rng.randrange(0, 25) for _ in range(points)] for b in order}   # baseline noise
    half = int(4 * SANGER_PEAK_WIDTH) + 1
    for i, (base, q, centre) in enumerate(zip(sequence, qualities, peaks)):
        height = 320 + 26 * min(q, 55) + rng.randrange(0, 90)        # tall where the call is confident
        calls = [(base, height)] if base in order else [(b, height // 4) for b in order]
        if i == SANGER_LEADER_NT + SANGER_MIXED_OFFSET:              # planted secondary peak, call unchanged
            other = order[(order.index(base) + 2) % 4] if base in order else "A"
            calls = [(base, height), (other, int(height * 0.40))]
        for b, h in calls:
            for d in range(-half, half + 1):
                p = centre + d
                if 0 <= p < points:
                    channels[b][p] += int(h * math.exp(-0.5 * (d / SANGER_PEAK_WIDTH) ** 2))
    for b in order:
        channels[b] = [min(32000, v) for v in channels[b]]           # int16, as the instrument writes it
    return _abif_bytes(_abif_items(sequence, qualities, peaks, channels, order))


def sanger_demo_trace_base64() -> str:
    """The demo trace as the ``data:`` text the panel posts (a job's inputs are stored as text)."""
    return "data:chemical/seq-na-abi;base64," + base64.b64encode(sanger_demo_trace()).decode("ascii")


def orf_demo_fasta() -> str:
    """The synthetic demo ORF sequence (285 nt, one 94 aa ORF in frame +1; not biological data)."""
    return _ORF_DEMO.read_text(encoding="utf-8")


def plasmid_fasta() -> str:
    seq = plasmid_sequence()
    lines = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return f">{PLASMID_NAME} sentetik örnek ({PLASMID_LENGTH} bp, dairesel)\n{lines}\n"


# --- in-silico PCR (native.pcr) -------------------------------------------------------------------------
# The template is the cloning vector above, so the PCR demo, the ligation demo and the Gibson demo all talk
# about the same synthetic molecule. The plain pair sits inside the clean body; the tailed pair adds an
# EcoRI and a HindIII site in the 5' tails, which is the textbook "amplify, then cut and ligate" route.
PCR_TEMPLATE_NAME = VECTOR_NAME
# The window was picked by scanning the clean body downstream of the MCS (so the tails below add the only
# EcoRI/HindIII sites) for the pair of 20-mers whose Tm difference is smallest: both footprints are 58.7 C.
PCR_FWD_START = 1459        # 1-based
PCR_REV_END = 1771          # 1-based, inclusive; the untailed amplicon is 313 bp
PCR_FOOTPRINT = 20
PCR_FWD_TAIL = "AAGAATTC"   # EcoRI, with a 2 nt clamp so the enzyme can cut near the end
PCR_REV_TAIL = "AAAAGCTT"   # HindIII


def _pcr_footprints() -> tuple:
    from . import restriction as rx
    t = cloning_vector_sequence()
    fwd = t[PCR_FWD_START - 1: PCR_FWD_START - 1 + PCR_FOOTPRINT]
    rev = rx.revcomp(t[PCR_REV_END - PCR_FOOTPRINT: PCR_REV_END])
    return fwd, rev


def pcr_template_fasta() -> str:
    """The synthetic cloning vector as a PCR template (yapay veri; circular)."""
    return cloning_vector_fasta()


def pcr_primers_fasta() -> str:
    """Two 20 nt primers that amplify a 313 bp window of the synthetic vector (yapay veri)."""
    fwd, rev = _pcr_footprints()
    return f">ornek_pcr_fwd\n{fwd}\n>ornek_pcr_rev\n{rev}\n"


def pcr_tailed_primers_fasta() -> str:
    """The same pair with EcoRI / HindIII 5' tails: the amplicon is 329 bp and carries both sites (yapay veri)."""
    fwd, rev = _pcr_footprints()
    return f">ornek_pcr_fwd_EcoRI\n{PCR_FWD_TAIL}{fwd}\n>ornek_pcr_rev_HindIII\n{PCR_REV_TAIL}{rev}\n"


# --- multi-fragment assembly (native.assembly) ----------------------------------------------------------
# Gibson: three fragments whose ends are shared 25 bp arms, so the circle is unique. The arms are generated
# with the same clean-body rule as the cloning example, so no example enzyme cuts them and no arm repeats.
GIBSON_ARM_NT = 25
GIBSON_BODIES = ((300, 20261230), (260, 20261231), (220, 20261232))
GIBSON_ARM_SEEDS = (20261240, 20261241, 20261242)

# Golden Gate: BsaI parts in the MoClo convention. Each input is linear and carries the site at both ends
# pointing inwards, so the digest leaves exactly one part per input (GGTCTC-N-NNNN: the 4 nt after the
# spacer is the overhang). Overhangs CGCT -> GGAG -> AATG -> CGCT close one circle and only one.
GG_ENZYME = "BsaI"
GG_OVERHANGS = ("CGCT", "GGAG", "AATG")     # backbone->insert1, insert1->insert2, insert2->backbone
GG_BODIES = ((1200, 20261250), (420, 20261251), (360, 20261252))
GG_PAD = "ACGTACGTAC"                        # a clamp so BsaI has flanking DNA to bind at each end
GG_NAMES = ("ornek_gg_omurga", "ornek_gg_parca1", "ornek_gg_parca2")


@functools.lru_cache(maxsize=1)
def gibson_fragments() -> tuple:
    """Three linear fragments sharing 25 bp terminal homology arms (yapay veri)."""
    arms = [_clean_body(GIBSON_ARM_NT, s) for s in GIBSON_ARM_SEEDS]
    bodies = [_clean_body(n, s) for n, s in GIBSON_BODIES]
    out = []
    for i in range(3):
        out.append((f"ornek_gibson_f{i + 1}", arms[i - 1] + bodies[i] + arms[i]))
    return tuple(out)


def gibson_fragments_fasta() -> str:
    lines = []
    for name, seq in gibson_fragments():
        body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
        lines.append(f">{name} sentetik ({len(seq)} bp, 25 bp homoloji kollu)\n{body}\n")
    return "".join(lines)


@functools.lru_cache(maxsize=1)
def goldengate_fragments() -> tuple:
    """Backbone + two parts, each linear with inward BsaI sites (yapay veri)."""
    bodies = [_clean_body(n, s) for n, s in GG_BODIES]
    out = []
    for i in range(3):
        left, right = GG_OVERHANGS[i], GG_OVERHANGS[(i + 1) % 3]
        out.append((GG_NAMES[i], GG_PAD + "GGTCTCA" + left + bodies[i] + right + "TGAGACC" + GG_PAD))
    return tuple(out)


def goldengate_fragments_fasta() -> str:
    lines = []
    for name, seq in goldengate_fragments():
        body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
        lines.append(f">{name} sentetik ({len(seq)} bp, iki ucu BsaI)\n{body}\n")
    return "".join(lines)


# --- multiple sequence alignment (native.msa) -----------------------------------------------------------
# Two example sets, both generated from one ancestor by a fixed mutation process, so the guide tree has a
# known right answer: the closest pair must come out first and the most mutated sequence must join last.
# Rates are per residue and split 70 % substitution / 15 % deletion / 15 % insertion.
MSA_PROTEIN_ANCESTOR_AA = 150
MSA_PROTEIN_SEED = 20261260
MSA_PROTEIN_RATES = ((0.00, 1), (0.04, 2), (0.09, 3), (0.18, 4), (0.32, 5))     # (rate, seed) per sequence
MSA_PROTEIN_NAMES = ("ornek_msa_p1_ata", "ornek_msa_p2", "ornek_msa_p3", "ornek_msa_p4", "ornek_msa_p5_uzak")
MSA_DNA_ANCESTOR_NT = 240
MSA_DNA_SEED = 20261270
MSA_DNA_RATES = ((0.00, 11), (0.03, 12), (0.07, 13), (0.14, 14))
MSA_DNA_NAMES = ("ornek_msa_d1_ata", "ornek_msa_d2", "ornek_msa_d3", "ornek_msa_d4")
_MSA_AA = "ACDEFGHIKLMNPQRSTVWY"


def _msa_mutate(seq: str, rate: float, seed: int, alphabet: str) -> str:
    """One pass of substitutions, deletions and insertions at ``rate`` per residue (deterministic)."""
    rnd = random.Random(seed)
    out = []
    for c in seq:
        v = rnd.random()
        if v < rate * 0.70:
            out.append(rnd.choice(alphabet))            # substitution
        elif v < rate * 0.85:
            continue                                    # deletion
        elif v < rate:
            out.append(c)
            out.append(rnd.choice(alphabet))            # insertion after the residue
        else:
            out.append(c)
    return "".join(out)


@functools.lru_cache(maxsize=1)
def msa_protein_family() -> tuple:
    """Five synthetic protein sequences: one ancestor and four increasingly mutated descendants."""
    rnd = random.Random(MSA_PROTEIN_SEED)
    ancestor = "M" + "".join(rnd.choice(_MSA_AA) for _ in range(MSA_PROTEIN_ANCESTOR_AA - 1))
    return tuple((MSA_PROTEIN_NAMES[i], _msa_mutate(ancestor, rate, seed, _MSA_AA))
                 for i, (rate, seed) in enumerate(MSA_PROTEIN_RATES))


@functools.lru_cache(maxsize=1)
def msa_dna_family() -> tuple:
    """Four synthetic nucleotide sequences from one ancestor (same process, nucleotide alphabet)."""
    rnd = random.Random(MSA_DNA_SEED)
    ancestor = "".join(rnd.choice("ACGT") for _ in range(MSA_DNA_ANCESTOR_NT))
    return tuple((MSA_DNA_NAMES[i], _msa_mutate(ancestor, rate, seed, "ACGT"))
                 for i, (rate, seed) in enumerate(MSA_DNA_RATES))


def _msa_fasta(records: tuple, unit: str) -> str:
    lines = []
    for name, seq in records:
        body = "\n".join(seq[i: i + 60] for i in range(0, len(seq), 60))
        lines.append(f">{name} sentetik ({len(seq)} {unit})\n{body}\n")
    return "".join(lines)


def msa_protein_fasta() -> str:
    return _msa_fasta(msa_protein_family(), "aa")


def msa_dna_fasta() -> str:
    return _msa_fasta(msa_dna_family(), "nt")


# ---------------------------------------------------------------------- local BLAST search examples
# A small synthetic "library" plus queries with known answers, so a BLAST run can be judged without any
# reference database: one query is an exact slice of a library member, one is the reverse complement of a
# slice (the hit must come out on the minus strand), one is a 22 nt primer-length piece (only the
# blastn-short task can seed it) and one is unrelated noise (no hit is the right answer).
BLAST_SEED = 20261280
BLAST_LIB_LENGTHS = (("ornek_blast_omurga", 1800), ("ornek_blast_kaset", 900), ("ornek_blast_ilgisiz", 600))
BLAST_EXACT = (0, 400, 700)          # (library index, start, end) of the plus-strand query
BLAST_RCOMP = (1, 120, 420)          # the minus-strand query
BLAST_SHORT = (1, 500, 522)          # the primer-length query
BLAST_NOISE_NT = 300


def _blast_rcomp(seq: str) -> str:
    return seq.translate(str.maketrans("ACGT", "TGCA"))[::-1]


@functools.lru_cache(maxsize=1)
def blast_library() -> tuple:
    """Three unrelated synthetic nucleotide sequences: the database a search is run against."""
    out = []
    for i, (name, length) in enumerate(BLAST_LIB_LENGTHS):
        rnd = random.Random(BLAST_SEED + i)
        out.append((name, "".join(rnd.choice("ACGT") for _ in range(length))))
    return tuple(out)


@functools.lru_cache(maxsize=1)
def blast_queries() -> tuple:
    """Four queries with a known expected answer against :func:`blast_library`."""
    lib = blast_library()
    i, a, b = BLAST_EXACT
    exact = lib[i][1][a:b]
    j, c, d = BLAST_RCOMP
    rcomp = _blast_rcomp(lib[j][1][c:d])
    k, e, f = BLAST_SHORT
    short = lib[k][1][e:f]
    rnd = random.Random(BLAST_SEED + 99)
    noise = "".join(rnd.choice("ACGT") for _ in range(BLAST_NOISE_NT))
    return (
        ("ornek_sorgu_tam", exact),              # exact slice of the backbone, plus strand
        ("ornek_sorgu_ters", rcomp),             # reverse complement of a cassette slice, minus strand
        ("ornek_sorgu_kisa", short),             # 22 nt: needs the blastn-short task
        ("ornek_sorgu_ilgisiz", noise),          # unrelated: the honest answer is "no hit"
    )


def blast_subject_fasta() -> str:
    return _msa_fasta(blast_library(), "nt")


def blast_query_fasta() -> str:
    return _msa_fasta(blast_queries(), "nt")


def blast_protein_subject_fasta() -> str:
    """The MSA protein family doubles as a small protein library (one ancestor, four descendants)."""
    return _msa_fasta(msa_protein_family(), "aa")


def blast_protein_query_fasta() -> str:
    """A 70-residue slice of the most mutated descendant: a real but imperfect protein match."""
    fam = msa_protein_family()
    seq = fam[-1][1][20:90]
    return _msa_fasta((("ornek_sorgu_protein", seq),), "aa")


# --------------------------------------------------------------------------- native.accession
# Synthetic database records for the accession desk. The accession numbers follow the published
# identifier rules so the classifier has something real to chew on; the sequences, the organism
# ("synthetic construct") and the entries themselves are made up. No database content is copied.
ACCESSION_PROTEIN = ("MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEKAVQVKVKALPDAQFEVVHSLAKWKRQ"
                     "TLGQHDFSAGEGLYTHMKALRPDEDRLSPLHSVYVDQWDWERVMGDGERQFSTLKSTVEAIWAGIKATEAAVSEEFGLA"
                     "PFLPDQIHFVHSQELLSRYPDLDAKGRERAIAKDLGAVFLVGIGGKLSDGHRHDVRAPDYDDWSTPSELGHAGLNGDIL"
                     "VWNPVLEDAFELSSMGIRVDADTLKHQLALTGDEDRLELEWHQALLRGEMPQTIGGGIGQSRLTMLLLQLPHIGQVQAG"
                     "VWPAAVRESVPSLL")
ACCESSION_NUCLEOTIDE = (
    "atgaaaacagcttatattgccaaacaacgccagatttcctttgtgaaatcgcattttagccgccagctggaagaacgtctgggc"
    "ctgattgaagtgcaggcgccgattctgagccgcgtgggcgatggcacccaggataacctgagcggcgcggaaaaagcggtgcag"
    "gtgaaagtgaaagcgctgccggatgcgcagtttgaagtggtgcatagcctggcgaaatggaaacgccagaccctgggccagcat"
    "gattttagcgcgggcgaaggcctgtatacccatatgaaagcgctgcgcccggatgaagatcgcctgagcccgctgcatagcgtg"
    "tatgtggatcagtgggattgggaacgcgtgatgggcgatggcgaacgccagtttagcaccctgaaaagcaccgtggaagcgatt"
    "tgggcgggcattaaagcgaccgaagcggcggtgagcgaagaatttggcctggcgccgtttctgccggatcagatt")
ACCESSION_UNIPROT_ID = "P99999"
ACCESSION_UNIPROT_SECONDARY = "Q99998"
ACCESSION_UNIPROT_NAME = "SYNTH_LOCBE"
ACCESSION_REFSEQ_ID = "NM_999999"
ACCESSION_REFSEQ_VERSION = "1"
ACCESSION_INSDC_ID = "XX999999"
ACCESSION_INSDC_VERSION = "2"
# average residue masses, only so the MW field of the SQ line is a plausible integer
_AA_MASS = {"A": 71, "C": 103, "D": 115, "E": 129, "F": 147, "G": 57, "H": 137, "I": 113, "K": 128,
            "L": 113, "M": 131, "N": 114, "P": 97, "Q": 128, "R": 156, "S": 87, "T": 101, "V": 99,
            "W": 186, "Y": 163}


def _wrap(seq: str, width: int) -> list:
    return [seq[i:i + width] for i in range(0, len(seq), width)]


def accession_uniprot_record() -> str:
    """A synthetic UniProtKB flat file, with a CRC64 that is genuinely the checksum of its sequence."""
    from . import accession as _acc                      # local import: avoids an import cycle
    seq = ACCESSION_PROTEIN
    crc = _acc.crc64(seq)
    mw = sum(_AA_MASS[c] for c in seq) + 18
    lines = [f"ID   {ACCESSION_UNIPROT_NAME:<23} Reviewed;{len(seq):>14} AA.",
             f"AC   {ACCESSION_UNIPROT_ID}; {ACCESSION_UNIPROT_SECONDARY};",
             "DT   06-DEC-2026, integrated into UniProtKB/Swiss-Prot.",
             "DT   06-DEC-2026, sequence version 3.",
             "DT   25-DEC-2026, entry version 7.",
             "DE   RecName: Full=Synthetic LocalBench test protein;",
             "DE            Short=SynTest;",
             "GN   Name=synA;",
             "OS   synthetic construct.",
             "OC   other sequences; artificial sequences.",
             "OX   NCBI_TaxID=32630;",
             "CC   -!- CAUTION: Synthetic example written for LocalBench. Not a real entry.",
             f"DR   EMBL; {ACCESSION_REFSEQ_ID}; XXX99999.1; -; mRNA.",
             "KW   Synthetic; Test.",
             f"FT   CHAIN           1..{len(seq)}",
             'FT                   /note="Synthetic LocalBench test protein"',
             f"SQ   SEQUENCE{len(seq):>5} AA; {mw:>6} MW; {crc} CRC64;"]
    for block in _wrap(seq, 60):
        lines.append("     " + " ".join(_wrap(block, 10)))
    lines.append("//")
    return "\n".join(lines) + "\n"


def accession_genbank_records() -> str:
    """Two synthetic GenBank records: one RefSeq-style mRNA, one INSDC-style circular plasmid."""
    seq = ACCESSION_NUCLEOTIDE
    out = []
    specs = ((ACCESSION_REFSEQ_ID, ACCESSION_REFSEQ_VERSION, "SYNA_mRNA",
              "Synthetic construct synthetic LocalBench test gene (synA), mRNA", "mRNA", "linear"),
             (ACCESSION_INSDC_ID, ACCESSION_INSDC_VERSION, "pSYNTEST",
              "Synthetic construct plasmid pSYNTEST, complete sequence", "DNA", "circular"))
    for acc, ver, name, definition, mol, topo in specs:
        # canonical GenBank LOCUS columns: name 13-28, length 30-40, 'bp' 42-43, molecule 48-53,
        # topology 56-63, division 65-67, date 69-79
        out += [f"LOCUS       {name:<16} {len(seq):>11} bp    {mol:<8}{topo:<9}SYN 06-DEC-2026",
                f"DEFINITION  {definition}.",
                f"ACCESSION   {acc}",
                f"VERSION     {acc}.{ver}",
                "KEYWORDS    synthetic; test.",
                "SOURCE      synthetic construct",
                "  ORGANISM  synthetic construct",
                "            other sequences; artificial sequences.",
                f"REFERENCE   1  (bases 1 to {len(seq)})",
                "  AUTHORS   LocalBench",
                "  TITLE     Synthetic example for the accession desk",
                "COMMENT     Generated example. Not a real database record.",
                "FEATURES             Location/Qualifiers",
                f"     source          1..{len(seq)}",
                '                     /organism="synthetic construct"',
                '                     /mol_type="other DNA"',
                f"     CDS             1..{len(seq) - len(seq) % 3}",
                '                     /gene="synA"',
                '                     /product="synthetic LocalBench test protein"',
                "ORIGIN"]
        for i in range(0, len(seq), 60):
            out.append(f"{i + 1:>9} " + " ".join(_wrap(seq[i:i + 60], 10)))
        out.append("//")
    return "\n".join(out) + "\n"


def accession_fasta_records() -> str:
    """The same two entries as FASTA, with a ``sp|`` prefixed header the desk has to strip."""
    out = [f">sp|{ACCESSION_UNIPROT_ID}|{ACCESSION_UNIPROT_NAME} Synthetic LocalBench test protein "
           f"OS=synthetic construct OX=32630"]
    out += _wrap(ACCESSION_PROTEIN, 60)
    out.append(f">{ACCESSION_REFSEQ_ID}.{ACCESSION_REFSEQ_VERSION} Synthetic construct synthetic "
               f"LocalBench test gene (synA), mRNA")
    out += _wrap(ACCESSION_NUCLEOTIDE.upper(), 60)
    return "\n".join(out) + "\n"


def write_examples(dst: pathlib.Path) -> list:
    dst.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in structure_examples().items():
        p = dst / f"{name}_synthetic.pdb"
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    p = dst / "alignment_synthetic.fasta"
    p.write_text(ALIGNMENT, encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "plasmid_synthetic.fasta"
    p.write_text(plasmid_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "insert_synthetic.fasta"
    p.write_text(insert_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "cloning_vector_synthetic.fasta"
    p.write_text(cloning_vector_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "msa_protein_family_synthetic.fasta"
    p.write_text(msa_protein_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "msa_dna_family_synthetic.fasta"
    p.write_text(msa_dna_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "blast_library_synthetic.fasta"
    p.write_text(blast_subject_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "blast_queries_synthetic.fasta"
    p.write_text(blast_query_fasta(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "accession_genbank_synthetic.gb"
    p.write_text(accession_genbank_records(), encoding="utf-8", newline="\n")
    written.append(p)
    p = dst / "accession_uniprot_synthetic.txt"
    p.write_text(accession_uniprot_record(), encoding="utf-8", newline="\n")
    written.append(p)
    return written


if __name__ == "__main__":
    for p in write_examples(pathlib.Path(sys.argv[1])):
        print(p)
