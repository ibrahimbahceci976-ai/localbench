"""Deterministic, synthetic example datasets for the native tools (no database content).

* ``helix_a``  idealised 30-residue alpha-helix backbone (N, CA, C, O), chain A
* ``helix_b``  the same helix moved by a rigid transform, 0.15 A Gaussian noise, and the last six residues
               displaced 3-6 A (a "flexible terminus": outliers for the rejection loop)
* ``dimer``    two-chain file: chain B is a rigid, noisy copy of chain A (superpose B onto A)
* ``alignment`` a small protein alignment with conserved, property-conserved, variable and gapped columns

The helix uses textbook cylindrical parameters (3.6 residues/turn, 1.5 A rise) only to look protein-like;
it is not a refined structure. Regenerate with ``python -m rea.native.examples_data <dir>``.
"""
from __future__ import annotations

import functools
import math
import pathlib
import random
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


def orf_demo_fasta() -> str:
    """The synthetic demo ORF sequence (285 nt, one 94 aa ORF in frame +1; not biological data)."""
    return _ORF_DEMO.read_text(encoding="utf-8")


def plasmid_fasta() -> str:
    seq = plasmid_sequence()
    lines = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return f">{PLASMID_NAME} sentetik örnek ({PLASMID_LENGTH} bp, dairesel)\n{lines}\n"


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
    return written


if __name__ == "__main__":
    for p in write_examples(pathlib.Path(sys.argv[1])):
        print(p)
