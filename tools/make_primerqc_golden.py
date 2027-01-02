"""Regenerate references/golden/native/primerqc_primer3.json: frozen hairpin / dimer comparisons.

Usage: .venv\\Scripts\\python.exe tools\\make_primerqc_golden.py

Two oracles are recorded per case:
  * Biopython ``Tm_NN`` (BSD-like), evaluated at two strand concentrations so the two-state equation can be
    solved for the helix dH and dS exactly. This is the *primary* oracle and the one the engine must match:
    every reported structure's helix dH/dS has to agree to ~1e-6. native.primerqc also runs this check at
    runtime (engine/localbench/crosscheck.py), so the frozen values here only let the suite judge the tool on a
    machine where Biopython is missing.
  * primer3-py ``calc_hairpin`` / ``calc_heterodimer`` / ``calc_homodimer``, recorded as a *secondary*
    oracle with a deliberately different model. primer3's ntthal also stacks dangling ends, bridges single
    mismatches and stacks the first loop base on the closing pair; native.primerqc scores one gapless
    Watson-Crick helix and nothing else. The two therefore agree on fully paired duplexes, where nothing is
    left to dangle (measured: within 0.05 kcal/mol), and differ wherever single-stranded overhangs exist:
    partial dimers read 0.4-2.4 kcal/mol and hairpins 0.3-3.7 kcal/mol less stable here. That difference is
    the point of freezing it: it is recorded, not hidden, and the engine's default thresholds are set on
    *this* model's scale.

Licence boundary (audit of 23 December 2026, extended 25 December 2026): this script ``import``s primer3
(primer3-py, GPL-2.0-or-later) in its own process, so it is a work combined with GPL-2 code -- like
tools/plannotate_win.py and tools/make_primer_golden.py, and unlike engine/ and applications/, which never
load it. What leaves this script is the generated JSON: data, not code. Keep it that way; code that has to
call primer3 belongs in a tools/ script, never in engine/. See THIRD_PARTY_NOTICES.md ("Awaiting a product decision")
and tests/test_license_boundary.py.
"""
from __future__ import annotations

import json
import math
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from Bio import __version__ as BIO_VERSION          # noqa: E402
from Bio.SeqUtils import MeltingTemp as mt          # noqa: E402

from localbench.native import primerqc                      # noqa: E402

try:
    import primer3
    P3_VERSION = getattr(primer3, "__version__", "unknown")
except Exception:                                    # noqa: BLE001
    primer3 = None
    P3_VERSION = None

SEED = 20261225
NA_MM = 50.0
TEMP_C = 37.0
HELIX_TOL = 1e-6


def random_primer(rng: random.Random, length: int) -> str:
    gc = rng.uniform(0.35, 0.65)
    return "".join(rng.choice("GC") if rng.random() < gc else rng.choice("AT") for _ in range(length))


def bio_helix_dh_ds(seq: str, na_mm: float) -> tuple[float, float]:
    """Recover a perfect duplex's dH and dS from two Tm_NN calls (exact; the concentration term cancels)."""
    t1 = mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=25, dnac2=25, saltcorr=5, selfcomp=False) + 273.15
    t2 = mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=2500, dnac2=2500, saltcorr=5, selfcomp=False) + 273.15
    k1, k2 = 12.5e-9, 1250e-9
    r = 1.987
    dh = r * math.log(k1 / k2) / (1000.0 * (1.0 / t1 - 1.0 / t2))
    ds = 1000.0 * dh / t1 - r * math.log(k1)
    return dh, ds


def oracle_helix(top: str, open_ends: int) -> tuple[float, float]:
    """Biopython helix dH/dS, with the loop-closing end's initiation term removed for a hairpin stem."""
    dh, ds = bio_helix_dh_ds(top, NA_MM)
    if open_ends == 1:
        if top[-1] in "AT":
            dh, ds = dh - 2.3, ds - 4.1
        else:
            dh, ds = dh - 0.1, ds + 2.8
    return dh, ds


def hairpin_case(name: str, seq: str) -> dict:
    cfg = primerqc.parse_params({"temp_c": TEMP_C, "na_mm": NA_MM})
    hp = primerqc.best_hairpin(seq, cfg)
    p3 = None
    if primer3 is not None:
        try:
            r = primer3.calc_hairpin(seq, mv_conc=NA_MM, dv_conc=0, dntp_conc=0, dna_conc=50.0, temp_c=TEMP_C)
            p3 = round(float(r.dg) / 1000.0, 4) if r.structure_found else 0.0
        except Exception:                            # noqa: BLE001
            p3 = None
    case = {"name": name, "kind": "hairpin", "sequence": seq,
            "engine_dg_kcal": None if hp is None else round(hp["dg_kcal_raw"], 4),
            "engine_stem_bp": None if hp is None else hp["stem_bp"],
            "engine_loop_nt": None if hp is None else hp["loop_nt"],
            "primer3_dg_kcal": p3}
    if hp is not None:
        dh, ds = oracle_helix(hp["stem5_seq"], 1)
        case["stem_top_strand"] = hp["stem5_seq"]
        case["oracle_helix_dh_kcal"] = round(dh, 6)
        case["oracle_helix_ds_cal"] = round(ds, 6)
        case["engine_helix_dh_kcal"] = round(hp["helix_dh_kcal"], 6)
        case["engine_helix_ds_cal"] = round(hp["helix_ds_cal"], 6)
        case["helix_dh_abs_diff"] = round(abs(dh - hp["helix_dh_kcal"]), 9)
        case["helix_ds_abs_diff"] = round(abs(ds - hp["helix_ds_cal"]), 9)
    return case


def dimer_case(name: str, a: str, b: str) -> dict:
    cfg = primerqc.parse_params({"temp_c": TEMP_C, "na_mm": NA_MM})
    st = primerqc._scan_dimer(a, b, cfg, require_3p=False)
    p3 = None
    if primer3 is not None:
        try:
            fn = primer3.calc_homodimer if a == b else primer3.calc_heterodimer
            args = (a,) if a == b else (a, b)
            r = fn(*args, mv_conc=NA_MM, dv_conc=0, dntp_conc=0, dna_conc=50.0, temp_c=TEMP_C)
            p3 = round(float(r.dg) / 1000.0, 4) if r.structure_found else 0.0
        except Exception:                            # noqa: BLE001
            p3 = None
    case = {"name": name, "kind": "homodimer" if a == b else "heterodimer", "sequence_a": a, "sequence_b": b,
            "engine_dg_kcal": None if st is None else round(st["dg_kcal_raw"], 4),
            "engine_bp": None if st is None else st["bp"],
            "engine_3p_anchored": None if st is None else st["three_prime_anchored"],
            "primer3_dg_kcal": p3}
    if st is not None:
        dh, ds = oracle_helix(st["duplex_seq"], 2)
        case["duplex_top_strand"] = st["duplex_seq"]
        case["oracle_helix_dh_kcal"] = round(dh, 6)
        case["oracle_helix_ds_cal"] = round(ds, 6)
        case["engine_helix_dh_kcal"] = round(st["helix_dh_kcal"], 6)
        case["engine_helix_ds_cal"] = round(st["helix_ds_cal"], 6)
        case["helix_dh_abs_diff"] = round(abs(dh - st["helix_dh_kcal"]), 9)
        case["helix_ds_abs_diff"] = round(abs(ds - st["helix_ds_cal"]), 9)
    return case


def main() -> None:
    rng = random.Random(SEED)
    hairpins = [
        ("hp_gc_stem_tetraloop", "GCGCTTAAAAGCGC"),
        ("hp_strong_8bp_stem", "GGGGCCCCTTTTGGGGCCCC"),
        ("hp_alternating_gcat", "ATGCATGCATGCATGCATGC"),
        ("hp_at_loop_6nt", "CCCCTTTTTTGGGG"),
        ("hp_demo_fwd", "GATCGATCGATGCATGCAGC"),
        ("hp_demo_rev", "TATCGCGCTCTCGATATCGC"),
        ("hp_poly_a_no_structure", "AAAAAAAAAAAAAAAAAAAA"),
        ("hp_gc_stem_5nt_loop", "GCGCGCGCAAAAAGCGCGCGC"),
        ("hp_acgt_repeat", "ACGTACGTTTTTACGTACGT"),
        ("hp_cg_repeat_40nt", "CG" * 20),
        ("hp_qc_demo_fwd", "GGCGCTTTTGCGCCATTATCTGCAGC"),
        ("hp_qc_demo_rev", "ACGTTAGCATAAGCTGCAG"),
    ]
    dimers = [
        ("dim_demo_pair", "GATCGATCGATGCATGCAGC", "TATCGCGCTCTCGATATCGC"),
        ("dim_full_gc_homo", "GCGCGCGCGCGC", "GCGCGCGCGCGC"),
        ("dim_at_homo", "AAAAAAAAAAAA", "TTTTTTTTTTTT"),
        ("dim_acgt_homo", "ACGTACGTACGT", "ACGTACGTACGT"),
        ("dim_qc_demo_pair", "GGCGCTTTTGCGCCATTATCTGCAGC", "ACGTTAGCATAAGCTGCAG"),
        ("dim_m13_self", "GTAAAACGACGGCCAGT", "GTAAAACGACGGCCAGT"),
    ]
    for i in range(10):
        hairpins.append((f"hp_random_{i + 1:02d}", random_primer(rng, rng.randint(16, 32))))
    for i in range(8):
        dimers.append((f"dim_random_{i + 1:02d}", random_primer(rng, rng.randint(16, 28)),
                       random_primer(rng, rng.randint(16, 28))))

    cases = [hairpin_case(n, s) for n, s in hairpins] + [dimer_case(n, a, b) for n, a, b in dimers]
    with_helix = [c for c in cases if "helix_dh_abs_diff" in c]
    worst_dh = max((c["helix_dh_abs_diff"] for c in with_helix), default=0.0)
    worst_ds = max((c["helix_ds_abs_diff"] for c in with_helix), default=0.0)
    p3_hp = [c for c in cases if c["kind"] == "hairpin" and c["primer3_dg_kcal"] is not None
             and c["engine_dg_kcal"] is not None]
    p3_dim = [c for c in cases if c["kind"] != "hairpin" and c["primer3_dg_kcal"] is not None
              and c["engine_dg_kcal"] is not None]
    hp_dev = [round(c["engine_dg_kcal"] - c["primer3_dg_kcal"], 4) for c in p3_hp]
    dim_dev = [round(c["engine_dg_kcal"] - c["primer3_dg_kcal"], 4) for c in p3_dim]
    full_dim = [c for c in p3_dim
                if c["engine_bp"] == len(c["sequence_a"]) == len(c["sequence_b"])]
    part_dim = [c for c in p3_dim if c not in full_dim]
    full_dev = [round(c["engine_dg_kcal"] - c["primer3_dg_kcal"], 4) for c in full_dim]
    part_dev = [round(c["engine_dg_kcal"] - c["primer3_dg_kcal"], 4) for c in part_dim]

    doc = {
        "schema": "localbench.primerqc-golden", "schema_version": "1.0.0",
        "oracle": (f"Biopython {BIO_VERSION} Bio.SeqUtils.MeltingTemp.Tm_NN(DNA_NN3, saltcorr=5) at two strand "
                   "concentrations, solved for helix dH and dS"),
        "oracle2": (f"primer3-py {P3_VERSION} calc_hairpin / calc_heterodimer / calc_homodimer "
                    f"(mv_conc={NA_MM}, dv_conc=0, dntp_conc=0, dna_conc=50, temp_c={TEMP_C})")
        if P3_VERSION else None,
        "conditions": {"na_mm": NA_MM, "temp_c": TEMP_C, "min_stem_bp": 3, "min_loop_nt": 3},
        "helix_tolerance": HELIX_TOL,
        "note": "Synthetic primers only. The engine's helix dH/dS must match the Biopython-derived values "
                "(primary oracle). primer3 dG is a secondary oracle with a fuller structure model and is "
                "recorded, not asserted: see model_difference.",
        "model_difference": {
            "fully_paired_duplexes": "when every base of both strands pairs there is nothing left to dangle "
                                     "or bridge, so the two models are the same calculation and agree within "
                                     "0.05 kcal/mol",
            "partial_dimers": "a dimer with single-stranded overhangs reads 0.4-2.4 kcal/mol less stable here: "
                              "primer3/ntthal stacks those dangling ends and can bridge an isolated mismatch "
                              "to join two helices, this model scores the helix only",
            "hairpins": "primer3/ntthal also stacks the first loop base on the closing pair, this model does "
                        "not, so this model reads hairpins 0.3-3.7 kcal/mol less stable; the ordering of "
                        "candidates is preserved and native.primerqc's default hairpin_dg_limit is set on "
                        "this model's scale",
            "direction": "this model is never more stable than primer3 by more than 0.05 kcal/mol, so it can "
                         "miss a structure primer3 would flag and never invents one",
        },
        "seed": SEED, "generated_by": "tools/make_primerqc_golden.py",
        "summary": {
            "cases": len(cases),
            "helix_checked": len(with_helix),
            "worst_helix_dh_abs_diff": worst_dh,
            "worst_helix_ds_abs_diff": worst_ds,
            "primer3_hairpin_cases": len(p3_hp),
            "primer3_hairpin_diff_kcal": {"min": min(hp_dev) if hp_dev else None,
                                          "max": max(hp_dev) if hp_dev else None},
            "primer3_dimer_cases": len(p3_dim),
            "primer3_dimer_diff_kcal": {"min": min(dim_dev) if dim_dev else None,
                                        "max": max(dim_dev) if dim_dev else None},
            "primer3_fully_paired_dimer_cases": len(full_dim),
            "primer3_fully_paired_diff_kcal": {"min": min(full_dev) if full_dev else None,
                                               "max": max(full_dev) if full_dev else None},
            "primer3_partial_dimer_cases": len(part_dim),
            "primer3_partial_diff_kcal": {"min": min(part_dev) if part_dev else None,
                                          "max": max(part_dev) if part_dev else None},
        },
        "cases": cases,
    }
    out = ROOT / "references" / "golden" / "native" / "primerqc_primer3.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(cases)} cases; worst helix dH diff {worst_dh:.2e}, dS diff {worst_ds:.2e}; "
          f"primer3 hairpin diff {min(hp_dev) if hp_dev else '-'}..{max(hp_dev) if hp_dev else '-'} kcal/mol; "
          f"primer3 dimer diff {min(dim_dev) if dim_dev else '-'}..{max(dim_dev) if dim_dev else '-'} kcal/mol)")


if __name__ == "__main__":
    main()
