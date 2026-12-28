"""Freeze Bio.Restriction (Biopython) cut positions as a golden file for tests/test_native_restriction.py.

The golden file is the executed oracle, recorded once so the test suite keeps the comparison even where
Biopython is not installed. Re-run only when the enzyme table changes:

    .venv\\Scripts\\python.exe tools\\make_restriction_golden.py
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

import Bio  # noqa: E402
from Bio.Restriction import RestrictionBatch  # noqa: E402
from Bio.Seq import Seq  # noqa: E402

from localbench.native import restriction as rx  # noqa: E402

OUT = ROOT / "references" / "golden" / "native" / "restriction_biopython.json"
SEED = 20261222


def main() -> int:
    rng = random.Random(SEED)
    sequences: dict[str, str] = {}
    cases: list[dict] = []
    for name in sorted(rx.ENZYMES):
        site = rx.ENZYMES[name]["site"]
        L = len(site)
        enz = RestrictionBatch([name]).get(name)
        made = []
        # two random sequences with planted sites + one sequence with the site across the origin
        for i in range(2):
            n = 400
            seq = "".join(rng.choice("ACGT") for _ in range(n))
            for _ in range(3):
                p = rng.randrange(0, n - L)
                concrete = "".join(rng.choice(sorted(rx.IUPAC[c])) for c in site)
                seq = seq[:p] + concrete + seq[p + L:]
            made.append((f"{name}-r{i}", seq))
        concrete = "".join(rng.choice(sorted(rx.IUPAC[c])) for c in site)
        body = "".join(rng.choice("ACGT") for _ in range(200))
        shift = max(1, L // 2)
        head, tail = concrete[L - shift:], concrete[:L - shift]
        made.append((f"{name}-origin", head + body[len(head): 200 - len(tail)] + tail))
        for key, seq in made:
            sequences[key] = seq
            for circular in (False, True):
                cases.append({"enzyme": name, "sequence": key, "circular": circular,
                              "cuts": sorted(enz.search(Seq(seq), linear=not circular))})
    payload = {"schema": "localbench.restriction-golden", "schema_version": "1.0.0",
               "oracle": f"Biopython {Bio.__version__} Bio.Restriction",
               "generator": "tools/make_restriction_golden.py", "seed": SEED,
               "note": "Cut positions are 1-based positions of the base immediately 3' of the top-strand cut, "
                       "as returned by Bio.Restriction.search(). Sequences are random with planted sites.",
               "enzymes": sorted(rx.ENZYMES), "sequences": sequences, "cases": cases}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(cases)} cases, {len(sequences)} sequences, "
          f"{OUT.stat().st_size / 1024:.1f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
