"""Regenerate references/golden/native/primer_biopython.json from Biopython Tm_NN (+ primer3 when present).

Usage: .venv\\Scripts\\python.exe tools\\make_primer_golden.py
The frozen cases let the test suite judge native.primer even where Biopython is not installed.
primer3-py values are recorded only as a secondary oracle under identical conditions; no primer3 code is used
by the tool.

Licence boundary (audit of 23 December 2026): this script `import`s primer3 (primer3-py, GPL-2.0-or-later) in its
own process, so it is a work combined with GPL-2 code -- like tools/plannotate_win.py, and unlike engine/ and
applications/, which never load it. What leaves this script is the generated JSON: data, not code. Keep it that
way; code that has to call primer3 belongs in a tools/ script, never in engine/. See THIRD_PARTY_NOTICES.md
("Awaiting a product decision") and tests/test_license_boundary.py.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from Bio import __version__ as BIO_VERSION          # noqa: E402
from Bio.SeqUtils import MeltingTemp as mt          # noqa: E402

from localbench.native import primer                       # noqa: E402

try:
    import primer3
    P3_VERSION = getattr(primer3, "__version__", "unknown")
except Exception:                                    # noqa: BLE001
    primer3 = None
    P3_VERSION = None

SEED = 20261223
DEFAULTS = {"na_mm": 50.0, "dnac1_nm": 25.0, "dnac2_nm": 25.0, "selfcomp": False, "max_tm_diff_c": 5.0}


def random_primer(rng: random.Random, length: int) -> str:
    gc = rng.uniform(0.35, 0.65)
    return "".join(rng.choice("GC") if rng.random() < gc else rng.choice("AT") for _ in range(length))


def main() -> None:
    rng = random.Random(SEED)
    fixed = [
        ("demo_fwd", "GATCGATCGATGCATGCAGC", {}),
        ("demo_rev", "TATCGCGCTCTCGATATCGC", {}),
        ("m13_forward_17", "GTAAAACGACGGCCAGT", {}),
        ("short_12mer", "ACGTACGTACGT", {}),
        ("all_at_20mer", "AAAAAAAAAAAAAAAAAAAA", {}),
        ("all_gc_20mer", "GGGGCCCCGGGGCCCCGGGG", {}),
        ("self_complementary", "GAATTCGAATTC", {"selfcomp": True}),
        ("high_salt_100mM", "GTAAAACGACGGCCAGT", {"na_mm": 100.0}),
        ("low_salt_10mM", "GTAAAACGACGGCCAGT", {"na_mm": 10.0}),
        ("high_concentration", "AGCGGATAACAATTTCACACAGGA", {"dnac1_nm": 250.0, "dnac2_nm": 250.0}),
        ("long_60mer", random_primer(rng, 60), {}),
        ("max_200mer", random_primer(rng, 200), {}),
    ]
    random_cases = []
    for i in range(24):
        seq = random_primer(rng, rng.randint(12, 35))
        random_cases.append((f"random_{i + 1:02d}", seq, {}))
    cases = []
    for name, seq, override in fixed + random_cases:
        p = dict(DEFAULTS)
        p.update(override)
        oracle_tm = float(mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=p["na_mm"], dnac1=p["dnac1_nm"],
                                   dnac2=p["dnac2_nm"], saltcorr=5, selfcomp=p["selfcomp"]))
        p3_tm = None
        if primer3 is not None and not p["selfcomp"] and p["na_mm"] > 0:
            try:
                p3_tm = float(primer3.calc_tm(seq, mv_conc=p["na_mm"], dv_conc=0, dntp_conc=0,
                                              dna_conc=p["dnac1_nm"] + p["dnac2_nm"]))
            except Exception:                        # noqa: BLE001
                p3_tm = None
        engine = primer.tm_nn(seq, na_mm=p["na_mm"], dnac1_nm=p["dnac1_nm"], dnac2_nm=p["dnac2_nm"],
                              selfcomp=p["selfcomp"], max_tm_diff_c=p["max_tm_diff_c"])
        cases.append({"name": name, "sequence": seq, "params": p, "oracle_tm_c": round(oracle_tm, 4),
                      "primer3_tm_c": None if p3_tm is None else round(p3_tm, 4),
                      "engine_tm_c": engine["tm_c"]})
    doc = {
        "schema": "localbench.primer-golden", "schema_version": "1.0.0",
        "oracle": f"Biopython {BIO_VERSION} Bio.SeqUtils.MeltingTemp.Tm_NN(DNA_NN3, saltcorr=5)",
        "oracle2": (f"primer3-py {P3_VERSION} primer3.calc_tm (tm_method='santalucia', "
                    "salt_corrections_method='santalucia'; mv_conc=na_mm, dv_conc=0, dntp_conc=0, "
                    "dna_conc=dnac1+dnac2)") if P3_VERSION else None,
        "note": "Synthetic primers only. DNA_NN3 is the Allawi & SantaLucia (1997) table; saltcorr=5 is the "
                "SantaLucia (1998) entropy correction. Conditions stated per case; Tm is only comparable with "
                "its salt and concentration conditions.",
        "tolerance_c": primer.TM_TOL_C, "seed": SEED, "generated_by": "tools/make_primer_golden.py",
        "primer3_note": "primer3-py calc_tm agrees with Tm_NN within 0.05 C on ordinary primer lengths (17-24 nt); "
                        "this fixture deliberately also contains a 12-mer and a 200-mer where primer3 differs "
                        "(recorded, not hidden). Biopython Tm_NN is the primary oracle.",
        "cases": cases,
    }
    p3 = [c for c in cases if c["primer3_tm_c"] is not None]
    dev = [abs(c["engine_tm_c"] - c["primer3_tm_c"]) for c in p3]
    doc["primer3_cases"] = len(p3)
    doc["primer3_max_abs_diff_c"] = round(max(dev), 4) if dev else None
    doc["primer3_outliers"] = [c["name"] for c in p3 if abs(c["engine_tm_c"] - c["primer3_tm_c"]) > 0.05]
    out = ROOT / "references" / "golden" / "native" / "primer_biopython.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    worst_bio = max(abs(c["engine_tm_c"] - c["oracle_tm_c"]) for c in cases)
    p3 = [c for c in cases if c["primer3_tm_c"] is not None]
    worst_p3 = max(abs(c["engine_tm_c"] - c["primer3_tm_c"]) for c in p3) if p3 else None
    print(f"wrote {out} ({len(cases)} cases; worst engine vs Biopython {worst_bio:.4f} C; "
          f"primer3 cases {len(p3)}; worst engine vs primer3 {worst_p3 if worst_p3 is None else round(worst_p3, 4)} C)")


if __name__ == "__main__":
    main()
