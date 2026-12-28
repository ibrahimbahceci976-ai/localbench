"""Write engine/localbench/native/data/substitution_matrices.json from the NCBI matrices Biopython ships.

Why a generator and not a hand-typed table: the numbers are factual data published by NCBI (public domain,
produced by `matblas` from the BLOCKS database) and typing 24x24 integers three times by hand is how a
silent error gets into a scoring scheme. Biopython (BSD-3-Clause) is only the *carrier* here; nothing of
Biopython's code ends up in the package, and the data file records where every matrix came from, including
the header comments of the original NCBI file.

Run from the repository root with the project's own environment:

    .venv/Scripts/python.exe tools/make_substitution_matrices.py

Biopython is a development-time dependency of this script only; the engine reads the JSON.
"""
from __future__ import annotations

import json
import pathlib
import sys

WANTED = ("BLOSUM45", "BLOSUM62", "BLOSUM80")
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "engine" / "localbench" / "native" / "data" / "substitution_matrices.json"


def main() -> int:
    try:
        import Bio
        from Bio.Align import substitution_matrices as sm
    except ImportError:
        print("Biopython is required to regenerate the matrices (pip install biopython)", file=sys.stderr)
        return 2

    data_dir = pathlib.Path(Bio.__file__).parent / "Align" / "substitution_matrices" / "data"
    out: dict = {
        "schema": "localbench.substitution-matrices",
        "source": "NCBI substitution matrices (public domain), as distributed in the Biopython package",
        "note": "Factual data only. The matrices were produced by matblas from the BLOCKS database "
                "(Henikoff & Henikoff 1992); no Biopython code is included in LocalBench.",
        "biopython_version": Bio.__version__,
        "reference": "Henikoff S, Henikoff JG (1992) Amino acid substitution matrices from protein blocks. "
                     "PNAS 89(22):10915-10919. doi:10.1073/pnas.89.22.10915",
        "matrices": {},
    }
    for name in WANTED:
        m = sm.load(name)
        letters = str(m.alphabet)
        header = [ln.lstrip("# ").rstrip() for ln in
                  (data_dir / name).read_text(encoding="utf-8").splitlines() if ln.startswith("#")]
        scores = {}
        for a in letters:
            for b in letters:
                v = m[a, b]
                if float(v) != int(v):
                    raise SystemExit(f"{name}: non-integer score for {a}{b}")
                scores[a + b] = int(v)
        out["matrices"][name] = {"alphabet": letters, "header": header, "scores": scores}
        print(f"{name}: {len(letters)} letters, {len(scores)} pairs")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
