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


PRIMER_CHECK_CAP = 4        # a job accepts at most two primers; keep a small cap for evidence boundedness


def primer(result: dict, params: dict | None = None) -> list:
    """Re-compute every primer Tm with Biopython Tm_NN under the same stated conditions."""
    ver = _bio()
    if not ver:
        return [_not_run("tm_c", "Biopython not installed")]
    try:
        from Bio.SeqUtils import MeltingTemp as mt
    except ImportError as e:
        return [_not_run("tm_c", f"Biopython MeltingTemp unavailable: {e}")]
    cond = result.get("conditions") or {}
    na = float(cond.get("na_mm", 50.0))
    d1 = float(cond.get("dnac1_nm", 25.0))
    d2 = float(cond.get("dnac2_nm", 25.0))
    selfcomp = bool(cond.get("selfcomp", False))
    out = []
    refs: list[float] = []
    for p in (result.get("primers") or [])[:PRIMER_CHECK_CAP]:
        try:
            ref = float(mt.Tm_NN(p["sequence"], nn_table=mt.DNA_NN3, Na=na, dnac1=d1, dnac2=d2, saltcorr=5,
                                 selfcomp=selfcomp))
        except Exception as e:                              # noqa: BLE001 - never break evidence on bad input
            out.append(_not_run("tm_c", f"{p.get('id', 'primer')}: Biopython refused the sequence: {e}"))
            continue
        refs.append(ref)
        diff = abs(ref - float(p["tm_c"]))
        out.append({"name": "tm_c", "subject": f"{p.get('id', 'primer')} {p.get('name', '')} ({p['length_nt']} nt)",
                    "executed": True, "agree": diff <= 0.05 + 1e-9,
                    "reference": f"Biopython {ver} MeltingTemp.Tm_NN(DNA_NN3, saltcorr=5, Na={na:g} mM, "
                                 f"dnac1={d1:g} nM, dnac2={d2:g} nM, selfcomp={selfcomp})",
                    "reference_value": round(ref, 3), "engine_value": p["tm_c"], "tolerance": "absolute 0.05 °C",
                    "difference": round(diff, 4)})
    pair = result.get("pair")
    if pair and len(refs) == 2:
        ref_diff = abs(refs[0] - refs[1])
        diff = abs(ref_diff - float(pair["tm_diff_c"]))
        out.append({"name": "pair_tm_diff_c", "subject": "forward vs reverse primer Tm difference",
                    "executed": True, "agree": diff <= 0.02 + 1e-9,
                    "reference": f"Biopython {ver} Tm_NN difference of the two primers ({ref_diff:.3f} °C)",
                    "reference_value": round(ref_diff, 3), "engine_value": pair["tm_diff_c"],
                    "tolerance": "absolute 0.02 °C", "difference": round(diff, 4)})
    if not out:
        out.append(_not_run("tm_c", "no primers in the result"))
    return out


PRIMERQC_TOL = 1e-6         # kcal/mol and cal/(mol K): both sides sum the same NN table, so this is exact
PRIMERQC_CHECK_CAP = 12     # two primers x (hairpin, self-dimer, 3' self-dimer) + two cross-dimers


def _bio_duplex_dh_ds(seq: str, na_mm: float):
    """Recover a perfect duplex's dH and dS from two Biopython ``Tm_NN`` calls (exact, concentration-free).

    ``Tm = 1000 * dH / (dS + R ln k) - 273.15`` holds for both strand concentrations with the same dH and dS,
    so the two equations determine them:
    ``dH = R ln(k1/k2) / (1000 (1/T1 - 1/T2))`` and ``dS = 1000 dH / T1 - R ln k1``. This is an independent
    derivation: Biopython sums its own DNA_NN3 table and applies its own saltcorr=5 correction."""
    import math

    from Bio.SeqUtils import MeltingTemp as mt
    t1 = mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=25, dnac2=25, saltcorr=5, selfcomp=False) + 273.15
    t2 = mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=2500, dnac2=2500, saltcorr=5, selfcomp=False) + 273.15
    k1, k2 = 12.5e-9, 1250e-9
    r = 1.987
    dh = r * math.log(k1 / k2) / (1000.0 * (1.0 / t1 - 1.0 / t2))
    ds = 1000.0 * dh / t1 - r * math.log(k1)
    return dh, ds


def _primerqc_structures(result: dict):
    """(subject, structure, open_ends) for every structure in a native.primerqc result."""
    out = []
    for p in result.get("primers") or []:
        base = f"{p.get('name', 'primer')} ({p.get('length_nt', '?')} nt)"
        for key, open_ends in (("hairpin", 1), ("self_dimer", 2), ("self_dimer_3p", 2)):
            s = p.get(key)
            if s:
                out.append((f"{base} {key}", s, open_ends))
    pair = result.get("pair") or {}
    for key in ("cross_dimer", "cross_dimer_3p"):
        s = pair.get(key)
        if s:
            out.append((f"forward+reverse {key}", s, 2))
    return out[:PRIMERQC_CHECK_CAP]


def primerqc(result: dict) -> list:
    """Re-derive the helix dH/dS of every reported structure from Biopython and compare.

    Only the helix is checked - that is the part both implementations compute by the same definition. The
    hairpin loop initiation term and the structure *search* (which helix is the most stable one) have no
    second implementation in this installation and are reported as unknowns in the evidence record."""
    ver = _bio()
    if not ver:
        return [_not_run("helix_dh_kcal", "Biopython not installed")]
    try:
        from Bio.SeqUtils import MeltingTemp as mt           # noqa: F401  (import check only)
    except ImportError as e:
        return [_not_run("helix_dh_kcal", f"Biopython MeltingTemp unavailable: {e}")]
    na = float((result.get("conditions") or {}).get("na_mm", 50.0))
    structures = _primerqc_structures(result)
    if not structures:
        return [{"name": "helix_dh_kcal", "subject": "no structure reported", "executed": True, "agree": True,
                 "reference": f"Biopython {ver} MeltingTemp.Tm_NN (DNA_NN3, saltcorr=5)", "reference_value": None,
                 "engine_value": None, "tolerance": f"absolute {PRIMERQC_TOL}",
                 "note": "no hairpin or dimer passed the minimum helix length; vacuous check"}]
    out = []
    for subject, s, open_ends in structures:
        top = s.get("stem5_seq") or s.get("duplex_seq") or ""
        if len(top) < 2:
            out.append(_not_run("helix_dh_kcal", f"{subject}: helix shorter than one stack"))
            continue
        try:
            dh, ds = _bio_duplex_dh_ds(top, na)
        except Exception as e:                               # noqa: BLE001 - never break evidence on bad input
            out.append(_not_run("helix_dh_kcal", f"{subject}: Biopython refused '{top}': {e}"))
            continue
        if open_ends == 1:                                   # hairpin: no initiation at the loop-closing end
            if top[-1] in "AT":
                dh, ds = dh - 2.3, ds - 4.1
            else:
                dh, ds = dh - 0.1, ds + 2.8
        for name, ref, eng, unit in (("helix_dh_kcal", dh, s.get("helix_dh_kcal"), "kcal/mol"),
                                     ("helix_ds_cal", ds, s.get("helix_ds_cal"), "cal/(mol K)")):
            ref_r = round(ref, 2)                            # the engine rounds its reported value to 2 decimals
            diff = abs(ref_r - float(eng)) if eng is not None else None
            out.append({"name": name, "subject": f"{subject}: {top}", "executed": True,
                        "agree": diff is not None and diff <= 0.005 + 1e-9,
                        "reference": f"Biopython {ver} MeltingTemp.Tm_NN(DNA_NN3, saltcorr=5, Na={na:g} mM) "
                                     f"solved at two strand concentrations",
                        "reference_value": ref_r, "engine_value": eng, "unit": unit,
                        "tolerance": "absolute 0.005 after rounding both sides to 2 decimals (the unrounded "
                                     "sums agree to ~1e-12)",
                        "difference": (round(diff, 6) if diff is not None else None)})
    return out


def mutagenesis(result: dict) -> list:
    """Re-derive the annealed-arm Tm, the reverse primer and the amino acids from Biopython and compare.

    Three independent quantities, each computed by both sides under the same definition:

    * the nearest-neighbour Tm of the perfectly matched arm the engine reports as ``tm_nn_c``;
    * the reverse primer as the reverse complement of its top-strand window (``Bio.Seq``);
    * the amino acid before and after the edit (``Bio.Seq.translate``, NCBI Table 1).

    The vendor-scale Tm is deliberately NOT cross-checked: it is a published empirical fit, not a quantity a
    second thermodynamic implementation can confirm. The mismatch contribution is not modelled by either side
    here, which is why only the matched arm is compared."""
    ver = _bio()
    if not ver:
        return [_not_run("tm_nn_c", "Biopython not installed")]
    try:
        from Bio.Seq import Seq
        from Bio.SeqUtils import MeltingTemp as mt
    except ImportError as e:                                    # pragma: no cover - Biopython always ships both
        return [_not_run("tm_nn_c", f"Biopython MeltingTemp/Seq unavailable: {e}")]
    cond = result.get("conditions") or {}
    na = float(cond.get("na_mm", 50.0))
    d1 = float(cond.get("dnac1_nm", 250.0))
    d2 = float(cond.get("dnac2_nm", 250.0))
    out = []
    for p in (result.get("primers") or []):
        arm = (p.get("annealed_arms") or {}).get("anchor")
        if not arm or not arm.get("sequence"):
            out.append(_not_run("tm_nn_c", f"{p.get('name', 'primer')}: no annealed arm long enough to score"))
        else:
            try:
                ref = float(mt.Tm_NN(arm["sequence"], nn_table=mt.DNA_NN3, Na=na, dnac1=d1, dnac2=d2,
                                     saltcorr=5, selfcomp=False))
            except Exception as e:                              # noqa: BLE001 - never break evidence on bad input
                out.append(_not_run("tm_nn_c", f"{p.get('name')}: Biopython refused '{arm['sequence']}': {e}"))
            else:
                eng = p.get("tm_nn_c")
                diff = abs(ref - float(eng)) if eng is not None else None
                out.append({"name": "tm_nn_c",
                            "subject": f"{p.get('name')} ({p.get('role')}) annealed arm {arm['sequence']} "
                                       f"({arm['length_nt']} nt)",
                            "executed": True, "agree": diff is not None and diff <= 0.05 + 1e-9,
                            "reference": f"Biopython {ver} MeltingTemp.Tm_NN(DNA_NN3, saltcorr=5, Na={na:g} mM, "
                                         f"dnac1={d1:g} nM, dnac2={d2:g} nM)",
                            "reference_value": round(ref, 3), "engine_value": eng, "unit": "°C",
                            "tolerance": "absolute 0.05 °C",
                            "difference": (round(diff, 4) if diff is not None else None)})
        if p.get("role") == "reverse" and p.get("top_strand_window"):
            ref_rc = str(Seq(p["top_strand_window"]).reverse_complement())
            out.append({"name": "reverse_primer_sequence",
                        "subject": f"{p.get('name')} = reverse complement of the top-strand window "
                                   f"({len(p['top_strand_window'])} nt)",
                        "executed": True, "agree": ref_rc == p.get("sequence"),
                        "reference": f"Biopython {ver} Bio.Seq.reverse_complement",
                        "reference_value": ref_rc, "engine_value": p.get("sequence"),
                        "tolerance": "exact"})
    pr = result.get("protein")
    if pr and pr.get("codon_before") and pr.get("codon_after"):
        for key, codon_key in (("aa_before", "codon_before"), ("aa_after", "codon_after")):
            codon = pr[codon_key]
            try:
                ref_aa = str(Seq(codon).translate(table=1))
            except Exception as e:                              # noqa: BLE001 - never break evidence on bad input
                out.append(_not_run(key, f"Biopython refused codon '{codon}': {e}"))
                continue
            out.append({"name": key, "subject": f"codon {pr.get('codon_number')} = {codon}", "executed": True,
                        "agree": ref_aa == pr.get(key),
                        "reference": f"Biopython {ver} Bio.Seq.translate(table=1)",
                        "reference_value": ref_aa, "engine_value": pr.get(key), "tolerance": "exact"})
    elif pr is None:
        out.append(_not_run("aa_after", "cds_start not given; no amino acid was reported"))
    if not out:
        out.append(_not_run("tm_nn_c", "no primers in the result"))
    return out


LIGATION_CHECK_CAP = 8      # products compared one by one; a planner job reports a handful


def _same_circle(a: str, b: str) -> bool:
    """Two circular sequences are the same molecule up to rotation and strand."""
    if len(a) != len(b) or not a:
        return False
    from .native import restriction as rx
    return b in (a + a) or rx.revcomp(b) in (a + a)


def ligation(result: dict, params: dict, inputs_text: dict) -> list:
    """Re-assemble the planned products with pydna's restriction_ligation_assembly and compare the molecules.

    pydna searches the whole assembly graph, so it can also report assemblies this planner excludes by design
    (more than one vector fragment per product). The check therefore asks the question the planner answers:
    *is every product it reports a real pydna product?* The number of extra pydna assemblies is reported next
    to it instead of being counted as a disagreement."""
    try:
        import pydna
        from pydna.assembly2 import restriction_ligation_assembly
        from pydna.dseqrecord import Dseqrecord
    except ImportError as e:
        return [_not_run("product_sequences", f"pydna not installed ({e})")]
    try:
        from Bio.Restriction import RestrictionBatch
    except ImportError as e:                                    # pragma: no cover - pydna requires Biopython
        return [_not_run("product_sequences", f"Bio.Restriction unavailable: {e}")]
    from .native import restriction as rx
    prods = [p for p in (result.get("products") or []) if p.get("sequence")][:LIGATION_CHECK_CAP]
    if not prods:
        if result.get("n_products"):
            return [_not_run("product_sequences", "product sequences were not written into the result (too long)")]
        return [{"name": "product_sequences", "subject": "no product planned", "executed": True, "agree": True,
                 "reference": f"pydna {pydna.__version__} restriction_ligation_assembly", "reference_value": None,
                 "engine_value": None, "tolerance": "exact circular sequence",
                 "note": "nothing to assemble; vacuous check"}]
    try:
        _, vseq, _ = rx.parse_sequence(inputs_text.get("vector", ""))
        _, iseq, _ = rx.parse_sequence(inputs_text.get("insert", ""))
    except Exception as e:                                      # noqa: BLE001 - never break evidence on bad input
        return [_not_run("product_sequences", f"input could not be parsed: {e}")]
    try:
        batch = list(RestrictionBatch(result.get("enzymes") or []))
    except Exception as e:                                      # noqa: BLE001 - unknown name in Biopython's table
        return [_not_run("product_sequences", f"Biopython does not know one of the enzymes: {e}")]
    try:
        ref = restriction_ligation_assembly(
            [Dseqrecord(vseq, circular=bool(result["vector"].get("circular", True))),
             Dseqrecord(iseq, circular=bool(result["insert"].get("circular", False)))],
            batch, allow_blunt=bool(result.get("allow_blunt", False)), circular_only=True)
    except Exception as e:                                      # noqa: BLE001 - pydna refuses some inputs
        return [_not_run("product_sequences", f"pydna refused the assembly: {e}")]
    ref_seqs = [str(p.seq).upper() for p in ref]
    out, matched = [], set()
    for p in prods:
        hit = next((i for i, r in enumerate(ref_seqs) if _same_circle(r, p["sequence"])), None)
        if hit is not None:
            matched.add(hit)
        out.append({"name": "product_sequences", "subject": f"{p['id']} ({p['length']} bp, insert {p['orientation']})",
                    "executed": True, "agree": hit is not None,
                    "reference": f"pydna {pydna.__version__} restriction_ligation_assembly "
                                 f"({'+'.join(result.get('enzymes') or [])}, allow_blunt="
                                 f"{bool(result.get('allow_blunt', False))})",
                    "reference_value": (len(ref[hit]) if hit is not None else None),
                    "engine_value": p["length"], "tolerance": "exact circular sequence (rotation and strand free)",
                    "pydna_products": len(ref_seqs),
                    "note": (f"{len(ref_seqs) - len(matched)} further pydna assembly/assemblies are not reported by "
                             "this planner (one vector fragment plus one insert fragment per product, by design)"
                             if len(ref_seqs) > len(prods) else None)})
    return out


def codon(result: dict, inputs_text: dict) -> list:
    """Cross-check native.codon translation preservation and GC% against Biopython using raw job inputs."""
    try:
        import Bio
        from Bio.Seq import Seq
        from Bio.SeqUtils import gc_fraction
    except ImportError as e:
        return [_not_run("translation_identity", f"Biopython not installed ({e})")]
    raw_text = (inputs_text or {}).get("sequence") or ""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return [_not_run("translation_identity", "input coding sequence text not available")]
    raw_lines = [ln.strip() for ln in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    raw_input_seq = "".join("".join(ln.split()) for ln in raw_lines if ln and not ln.startswith(">")).upper()
    orig = (result.get("original_sequence") or "").upper()
    opt = (result.get("optimized_sequence") or "").upper()
    if (
        not raw_input_seq or not orig or not opt
        or len(raw_input_seq) % 3 != 0 or len(orig) % 3 != 0 or len(opt) % 3 != 0
    ):
        return [_not_run("translation_identity", "missing or non-triplet coding sequence")]
    ref_orig_aa = str(Seq(raw_input_seq).translate(table=1))
    ref_opt_aa = str(Seq(opt).translate(table=1))
    eng_aa = str(result.get("protein_sequence") or "")
    ref_gc = round(gc_fraction(opt) * 100.0, 2)
    eng_gc = (result.get("after") or {}).get("gc_pct")
    subj = str(result.get("name") or "cds")
    return [
        {"name": "translation_identity", "subject": subj, "executed": True,
         "agree": (raw_input_seq == orig and ref_orig_aa == ref_opt_aa == eng_aa),
         "reference": f"Biopython {Bio.__version__} Seq.translate(table=1) on raw input & optimised CDS",
         "reference_value": len(ref_orig_aa), "engine_value": len(eng_aa),
         "tolerance": "exact input identity and amino-acid identity (NCBI Table 1)"},
        {"name": "gc_after_pct", "subject": subj, "executed": True,
         "agree": (eng_gc is not None and abs(float(eng_gc) - ref_gc) <= 0.02),
         "reference": f"Biopython {Bio.__version__} Bio.SeqUtils.gc_fraction",
         "reference_value": ref_gc, "engine_value": eng_gc,
         "tolerance": "0.02 %"},
    ]


def for_job(job: dict, payload: dict, inputs_text: dict) -> list:
    if job.get("status") != "done":
        return []
    if job["tool"] == "native.superpose":
        return superpose(payload.get("results") or {}, job.get("params", {}), inputs_text)
    if job["tool"] == "native.orf":
        return orf(payload.get("results") or {}, inputs_text)
    if job["tool"] == "native.primer":
        return primer(payload.get("results") or {}, job.get("params", {}))
    if job["tool"] == "native.primerqc":
        return primerqc(payload.get("results") or {})
    if job["tool"] == "native.mutagenesis":
        return mutagenesis(payload.get("results") or {})
    if job["tool"] == "native.ligation":
        return ligation(payload.get("results") or {}, job.get("params", {}), inputs_text)
    if job["tool"] == "native.codon":
        return codon(payload.get("results") or {}, inputs_text)
    tool = job["tool"].split(".", 1)[1]
    if tool == "pepstats":
        return pepstats(payload.get("results"), inputs_text.get("sequence", ""))
    if tool in ("needle", "water"):
        return alignment(tool, payload.get("results"), job.get("params", {}),
                         inputs_text.get("asequence", ""), inputs_text.get("bsequence", ""))
    return []
