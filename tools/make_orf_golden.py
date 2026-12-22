"""Regenerate references/golden/native/orf_biopython.json from Biopython's Seq.translate.

Usage: .venv\\Scripts\\python.exe tools\\make_orf_golden.py
The frozen case lets the test suite judge native.orf even where Biopython is not installed.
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

from rea.native import examples_data, orf           # noqa: E402


def main() -> None:
    fasta = examples_data.orf_demo_fasta()
    seq = "".join(line.strip() for line in fasta.splitlines() if not line.startswith(">"))
    res = orf.TOOL.run({"min_aa": 30, "genetic_code": "1"}, {"sequence": fasta})
    biopython = str(Seq(seq).translate(table=1))
    assert biopython.endswith("*") and "*" not in biopython[:-1]
    expected = []
    for o in res["orfs"]:
        nt = seq[o["start"] - 1: o["end"]]
        translation = str(Seq(nt).translate(table=11 if res["genetic_code"] == "11" else 1))
        protein = "M" + translation[1:-1]
        expected.append({k: o[k] for k in ("id", "frame", "start", "end", "length_nt", "length_aa",
                                           "start_codon", "stop_codon")} | {"protein": protein})
    doc = {"schema": "rea-lab.orf-golden", "schema_version": "1.0.0",
           "oracle": f"Biopython {BIO_VERSION} Bio.Seq.Seq.translate(table=1)",
           "note": "Synthetic demo DNA (examples/dna/01_demo_orf_yapay.fasta); one ORF in frame +1. "
                   "Initiator M, stop codon excluded.",
           "generated_by": "tools/make_orf_golden.py",
           "cases": [{"name": "demo_orf", "sequence": "examples/dna/01_demo_orf_yapay.fasta",
                      "sequence_sha256": hashlib.sha256(seq.encode()).hexdigest(),
                      "params": {"min_aa": 30, "genetic_code": "1"}, "expected_orfs": expected}]}
    out = ROOT / "references" / "golden" / "native" / "orf_biopython.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(expected)} ORF)")


if __name__ == "__main__":
    main()
