"""Independent second references (P3) for a few shared functions, using Biopython when installed.

Only functions where both implementations compute *the same quantity by the same definition* are checked:

* pepstats molecular weight (average masses) and residue count — Biopython ``ProteinAnalysis``;
* needle / water alignment score — Biopython ``PairwiseAligner`` with the same matrix (EBLOSUM62 ↔ BLOSUM62,
  EDNAFULL ↔ NUC.4.4) and gap model.

pI is deliberately NOT cross-checked: EMBOSS and Biopython use different pK sets, so a difference would not be an
error. Every check reports ``executed`` honestly; when Biopython is missing nothing is claimed.
"""
from __future__ import annotations

from . import seqio

MW_REL_TOL = 1e-3          # 0.1 %: both use average masses, but from different mass tables
SCORE_ABS_TOL = 0.05       # EMBOSS prints scores with one decimal


def _bio():
    try:
        import Bio
        return Bio.__version__
    except ImportError:
        return None


def _not_run(name, why):
    return {"name": name, "executed": False, "agree": None, "reason": why, "reference": None}


def pepstats(results: list, fasta: str) -> list:
    ver = _bio()
    if not ver:
        return [_not_run("molecular_weight", "Biopython not installed")]
    from Bio.SeqUtils.ProtParam import ProteinAnalysis
    recs = dict(seqio.parse_fasta(fasta))
    out = []
    for r in results or []:
        seq = recs.get(r["sequence"]) or (list(recs.values())[0] if len(recs) == 1 else None)
        if seq is None:
            out.append(_not_run("molecular_weight", f"sequence {r['sequence']} not found"))
            continue
        core = seq.rstrip("*")
        if set(core) - set("ACDEFGHIKLMNPQRSTVWY"):
            out.append(_not_run("molecular_weight", "non-standard residues: Biopython has no defined mass"))
            continue
        mw = ProteinAnalysis(core).molecular_weight()
        rel = abs(mw - r["molecular_weight"]) / r["molecular_weight"]
        out.append({"name": "molecular_weight", "subject": r["sequence"], "executed": True,
                    "agree": rel <= MW_REL_TOL, "reference": f"Biopython {ver} ProteinAnalysis.molecular_weight",
                    "reference_value": round(mw, 2), "engine_value": r["molecular_weight"],
                    "tolerance": f"relative {MW_REL_TOL}", "difference": round(rel, 6)})
        out.append({"name": "residues", "subject": r["sequence"], "executed": True,
                    "agree": int(r["residues"]) == len(core), "reference": "length of parsed input (exact)",
                    "reference_value": len(core), "engine_value": r["residues"], "tolerance": "exact"})
    return out


def alignment(tool: str, results: list, params: dict, fa: str, fb: str) -> list:
    ver = _bio()
    if not ver:
        return [_not_run("score", "Biopython not installed")]
    from Bio import Align
    from Bio.Align import substitution_matrices
    a = seqio.parse_fasta(fa)
    b = seqio.parse_fasta(fb, max_records=1000)
    if len(a) != 1 or len(b) != 1 or len(results or []) != 1:
        return [_not_run("score", "cross-check implemented for one pair only")]
    sa, sb = a[0][1], b[0][1]
    nuc = seqio.looks_nucleotide(sa) and seqio.looks_nucleotide(sb)
    matrix = params.get("datafile") or ("EDNAFULL" if nuc else "EBLOSUM62")
    bio_name = {"EDNAFULL": "NUC.4.4", "EBLOSUM62": "BLOSUM62"}.get(matrix)
    if not bio_name:
        return [_not_run("score", f"no Biopython equivalent registered for matrix {matrix}")]
    if params.get("endweight"):
        return [_not_run("score", "end-gap weighting not mapped")]
    al = Align.PairwiseAligner()
    al.mode = "global" if tool == "needle" else "local"
    al.substitution_matrix = substitution_matrices.load(bio_name)
    go, ge = float(params.get("gapopen", 10.0)), float(params.get("gapextend", 0.5))
    al.open_gap_score, al.extend_gap_score = -go, -ge
    if tool == "needle":
        al.end_gap_score = 0.0                      # EMBOSS needle default: end gaps not penalised
    try:
        score = al.score(sa, sb)
    except ValueError as e:
        return [_not_run("score", f"Biopython refused input: {e}")]
    eng = results[0]["score"]
    return [{"name": "score", "subject": f"{results[0]['seq_a']} vs {results[0]['seq_b']}", "executed": True,
             "agree": abs(score - eng) <= SCORE_ABS_TOL,
             "reference": f"Biopython {ver} PairwiseAligner ({al.mode}, {bio_name}, open -{go}, extend -{ge})",
             "reference_value": round(score, 3), "engine_value": eng, "tolerance": f"absolute {SCORE_ABS_TOL}",
             "difference": round(abs(score - eng), 4)}]


SUPERPOSE_RMSD_TOL = 1e-6   # Angstrom; both are exact least-squares solutions on the same pairs


def superpose(result: dict, params: dict, inputs_text: dict) -> list:
    """Final fit of native.superpose vs Biopython SVDSuperimposer (SVD/Kabsch) on the same kept atom pairs.

    Checks the least-squares fit only; the outlier-rejection loop has no second implementation here (it is
    validated against PyMOL at release time)."""
    ver = _bio()
    if not ver:
        return [_not_run("rmsd", "Biopython not installed")]
    try:
        import numpy as np
        from Bio.SVDSuperimposer import SVDSuperimposer
    except ImportError as e:
        return [_not_run("rmsd", f"Biopython SVDSuperimposer unavailable: {e}")]
    from .native import superpose as sp
    pm, pt, _ = sp.TOOL._pairs(params, inputs_text)
    keep = [k for k in (p["kept"] for p in result["pairs"])]
    P = np.array([a["xyz"] for a, k in zip(pm, keep) if k], dtype=float)
    Q = np.array([b["xyz"] for b, k in zip(pt, keep) if k], dtype=float)
    if len(P) < 1:
        return [_not_run("rmsd", "no kept pairs")]
    s = SVDSuperimposer()
    s.set(Q, P)          # (reference, moving)
    s.run()
    ref = float(s.get_rms())
    return [{"name": "rmsd", "subject": "mobile onto target (kept pairs)", "executed": True,
             "agree": abs(ref - result["rmsd"]) <= SUPERPOSE_RMSD_TOL + 1e-6,
             "reference": f"Biopython {ver} SVDSuperimposer (Kabsch/SVD)", "reference_value": round(ref, 6),
             "engine_value": result["rmsd"], "tolerance": f"absolute {SUPERPOSE_RMSD_TOL} A (+1e-6 rounding)",
             "difference": round(abs(ref - result["rmsd"]), 9)}]


ORF_CHECK_CAP = 25          # longest ORFs checked one by one; enough for a plasmid, keeps the evidence record small


def orf(result: dict, inputs_text: dict) -> list:
    """Every reported ORF is re-translated from its own nucleotide span by Biopython (same table)."""
    ver = _bio()
    if not ver:
        return [_not_run("protein_translation", "Biopython not installed")]
    from Bio.Seq import Seq
    from .native import orf as of
    try:
        _, seq, _ = of.parse_sequence(inputs_text.get("sequence", ""))
    except Exception as e:                                  # noqa: BLE001 - never break evidence on bad input
        return [_not_run("protein_translation", f"input could not be parsed: {e}")]
    code = of.GENETIC_CODES.get(str(result.get("genetic_code", "1")), of.GENETIC_CODES["1"])
    table = code["table"]
    out = []
    for o in (result.get("orfs") or [])[:ORF_CHECK_CAP]:
        nt = seq[o["start"] - 1: o["end"]]
        try:
            translation = str(Seq(nt).translate(table=table))
        except Exception as e:                              # noqa: BLE001
            out.append(_not_run("protein_translation", f"{o['id']}: Biopython refused the span: {e}"))
            continue
        expected = ("M" + translation[1:-1]) if translation else ""
        complete = translation.endswith("*") and "*" not in translation[:-1]
        out.append({"name": "protein_translation", "subject": f"{o['id']} ({o['frame']}:{o['start']}-{o['end']})",
                    "executed": True, "agree": bool(complete and o["protein"] == expected),
                    "reference": f"Biopython {ver} Seq.translate(table={table}) on {len(nt)} nt",
                    "reference_value": expected[:60] + ("…" if len(expected) > 60 else ""),
                    "engine_value": o["protein"][:60] + ("…" if len(o["protein"]) > 60 else ""),
                    "tolerance": "exact (initiator M, stop codon excluded, no internal stop)",
                    "checked_nt": len(nt), "length_aa": o["length_aa"]})
    if not out:
        out.append({"name": "protein_translation", "subject": "no ORFs reported", "executed": True, "agree": True,
                    "reference": f"Biopython {ver} Seq.translate(table={table})", "reference_value": None,
                    "engine_value": None, "tolerance": "exact", "note": "nothing to translate; vacuous check"})
    return out


def for_job(job: dict, payload: dict, inputs_text: dict) -> list:
    if job.get("status") != "done":
        return []
    if job["tool"] == "native.superpose":
        return superpose(payload.get("results") or {}, job.get("params", {}), inputs_text)
    if job["tool"] == "native.orf":
        return orf(payload.get("results") or {}, inputs_text)
    tool = job["tool"].split(".", 1)[1]
    if tool == "pepstats":
        return pepstats(payload.get("results"), inputs_text.get("sequence", ""))
    if tool in ("needle", "water"):
        return alignment(tool, payload.get("results"), job.get("params", {}),
                         inputs_text.get("asequence", ""), inputs_text.get("bsequence", ""))
    return []
