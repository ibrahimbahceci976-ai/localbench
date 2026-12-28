"""Minimal, strict sequence input handling (FASTA / raw) for the application engine."""
from __future__ import annotations

import re

PROTEIN = set("ACDEFGHIKLMNPQRSTVWYBZJXUO*")   # EMBOSS protein alphabet incl. B/Z/J/X ambiguity, U, O
NUCLEOTIDE = set("ACGTUNRYKMSWBDHV")


def _upper(s: str) -> str:
    """ASCII-only upper-casing: str.upper() maps Turkish dotless 'ı' to 'I', which would hide an invalid letter."""
    return re.sub(r"[a-z]+", lambda m: m.group(0).upper(), s)


def parse_fasta(text: str, max_records: int = 1000, max_residues: int = 2_000_000) -> list[tuple[str, str]]:
    # BOM and old-Mac CR line endings: normalise instead of merging lines (P0 audit 2026-12-06)
    text = (text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    records: list[tuple[str, str]] = []
    if not text.strip():
        raise ValueError("empty sequence input")
    if not text.lstrip().startswith(">"):
        seq = _upper(re.sub(r"[\s\d]", "", text))
        records = [("query", seq)]
    else:
        name, buf = None, []
        for line in text.splitlines():
            if line.startswith(">"):
                if name is not None:
                    records.append((name, "".join(buf)))
                name, buf = line[1:].strip() or f"seq{len(records) + 1}", []
            else:
                buf.append(_upper(re.sub(r"[\s\d]", "", line)))
        if name is not None:
            records.append((name, "".join(buf)))
    if len(records) > max_records:
        raise ValueError(f"too many sequences (> {max_records})")
    total = 0
    for name, seq in records:
        if not seq:
            raise ValueError(f"sequence '{name}' is empty")
        total += len(seq)
    if total > max_residues:
        raise ValueError(f"input too large (> {max_residues} residues)")
    return records


def looks_nucleotide(seq: str) -> bool:
    """Same rule as the browser (seqtools.js detectType): only IUPAC nucleotide letters and >= 90 % A/C/G/T/U/N.
    Applied from 20 residues on; shorter strings are ambiguous (e.g. 'GATTACA' is also a valid peptide)."""
    if len(seq) < 20 or not set(seq) <= NUCLEOTIDE:
        return False
    return sum(seq.count(c) for c in "ACGTUN") / len(seq) >= 0.9


def check_alphabet(records, seq_type: str) -> list[str]:
    """Return warnings; raise on characters that are invalid for the declared type."""
    warnings = []
    protein = seq_type in ("protein", "stopprotein")
    for name, seq in records:
        bad = set(seq) - (PROTEIN if protein else PROTEIN | NUCLEOTIDE)
        if bad:
            raise ValueError(f"sequence '{name}' contains invalid characters: {''.join(sorted(bad))}")
        if protein and looks_nucleotide(seq):
            warnings.append(f"sequence '{name}' looks like DNA/RNA but a protein is expected")
            continue
        if protein and "*" in seq.rstrip("*"):
            warnings.append(f"sequence '{name}' contains an internal stop '*'; EMBOSS counts it as a residue")
        amb = sum(seq.count(c) for c in "BZJX")
        if protein and amb:
            warnings.append(f"sequence '{name}' contains {amb} ambiguous residue(s) (B/Z/J/X); "
                            "values that depend on them are approximate")
    return warnings


def to_fasta(records) -> str:
    out = []
    for name, seq in records:
        out.append(f">{name}")
        out.extend(seq[i:i + 60] for i in range(0, len(seq), 60))
    return "\n".join(out) + "\n"
