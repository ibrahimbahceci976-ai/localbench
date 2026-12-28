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
        # Coordinates are 1-based on the forward strand for both strands (start <= end always holds), so a
        # minus-strand ORF is read from the reverse complement of its span. Biopython does the complementing
        # as well as the translation, which keeps the whole reference side independent of the engine.
        minus = o.get("strand", 1) == -1
        span = Seq(seq[o["start"] - 1: o["end"]])
        if minus:
            span = span.reverse_complement()
        nt = str(span)
        try:
            translation = str(span.translate(table=table))
        except Exception as e:                              # noqa: BLE001
            out.append(_not_run("protein_translation", f"{o['id']}: Biopython refused the span: {e}"))
            continue
        expected = ("M" + translation[1:-1]) if translation else ""
        complete = translation.endswith("*") and "*" not in translation[:-1]
        call = "Seq.reverse_complement().translate" if minus else "Seq.translate"
        out.append({"name": "protein_translation", "subject": f"{o['id']} ({o['frame']}:{o['start']}-{o['end']})",
                    "executed": True, "agree": bool(complete and o["protein"] == expected),
                    "reference": f"Biopython {ver} {call}(table={table}) on {len(nt)} nt",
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


PCR_CHECK_CAP = 8
ASSEMBLY_CHECK_CAP = 8


def _same_molecule(a: str, b: str, circular: bool) -> bool:
    if circular:
        return _same_circle(a, b)
    from .native import restriction as rx
    return a == b or a == rx.revcomp(b)


def pcr(result: dict, inputs_text: dict) -> list:
    """Re-amplify with pydna's Anneal/pcr on the same template and primers and compare the amplicons.

    pydna's ``limit`` is the same idea as this tool's ``min_anneal``: the shortest exact 3' footprint it will
    accept. Products are compared as sequences, not just lengths, because a tail is copied into the product
    and a wrong coordinate would still give the right length."""
    try:
        import pydna
        from pydna.amplify import Anneal
        from pydna.dseqrecord import Dseqrecord
        from pydna.primer import Primer
    except ImportError as e:
        return [_not_run("amplicon_sequences", f"pydna not installed ({e})")]
    from .native import pcr as native_pcr
    prods = [p for p in (result.get("products") or []) if p.get("sequence")][:PCR_CHECK_CAP]
    circular = bool((result.get("template") or {}).get("circular"))
    limit = int((result.get("conditions") or {}).get("min_anneal") or native_pcr.DEFAULT_MIN_ANNEAL)
    try:
        _, tseq, _ = native_pcr.parse_template(inputs_text.get("template", ""))
        primers = native_pcr.parse_primers(inputs_text.get("primers", ""))
    except Exception as e:                                      # noqa: BLE001 - never break evidence on bad input
        return [_not_run("amplicon_sequences", f"input could not be parsed: {e}")]
    try:
        ann = Anneal([Primer(p["sequence"], id=p["id"]) for p in primers],
                     Dseqrecord(tseq, circular=circular), limit=limit)
        ref_seqs = [str(a.seq).upper() for a in ann.products]
    except Exception as e:                                      # noqa: BLE001 - pydna refuses some inputs
        return [_not_run("amplicon_sequences", f"pydna refused the amplification: {e}")]
    ref = f"pydna {pydna.__version__} Anneal/pcr (limit={limit}, circular={circular})"
    if not prods:
        if result.get("n_products"):
            return [_not_run("amplicon_sequences", "product sequences were not written into the result (too long)")]
        return [{"name": "amplicon_sequences", "subject": "no product predicted", "executed": True,
                 "agree": not ref_seqs, "reference": ref, "reference_value": len(ref_seqs),
                 "engine_value": 0, "tolerance": "exact sequence",
                 "note": "both engines predict no amplicon" if not ref_seqs else
                         "pydna predicts an amplicon this engine does not"}]
    out, matched = [], set()
    for p in prods:
        hit = next((i for i, r in enumerate(ref_seqs)
                    if i not in matched and _same_molecule(r, p["sequence"], False)), None)
        if hit is not None:
            matched.add(hit)
        out.append({"name": "amplicon_sequences",
                    "subject": f"{p['id']} ({p['length']} bp, {p['forward_primer']} x {p['reverse_primer']})",
                    "executed": True, "agree": hit is not None, "reference": ref,
                    "reference_value": (len(ref_seqs[hit]) if hit is not None else None),
                    "engine_value": p["length"], "tolerance": "exact sequence (5' tails included)",
                    "pydna_products": len(ref_seqs),
                    "note": (f"pydna reports {len(ref_seqs)} amplicon(s), this engine {len(prods)}"
                             if len(ref_seqs) != len(prods) else None)})
    return out


def assembly(result: dict, inputs_text: dict) -> list:
    """Re-assemble with pydna's gibson_assembly / golden_gate_assembly and compare the products."""
    try:
        import pydna
        from pydna.assembly2 import gibson_assembly, golden_gate_assembly
        from pydna.dseqrecord import Dseqrecord
    except ImportError as e:
        return [_not_run("assembly_sequences", f"pydna not installed ({e})")]
    from .native import assembly as native_asm
    method = result.get("method")
    circular = result.get("topology") == "circular"
    cond = result.get("conditions") or {}
    try:
        frags = native_asm.parse_fragments(inputs_text.get("fragments", ""))
    except Exception as e:                                      # noqa: BLE001 - never break evidence on bad input
        return [_not_run("assembly_sequences", f"input could not be parsed: {e}")]
    recs = [Dseqrecord(f["sequence"], circular=bool(cond.get("fragments_circular"))) for f in frags]
    try:
        if method == "gibson":
            limit = int(cond.get("min_overlap") or 15)
            ref_recs = gibson_assembly(recs, limit=limit, circular_only=circular)
            ref = f"pydna {pydna.__version__} gibson_assembly (limit={limit}, circular_only={circular})"
        else:
            from Bio.Restriction import RestrictionBatch
            batch = list(RestrictionBatch([cond.get("enzyme") or "BsaI"]))
            ref_recs = golden_gate_assembly(recs, batch, allow_blunt=False, circular_only=circular)
            ref = (f"pydna {pydna.__version__} golden_gate_assembly ({cond.get('enzyme')}, allow_blunt=False, "
                   f"circular_only={circular})")
    except Exception as e:                                      # noqa: BLE001 - pydna refuses some inputs
        return [_not_run("assembly_sequences", f"pydna refused the assembly: {e}")]
    ref_seqs = [str(r.seq).upper() for r in ref_recs]
    asms = [a for a in (result.get("assemblies") or []) if a.get("sequence")][:ASSEMBLY_CHECK_CAP]
    if not asms:
        if result.get("n_assemblies"):
            return [_not_run("assembly_sequences", "product sequences were not written into the result (too long)")]
        return [{"name": "assembly_sequences", "subject": "no assembly planned", "executed": True,
                 "agree": not ref_seqs, "reference": ref, "reference_value": len(ref_seqs), "engine_value": 0,
                 "tolerance": "exact sequence",
                 "note": "both engines find no product" if not ref_seqs else
                         "pydna finds a product this engine does not"}]
    out, matched = [], set()
    for i, a in enumerate(asms, 1):
        hit = next((k for k, r in enumerate(ref_seqs)
                    if k not in matched and _same_molecule(r, a["sequence"], circular)), None)
        if hit is not None:
            matched.add(hit)
        order = "+".join(f"{o['name']}({o['orientation']})" for o in a["order"])
        out.append({"name": "assembly_sequences", "subject": f"A{i} ({a['length']} bp {a['topology']}, {order})",
                    "executed": True, "agree": hit is not None, "reference": ref,
                    "reference_value": (len(ref_seqs[hit]) if hit is not None else None),
                    "engine_value": a["length"],
                    "tolerance": ("exact circular sequence (rotation and strand free)" if circular
                                  else "exact sequence (strand free)"),
                    "pydna_products": len(ref_seqs),
                    "note": (f"pydna reports {len(ref_seqs)} assembly/assemblies, this engine {len(asms)}"
                             if len(ref_seqs) != len(asms) else None)})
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


def sanger(result: dict, inputs_text: dict) -> list:
    """Re-read the .ab1 with Biopython and re-derive the read, the quality window and the alignment score.

    Four quantities, each produced twice by fully separate code:

    * **base calls and quality window** — ``Bio.SeqIO`` ``abi`` parses the same file, and the engine's trim
      offsets are applied to *its* calls; the result must be the engine's read (reverse complemented with
      ``Bio.Seq`` when the engine turned the read around), and the mean of its qualities must be the
      engine's ``trim.mean_qv``.
    * **trim window** — ``abi-trim`` is Biopython's own Mott implementation. It is expected to return exactly
      the engine's window minus its final base (its cumulative-score argmax is dropped, see
      ``Bio/SeqIO/AbiIO.py``), so the check is "Biopython's trimmed read is a prefix of ours, one base
      shorter". A difference anywhere else is a real disagreement.
    * **alignment score** — ``Bio.Align.PairwiseAligner`` with the same match/mismatch and affine gap model
      and free query end gaps (the glocal case).

    Nothing here re-calls bases: both sides read the instrument's calls. That is the honest limit of the
    comparison and it is stated in the tool's limitations, not hidden.
    """
    ver = _bio()
    if not ver:
        return [_not_run("base_calls", "Biopython not installed")]
    import base64
    import binascii
    import io
    try:
        from Bio import SeqIO
        from Bio.Align import PairwiseAligner
        from Bio.Seq import Seq
    except ImportError as e:                                    # pragma: no cover - Biopython always ships these
        return [_not_run("base_calls", f"Biopython SeqIO/Align unavailable: {e}")]

    raw = (inputs_text.get("trace") or "").strip()
    if "," in raw[:120] and raw[:5] == "data:":
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode("".join(raw.split()), validate=True)
    except (binascii.Error, ValueError) as e:
        return [_not_run("base_calls", f"trace input is not base64 text: {e}")]
    if data[:4] != b"ABIF":
        return [_not_run("base_calls", "trace input is not an ABIF file")]
    try:
        rec = SeqIO.read(io.BytesIO(data), "abi")
        trimmed = SeqIO.read(io.BytesIO(data), "abi-trim")
    except Exception as e:                                      # noqa: BLE001 - never break evidence on bad input
        return [_not_run("base_calls", f"Biopython refused the trace: {e}")]

    calls = str(rec.seq).upper()
    quals = list(rec.letter_annotations.get("phred_quality") or [])
    trim = result.get("trim") or {}
    read = result.get("read") or {}
    start, end = int(trim.get("start") or 0), int(trim.get("end") or 0)
    window = calls[max(0, start - 1):end] if end > start - 1 >= 0 else ""
    eng_read = str(read.get("sequence") or "").upper()
    ref_read = str(Seq(window).reverse_complement()).upper() if read.get("reverse_complemented") else window
    qwin = quals[max(0, start - 1):end]
    ref_mean = round(sum(qwin) / len(qwin), 2) if qwin else None
    bio_trim = str(trimmed.seq).upper()
    subj = str(read.get("name") or "okuma")
    # abi-trim keeps our window minus its last base, but only when both sides use the same rule: Biopython's
    # implementation hard-codes cutoff 0.05 and a 20 nt minimum, so another setting makes the two windows
    # different by definition and the check is reported as not run rather than as a disagreement.
    same_rule = abs(float(trim.get("cutoff", 0.05)) - 0.05) < 1e-12 and int(trim.get("min_length_nt", 20)) == 20
    trim_agrees = bio_trim == window[:-1]

    if not window:
        # the quality trim left nothing: both sides agree there is no read, but there is no sequence to
        # compare, so the two sequence checks are reported as not run instead of as a false disagreement
        no_window = "quality trim left no window, so there is no read to compare"
        return [_not_run("base_calls", no_window), _not_run("quality_window_mean_qv", no_window),
                {"name": "trim_window", "subject": f"{subj} Mott cutoff {trim.get('cutoff')}", "executed": True,
                 "agree": bio_trim == "", "reference": f"Biopython {ver} Bio.SeqIO 'abi-trim'",
                 "reference_value": len(bio_trim), "engine_value": 0,
                 "tolerance": "both sides must reject the whole read"},
                _not_run("alignment_score", no_window)]
    out = [
        {"name": "base_calls", "subject": f"{subj} ({len(calls)} çağrı)", "executed": True,
         "agree": bool(eng_read) and eng_read == ref_read,
         "reference": f"Biopython {ver} Bio.SeqIO 'abi' calls, cut to the engine's trim window"
                      + (" and reverse complemented (Bio.Seq)" if read.get("reverse_complemented") else ""),
         "reference_value": len(ref_read), "engine_value": len(eng_read),
         "tolerance": "exact sequence identity"},
        {"name": "quality_window_mean_qv", "subject": subj, "executed": True,
         "agree": (ref_mean is not None and trim.get("mean_qv") is not None
                   and abs(float(trim["mean_qv"]) - ref_mean) <= 0.01),
         "reference": f"Biopython {ver} phred_quality over the same window",
         "reference_value": ref_mean, "engine_value": trim.get("mean_qv"),
         "tolerance": "0.01 Q"},
        {"name": "trim_window", "subject": f"{subj} Mott cutoff {trim.get('cutoff')}", "executed": True,
         "agree": trim_agrees,
         "reference": f"Biopython {ver} Bio.SeqIO 'abi-trim' (expected: our window minus its last base)",
         "reference_value": len(bio_trim), "engine_value": len(window),
         "tolerance": "prefix identity, length difference exactly 1 base"}
        if same_rule else
        _not_run("trim_window", f"Biopython 'abi-trim' is fixed at cutoff 0.05 and 20 nt; this run used "
                                f"cutoff {trim.get('cutoff')} and {trim.get('min_length_nt')} nt"),
    ]

    aln = result.get("alignment")
    reference_seq = ""
    ref_raw = (inputs_text.get("reference") or "").strip()
    if ref_raw:
        lines = [ln.strip() for ln in ref_raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        first = True
        for ln in lines:
            if ln.startswith(">"):
                if not first:
                    break
                first = False
                continue
            first = False
            reference_seq += "".join(ln.split())
        reference_seq = reference_seq.upper()
    if not aln or not reference_seq or not eng_read:
        out.append(_not_run("alignment_score", "no reference sequence was given, so nothing was aligned"))
        return out
    cond = result.get("conditions") or {}
    a = PairwiseAligner()
    a.mode = "global"
    a.match_score = float(cond.get("match", 5))
    a.mismatch_score = float(cond.get("mismatch", -4))
    a.open_gap_score = float(cond.get("gap_open", -10))
    a.extend_gap_score = float(cond.get("gap_extend", -1))
    a.query_end_gap_score = 0.0                 # glocal: the short read is anchored, the reference ends are free
    try:
        ref_score = float(a.score(reference_seq, eng_read))
    except Exception as e:                                      # noqa: BLE001
        out.append(_not_run("alignment_score", f"Biopython refused the pair: {e}"))
        return out
    out.append({"name": "alignment_score", "subject": f"{subj} vs {(result.get('reference') or {}).get('name')}",
                "executed": True,
                "agree": abs(ref_score - float(aln.get("score", 0))) <= 1e-9,
                "reference": f"Biopython {ver} Bio.Align.PairwiseAligner, same affine gap model, "
                             "free query end gaps",
                "reference_value": ref_score, "engine_value": aln.get("score"),
                "tolerance": "exact (integer scores)"})
    return out


MSA_PAIR_CAP = 10           # leaf pairs scored by the oracle; keeps the evidence record small on 50 sequences


def msa(result: dict, params: dict, inputs_text: dict) -> list:
    """Two independent checks on a progressive alignment.

    1. ``sequences_preserved``: every aligned row, with its gaps removed, is the input sequence again. This
       needs no second implementation - it is the one property an alignment may never break.
    2. ``pairwise_score``: the engine's own optimal pairwise score for up to ``MSA_PAIR_CAP`` leaf pairs,
       against ``Bio.Align.PairwiseAligner`` with the same matrix and the same affine gap model. This checks
       the dynamic-programming kernel the progressive stage is built on.

    The progressive alignment itself is NOT cross-checked: no second progressive aligner is bundled, and a
    progressive result is not claimed to be optimal."""
    from .native import msa as native_msa
    out: list = []
    rows = result.get("sequences") or []
    try:
        recs = native_msa.parse_fasta(inputs_text.get("sequences", ""))
    except Exception as e:                                      # noqa: BLE001
        return [_not_run("sequences_preserved", f"input could not be re-parsed: {e}")]
    if len(recs) != len(rows):
        return [_not_run("sequences_preserved", "input record count does not match the result")]
    try:
        cfg = native_msa.parse_conditions(params, recs)
        sub, letters = native_msa.substitution(cfg)
    except Exception as e:                                      # noqa: BLE001
        return [_not_run("sequences_preserved", f"conditions could not be rebuilt: {e}")]
    bare = []
    for rec, row in zip(recs, rows):
        want = native_msa.canonical(rec["sequence"], letters, cfg["seq_type"])
        got = str(row.get("aligned", "")).replace(native_msa.GAP, "")
        bare.append(got)
        if got != want:
            out.append({"name": "sequences_preserved", "subject": row.get("label"), "executed": True,
                        "agree": False, "reference": "the input sequence itself (exact)",
                        "reference_value": len(want), "engine_value": len(got), "tolerance": "exact"})
    if not out:
        total = sum(len(s) for s in bare)
        out.append({"name": "sequences_preserved", "subject": f"{len(recs)} sequences", "executed": True,
                    "agree": True, "reference": "the input sequences themselves (exact)",
                    "reference_value": total, "engine_value": total,
                    "tolerance": "exact (residue by residue)"})
    ver = _bio()
    if not ver:
        out.append(_not_run("pairwise_score", "Biopython not installed"))
        return out
    try:
        from Bio.Align import PairwiseAligner, substitution_matrices
    except ImportError as e:
        out.append(_not_run("pairwise_score", f"Biopython aligner unavailable: {e}"))
        return out
    a = PairwiseAligner()
    a.mode = "global"
    a.open_gap_score = float(cfg["gap_open"])
    a.extend_gap_score = float(cfg["gap_extend"])
    if cfg["seq_type"] == "protein":
        try:
            bio_matrix = substitution_matrices.load(cfg["matrix"])
        except Exception as e:                                  # noqa: BLE001
            out.append(_not_run("pairwise_score", f"Biopython has no matrix {cfg['matrix']}: {e}"))
            return out
        a.substitution_matrix = bio_matrix
        model = cfg["matrix"]
        allowed = set("".join(bio_matrix.alphabet))
    else:
        # Our nucleotide table scores every ambiguous base 0 against everything (itself included) and reads
        # T as U; match_score/mismatch_score cannot express that, so such pairs are not claimed here.
        a.match_score = float(cfg["match"])
        a.mismatch_score = float(cfg["mismatch"])
        model = f"match +{cfg['match']} / mismatch {cfg['mismatch']}"
        allowed = set("ACGT")
    pairs = [(i, j) for i in range(len(recs)) for j in range(i + 1, len(recs))][:MSA_PAIR_CAP]
    if not pairs:
        out.append(_not_run("pairwise_score", "fewer than two sequences"))
        return out
    for i, j in pairs:
        sa, sb = bare[i], bare[j]
        subj = f"{rows[i].get('label')} vs {rows[j].get('label')}"
        if set(sa + sb) - allowed:
            out.append(_not_run("pairwise_score", f"{subj}: letters outside {''.join(sorted(allowed))} are "
                                                  "scored by a rule with no Biopython equivalent"))
            continue
        try:
            ref = float(a.score(sa, sb))
        except Exception as e:                                  # noqa: BLE001
            out.append(_not_run("pairwise_score", f"{subj}: Biopython refused the pair: {e}"))
            continue
        eng = native_msa.pairwise_score(sa, sb, cfg, sub)
        out.append({"name": "pairwise_score", "subject": subj, "executed": True,
                    "agree": abs(ref - eng) <= 1e-9,
                    "reference": f"Biopython {ver} Bio.Align.PairwiseAligner (global, {model}, "
                                 f"open {cfg['gap_open']}, extend {cfg['gap_extend']})",
                    "reference_value": ref, "engine_value": eng, "tolerance": "exact (integer scores)"})
    return out


#: How many HSPs are re-derived with Biopython; the rest are covered by the engine's own recount.
BLAST_HIT_CAP = 40


def blast(result: dict, params: dict, inputs_text: dict) -> list:
    """Re-derive each reported HSP from the input sequences, independently of the engine.

    BLAST+ is the reference implementation of its own search, so there is no second program to ask "did
    you find the right hits?" - a heuristic search has no ground truth here. What *can* be checked is every
    number BLAST prints about a hit it reported, and that is what this does, with Biopython instead of the
    engine's own helpers:

    1. ``hit_letters``: the aligned strings, gaps removed, must be exactly the input residues at the
       reported coordinates - with ``Bio.Seq.reverse_complement`` for a minus-strand hit, not the engine's
       own complement table. A coordinate or strand slip shows up here.
    2. ``hit_identity``: identity, alignment length and mismatches recounted column by column with
       ``collections.Counter`` over the aligned pair, against the percentages BLAST printed.

    Neither check can bless a *missing* hit: a seed-based search may report nothing for a real similarity,
    which is a limitation of the method, not a defect this cross-check could detect."""
    from .native import blast as native_blast
    hits = result.get("hits") or []
    if not hits:
        return [_not_run("hit_letters", "the search reported no hit above the thresholds: nothing to verify")]
    try:
        query = {r["label"]: r["sequence"]
                 for r in native_blast.parse_fasta(inputs_text.get("query", ""), "query",
                                                   native_blast.MAX_QUERIES, native_blast.MAX_QUERY_LENGTH,
                                                   native_blast.MAX_QUERY_TOTAL)}
        subject = {r["label"]: r["sequence"]
                   for r in native_blast.parse_fasta(inputs_text.get("subject", ""), "subject",
                                                     native_blast.MAX_SUBJECTS,
                                                     native_blast.MAX_SUBJECT_LENGTH,
                                                     native_blast.MAX_SUBJECT_TOTAL)}
    except Exception as e:                                      # noqa: BLE001
        return [_not_run("hit_letters", f"input could not be re-parsed: {e}")]
    ver = _bio()
    if not ver:
        return [_not_run("hit_letters", "Biopython not installed")]
    try:
        from Bio.Seq import Seq
    except ImportError as e:
        return [_not_run("hit_letters", f"Biopython Seq unavailable: {e}")]
    import collections

    out: list = []
    checked = hits[:BLAST_HIT_CAP]
    bad_letters: list[str] = []
    for h in checked:
        q_seq, s_seq = query.get(h["query"]), subject.get(h["subject"])
        if q_seq is None or s_seq is None:
            bad_letters.append(f"{h['id']} (record not in the input)")
            continue
        q_bare = str(h["query_aligned"]).replace("-", "")
        s_bare = str(h["subject_aligned"]).replace("-", "")
        want_q = q_seq[h["q_start"] - 1:h["q_end"]]
        lo, hi = sorted((h["s_start"], h["s_end"]))
        want_s = s_seq[lo - 1:hi]
        if h["strand"] == "minus":
            want_s = str(Seq(want_s).reverse_complement())
        if q_bare != want_q:
            bad_letters.append(f"{h['id']} (query {h['q_start']}-{h['q_end']})")
        elif s_bare != want_s:
            bad_letters.append(f"{h['id']} (subject {h['s_start']}-{h['s_end']} {h['strand']})")
    ref = (f"Biopython {ver} Bio.Seq.reverse_complement + the input residues at the reported coordinates"
           if any(h["strand"] == "minus" for h in checked)
           else f"the input residues at the reported coordinates (Biopython {ver} available)")
    out.append({"name": "hit_letters",
                "subject": f"{len(checked)} of {len(hits)} HSPs" if len(checked) < len(hits)
                           else f"{len(checked)} HSPs",
                "executed": True, "agree": not bad_letters, "reference": ref,
                "reference_value": len(checked), "engine_value": len(checked) - len(bad_letters),
                "tolerance": "exact (residue by residue)",
                **({"detail": "; ".join(bad_letters[:5])} if bad_letters else {})})

    disagreed: list[str] = []
    for h in checked:
        pair = list(zip(str(h["query_aligned"]), str(h["subject_aligned"])))
        if len(pair) != len(str(h["query_aligned"])) or not pair:
            disagreed.append(f"{h['id']} (aligned strings of unequal length)")
            continue
        counts = collections.Counter("gap" if "-" in (a, b) else ("match" if a == b else "mismatch")
                                     for a, b in pair)
        ident = round(counts["match"] * 100.0 / len(pair), 3)
        if abs(float(h["identity"]) - ident) > 0.1:
            disagreed.append(f"{h['id']} (identity {h['identity']} vs {ident})")
        elif int(h["length"]) != len(pair):
            disagreed.append(f"{h['id']} (length {h['length']} vs {len(pair)})")
        elif int(h["mismatches"]) != counts["mismatch"]:
            disagreed.append(f"{h['id']} (mismatches {h['mismatches']} vs {counts['mismatch']})")
    out.append({"name": "hit_identity",
                "subject": f"{len(checked)} of {len(hits)} HSPs" if len(checked) < len(hits)
                           else f"{len(checked)} HSPs",
                "executed": True, "agree": not disagreed,
                "reference": "identity, alignment length and mismatches recounted from BLAST's own aligned "
                             "strings with collections.Counter",
                "reference_value": len(checked), "engine_value": len(checked) - len(disagreed),
                "tolerance": "identity 0.1 percentage points, counts exact",
                **({"detail": "; ".join(disagreed[:5])} if disagreed else {})})
    return out


def accession(result: dict, inputs_text: dict) -> list:
    """Re-read the supplied record with Biopython and with the record's own checksum.

    There is nothing to cross-check about a fetch URL: it is generated text, and this tool never calls
    it. What can be checked is the half that produces numbers — the record the user downloaded:

    1. ``record_fields``: the accession, version, sequence length and the sequence letters of every
       parsed record, against ``Bio.SeqIO`` reading the same bytes (``genbank`` for GenBank, ``swiss``
       for a UniProt flat file, ``fasta`` for FASTA). A field this engine reads out of the wrong line
       shows up here.
    2. ``record_crc64``: the CRC64 the engine recomputed from the letters, against
       ``Bio.SeqUtils.CheckSum.crc64`` — and, for a UniProt record, against the checksum the file
       prints for itself. That is an independent integrity statement from the database itself.

    Neither check can say the accession *exists*, or that the file came from the database it claims:
    offline, the accession match and the file's own checksum are the whole of the evidence."""
    import io

    records = result.get("records") or []
    if not records:
        return [_not_run("record_fields", "no record was supplied: there is nothing to re-parse "
                                          "(the fetch plan is generated text and is never called)")]
    ver = _bio()
    if not ver:
        return [_not_run("record_fields", "Biopython not installed")]
    fmt = {"genbank": "genbank", "uniprot-text": "swiss", "fasta": "fasta"}.get(result.get("record_format"))
    if not fmt:
        return [_not_run("record_fields", f"Biopython has no reader for a "
                                          f"{result.get('record_format')!r} record in this role")]
    text = inputs_text.get("record", "")
    try:
        from Bio import SeqIO
        from Bio.SeqUtils.CheckSum import crc64 as bio_crc64
        bio = list(SeqIO.parse(io.StringIO(text), fmt))
    except Exception as e:                                      # noqa: BLE001
        return [_not_run("record_fields", f"Biopython could not re-parse the record: {e}")]
    if len(bio) != len(records):
        return [{"name": "record_fields", "subject": f"{result.get('record_format')} input",
                 "executed": True, "agree": False,
                 "reference": f"Biopython {ver} Bio.SeqIO '{fmt}'", "reference_value": len(bio),
                 "engine_value": len(records), "tolerance": "exact",
                 "detail": "the two readers disagree on how many records the file contains"}]

    bad: list = []
    for mine, theirs in zip(records, bio):
        label = mine.get("accession") or mine.get("name") or theirs.id
        their_id = theirs.id or ""
        their_base, _, their_ver = their_id.rpartition(".")
        if not (their_ver.isdigit() and their_base):
            their_base, their_ver = their_id, ""
        # a FASTA header keeps its database prefix; compare on the part this engine extracted
        names = {their_base.upper(), their_id.upper(), (theirs.name or "").upper()}
        names |= {p.upper() for p in their_id.split("|") if p}
        if (mine.get("accession") or "").upper() not in names:
            bad.append(f"{label}: accession {mine.get('accession')!r} vs Biopython {their_id!r}")
            continue
        if mine.get("version") and their_ver and mine["version"] != their_ver:
            bad.append(f"{label}: version .{mine['version']} vs Biopython .{their_ver}")
            continue
        if (mine.get("sequence") or "").upper() != str(theirs.seq).upper():
            bad.append(f"{label}: sequence differs ({len(mine.get('sequence') or '')} vs "
                       f"{len(theirs.seq)} letters)")
    out = [{"name": "record_fields", "subject": f"{len(records)} record(s), "
                                                f"{result.get('record_format')}",
            "executed": True, "agree": not bad,
            "reference": f"Biopython {ver} Bio.SeqIO '{fmt}' on the same bytes",
            "reference_value": len(bio), "engine_value": len(records) - len(bad),
            "tolerance": "exact (accession, version and every sequence letter)",
            **({"detail": "; ".join(bad[:5])} if bad else {})}]

    prov = result.get("provenance") or {}
    checked = [r for r in (prov.get("records") or []) if r.get("crc64")]
    if not checked:
        out.append(_not_run("record_crc64", "no record carried a sequence to checksum"))
        return out
    wrong: list = []
    for r, theirs in zip(prov["records"], bio):
        if not r.get("crc64"):
            continue
        want = bio_crc64(str(theirs.seq)).replace("CRC-", "")
        if r["crc64"] != want:
            wrong.append(f"{r.get('accession') or r.get('name')}: {r['crc64']} vs Biopython {want}")
    declared = [c for rec in records for c in check_record_claims(rec)]
    for name, want, got in declared:
        if want != got:
            wrong.append(f"{name}: the file declares {want}, the letters give {got}")
    out.append({"name": "record_crc64", "subject": f"{len(checked)} sequence(s)",
                "executed": True, "agree": not wrong,
                "reference": f"Biopython {ver} Bio.SeqUtils.CheckSum.crc64"
                             + (" and the CRC64 the UniProt file prints for itself"
                                if result.get("record_format") == "uniprot-text" else ""),
                "reference_value": len(checked), "engine_value": len(checked) - len(wrong),
                "tolerance": "exact (16 hex digits)",
                **({"detail": "; ".join(wrong[:5])} if wrong else {})})
    return out


def check_record_claims(rec: dict) -> list:
    """(label, declared, computed) for every checksum a record states about itself."""
    out = []
    if rec.get("source_format") == "uniprot-text" and rec.get("declared_crc64"):
        from .native import accession as native_accession
        out.append((rec.get("accession") or rec.get("name") or "record", rec["declared_crc64"],
                    native_accession.crc64(rec.get("sequence") or "")))
    return out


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
    if job["tool"] == "native.sanger":
        return sanger(payload.get("results") or {}, inputs_text)
    if job["tool"] == "native.pcr":
        return pcr(payload.get("results") or {}, inputs_text)
    if job["tool"] == "native.assembly":
        return assembly(payload.get("results") or {}, inputs_text)
    if job["tool"] == "native.msa":
        return msa(payload.get("results") or {}, job.get("params", {}), inputs_text)
    if job["tool"] == "native.blast":
        return blast(payload.get("results") or {}, job.get("params", {}), inputs_text)
    if job["tool"] == "native.accession":
        return accession(payload.get("results") or {}, inputs_text)
    tool = job["tool"].split(".", 1)[1]
    if tool == "pepstats":
        return pepstats(payload.get("results"), inputs_text.get("sequence", ""))
    if tool in ("needle", "water"):
        return alignment(tool, payload.get("results"), job.get("params", {}),
                         inputs_text.get("asequence", ""), inputs_text.get("bsequence", ""))
    return []
