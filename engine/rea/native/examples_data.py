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


_ORF_DEMO = pathlib.Path(__file__).resolve().parents[3] / "examples" / "dna" / "01_demo_orf_yapay.fasta"


_PRIMER_DEMO = (("ornek_fwd", "GATCGATCGATGCATGCAGC"), ("ornek_rev", "TATCGCGCTCTCGATATCGC"))


def primer_demo_fasta() -> str:
    """Two synthetic 20-mer primers (yapay veri; not a validated PCR assay). Tm near 54.3 C at 50 mM Na+."""
    return "".join(f">{name}\n{seq}\n" for name, seq in _PRIMER_DEMO)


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
    return written


if __name__ == "__main__":
    for p in write_examples(pathlib.Path(sys.argv[1])):
        print(p)
