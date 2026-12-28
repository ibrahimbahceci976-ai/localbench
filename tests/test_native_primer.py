"""native.primer against Biopython Tm_NN (Biopython 1.85) and primer3-py under stated conditions, plus limits.

Biopython and primer3 are test-time oracles only: the tool itself imports nothing but the standard library.
"""
import json
import random

import pytest

from localbench import crosscheck
from localbench.fsutil import ROOT
from localbench.native import examples_data, primer, registry
from localbench.native.base import ToolError

GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "primer_biopython.json").read_text(encoding="utf-8"))
DEMO = examples_data.primer_demo_fasta()


def bio_tm(seq, na=50.0, d1=25.0, d2=25.0, selfcomp=False):
    mt = pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    return float(mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na, dnac1=d1, dnac2=d2, saltcorr=5, selfcomp=selfcomp))


def random_primer(rng, length, gc=None):
    gc = rng.uniform(0.35, 0.65) if gc is None else gc
    return "".join(rng.choice("GC") if rng.random() < gc else rng.choice("AT") for _ in range(length))


def test_registry_lists_the_tool_and_its_contract():
    assert "native.primer" in registry.ids() and registry.ids() == sorted(registry.ids())
    spec = registry.describe("native.primer")
    assert spec["backend"] == "python:localbench.native.primer"
    assert [p["name"] for p in spec["params"]] == ["primers", "na_mm", "dnac1_nm", "dnac2_nm", "max_tm_diff_c",
                                                  "selfcomp"]
    t = registry.get("native.primer")
    assert t.validation["test"] == "tests/test_native_primer.py"
    assert "Biopython" in t.validation["oracle"] and t.validation["golden"].endswith("primer_biopython.json")
    assert any("Allawi" in r and "SantaLucia" in r for r in t.references)
    assert any("primer3" in r for r in t.references)


def test_demo_pair_values_roles_and_determinism():
    res = primer.TOOL.run({}, {"primers": DEMO})
    assert res["n_primers"] == 2 and res["warnings"] == []
    a, b = res["primers"]
    assert [(p["id"], p["name"], p["role"]) for p in res["primers"]] == [
        ("primer1", "ornek_fwd", "forward"), ("primer2", "ornek_rev", "reverse")]
    assert (a["sequence"], b["sequence"]) == ("GATCGATCGATGCATGCAGC", "TATCGCGCTCTCGATATCGC")
    assert (a["length_nt"], b["length_nt"]) == (20, 20)
    assert (a["gc_percent"], b["gc_percent"]) == (55.0, 55.0)
    assert (a["tm_c"], b["tm_c"]) == (54.32, 54.38)
    assert (a["delta_h_kcal"], b["delta_s_cal"], a["salt_correction_cal"]) == (-162.0, -458.45, -20.95)
    pair = res["pair"]
    assert pair["within_tm_diff"] is True and pair["tm_diff_c"] == 0.07 and pair["max_tm_diff_c"] == 5.0
    assert pair["gc_diff_percent"] == 0.0 and pair["length_diff_nt"] == 0
    assert "not evaluated" in pair["note"] and "hairpins" in pair["note"]
    c = res["conditions"]
    assert (c["na_mm"], c["dnac1_nm"], c["dnac2_nm"], c["selfcomp"]) == (50.0, 25.0, 25.0, False)
    assert "DNA_NN3" in c["nn_table"] and "monovalent Na+ only" in c["salt_model"]
    assert res == primer.TOOL.run({}, {"primers": DEMO})


def test_all_sixteen_dinucleotides_resolve_to_the_ten_unique_stacks():
    keys = {primer._nn_key(a + b) for a in "ACGT" for b in "ACGT"}
    assert len(primer.NN_TABLE) == 10 and keys == set(primer.NN_TABLE)
    assert primer._nn_key("AC") == "GT/CA" and primer._nn_key("GT") == "GT/CA"      # reverse-complement symmetry
    assert primer._nn_key("CG") == "CG/GC" and primer._nn_key("GC") == "GC/CG"


def test_frozen_biopython_golden_reproduces_without_importing_biopython():
    assert GOLDEN["schema"] == "localbench.primer-golden" and GOLDEN["tolerance_c"] == 0.05
    assert GOLDEN["oracle"].startswith("Biopython") and len(GOLDEN["cases"]) == 36
    worst = 0.0
    for case in GOLDEN["cases"]:
        p = case["params"]
        got = primer.tm_nn(case["sequence"], na_mm=p["na_mm"], dnac1_nm=p["dnac1_nm"], dnac2_nm=p["dnac2_nm"],
                           selfcomp=p["selfcomp"], max_tm_diff_c=p["max_tm_diff_c"])
        assert got["tm_c"] == case["engine_tm_c"], case["name"]
        diff = abs(got["tm_c"] - case["oracle_tm_c"])
        worst = max(worst, diff)
        assert diff <= GOLDEN["tolerance_c"], (case["name"], got["tm_c"], case["oracle_tm_c"])
    assert worst < 0.006                                        # engine stores 2 decimals


def test_primer3_agreement_and_recorded_outliers_in_the_golden():
    outliers = set(GOLDEN["primer3_outliers"])
    assert outliers == {"short_12mer", "max_200mer"} and GOLDEN["primer3_cases"] == 35
    checked = 0
    for case in GOLDEN["cases"]:
        if case["primer3_tm_c"] is None:
            continue
        diff = abs(case["engine_tm_c"] - case["primer3_tm_c"])
        if case["name"] in outliers:
            assert diff > 0.05
        else:
            assert diff <= 0.05, (case["name"], diff)
            checked += 1
    assert checked == 33
    assert GOLDEN["primer3_max_abs_diff_c"] == round(max(abs(c["engine_tm_c"] - c["primer3_tm_c"])
                                                           for c in GOLDEN["cases"] if c["primer3_tm_c"] is not None), 4)


def test_live_biopython_agreement_on_random_primers_and_conditions():
    rng = random.Random(20261223)
    for i in range(30):
        seq = random_primer(rng, rng.randint(10, 45))
        got = primer.tm_nn(seq)
        assert abs(got["tm_c"] - bio_tm(seq)) < 0.006, seq
    seq = "GATCGATCGATGCATGCAGC"
    for kw in ({"na_mm": 10.0}, {"na_mm": 100.0}, {"dnac1_nm": 250.0, "dnac2_nm": 250.0},
               {"dnac1_nm": 250.0, "dnac2_nm": 0.0}):
        got = primer.tm_nn(seq, **kw)
        ref = bio_tm(seq, na=kw.get("na_mm", 50.0), d1=kw.get("dnac1_nm", 25.0), d2=kw.get("dnac2_nm", 25.0))
        assert abs(got["tm_c"] - ref) < 0.006, kw
    pal = "GAATTCGAATTC"                                        # reverse complement equals itself
    assert primer.revcomp(pal) == pal
    got = primer.tm_nn(pal, selfcomp=True)
    assert abs(got["tm_c"] - bio_tm(pal, selfcomp=True)) < 0.006
    assert got["tm_c"] != primer.tm_nn(pal, selfcomp=False)["tm_c"]


def test_live_primer3_agreement_under_the_same_conditions():
    p3 = pytest.importorskip("primer3")
    for seq in ("GATCGATCGATGCATGCAGC", "TATCGCGCTCTCGATATCGC", "GTAAAACGACGGCCAGT", "AGCGGATAACAATTTCACACAGGA"):
        ref = float(p3.calc_tm(seq, mv_conc=50, dv_conc=0, dntp_conc=0, dna_conc=50))
        assert abs(primer.tm_nn(seq)["tm_c"] - ref) < 0.05, (seq, ref)


def test_higher_salt_and_higher_concentration_raise_tm():
    seq = "GTAAAACGACGGCCAGT"
    assert primer.tm_nn(seq, na_mm=100.0)["tm_c"] > primer.tm_nn(seq, na_mm=10.0)["tm_c"] + 8
    assert primer.tm_nn(seq, dnac1_nm=250.0, dnac2_nm=250.0)["tm_c"] > primer.tm_nn(seq)["tm_c"] + 3.5
    assert primer.tm_nn(seq)["salt_correction_cal"] < 0


def test_plain_single_primer_and_fasta_pair_parsing():
    one = primer.TOOL.run({}, {"primers": "acgt acgt\nacgt\n"})
    assert one["n_primers"] == 1 and one["pair"] is None
    p = one["primers"][0]
    assert (p["id"], p["name"], p["role"], p["sequence"]) == ("primer1", "primer1", "forward", "ACGTACGTACGT")
    assert p["gc_percent"] == 50.0 and any("outside the usual" in w for w in one["warnings"])
    fasta = ">fwd here\nGATCGATCGATGCATGCAGC\n>rev\nTATCGCGCTCTCGATATCGC\n"
    res = primer.TOOL.run({}, {"primers": fasta})
    assert [p["name"] for p in res["primers"]] == ["fwd here", "rev"]
    prepared, warns = primer.TOOL.prepare({}, {"primers": "gatc gatc\n"})
    assert prepared == {"primers": ">primer1\nGATCGATC\n"} and warns == []


def test_parse_errors_are_typed_and_name_the_primers_field():
    cases = [
        ("", "required"), ("   ", "required"), (">a\nACGT\n>b\nACGT\n>c\nACGT\n", "at most two"),
        (">a\nACGN\n", "non-ACGT"), ("ACGTU", "non-ACGT"), ("A", "too short"), ("A" * 201, "too long"),
        (">a\n\n", "empty"), (">\n\n", "empty"),
    ]
    for text, needle in cases:
        with pytest.raises(ToolError) as e:
            primer.TOOL.run({}, {"primers": text})
        assert (e.value.code, e.value.field) == ("invalid_input", "primers"), text
        assert needle in e.value.message, (text, e.value.message)
    with pytest.raises(ToolError) as e:
        primer.TOOL.prepare({}, {"primers": None})
    assert (e.value.code, e.value.field) == ("invalid_input", "primers")


def test_parameter_errors_are_typed_and_name_the_field():
    good = {"primers": DEMO}
    cases = [({"na_mm": 0}, "na_mm"), ({"na_mm": 1001}, "na_mm"), ({"na_mm": "abc"}, "na_mm"),
             ({"na_mm": True}, "na_mm"), ({"na_mm": float("nan")}, "na_mm"),
             ({"dnac1_nm": 0}, "dnac1_nm"), ({"dnac1_nm": 2_000_000}, "dnac1_nm"),
             ({"dnac2_nm": -1}, "dnac2_nm"), ({"dnac1_nm": 25.0, "dnac2_nm": 50.0}, "dnac2_nm"),
             ({"max_tm_diff_c": -1}, "max_tm_diff_c"), ({"max_tm_diff_c": 51}, "max_tm_diff_c"),
             ({"max_tm_diff_c": "x"}, "max_tm_diff_c")]
    for params, field in cases:
        with pytest.raises(ToolError) as e:
            primer.TOOL.run(params, good)
        assert (e.value.code, e.value.field) == ("invalid_parameter", field), params
        with pytest.raises(ToolError) as e:
            primer.TOOL.prepare(params, good)
        assert (e.value.code, e.value.field) == ("invalid_parameter", field), params


def test_pair_tm_difference_limit_is_advisory_and_can_be_tightened():
    tight = primer.TOOL.run({"max_tm_diff_c": 0.01}, {"primers": DEMO})
    pair = tight["pair"]
    assert pair["within_tm_diff"] is False and pair["max_tm_diff_c"] == 0.01 and pair["tm_diff_c"] == 0.07
    assert any("exceeds the 0.01" in w for w in tight["warnings"])
    loose = primer.TOOL.run({"max_tm_diff_c": 0.07}, {"primers": DEMO})
    assert loose["pair"]["within_tm_diff"] is True and loose["warnings"] == []
    far = primer.TOOL.run({}, {"primers": ">a\nACGTACGT\n>b\n" + "GC" * 15 + "\n"})
    assert far["pair"]["within_tm_diff"] is False and far["pair"]["length_diff_nt"] == 22
    assert far["pair"]["gc_diff_percent"] == 50.0
    assert any("GC content 100.0%" in w for w in far["warnings"])


def test_advisory_warnings_do_not_change_the_tm():
    res = primer.TOOL.run({}, {"primers": "AAAAAAAAAAAAAAAAAAAA"})
    p = res["primers"][0]
    assert p["gc_percent"] == 0.0 and p["tm_c"] < 40
    text = " ".join(res["warnings"])
    assert "GC content" in text and "homopolymer run of 20" in text
    assert res["conditions"]["max_tm_diff_c"] == 5.0


def test_table_evidence_envelope_and_selfcomp_string():
    res = primer.TOOL.run({}, {"primers": DEMO})
    head, rows = primer.TOOL.table(res)
    assert head == ["primer", "role", "name", "sequence", "length_nt", "gc_percent", "tm_c", "delta_h_kcal",
                    "delta_s_cal", "salt_correction_cal", "pair_within_tm_diff"]
    assert len(rows) == 2 and rows[0][0] == "primer1" and rows[0][6] == 54.32 and rows[0][-1] == "True"
    ev = primer.TOOL.evidence_results(res)
    assert [(x["name"], x["value"]) for x in ev] == [
        ("tm_c", 54.32), ("gc_percent", 55.0), ("tm_c", 54.38), ("gc_percent", 55.0),
        ("pair_tm_diff_c", 0.07), ("pair_within_tm_diff", True)]
    env = primer.TOOL.envelope({}, res, [])
    assert env["schema"] == "localbench.native-result" and env["tool"] == "native.primer"
    one = primer.TOOL.run({}, {"primers": "GATCGATCGATGCATGCAGC"})
    assert one["pair"] is None and len(primer.TOOL.evidence_results(one)) == 2
    assert rows[0][-1] == "True" and primer.TOOL.table(one)[1][0][-1] == ""
    # selfcomp accepts the string form a web form would send
    assert primer.TOOL.run({"selfcomp": "yes"}, {"primers": "GAATTCGAATTC"})["conditions"]["selfcomp"] is True


def test_runtime_crosscheck_biopython_agrees_flags_errors_and_for_job_dispatch():
    pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    prepared, _ = primer.TOOL.prepare({}, {"primers": DEMO})
    res = primer.TOOL.run({}, {"primers": prepared["primers"]})
    checks = crosscheck.primer(res)
    assert [c["name"] for c in checks] == ["tm_c", "tm_c", "pair_tm_diff_c"]
    assert all(c["executed"] and c["agree"] for c in checks)
    assert abs(checks[0]["reference_value"] - 54.318) < 0.002 and "Biopython" in checks[0]["reference"]
    bad = json.loads(json.dumps(res))
    bad["primers"][0]["tm_c"] = 55.02
    flagged = crosscheck.primer(bad)
    assert flagged[0]["agree"] is False and flagged[1]["agree"] is True
    bad2 = json.loads(json.dumps(res))
    bad2["pair"]["tm_diff_c"] = 0.9
    assert crosscheck.primer(bad2)[2]["agree"] is False
    job = {"tool": "native.primer", "status": "done", "params": {}}
    assert crosscheck.for_job(job, {"results": res}, {"primers": prepared["primers"]})[0]["name"] == "tm_c"
    assert crosscheck.for_job({"tool": "native.primer", "status": "failed"}, {"results": res}, {}) == []
