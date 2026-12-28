"""Regenerate references/golden/native/msa_biopython.json: frozen MSA cases + Biopython oracles.

Usage: .venv\\Scripts\\python.exe tools\\make_msa_golden.py

The oracle is Biopython (BSD-3-Clause-like Biopython licence; no GPL is imported here):

  * ``Bio.Align.PairwiseAligner`` in global mode, with the same substitution matrix and the same affine gap
    model (open = gap_open for the first position of a gap, extend = gap_extend for each further position),
    run on every leaf pair of a case (capped per case).

What the comparison pins and what it does not:

  * Pinned: the pairwise dynamic-programming kernel the whole progressive stage is built on. For a case with
    exactly two sequences the progressive result *is* that pairwise alignment, so there the engine's own
    aligned rows are re-scored column by column here (by a scorer written independently of the DP) and must
    equal Biopython's optimum.
  * Pinned as frozen engine output, not compared with a second tool: the guide tree, the merge order, the
    column count, the sum-of-pairs score and the identity matrix of cases with three or more sequences. A
    later change in those numbers becomes visible in the diff; Biopython is not asked about them.
  * Not a claim: that the progressive alignment is optimal. MAFFT, MUSCLE, Clustal Omega and T-Coffee are
    not bundled and are not called, and no BAliBASE/Prefab-style benchmark score is claimed.

Every sequence here is synthetic (seeded RNG inside localbench.native.examples_data, or written here), so no
third-party sequence is redistributed. The BLOSUM values live in engine/localbench/native/data (NCBI public-domain
tables, Henikoff & Henikoff 1992).
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

import Bio                                              # noqa: E402
from Bio.Align import PairwiseAligner, substitution_matrices   # noqa: E402

from localbench.native import examples_data, msa               # noqa: E402

OUT = ROOT / "references" / "golden" / "native" / "msa_biopython.json"
PAIR_CAP = 10


def _fasta(pairs) -> str:
    out = []
    for name, seq in pairs:
        body = "\n".join(seq[i: i + 60] for i in range(0, len(seq), 60))
        out.append(f">{name}\n{body}\n")
    return "".join(out)


def _score_alignment(a: str, b: str, cfg: dict, sub: dict) -> int:
    """Score two aligned rows by walking the columns: written here, independent of the engine's DP.

    A gap run costs ``gap_open`` for its first column and ``gap_extend`` for every further column - the model
    the engine's recursion implements and the one PairwiseAligner is configured with.
    """
    total = 0
    run = None                      # "a" or "b": which row is currently in a gap
    for x, y in zip(a, b):
        if x == msa.GAP and y == msa.GAP:
            raise ValueError("a pairwise alignment must not contain a gap-only column")
        if x == msa.GAP or y == msa.GAP:
            side = "a" if x == msa.GAP else "b"
            total += cfg["gap_extend"] if run == side else cfg["gap_open"]
            run = side
        else:
            total += sub[x][y] // msa.SCALE
            run = None
    return total


def aligner(cfg: dict) -> PairwiseAligner:
    al = PairwiseAligner()
    al.mode = "global"
    al.open_gap_score = float(cfg["gap_open"])
    al.extend_gap_score = float(cfg["gap_extend"])
    if cfg["seq_type"] == "protein":
        al.substitution_matrix = substitution_matrices.load(cfg["matrix"])
    else:
        al.match_score = float(cfg["match"])
        al.mismatch_score = float(cfg["mismatch"])
    return al


def cases() -> list[dict]:
    out: list[dict] = []
    prot = examples_data.msa_protein_family()
    dna = examples_data.msa_dna_family()

    # 1-2. the two examples the interface loads
    out.append({"name": "protein_family_example",
                "note": "the example the UI loads: five synthetic descendants of one ancestor, BLOSUM62",
                "sequences": examples_data.msa_protein_fasta(),
                "params": {"seq_type": "auto", "matrix": "BLOSUM62", "gap_open": -11, "gap_extend": -1,
                           "distance": "kmer"}})
    out.append({"name": "dna_family_example",
                "note": "the example the UI loads: four synthetic nucleotide descendants, alignment distances",
                "sequences": examples_data.msa_dna_fasta(),
                "params": {"seq_type": "dna", "match": 5, "mismatch": -4, "gap_open": -10, "gap_extend": -1,
                           "distance": "alignment"}})

    # 3-4. exactly two sequences: here the progressive result IS the optimal pairwise alignment
    out.append({"name": "protein_pair_blosum62",
                "note": "two sequences only: the engine's own rows are re-scored and must hit the optimum",
                "sequences": _fasta([(n, s) for n, s in prot[:2]]),
                "params": {"seq_type": "protein", "matrix": "BLOSUM62", "gap_open": -11, "gap_extend": -1,
                           "distance": "kmer"}})
    out.append({"name": "dna_pair_default",
                "note": "two nucleotide sequences, default nucleotide scoring",
                "sequences": _fasta([(n, s) for n, s in dna[:2]]),
                "params": {"seq_type": "dna", "match": 5, "mismatch": -4, "gap_open": -10, "gap_extend": -1,
                           "distance": "kmer"}})

    # 5-6. the other two matrices, so the matrix wiring itself is pinned
    for name in ("BLOSUM45", "BLOSUM80"):
        out.append({"name": f"protein_pair_{name.lower()}",
                    "note": f"the same distant pair scored with {name}: pins the bundled matrix tables",
                    "sequences": _fasta([prot[0], prot[-1]]),
                    "params": {"seq_type": "protein", "matrix": name, "gap_open": -13, "gap_extend": -2,
                               "distance": "kmer"}})

    # 7. a long internal deletion: the affine model must open one gap, not many
    full = prot[0][1]
    cut = full[:40] + full[70:]
    out.append({"name": "protein_pair_internal_deletion",
                "note": "a 30-residue internal deletion: one opened gap, 29 extensions",
                "sequences": _fasta([("ata", full), ("delesyon", cut)]),
                "params": {"seq_type": "protein", "matrix": "BLOSUM62", "gap_open": -11, "gap_extend": -1,
                           "distance": "kmer"}})

    # 8. identical sequences: no gap may be invented, every column fully conserved
    out.append({"name": "dna_identical_triple",
                "note": "three identical sequences: the alignment must stay gap-free and 100 % identical",
                "sequences": _fasta([("a", dna[0][1]), ("b", dna[0][1]), ("c", dna[0][1])]),
                "params": {"seq_type": "dna", "match": 5, "mismatch": -4, "gap_open": -10, "gap_extend": -1,
                           "distance": "kmer"}})

    # 9. very different lengths: half of one sequence against the whole of another
    out.append({"name": "protein_length_spread",
                "note": "a half-length fragment among full-length relatives: terminal gaps are charged",
                "sequences": _fasta([prot[0], prot[1], (prot[2][0] + "_yarim", prot[2][1][:75])]),
                "params": {"seq_type": "protein", "matrix": "BLOSUM62", "gap_open": -11, "gap_extend": -1,
                           "distance": "kmer"}})

    # 10. an ambiguous base in a nucleotide set: scored 0 against everything, including itself
    amb = dna[1][1]
    amb = amb[:30] + "N" * 5 + amb[35:]
    out.append({"name": "dna_with_ambiguous_bases",
                "note": "five N bases: scored 0 against everything, so no match and no mismatch is claimed",
                "sequences": _fasta([dna[0], (dna[1][0] + "_N", amb)]),
                "params": {"seq_type": "dna", "match": 5, "mismatch": -4, "gap_open": -10, "gap_extend": -1,
                           "distance": "kmer"}})
    return out


def engine(case: dict) -> dict:
    res = msa.TOOL.run(case["params"], {"sequences": case["sequences"]})
    return {"seq_type": res["seq_type"], "matrix": res["matrix"],
            "n_sequences": res["n_sequences"], "n_columns": res["n_columns"],
            "aligned": [s["aligned"] for s in res["sequences"]],
            "labels": [s["label"] for s in res["sequences"]],
            "symbols": res["symbols"], "consensus": res["consensus"],
            "fully_conserved_columns": res["fully_conserved_columns"],
            "gap_free_columns": res["gap_free_columns"],
            "identity_matrix": res["identity_matrix"],
            "mean_identity": res["mean_identity"], "min_identity": res["min_identity"],
            "sum_of_pairs": res["sum_of_pairs"],
            "guide_tree_newick": res["guide_tree_newick"],
            "merges": [[m["left"], m["right"], m["distance"]] for m in res["merges"]],
            # engine-only reading of the result; frozen so a change is visible, not compared with Biopython
            "risks": [[r["type"], r["severity"]] for r in res["risks"]],
            "advisory_count": res["n_advisories"]}


def oracle(case: dict, eng: dict) -> dict:
    recs = msa.parse_fasta(case["sequences"])
    cfg = msa.parse_conditions(case["params"], recs)
    sub, letters = msa.substitution(cfg)
    bare = [msa.canonical(r["sequence"], letters, cfg["seq_type"]) for r in recs]
    allowed = set("".join(substitution_matrices.load(cfg["matrix"]).alphabet)) \
        if cfg["seq_type"] == "protein" else set("ACGT")
    al = aligner(cfg)
    pairs, skipped = [], []
    todo = [(i, j) for i in range(len(recs)) for j in range(i + 1, len(recs))][:PAIR_CAP]
    for i, j in todo:
        sa, sb = bare[i], bare[j]
        subj = f"{recs[i]['label']} vs {recs[j]['label']}"
        if set(sa + sb) - allowed:
            skipped.append({"pair": subj, "why": "letters scored by a rule with no Biopython equivalent"})
            continue
        ref = int(al.score(sa, sb))
        pairs.append({"pair": subj, "biopython_score": ref, "engine_score": msa.pairwise_score(sa, sb, cfg, sub),
                      "agree": ref == msa.pairwise_score(sa, sb, cfg, sub)})
    out = {"biopython_version": Bio.__version__, "pairwise": pairs, "pairs_not_compared": skipped}
    if len(recs) == 2 and not skipped:
        rows = eng["aligned"]
        out["engine_alignment_score"] = _score_alignment(rows[0], rows[1], cfg, sub)
        out["optimum"] = pairs[0]["biopython_score"]
        out["engine_alignment_is_optimal"] = out["engine_alignment_score"] == out["optimum"]
    return out


def main() -> None:
    built, disagreements = [], []
    for case in cases():
        eng = engine(case)
        orc = oracle(case, eng)
        bad = [p["pair"] for p in orc["pairwise"] if not p["agree"]]
        suboptimal = orc.get("engine_alignment_is_optimal") is False
        if bad or suboptimal:
            disagreements.append({"case": case["name"], "pairs": bad,
                                  "alignment_suboptimal": suboptimal})
        # the one invariant that needs no oracle: gaps removed, every row is its input again
        recs = msa.parse_fasta(case["sequences"])
        cfg = msa.parse_conditions(case["params"], recs)
        letters = msa.substitution(cfg)[1]
        preserved = all(row.replace(msa.GAP, "") == msa.canonical(r["sequence"], letters, cfg["seq_type"])
                        for r, row in zip(recs, eng["aligned"]))
        if not preserved:
            disagreements.append({"case": case["name"], "sequences_preserved": False})
        built.append({**case, "engine": eng, "oracle": orc,
                      "agreement": {"pairwise_kernel_equal": not bad,
                                    "sequences_preserved": preserved,
                                    "progressive_result": "frozen engine output; no second progressive "
                                                          "aligner is bundled"}})

    doc = {
        "schema": "localbench.msa-golden",
        "schema_version": 1,
        "oracle": {"name": "Biopython", "version": Bio.__version__,
                   "call": "Bio.Align.PairwiseAligner (global, same matrix, open=gap_open, extend=gap_extend)",
                   "licence": "Biopython License Agreement (BSD-3-Clause compatible)"},
        "tolerances": {"pairwise_score": "exact (integer scores)",
                       "two_sequence_alignment": "the engine's rows must re-score to Biopython's optimum",
                       "guide_tree_and_sum_of_pairs": "not compared: frozen engine output"},
        "note": ("Every sequence here is synthetic. The oracle pins the pairwise kernel; the progressive "
                 "alignment itself has no second implementation in this package and is not claimed optimal. "
                 "MAFFT / MUSCLE / Clustal Omega / T-Coffee are not bundled and are not called."),
        "matrix_source": msa.MATRIX_SOURCE,
        "generated_by": "tools/make_msa_golden.py",
        "summary": {"cases": len(built), "disagreements": disagreements,
                    "engine_version": msa.TOOL.spec.version},
        "cases": built,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(built)} cases, {len(disagreements)} disagreement(s)")
    for d in disagreements:
        print("  DISAGREEMENT", d)


if __name__ == "__main__":
    main()
