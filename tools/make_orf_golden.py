"""Regenerate references/golden/native/orf_biopython.json from Biopython's Seq.translate.

Usage: .venv\\Scripts\\python.exe tools\\make_orf_golden.py
The frozen cases let the test suite judge native.orf even where Biopython is not installed.

Two cases, deliberately. The short demo DNA carries a single ORF in frame +1; a forward-only golden cannot
tell a correct reverse-strand translation from a wrong one, so the second case is a synthetic plasmid whose
ORFs sit mostly on the minus strand. That gap is not hypothetical: the runtime cross-check translated every
ORF from the forward strand regardless of frame, and no frozen case exercised the minus strand, so the
defect survived while the suite stayed green.

Coordinates are 1-based on the forward strand for both strands (start <= end always holds), so a
minus-strand ORF is read from the reverse complement of its span. Biopython does the complementing as well
as the translation, which keeps the oracle independent of the engine's own complement table.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from Bio import __version__ as BIO_VERSION          # noqa: E402
from Bio.Seq import Seq                             # noqa: E402

from localbench.native import examples_data, orf           # noqa: E402

KEYS = ("id", "frame", "start", "end", "length_nt", "length_aa", "start_codon", "stop_codon")


def bare(fasta: str) -> str:
    return "".join(line.strip() for line in fasta.splitlines() if not line.startswith(">"))


def expected_orfs(fasta: str, params: dict) -> list:
    """Every ORF the engine reports, with the protein re-derived by Biopython on the right strand."""
    seq = bare(fasta)
    res = orf.TOOL.run(params, {"sequence": fasta})
    table = 11 if res["genetic_code"] == "11" else 1
    out = []
    for o in res["orfs"]:
        span = Seq(seq[o["start"] - 1: o["end"]])
        if o["strand"] == -1:
            span = span.reverse_complement()
        translation = str(span.translate(table=table))
        assert translation.endswith("*") and "*" not in translation[:-1], o["id"]
        out.append({k: o[k] for k in KEYS} | {"protein": "M" + translation[1:-1]})
    return out


def case(name: str, source: str, fasta: str, params: dict) -> dict:
    return {"name": name, "sequence": source, "sequence_sha256": hashlib.sha256(bare(fasta).encode()).hexdigest(),
            "params": params, "expected_orfs": expected_orfs(fasta, params)}


def main() -> None:
    demo = examples_data.orf_demo_fasta()
    biopython = str(Seq(bare(demo)).translate(table=1))
    assert biopython.endswith("*") and "*" not in biopython[:-1]

    plasmid = examples_data.plasmid_fasta()
    cases = [case("demo_orf", "examples/dna/01_demo_orf_yapay.fasta", demo, {"min_aa": 30, "genetic_code": "1"}),
             case("synthetic_plasmid", "localbench.native.examples_data.plasmid_fasta()", plasmid,
                  {"min_aa": 30, "genetic_code": "1"})]

    minus = [o for o in cases[1]["expected_orfs"] if o["frame"].startswith("-")]
    assert len(minus) >= 5, f"the second case must exercise the minus strand, got {len(minus)}"

    doc = {"schema": "localbench.orf-golden", "schema_version": "1.1.0",
           "oracle": f"Biopython {BIO_VERSION} Bio.Seq.Seq.translate(table=1), on the reverse complement "
                     f"(Bio.Seq.Seq.reverse_complement) for a minus-strand ORF",
           "note": "Two frozen cases. 1) Synthetic demo DNA (examples/dna/01_demo_orf_yapay.fasta); one ORF "
                   "in frame +1. 2) Deterministic synthetic plasmid (3000 bp, Lehmer generator in "
                   "localbench.native.examples_data); most of its ORFs are on the minus strand, so a strand error "
                   "in the oracle or in the engine cannot pass unnoticed. Initiator M, stop codon excluded. "
                   "Coordinates are 1-based on the forward strand for both strands.",
           "generated_by": "tools/make_orf_golden.py",
           "cases": cases}
    out = ROOT / "references" / "golden" / "native" / "orf_biopython.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(cases)} case, "
          f"{sum(len(c['expected_orfs']) for c in cases)} ORF, {len(minus)} of them minus-strand)")


if __name__ == "__main__":
    main()
