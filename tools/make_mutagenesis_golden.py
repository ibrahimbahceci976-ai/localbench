"""Regenerate references/golden/native/mutagenesis_biopython.json: frozen mutagenesis designs + oracles.

Usage: .venv\\Scripts\\python.exe tools\\make_mutagenesis_golden.py

Three independent oracles are recorded per case, all of them from Biopython (BSD-like, no GPL in this
script):
  * ``Bio.SeqUtils.MeltingTemp.Tm_NN`` (DNA_NN3, saltcorr=5) on the annealed arm the engine reports, under the
    case's own salt and strand concentrations. This is the thermodynamic scale and must agree within
    0.05 degC. native.mutagenesis also runs this check at runtime (engine/localbench/crosscheck.py); the frozen
    values let the suite judge the tool on a machine where Biopython is missing.
  * ``Bio.Seq.reverse_complement`` on the reverse primer's top-strand window: the designed reverse primer must
    be its exact reverse complement.
  * ``Bio.Seq.translate`` (NCBI Table 1) for the codon before and after the edit, when a reading frame is
    given.

The vendor melting temperature is recomputed here from the published QuikChange formula with an independent
GC count, so the frozen file also pins the empirical scale the ">= 78 degC" rule is stated on. It is *not*
a thermodynamic value and is deliberately not reconciled with Tm_NN: the two disagree by design and the
difference per case is recorded in ``tm_scale_gap_c``.

What is frozen beyond the oracles is the chosen design itself (sequence, flanks, layout). That makes this
file a regression anchor for the deterministic search: if the ranking changes, the suite says so instead of
silently shipping a different primer pair. Synthetic templates only; no third-party sequence data.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from Bio import __version__ as BIO_VERSION          # noqa: E402
from Bio.Seq import Seq                             # noqa: E402
from Bio.SeqUtils import MeltingTemp as mt          # noqa: E402

from localbench.native import examples_data, mutagenesis    # noqa: E402

SEED = 20261225
TM_TOL = 0.05


def bio_tm(seq: str, na_mm: float, dnac1_nm: float, dnac2_nm: float) -> float:
    return mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=dnac1_nm, dnac2=dnac2_nm,
                    saltcorr=5, selfcomp=False)


def vendor_tm_independent(primer: str, mismatch_count: int, insert_len: int) -> float:
    """QuikChange manual formula, recomputed here with its own GC count (no engine helper is used)."""
    n = len(primer) - insert_len
    gc = 100.0 * sum(1 for c in primer if c in "GC") / len(primer)
    pct_mismatch = 100.0 * mismatch_count / len(primer) if mismatch_count else 0.0
    return 81.5 + 0.41 * gc - 675.0 / n - pct_mismatch


def random_template(rng: random.Random, length: int) -> str:
    gc = rng.uniform(0.38, 0.62)
    return "".join(rng.choice("GC") if rng.random() < gc else rng.choice("AT") for _ in range(length))


def case(name: str, template_fasta: str, params: dict) -> dict:
    inputs, _ = mutagenesis.TOOL.prepare(params, {"sequence": template_fasta})
    res = mutagenesis.TOOL.run(params, inputs)
    cond = res["conditions"]

    primers = []
    worst_tm = 0.0
    for p in res["primers"]:
        arm = (p["annealed_arms"] or {}).get("anchor")
        entry = {
            "name": p["name"], "role": p["role"], "sequence": p["sequence"], "length_nt": p["length_nt"],
            "gc_percent": p["gc_percent"], "flank5_nt": p["flank5_nt"], "flank3_nt": p["flank3_nt"],
            "mismatch_count": p["mismatch_count"], "ends_gc": p["ends_gc"], "max_run_nt": p["max_run_nt"],
            "engine_tm_vendor_c": p["tm_vendor_c"],
            "oracle_tm_vendor_c": round(vendor_tm_independent(
                p["sequence"], p["mismatch_count"],
                res["edit"]["added_nt"] if res["edit"]["added_nt"] and not p["mismatch_count"] else 0), 2),
            "engine_tm_nn_c": p["tm_nn_c"],
        }
        if arm:
            o = bio_tm(arm["sequence"], cond["na_mm"], cond["dnac1_nm"], cond["dnac2_nm"])
            entry["annealed_arm"] = arm["sequence"]
            entry["oracle_tm_nn_c"] = round(o, 6)
            entry["tm_nn_abs_diff"] = round(abs(o - p["tm_nn_c"]), 9)
            worst_tm = max(worst_tm, entry["tm_nn_abs_diff"])
        if p["tm_nn_c"] is not None:
            entry["tm_scale_gap_c"] = round(p["tm_vendor_c"] - p["tm_nn_c"], 2)
        if p["role"] == "reverse":
            window = p.get("top_strand_window")
            entry["top_strand_window"] = window
            entry["oracle_reverse_complement"] = str(Seq(window).reverse_complement()) if window else None
        primers.append(entry)

    out = {
        "name": name, "params": dict(params),
        # the template is stored so the suite can replay the case without re-running the generator
        "template_fasta": template_fasta,
        "template_name": res["template_name"], "template_length_nt": res["template_length_nt"],
        "mutant_length_nt": res["mutant_length_nt"],
        "edit_label": res["edit"]["label"], "edit_type": res["edit"]["type"],
        "mismatch_count": res["edit"]["mismatch_count"],
        "method_used": res["method_used"], "layout_method": res["layout"]["method"],
        "n_advisories": res["n_advisories"], "clean": res["clean"],
        "verification": res["verification"],
        "primers": primers,
        "worst_tm_nn_abs_diff": worst_tm,
    }
    pr = res.get("protein")
    if pr and pr.get("codon_before") and pr.get("codon_after"):
        out["protein"] = {
            "codon_number": pr["codon_number"], "codon_before": pr["codon_before"],
            "codon_after": pr["codon_after"], "engine_aa_before": pr["aa_before"],
            "engine_aa_after": pr["aa_after"], "effect": pr["effect"],
            "oracle_aa_before": str(Seq(pr["codon_before"]).translate(table=1)),
            "oracle_aa_after": str(Seq(pr["codon_after"]).translate(table=1)),
        }
    return out


def main() -> None:
    rng = random.Random(SEED)
    demo = examples_data.mutagenesis_demo_fasta()
    pos = examples_data.MUTAGENESIS_DEMO_POSITION
    cases = [
        case("demo_point_k42a", demo,
             {"edit_type": "substitution", "position": pos, "new_bases": "GCA", "method": "complementary",
              "min_flank_nt": 12, "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}),
        case("demo_insertion_6nt", demo,
             {"edit_type": "insertion", "position": pos - 1, "new_bases": "GGTGGC",
              "method": "partial_overlap", "min_flank_nt": 15, "max_primer_len": 45,
              "min_tm_vendor_c": 78.0, "cds_start": 1}),
        case("demo_deletion_codon", demo,
             {"edit_type": "deletion", "position": pos, "delete_len": 3, "method": "partial_overlap",
              "min_flank_nt": 15, "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}),
        case("demo_point_auto_no_frame", demo,
             {"edit_type": "substitution", "position": pos, "new_bases": "T", "method": "auto",
              "min_flank_nt": 12, "max_primer_len": 45, "min_tm_vendor_c": 78.0}),
        case("demo_silent_third_base", demo,
             {"edit_type": "substitution", "position": pos + 2, "new_bases": "A", "method": "auto",
              "min_flank_nt": 10, "max_primer_len": 40, "min_tm_vendor_c": 78.0, "cds_start": 1}),
        case("demo_high_salt_low_strand", demo,
             {"edit_type": "substitution", "position": pos, "new_bases": "GCA", "method": "complementary",
              "min_flank_nt": 12, "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1,
              "na_mm": 200.0, "dnac1_nm": 25.0, "dnac2_nm": 25.0}),
    ]
    for i in range(8):
        tpl = random_template(rng, rng.randint(120, 400))
        p = rng.randint(40, len(tpl) - 40)
        kind = ("substitution", "insertion", "deletion")[i % 3]
        params = {"edit_type": kind, "position": p, "method": "auto",
                  "min_flank_nt": 15 if kind != "substitution" else 12,
                  "max_primer_len": 45, "min_tm_vendor_c": 78.0}
        if kind == "substitution":
            old = tpl[p - 1]
            params["new_bases"] = rng.choice([b for b in "ACGT" if b != old])
        elif kind == "insertion":
            params["new_bases"] = "".join(rng.choice("ACGT") for _ in range(rng.choice([3, 6, 9])))
        else:
            params["delete_len"] = rng.choice([1, 3, 6])
        cases.append(case(f"random_{i + 1:02d}_{kind}", f">rastgele_{i + 1:02d}\n{tpl}\n", params))

    worst = max(c["worst_tm_nn_abs_diff"] for c in cases)
    gaps = [p["tm_scale_gap_c"] for c in cases for p in c["primers"] if "tm_scale_gap_c" in p]
    doc = {
        "schema": "localbench.mutagenesis-golden", "schema_version": "1.0.0",
        "oracle": (f"Biopython {BIO_VERSION} Bio.SeqUtils.MeltingTemp.Tm_NN(DNA_NN3, saltcorr=5) on the "
                   "reported annealed arm, Bio.Seq.reverse_complement on the reverse primer's top-strand "
                   "window, and Bio.Seq.translate(table=1) on the codon before and after the edit"),
        "oracle2": "QuikChange manual formula 81.5 + 0.41*GC% - 675/N - %mismatch, recomputed here with an "
                   "independent GC count (empirical, not thermodynamic)",
        "tm_tolerance_c": TM_TOL,
        "note": "Synthetic templates only. The engine's annealed-arm Tm must match the Biopython value within "
                "the tolerance, the reverse primer must be the exact reverse complement of its window, and "
                "the amino acids must match Bio.Seq.translate. The designed sequences themselves are frozen "
                "as a regression anchor for the deterministic search, not as an external ground truth.",
        "scale_difference": {
            "what": "tm_scale_gap_c = vendor Tm - nearest-neighbour Tm for the same primer",
            "measured_range_c": [min(gaps), max(gaps)] if gaps else None,
            "why": "the vendor formula is an empirical fit over long self-complementary mutagenesis primers "
                   "and reads much higher than the two-state nearest-neighbour Tm of the arm that actually "
                   "pairs; the published '>= 78 degC' rule is defined on the vendor scale and on no other, so "
                   "the engine gates on that scale and reports both",
            "not_modelled": "mismatch and loop thermodynamics (Allawi & SantaLucia mismatch parameters) are "
                            "not implemented; mismatched or inserted bases are excluded from the "
                            "nearest-neighbour sum rather than scored",
        },
        "seed": SEED, "generated_by": "tools/make_mutagenesis_golden.py",
        "summary": {
            "cases": len(cases),
            "primers": sum(len(c["primers"]) for c in cases),
            "worst_tm_nn_abs_diff": worst,
            "tm_scale_gap_min_c": min(gaps) if gaps else None,
            "tm_scale_gap_max_c": max(gaps) if gaps else None,
        },
        "cases": cases,
    }
    out = ROOT / "references" / "golden" / "native" / "mutagenesis_biopython.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(cases)} cases, {doc['summary']['primers']} primers; "
          f"worst Tm_NN diff {worst:.2e} °C; vendor-minus-NN gap "
          f"{min(gaps):.2f}..{max(gaps):.2f} °C)")


if __name__ == "__main__":
    main()
