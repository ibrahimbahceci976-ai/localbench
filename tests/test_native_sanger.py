"""native.sanger: trace reading, quality trimming, orientation, differences, evidence and the frozen golden.

What is asserted here, and what is deliberately not:

* The *planted* answers of the synthetic trace (examples_data writes it, so the truth is known): one
  substitution at a known position, a known trim window, a known mixed-base position.
* Agreement with Biopython on the three quantities both sides compute the same way: the base calls, the
  per-base qualities and the alignment score. The *chosen* alignment path is not an oracle; ties are
  reported by the tool and asserted to be reported, not asserted to match another tool.
* The two real instrument traces are used where they exist. They are skipped, not faked, when the test data
  is absent.

No test here claims the instrument's base calls are correct: neither side re-calls bases. That is the stated
limit of this tool and it is checked as a *documented limitation*, not worked around.
"""
import base64
import json

import pytest

from localbench import abif, crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import examples_data, registry, sanger
from localbench.native.base import ToolError

REAL = ROOT / "tests" / "data" / "abi"
needs_real = pytest.mark.skipif(not (REAL / "3730.ab1").exists(), reason="real .ab1 test data not present")
GOLDEN = ROOT / "references" / "golden" / "native" / "sanger_biopython.json"
COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}
DEFAULTS = {"orientation": "auto", "trim_cutoff": 0.05, "trim_min_len": 20, "min_variant_qv": 20,
            "secondary_peak_ratio": 0.25}


@pytest.fixture(scope="module")
def demo_b64():
    return examples_data.sanger_demo_trace_base64()


@pytest.fixture(scope="module")
def demo_ref():
    return examples_data.sanger_reference_fasta()


def revcomp(s):
    return "".join(COMPLEMENT.get(c, "N") for c in reversed(s))


def real_b64(name):
    return base64.b64encode((REAL / name).read_bytes()).decode("ascii")


# ---------------------------------------------------------------- the planted answers
def test_the_demo_trace_reports_exactly_the_planted_substitution(demo_b64, demo_ref):
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref})
    expect_pos = examples_data.SANGER_READ_START + examples_data.SANGER_VARIANT_OFFSET + 1
    assert [v["label"] for v in res["variants"]] == [
        f"c.{expect_pos}{examples_data.sanger_reference_sequence()[expect_pos - 1]}>"
        f"{COMPLEMENT[examples_data.sanger_reference_sequence()[expect_pos - 1]]}"]
    v = res["variants"][0]
    assert v["type"] == "substitution" and v["confident"] is True and v["quality"] >= 40
    assert v["reference_position"] == expect_pos
    assert len(v["reference_context"]) == len(v["read_context"]) == 2 * sanger.CONTEXT_NT + 1
    assert res["alignment"]["cigar"] == f"{res['read']['length_nt']}M"
    assert res["alignment"]["mismatches"] == 1 and res["alignment"]["gaps"] == 0
    assert res["reference"]["aligned_start"] == examples_data.SANGER_READ_START + 1
    assert res["read"]["orientation"] == "forward" and res["read"]["reverse_complemented"] is False


def test_the_quality_trim_removes_the_planted_bad_ends(demo_b64, demo_ref):
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref})
    trim = res["trim"]
    # the lead-in is noise and the tail is decayed; the window must be the good middle, give or take a base
    assert abs(trim["trimmed_5p_nt"] - examples_data.SANGER_LEADER_NT) <= 1
    assert abs(trim["length_nt"] - examples_data.SANGER_READ_LENGTH) <= 2
    assert trim["trimmed_3p_nt"] >= examples_data.SANGER_TAIL_NT - 1
    # the window is better than the whole trace, which still carries the noisy ends
    assert res["quality"]["mean_qv"] < trim["mean_qv"]
    assert trim["algorithm"].startswith("Mott")


def test_the_planted_mixed_peak_is_flagged_but_not_called_as_an_allele(demo_b64, demo_ref):
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref})
    assert len(res["mixed_bases"]) == 1
    m = res["mixed_bases"][0]
    expect = examples_data.SANGER_MIXED_OFFSET + examples_data.SANGER_LEADER_NT + 1 - res["trim"]["trimmed_5p_nt"]
    assert abs(m["read_position"] - expect) <= 1
    assert 0.3 < m["secondary_ratio"] < 0.6
    # it is a flag: no genotype, no IUPAC code, and it is not reported as a difference
    assert m["base"] in "ACGT"
    assert all(v["read_position"] != m["read_position"] for v in res["variants"])
    assert any("ikincil tepe" in a for a in res["advisories"])


def test_a_stricter_cutoff_shortens_the_window_and_a_looser_one_lengthens_it(demo_b64, demo_ref):
    lengths = []
    for cutoff in (0.001, 0.01, 0.05, 0.2):
        res = sanger.TOOL.run(dict(DEFAULTS, trim_cutoff=cutoff), {"trace": demo_b64, "reference": demo_ref})
        lengths.append(res["trim"]["length_nt"])
    assert lengths == sorted(lengths), lengths
    assert lengths[0] < lengths[-1]


def test_the_orientation_is_detected_and_can_be_forced(demo_b64, demo_ref):
    seq = examples_data.sanger_reference_sequence()
    rc_fasta = f">rc\n{revcomp(seq)}\n"
    auto = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": rc_fasta})
    assert auto["read"]["orientation"] == "reverse" and auto["read"]["reverse_complemented"] is True
    assert auto["alignment"]["orientation_scores"]["reverse"] > auto["alignment"]["orientation_scores"]["forward"]
    assert auto["alignment"]["identity_percent"] > 99.0

    forced = sanger.TOOL.run(dict(DEFAULTS, orientation="forward"), {"trace": demo_b64, "reference": rc_fasta})
    assert forced["read"]["reverse_complemented"] is False
    assert forced["alignment"]["identity_percent"] < 70.0        # forcing the wrong strand must look wrong
    assert any("kimlik" in a or "yön" in a for a in forced["advisories"])

    # the read of the reverse run is the reverse complement of the forward one, base for base
    fwd = sanger.TOOL.run(dict(DEFAULTS, orientation="forward"), {"trace": demo_b64})
    rev = sanger.TOOL.run(dict(DEFAULTS, orientation="reverse"), {"trace": demo_b64})
    assert rev["read"]["sequence"] == revcomp(fwd["read"]["sequence"])


def test_the_reverse_read_renumbers_its_peaks_and_complements_their_channels(demo_b64):
    fwd = sanger.TOOL.run(dict(DEFAULTS, orientation="forward"), {"trace": demo_b64})
    rev = sanger.TOOL.run(dict(DEFAULTS, orientation="reverse"), {"trace": demo_b64})
    assert len(fwd["peaks"]) == len(rev["peaks"])
    n = len(fwd["peaks"])
    for i in (0, 5, n // 2, n - 1):
        f, r = fwd["peaks"][i], rev["peaks"][n - 1 - i]
        assert r["position"] == n - f["position"] + 1
        assert r["base"] == COMPLEMENT.get(f["base"], f["base"])
        # heights follow the base: A<->T and C<->G swap, so heights[0] is still the A channel
        assert r["heights"] == [f["heights"][2 if k == 1 else 3 if k == 0 else 1 if k == 2 else 0]
                                for k in range(4)] or r["heights"] == list(reversed(f["heights"]))
        assert r["secondary_ratio"] == pytest.approx(f["secondary_ratio"])


# ---------------------------------------------------------------- no reference, bad trace
def test_without_a_reference_only_the_quality_report_is_produced(demo_b64):
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64})
    assert res["alignment"] is None and res["variants"] == []
    assert res["reference"]["length_nt"] == 0 and res["reference"]["aligned_start"] is None
    assert res["read"]["length_nt"] > 300 and res["quality"]["q20_percent"] > 80
    assert any("referans dizi verilmedi" in a for a in res["advisories"])
    assert all(res["verification"].values())


@needs_real
def test_an_unusable_trace_says_the_run_must_be_repeated():
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": real_b64("310.ab1")})
    assert res["trim"]["length_nt"] == 0 and res["read"]["sequence"] == ""
    assert res["quality"]["mean_qv"] == 0.0 and res["quality"]["q20_percent"] == 0.0
    joined = " | ".join(res["advisories"])
    assert "tekrarlanmalı" in joined and res["clean"] is False
    assert all(res["verification"].values())            # the invariants still have to hold on an empty read


@needs_real
def test_a_real_trace_against_a_reference_built_from_its_own_window():
    data = (REAL / "3730.ab1").read_bytes()
    calls = abif.read_trace(data)["sequence"]
    core = calls[14:1090]
    ref = "ACGT" * 15 + core[:260] + COMPLEMENT[core[260]] + core[261:] + "TTGACC" * 10
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": real_b64("3730.ab1"), "reference": f">ref\n{ref}\n"})
    assert len(res["variants"]) == 1 and res["variants"][0]["type"] == "substitution"
    assert res["variants"][0]["confident"] is True
    assert res["alignment"]["identity_percent"] > 99.8
    assert res["trace"]["model"].strip() == "3730" and res["trace"]["points"] > 10_000
    assert res["trace"]["sha256"] and res["trace"]["bytes"] == len(data)
    assert all(res["verification"].values())


@needs_real
@pytest.mark.parametrize("kind,builder,expect", [
    ("insertion", lambda c: c[:300] + c[303:], "insertion"),
    ("deletion", lambda c: c[:300] + "GGGG" + c[300:], "deletion"),
])
def test_indels_against_a_real_trace_are_reported_once_with_their_length(kind, builder, expect):
    calls = abif.read_trace((REAL / "3730.ab1").read_bytes())["sequence"]
    ref = "ACGT" * 15 + builder(calls[14:1090]) + "TTGACC" * 10
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": real_b64("3730.ab1"), "reference": f">ref\n{ref}\n"})
    assert [v["type"] for v in res["variants"]] == [expect]
    v = res["variants"][0]
    assert v["length"] in (3, 4) and v["confident"] is True
    assert ("ins" in v["label"]) == (expect == "insertion")
    assert ("del" in v["label"]) == (expect == "deletion")
    assert res["alignment"]["gap_openings"] == 1


# ---------------------------------------------------------------- input handling
def test_a_file_that_is_not_an_ab1_is_refused_with_a_field(demo_b64):
    for bad in ("", "   ", "not base64 at all !!", base64.b64encode(b"RIFF" + b"\x00" * 200).decode()):
        with pytest.raises(ToolError) as e:
            sanger.TOOL.run(dict(DEFAULTS), {"trace": bad})
        assert e.value.code == "invalid_input" and e.value.field == "trace"


def test_a_truncated_ab1_is_refused_not_half_read(demo_b64):
    raw = base64.b64decode(demo_b64.split(",", 1)[1])
    with pytest.raises(ToolError) as e:
        sanger.TOOL.run(dict(DEFAULTS), {"trace": base64.b64encode(raw[:4000]).decode()})
    assert e.value.code == "invalid_input" and e.value.field == "trace"


def test_an_oversized_trace_is_refused_before_it_is_parsed():
    big = base64.b64encode(b"ABIF" + b"\x00" * (sanger.MAX_TRACE_BYTES + 10)).decode()
    with pytest.raises(ToolError) as e:
        sanger.TOOL.run(dict(DEFAULTS), {"trace": big})
    assert e.value.field == "trace"


def test_a_data_url_prefix_and_whitespace_are_accepted(demo_b64):
    raw = demo_b64.split(",", 1)[1]
    plain = sanger.TOOL.run(dict(DEFAULTS), {"trace": raw})
    wrapped = sanger.TOOL.run(dict(DEFAULTS), {"trace": "\n".join(raw[i:i + 76]
                                                                 for i in range(0, len(raw), 76))})
    assert plain["read"]["sequence"] == wrapped["read"]["sequence"]


@pytest.mark.parametrize("params,field", [
    ({"orientation": "sideways"}, "orientation"),
    ({"trim_cutoff": 0.9}, "trim_cutoff"),
    ({"trim_cutoff": 0.0}, "trim_cutoff"),
    ({"trim_min_len": 0}, "trim_min_len"),
    ({"min_variant_qv": 200}, "min_variant_qv"),
    ({"secondary_peak_ratio": 0.0}, "secondary_peak_ratio"),
    ({"match": 0}, "match"),
    ({"mismatch": 1}, "mismatch"),
    ({"gap_extend": -50}, "gap_extend"),
    ({"gap_open": -2, "gap_extend": -1}, "gap_open"),
])
def test_bad_parameters_name_the_field_they_fail_on(demo_b64, params, field):
    with pytest.raises(ToolError) as e:
        sanger.TOOL.run(dict(DEFAULTS, **params), {"trace": demo_b64})
    assert e.value.code in ("invalid_parameter", "invalid_input") and e.value.field == field


def test_a_reference_that_is_too_short_or_too_long_is_refused(demo_b64):
    with pytest.raises(ToolError) as e:
        sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": ">x\nACGTACGT\n"})
    assert e.value.field == "reference"
    with pytest.raises(ToolError) as e:
        sanger.TOOL.run(dict(DEFAULTS),
                        {"trace": demo_b64, "reference": ">x\n" + "ACGT" * (sanger.MAX_REFERENCE_NT // 4 + 10)})
    assert e.value.field == "reference"


def test_a_protein_reference_is_refused_rather_than_aligned(demo_b64):
    with pytest.raises(ToolError) as e:
        sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": ">p\n" + "MKWVTFISLLLLFSSAYS" * 4})
    assert e.value.field == "reference"


# ---------------------------------------------------------------- contract, files, evidence
def test_the_tool_declares_a_trace_input_and_writes_the_files_it_promises(demo_b64, demo_ref):
    spec = sanger.TOOL.spec
    assert spec.id == "native.sanger" and registry.get("native.sanger") is sanger.TOOL
    types = {p.name: p.type for p in spec.params}
    assert types["trace"] == "trace" and types["reference"] == "sequence"
    assert "trace" in registry.describe("native.sanger")["interface"]["inputs"]

    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref})
    files = sanger.TOOL.files(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref}, res)
    # the contract is a {filename: text} mapping, not a list of records
    assert isinstance(files, dict) and all(isinstance(v, str) for v in files.values())
    assert {"read_trimmed.fasta", "alignment.txt"} <= set(files)
    fasta = files["read_trimmed.fasta"]
    assert fasta.startswith(">") and res["read"]["sequence"] in fasta.replace("\n", "")
    aln_txt = files["alignment.txt"]
    assert "okuma" in aln_txt and "referans" in aln_txt
    head, rows = sanger.TOOL.table(res)
    assert rows and len(head) == len(rows[0])


def test_the_table_and_evidence_results_stay_consistent(demo_b64, demo_ref):
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref})
    ev = sanger.TOOL.evidence_results(res)
    assert ev and all({"name", "value"} <= set(e) for e in ev)
    joined = json.dumps(ev, ensure_ascii=False)
    assert str(res["read"]["length_nt"]) in joined
    lim = evidence.NATIVE_LIMITATIONS["native.sanger"]
    assert any("not re-called" in t or "re-call" in t for t in lim)
    assert any("flag, not an allele call" in t for t in lim)


def test_the_crosscheck_agrees_with_biopython_on_the_demo_and_says_so(demo_b64, demo_ref):
    pytest.importorskip("Bio")
    res = sanger.TOOL.run(dict(DEFAULTS), {"trace": demo_b64, "reference": demo_ref})
    checks = crosscheck.sanger(res, {"trace": demo_b64, "reference": demo_ref})
    by_name = {c["name"]: c for c in checks}
    assert {"base_calls", "quality_window_mean_qv", "trim_window", "alignment_score"} == set(by_name)
    assert all(c["executed"] and c["agree"] for c in checks), checks
    assert "Biopython" in by_name["alignment_score"]["reference"]


def test_the_crosscheck_reports_not_run_rather_than_a_false_disagreement(demo_b64):
    pytest.importorskip("Bio")
    # a non-default Mott cutoff: Biopython's abi-trim hard-codes 0.05 / 20 nt, so the windows differ by design
    res = sanger.TOOL.run(dict(DEFAULTS, trim_cutoff=0.01), {"trace": demo_b64})
    checks = {c["name"]: c for c in crosscheck.sanger(res, {"trace": demo_b64})}
    assert checks["trim_window"]["executed"] is False and checks["trim_window"]["agree"] is None
    assert "0.05" in checks["trim_window"]["reason"]
    assert checks["base_calls"]["agree"] is True          # that one is independent of the cutoff
    assert checks["alignment_score"]["executed"] is False


# ---------------------------------------------------------------- frozen golden
def test_the_frozen_golden_reproduces_every_case_and_its_oracles():
    pytest.importorskip("Bio")
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["schema"] == "localbench.sanger-golden" and doc["cases"]
    assert doc["summary"]["disagreements"] == [] and doc["summary"]["unverified_invariants"] == []
    seen = 0
    for case in doc["cases"]:
        name = case["name"]
        if name.startswith("real_"):
            src = REAL / ("3730.ab1" if "3730" in name else "310.ab1")
            if not src.exists():
                continue
            data = src.read_bytes()
        else:
            data = examples_data.sanger_demo_trace()
        assert __import__("hashlib").sha256(data).hexdigest() == case["trace_sha256"], name
        inputs = {"trace": base64.b64encode(data).decode("ascii")}
        if case["reference_fasta"]:
            inputs["reference"] = case["reference_fasta"]
        res = sanger.TOOL.run(case["params"], inputs)
        eng = case["engine"]
        assert res["trim"]["start"] == eng["trim_start"] and res["trim"]["end"] == eng["trim_end"], name
        assert res["read"]["length_nt"] == eng["read_nt"] and res["read"]["orientation"] == eng["orientation"]
        assert res["quality"]["mean_qv"] == eng["mean_qv"], name
        assert all(res["verification"].values()), name
        assert [[v["label"], v["type"], v["quality"], v["confident"]] for v in res["variants"]] == \
               eng["variants"], name
        if res["alignment"]:
            assert res["alignment"]["score"] == eng["alignment_score"], name
            assert res["alignment"]["cigar"] == eng["cigar"], name
            assert res["alignment"]["identity_percent"] == eng["identity_percent"], name
            # the oracle's score, frozen at generation time, is the one Biopython produced
            assert case["oracle"]["biopython_alignment_score"] == eng["alignment_score"], name
        assert case["agreement"]["calls_equal"] and case["agreement"]["qualities_equal"], name
        seen += 1
    assert seen >= 3                                       # the synthetic cases always run
