"""native.primerqc: hairpin / dimer thermodynamics against Biopython, frozen primer3 comparisons, and limits.

Biopython and primer3 are test-time oracles only: the tool itself imports nothing but the standard library
(and ``localbench.native.primer`` for the shared nearest-neighbour table).

The exactly verifiable quantity is the helix: Biopython ``Tm_NN`` is called at two strand concentrations and
the two-state equation is solved for dH and dS, which must match the engine to ~1e-6. primer3's dG is a
*different model* (it stacks dangling ends and the first loop base); the measured gap is asserted as a range,
not as agreement, so that a future change which accidentally starts matching primer3 is noticed too.
"""
import json
import math
import random

import pytest

from localbench import crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import examples_data, primerqc, registry
from localbench.native.base import ToolError

GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "primerqc_primer3.json")
                    .read_text(encoding="utf-8"))
DEMO = examples_data.primerqc_demo_fasta()
CLEAN = examples_data.primer_demo_fasta()


def random_primer(rng, length):
    gc = rng.uniform(0.35, 0.65)
    return "".join(rng.choice("GC") if rng.random() < gc else rng.choice("AT") for _ in range(length))


def bio_helix(seq, na_mm=50.0, open_ends=2):
    """Helix dH/dS from Biopython, with the loop-closing initiation term removed when open_ends == 1."""
    mt = pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    t1 = mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=25, dnac2=25, saltcorr=5, selfcomp=False) + 273.15
    t2 = mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na_mm, dnac1=2500, dnac2=2500, saltcorr=5, selfcomp=False) + 273.15
    k1, k2 = 12.5e-9, 1250e-9
    r = 1.987
    dh = r * math.log(k1 / k2) / (1000.0 * (1.0 / t1 - 1.0 / t2))
    ds = 1000.0 * dh / t1 - r * math.log(k1)
    if open_ends == 1:
        dh, ds = (dh - 2.3, ds - 4.1) if seq[-1] in "AT" else (dh - 0.1, ds + 2.8)
    return dh, ds


# --------------------------------------------------------------------------- contract


def test_registry_lists_the_tool_and_its_contract():
    assert "native.primerqc" in registry.ids() and registry.ids() == sorted(registry.ids())
    spec = registry.describe("native.primerqc")
    assert spec["backend"] == "python:localbench.native.primerqc"
    assert [p["name"] for p in spec["params"]] == [
        "primers", "assay", "temp_c", "na_mm", "dnac1_nm", "dnac2_nm", "min_stem_bp", "min_loop_nt",
        "hairpin_dg_limit", "dimer_dg_limit", "dimer_3p_dg_limit", "amplicon_bp"]
    t = registry.get("native.primerqc")
    assert t.validation["test"] == "tests/test_native_primerqc.py"
    assert "Biopython" in t.validation["oracle"] and t.validation["golden"].endswith("primerqc_primer3.json")
    assert "no second implementation" in t.validation["oracle"]
    assert any("SantaLucia" in r and "Hicks" in r for r in t.references)
    assert any("primer3" in r and "test-time" in r for r in t.references)
    assert [o["name"] for o in spec["outputs"]] == ["result.json", "structures.txt"]
    # Guided mode only shows parameter/standard levels; the salt and search knobs stay advanced.
    levels = {p["name"]: p["level"] for p in spec["params"]}
    assert levels["primers"] == "parameter" and levels["assay"] == "parameter"
    assert levels["na_mm"] == "advanced" and levels["min_stem_bp"] == "advanced"


def test_the_tool_imports_no_third_party_module():
    """Only the import statements count: the docstring names Biopython and primer3 on purpose."""
    import ast
    tree = ast.parse((ROOT / "engine" / "localbench" / "native" / "primerqc.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0] if node.level == 0 else "")
    assert not (names & {"primer3", "Bio", "numpy", "scipy", "pandas"}), sorted(names)
    assert names <= {"", "math", "__future__", "typing"}, sorted(names)


# --------------------------------------------------------------------------- demo values


def test_problem_demo_pair_is_deterministic_and_flags_every_planted_defect():
    res = primerqc.TOOL.run({}, {"primers": DEMO})
    assert res == primerqc.TOOL.run({}, {"primers": DEMO})
    assert (res["n_primers"], res["assay"], res["assay_label"]) == (2, "standard", "standart PCR")
    fwd, rev = res["primers"]
    assert [(p["id"], p["name"], p["role"]) for p in res["primers"]] == [
        ("primer1", "ornek_qc_fwd", "forward"), ("primer2", "ornek_qc_rev", "reverse")]
    assert (fwd["length_nt"], fwd["gc_percent"], fwd["tm_c"]) == (26, 57.7, 63.84)
    assert (rev["length_nt"], rev["gc_percent"], rev["tm_c"]) == (19, 47.4, 50.1)
    assert (fwd["gc_clamp_3p"], fwd["max_run_nt"], fwd["max_run_base"]) == (4, 4, "T")
    assert (fwd["three_prime_base"], rev["three_prime_base"]) == ("C", "G")

    # planted hairpin: 5 bp GC stem (GGCGC/GCGCC) closed by a TTTT tetraloop
    hp = fwd["hairpin"]
    assert (hp["stem_bp"], hp["loop_nt"], hp["dg_kcal"]) == (5, 4, -2.62)
    assert (hp["stem5_seq"], hp["helix_dh_kcal"], hp["helix_ds_cal"]) == ("GGCGC", -38.1, -103.11)
    # planted 3'-end cross-dimer: fwd ...CTGCAGC against rev ...GCTGCAG
    cd3 = res["pair"]["cross_dimer_3p"]
    assert (cd3["bp"], cd3["dg_kcal"], cd3["three_prime_anchored"]) == (7, -5.97, True)
    assert (cd3["three_prime_bp_a"], cd3["three_prime_bp_b"]) >= (1, 1)
    # planted Tm mismatch
    assert res["pair"]["tm_diff_c"] == 13.74 and res["pair"]["within_tm_diff"] is False
    assert (res["pair"]["gc_diff_percent"], res["pair"]["length_diff_nt"]) == (10.3, 7)

    assert res["clean"] is False and res["n_flags"] == 3
    assert [(f["primer"], f["kind"]) for f in res["flags"]] == [
        ("ornek_qc_fwd", "hairpin"), ("çift", "pair_tm_diff"), ("çift", "cross_dimer_3p")]
    text = " ".join(res["warnings"])
    assert "son 5 bazda 4 G/C" in text and "50.10" in text and "13.74" in text


def test_the_clean_primer_pair_raises_no_flag():
    res = primerqc.TOOL.run({}, {"primers": CLEAN})
    assert res["clean"] is True and res["flags"] == [] and res["n_flags"] == 0
    assert res["pair"]["within_tm_diff"] is True and res["pair"]["tm_diff_c"] == 0.07
    # structures are still reported, they just stay above the thresholds
    for p in res["primers"]:
        assert p["hairpin"] is None or p["hairpin"]["dg_kcal"] > res["conditions"]["hairpin_dg_limit"]
        assert p["self_dimer"] is None or p["self_dimer"]["dg_kcal"] > res["conditions"]["dimer_dg_limit"]


def test_conditions_record_the_model_in_words_not_only_numbers():
    c = primerqc.TOOL.run({}, {"primers": DEMO})["conditions"]
    assert (c["temp_c"], c["na_mm"], c["dnac1_nm"], c["dnac2_nm"]) == (37.0, 50.0, 25.0, 25.0)
    assert (c["min_stem_bp"], c["min_loop_nt"]) == (3, 3)
    assert (c["hairpin_dg_limit"], c["dimer_dg_limit"], c["dimer_3p_dg_limit"]) == (-2.0, -9.0, -5.0)
    assert "DNA_NN3" in c["nn_table"] and "SantaLucia" in c["loop_table"]
    assert "monovalent Na+ only" in c["salt_model"] and "gapless" in c["structure_model"]
    assert "no bulges" in c["structure_model"]


# --------------------------------------------------------------------------- thermodynamics


def test_every_reported_helix_matches_biopython_exactly():
    pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    rng = random.Random(20261225)
    seqs = ["GGCGCTTTTGCGCCATTATCTGCAGC", "ACGTTAGCATAAGCTGCAG", "GCGCGCGCAAAAAGCGCGCGC",
            "GATCGATCGATGCATGCAGC"] + [random_primer(rng, rng.randint(14, 40)) for _ in range(12)]
    checked = 0
    for seq in seqs:
        res = primerqc.TOOL.run({}, {"primers": seq})
        p = res["primers"][0]
        if p["hairpin"]:
            dh, ds = bio_helix(p["hairpin"]["stem5_seq"], open_ends=1)
            assert abs(round(dh, 2) - p["hairpin"]["helix_dh_kcal"]) < 1e-9, seq
            assert abs(round(ds, 2) - p["hairpin"]["helix_ds_cal"]) < 1e-9, seq
            checked += 1
        for key in ("self_dimer", "self_dimer_3p"):
            if p[key]:
                dh, ds = bio_helix(p[key]["duplex_seq"], open_ends=2)
                assert abs(round(dh, 2) - p[key]["helix_dh_kcal"]) < 1e-9, (seq, key)
                assert abs(round(ds, 2) - p[key]["helix_ds_cal"]) < 1e-9, (seq, key)
                checked += 1
    assert checked >= 20


def test_free_energy_follows_from_dh_ds_and_the_reporting_temperature():
    res = primerqc.TOOL.run({"temp_c": 37.0}, {"primers": DEMO})
    hp = res["primers"][0]["hairpin"]
    dg = hp["helix_dh_kcal"] + hp["loop_dh_kcal"] - 310.15 * (hp["helix_ds_cal"] + hp["loop_ds_cal"]) / 1000.0
    assert abs(dg - hp["dg_kcal"]) < 0.02                       # the parts are stored rounded to 2 decimals
    warm = primerqc.TOOL.run({"temp_c": 60.0}, {"primers": DEMO})["primers"][0]["hairpin"]
    cold = primerqc.TOOL.run({"temp_c": 10.0}, {"primers": DEMO})["primers"][0]["hairpin"]
    assert cold["dg_kcal"] < hp["dg_kcal"] < warm["dg_kcal"]     # heat destabilises
    assert (cold["stem_bp"], warm["stem_bp"]) == (hp["stem_bp"], hp["stem_bp"])


def test_higher_salt_stabilises_every_structure():
    low = primerqc.TOOL.run({"na_mm": 10.0}, {"primers": DEMO})["primers"][0]["hairpin"]
    high = primerqc.TOOL.run({"na_mm": 500.0}, {"primers": DEMO})["primers"][0]["hairpin"]
    assert high["dg_kcal"] < low["dg_kcal"]
    assert high["helix_ds_cal"] > low["helix_ds_cal"]            # salt correction is positive on dS


def test_the_hairpin_loop_term_is_purely_entropic_and_interpolated():
    assert primerqc.LOOP_DG37[3] == 3.5 and primerqc.LOOP_DG37[30] == 6.3
    dh, ds, dg = primerqc.loop_terms(4, 37.0)
    assert dh == 0.0 and abs(dg - 3.5) < 1e-9 and ds < 0
    # between table entries: 11 nt sits halfway between 10 (4.6) and 12 (5.0)
    assert abs(primerqc.loop_dg37(11) - 4.8) < 1e-9
    # Jacobson-Stockmayer above the table
    assert primerqc.loop_dg37(40) > primerqc.loop_dg37(30)
    assert abs(primerqc.loop_dg37(30) - 6.3) < 1e-9
    # the loop term rises with temperature, so dG_loop(T) = T/310.15 * dG37
    _, _, hot = primerqc.loop_terms(4, 90.0)
    assert hot > dg


def test_a_longer_stem_is_not_automatically_chosen_the_total_is_scored():
    """A hairpin that extends its stem by one pair shortens its loop by two, which can cost more than it gains."""
    res = primerqc.TOOL.run({}, {"primers": "GCGCGCGCAAAAAGCGCGCGC"})
    hp = res["primers"][0]["hairpin"]
    assert hp["stem_bp"] == 8 and hp["loop_nt"] == 5
    forced = primerqc.best_hairpin("GCGCGCGCAAAAAGCGCGCGC", primerqc.parse_params({"min_stem_bp": 9}))
    assert forced is None or forced["dg_kcal_raw"] > hp["dg_kcal_raw"] - 1e-9


def test_only_maximal_helices_are_reported_and_the_three_prime_variant_is_stricter():
    res = primerqc.TOOL.run({}, {"primers": DEMO})
    p = res["primers"][0]
    # the 3'-anchored search is a subset: it can never be more stable than the unrestricted one
    assert p["self_dimer_3p"]["dg_kcal"] >= p["self_dimer"]["dg_kcal"]
    assert p["self_dimer_3p"]["three_prime_anchored"] is True
    assert p["self_dimer"]["bp"] >= p["self_dimer_3p"]["bp"]


# --------------------------------------------------------------------------- golden file


def test_the_frozen_golden_reproduces_without_biopython_or_primer3():
    assert GOLDEN["schema"] == "localbench.primerqc-golden" and len(GOLDEN["cases"]) == 36
    assert GOLDEN["oracle"].startswith("Biopython") and GOLDEN["helix_tolerance"] == 1e-6
    cfg = primerqc.parse_params({"temp_c": GOLDEN["conditions"]["temp_c"],
                                 "na_mm": GOLDEN["conditions"]["na_mm"]})
    for case in GOLDEN["cases"]:
        if case["kind"] == "hairpin":
            got = primerqc.best_hairpin(case["sequence"], cfg)
            if case["engine_dg_kcal"] is None:
                assert got is None, case["name"]
                continue
            assert round(got["dg_kcal_raw"], 4) == case["engine_dg_kcal"], case["name"]
            assert (got["stem_bp"], got["loop_nt"]) == (case["engine_stem_bp"], case["engine_loop_nt"])
        else:
            got = primerqc._scan_dimer(case["sequence_a"], case["sequence_b"], cfg, require_3p=False)
            if case["engine_dg_kcal"] is None:
                assert got is None, case["name"]
                continue
            assert round(got["dg_kcal_raw"], 4) == case["engine_dg_kcal"], case["name"]
            assert got["bp"] == case["engine_bp"], case["name"]
        if "oracle_helix_dh_kcal" in case:
            assert case["helix_dh_abs_diff"] <= GOLDEN["helix_tolerance"], case["name"]
            assert case["helix_ds_abs_diff"] <= GOLDEN["helix_tolerance"], case["name"]
    assert GOLDEN["summary"]["worst_helix_dh_abs_diff"] <= GOLDEN["helix_tolerance"]
    assert GOLDEN["summary"]["worst_helix_ds_abs_diff"] <= GOLDEN["helix_tolerance"]


def test_the_measured_primer3_gap_is_asserted_as_a_range_not_as_agreement():
    """primer3 is a different, fuller model: the honest claim is the size and the sign of the difference."""
    s = GOLDEN["summary"]
    assert s["primer3_fully_paired_dimer_cases"] == 3
    assert abs(s["primer3_fully_paired_diff_kcal"]["max"]) <= 0.05        # nothing left to dangle
    assert abs(s["primer3_fully_paired_diff_kcal"]["min"]) <= 0.05
    assert 0.3 <= s["primer3_partial_diff_kcal"]["min"] and s["primer3_partial_diff_kcal"]["max"] <= 2.5
    assert 0.3 <= s["primer3_hairpin_diff_kcal"]["min"] and s["primer3_hairpin_diff_kcal"]["max"] <= 3.7
    # the sign matters: this model is never materially more stable than primer3, so it under-calls, never over-calls
    for case in GOLDEN["cases"]:
        if case["primer3_dg_kcal"] is None or case["engine_dg_kcal"] is None:
            continue
        assert case["engine_dg_kcal"] - case["primer3_dg_kcal"] >= -0.05, case["name"]
    assert "dangling" in GOLDEN["model_difference"]["partial_dimers"]
    assert "never invents one" in GOLDEN["model_difference"]["direction"]


def test_live_primer3_still_sits_where_the_golden_says_it_does():
    p3 = pytest.importorskip("primer3")
    cfg = primerqc.parse_params({})
    for seq in ("GCGCTTAAAAGCGC", "GGGGCCCCTTTTGGGGCCCC", "GCGCGCGCAAAAAGCGCGCGC"):
        ours = primerqc.best_hairpin(seq, cfg)
        ref = p3.calc_hairpin(seq, mv_conc=50, dv_conc=0, dntp_conc=0, dna_conc=50.0, temp_c=37.0)
        assert ref.structure_found and ours is not None
        gap = ours["dg_kcal_raw"] - ref.dg / 1000.0
        assert 0.3 <= gap <= 3.7, (seq, gap)
    full = p3.calc_homodimer("GCGCGCGCGCGC", mv_conc=50, dv_conc=0, dntp_conc=0, dna_conc=50.0, temp_c=37.0)
    ours = primerqc._scan_dimer("GCGCGCGCGCGC", "GCGCGCGCGCGC", cfg, require_3p=False)
    assert abs(ours["dg_kcal_raw"] - full.dg / 1000.0) <= 0.05


# --------------------------------------------------------------------------- assay bands


def test_the_assay_only_moves_the_advisory_bands_not_the_thermodynamics():
    std = primerqc.TOOL.run({"assay": "standard"}, {"primers": DEMO})
    qpcr = primerqc.TOOL.run({"assay": "qpcr"}, {"primers": DEMO})
    assert qpcr["assay_label"] == "qPCR (kısa amplikon)"
    for a, b in zip(std["primers"], qpcr["primers"]):
        assert a["tm_c"] == b["tm_c"] and a["hairpin"] == b["hairpin"] and a["self_dimer"] == b["self_dimer"]
    assert std["pair"]["cross_dimer"] == qpcr["pair"]["cross_dimer"]
    # qPCR is stricter: 2 C instead of 5 C, and 18-24 nt instead of 18-30
    assert std["pair"]["max_tm_diff_c"] == 5.0 and qpcr["pair"]["max_tm_diff_c"] == 2.0
    assert qpcr["n_flags"] >= std["n_flags"]
    assert any("26 nt" in w for w in qpcr["warnings"])


def test_the_amplicon_band_is_only_checked_when_a_length_is_given():
    assert primerqc.TOOL.run({}, {"primers": DEMO})["amplicon"] is None
    ok = primerqc.TOOL.run({"amplicon_bp": 500}, {"primers": DEMO})["amplicon"]
    assert (ok["length_bp"], ok["band_bp"], ok["within_band"]) == (500, [100, 3000], True)
    bad = primerqc.TOOL.run({"assay": "qpcr", "amplicon_bp": 500}, {"primers": DEMO})
    assert bad["amplicon"]["within_band"] is False and bad["amplicon"]["band_bp"] == [70, 150]
    assert any("70-150 bp" in w for w in bad["warnings"])


def test_thresholds_are_advisory_and_can_be_tightened_or_loosened():
    loose = primerqc.TOOL.run({"hairpin_dg_limit": -20.0, "dimer_3p_dg_limit": -20.0}, {"primers": DEMO})
    assert [f["kind"] for f in loose["flags"]] == ["pair_tm_diff"]
    tight = primerqc.TOOL.run({"hairpin_dg_limit": 0.0, "dimer_dg_limit": 0.0, "dimer_3p_dg_limit": 0.0},
                              {"primers": DEMO})
    assert tight["n_flags"] > loose["n_flags"]
    assert {f["kind"] for f in tight["flags"]} >= {"hairpin", "self_dimer", "cross_dimer", "cross_dimer_3p"}
    # every flag states the limit it crossed, so a reader can see which setting produced it
    for f in tight["flags"]:
        if f["kind"] != "pair_tm_diff":
            assert f["limit_kcal"] is not None and f["dg_kcal"] <= f["limit_kcal"] + 1e-9


def test_a_single_primer_has_no_pair_section():
    res = primerqc.TOOL.run({}, {"primers": "GGCGCTTTTGCGCCATTATCTGCAGC"})
    assert res["n_primers"] == 1 and res["pair"] is None
    assert all(f["primer"] != "çift" for f in res["flags"])


# --------------------------------------------------------------------------- errors


def test_input_errors_are_typed_and_name_the_primers_field():
    cases = [("", "required"), ("   ", "required"), (">a\nACGT\n>b\nACGT\n>c\nACGT\n", "at most two"),
             (">a\nACGN\n", "non-ACGT"), ("ACG", "en az 4"), ("A" * 101, "sınır 100 nt"),
             (">a\n\n", "empty")]
    for text, needle in cases:
        with pytest.raises(ToolError) as e:
            primerqc.TOOL.run({}, {"primers": text})
        assert (e.value.code, e.value.field) == ("invalid_input", "primers"), text
        assert needle in e.value.message, (text, e.value.message)
    # prepare refuses the same input, before a job is ever queued
    with pytest.raises(ToolError) as e:
        primerqc.TOOL.prepare({}, {"primers": "A" * 101})
    assert (e.value.code, e.value.field) == ("invalid_input", "primers")
    assert "Tm aracı 200 nt" in e.value.message          # points at the tool that does accept it


def test_parameter_errors_are_typed_and_name_the_field():
    good = {"primers": DEMO}
    cases = [({"assay": "triple"}, "assay"), ({"assay": 3}, "assay"),
             ({"temp_c": -300}, "temp_c"), ({"temp_c": 200}, "temp_c"), ({"temp_c": "x"}, "temp_c"),
             ({"temp_c": True}, "temp_c"), ({"temp_c": float("nan")}, "temp_c"),
             ({"na_mm": 0}, "na_mm"), ({"na_mm": 1001}, "na_mm"),
             ({"dnac1_nm": 0}, "dnac1_nm"), ({"dnac2_nm": -1}, "dnac2_nm"),
             ({"min_stem_bp": 1}, "min_stem_bp"), ({"min_stem_bp": 31}, "min_stem_bp"),
             ({"min_stem_bp": 2.5}, "min_stem_bp"), ({"min_loop_nt": 2}, "min_loop_nt"),
             ({"hairpin_dg_limit": 1}, "hairpin_dg_limit"), ({"dimer_dg_limit": 1}, "dimer_dg_limit"),
             ({"dimer_3p_dg_limit": 1}, "dimer_3p_dg_limit"), ({"amplicon_bp": -1}, "amplicon_bp"),
             ({"amplicon_bp": 1.5}, "amplicon_bp")]
    for params, field in cases:
        with pytest.raises(ToolError) as e:
            primerqc.TOOL.run(params, good)
        assert (e.value.code, e.value.field) == ("invalid_parameter", field), params
        with pytest.raises(ToolError) as e:
            primerqc.TOOL.prepare(params, good)
        assert (e.value.code, e.value.field) == ("invalid_parameter", field), params


def test_an_empty_or_missing_input_key_is_an_input_error_not_a_crash():
    for inputs in ({}, {"primers": None}, {"primers": 5}):
        with pytest.raises(ToolError) as e:
            primerqc.TOOL.prepare({}, inputs)
        assert e.value.code == "invalid_input" and e.value.field == "primers"


# --------------------------------------------------------------------------- envelope, files, evidence


def test_table_files_and_evidence_envelope():
    res = primerqc.TOOL.run({}, {"primers": DEMO})
    head, rows = primerqc.TOOL.table(res)
    assert head == ["primer", "role", "name", "sequence", "length_nt", "gc_percent", "tm_c", "gc_clamp_3p",
                    "max_run_nt", "structure", "bp", "loop_nt", "dg_kcal", "three_prime_anchored", "diagram"]
    assert len(rows) == 8                                   # 3 structures x 2 primers + 2 pair structures
    assert rows[0][:4] == ["primer1", "forward", "ornek_qc_fwd", "GGCGCTTTTGCGCCATTATCTGCAGC"]
    assert rows[0][9] == "hairpin" and rows[0][12] == -2.62
    assert all(len(r) == len(head) for r in rows)

    files = primerqc.TOOL.files({}, {"primers": DEMO}, res)
    assert list(files) == ["structures.txt"]
    txt = files["structures.txt"]
    assert "ornek_qc_fwd" in txt and "GGCGC" in txt and "|||||" in txt
    assert "TTTT" in txt and "kcal/mol" in txt

    ev = primerqc.TOOL.evidence_results(res)
    names = [x["name"] for x in ev]
    assert names[:5] == ["tm_c", "gc_clamp_3p", "hairpin_dg_kcal", "self_dimer_dg_kcal", "self_dimer_3p_dg_kcal"]
    assert ("cross_dimer_3p_dg_kcal" in names) and names[-1] == "n_flags"
    assert [x["value"] for x in ev if x["name"] == "n_flags"] == [3]
    assert all(x.get("subject") for x in ev[:5])

    env = primerqc.TOOL.envelope({}, res, [])
    assert env["schema"] == "localbench.native-result" and env["tool"] == "native.primerqc"
    assert primerqc.TOOL.estimate_mem_mb({"primers": DEMO}) > 0


def test_the_evidence_record_states_the_model_difference_it_measured():
    lims = evidence.NATIVE_LIMITATIONS["native.primerqc"]
    assert len(lims) == 5
    text = " ".join(lims)
    assert "gapless Watson-Crick helix" in text and "no partition" in text
    assert "0.4-2.4" in text and "0.3-3.7" in text and "never invents one" in text
    assert "monovalent Na+" in text and "independent second implementation" in text
    assert "look at this primer again" in text


# --------------------------------------------------------------------------- runtime cross-check


def test_runtime_crosscheck_agrees_flags_a_tampered_value_and_dispatches():
    pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    prepared, warns = primerqc.TOOL.prepare({}, {"primers": DEMO})
    assert warns == [] and prepared["primers"].startswith(">ornek_qc_fwd")
    res = primerqc.TOOL.run({}, {"primers": prepared["primers"]})
    checks = crosscheck.primerqc(res)
    assert checks and all(c["executed"] and c["agree"] for c in checks)
    assert {c["name"] for c in checks} == {"helix_dh_kcal", "helix_ds_cal"}
    assert all("Biopython" in c["reference"] for c in checks)
    assert all("2 decimals" in c["tolerance"] for c in checks)
    assert len(checks) <= 2 * primerqc.PRIMERQC_CHECK_CAP if hasattr(primerqc, "PRIMERQC_CHECK_CAP") else True

    bad = json.loads(json.dumps(res))
    bad["primers"][0]["hairpin"]["helix_dh_kcal"] = -40.0
    flagged = crosscheck.primerqc(bad)
    assert flagged[0]["agree"] is False and flagged[1]["agree"] is True

    job = {"tool": "native.primerqc", "status": "done", "params": {}}
    dispatched = crosscheck.for_job(job, {"results": res}, {"primers": prepared["primers"]})
    assert dispatched and dispatched[0]["name"] == "helix_dh_kcal"
    assert crosscheck.for_job({"tool": "native.primerqc", "status": "failed"}, {"results": res}, {}) == []


def test_the_crosscheck_is_capped_so_a_long_primer_cannot_stall_a_job():
    pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    res = primerqc.TOOL.run({}, {"primers": ">a\n" + "CG" * 50 + "\n"})
    checks = crosscheck.primerqc(res)
    assert len(checks) <= 2 * crosscheck.PRIMERQC_CHECK_CAP
    assert all(c["executed"] for c in checks)
