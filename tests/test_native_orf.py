"""native.orf against Biopython 1.85 Seq.translate as an executed oracle, plus start rules and limits.

The oracle is only used here and in the runtime cross-check: the tool itself imports nothing but the
standard library. Biopython is skipped with pytest.importorskip where it is the judge.
"""
import hashlib
import json
import random
from collections import Counter

import pytest

from localbench import crosscheck
from localbench.fsutil import ROOT
from localbench.native import examples_data, orf, registry
from localbench.native.base import ToolError

COMP = str.maketrans("ACGT", "TGCA")


def rc(s: str) -> str:
    return s.translate(COMP)[::-1]


def random_dna(n: int, seed: int) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(n))


def demo_fasta():
    return examples_data.orf_demo_fasta()


def test_registry_lists_the_tool_and_its_contract():
    assert "native.orf" in registry.ids()
    assert registry.ids() == sorted(registry.ids())
    spec = registry.describe("native.orf")
    assert spec["backend"] == "python:localbench.native.orf"
    assert [p["name"] for p in spec["params"]] == ["sequence", "min_aa", "genetic_code"]
    assert spec["params"][1]["default"] == 30
    t = registry.get("native.orf")
    assert t.validation["test"] == "tests/test_native_orf.py" and "Biopython" in t.validation["oracle"]
    assert any("Biopython" in r for r in t.references)


def test_demo_orf_has_the_expected_coordinates_and_translation():
    res = orf.TOOL.run({"min_aa": 30, "genetic_code": "1"}, {"sequence": demo_fasta()})
    assert res["length"] == 285 and res["n_orfs"] == 1
    o = res["orfs"][0]
    assert (o["id"], o["frame"], o["start"], o["end"]) == ("orf1", "+1", 1, 285)
    assert (o["length_nt"], o["length_aa"]) == (285, 94)
    assert (o["start_codon"], o["stop_codon"]) == ("ATG", "TAA")
    assert o["protein"].startswith("MASKGEELFTGVVPILVELDGDVNGHKFSV")
    assert "*" not in o["protein"] and len(o["protein"]) == 94
    assert res["longest"]["length_aa"] == 94 and res["longest"]["frame"] == "+1"
    assert res["circular"] is False and res["partial_frames"] >= 1


def golden_fasta(source: str) -> str:
    """Resolve a golden case's stated origin: a repository file, or a named examples_data generator."""
    if source.endswith("()"):
        return getattr(examples_data, source.rsplit(".", 1)[1][:-2])()
    return (ROOT / source).read_text(encoding="utf-8")


def test_frozen_biopython_golden_reproduces_without_biopython():
    """Every frozen case replays exactly, and the frozen set really covers both strands.

    The coverage assertion is the half that matters. While the golden held only a forward-strand case, a
    reverse-strand error could not fail this test, and exactly such an error did sit unnoticed in the
    runtime cross-check: it translated every ORF from the forward strand whatever its frame.
    """
    g = json.loads((ROOT / "references" / "golden" / "native" / "orf_biopython.json").read_text(encoding="utf-8"))
    assert g["schema"] == "localbench.orf-golden" and g["oracle"].startswith("Biopython")
    assert g["cases"], "the golden must hold at least one case"
    frames = Counter()
    for case in g["cases"]:
        fasta = golden_fasta(case["sequence"])
        seq = "".join(l.strip() for l in fasta.splitlines() if not l.startswith(">"))
        assert hashlib.sha256(seq.encode()).hexdigest() == case["sequence_sha256"], case["name"]
        res = orf.TOOL.run(case["params"], {"sequence": fasta})
        keys = case["expected_orfs"][0]
        assert [{k: o[k] for k in keys} for o in res["orfs"]] == case["expected_orfs"], case["name"]
        frames.update(o["frame"][0] for o in case["expected_orfs"])
    assert frames["+"] >= 1 and frames["-"] >= 5, frames        # neither strand may go unexercised


def test_demo_orf_matches_biopython_translation():
    Bio = pytest.importorskip("Bio")
    from Bio.Seq import Seq
    seq = "".join(l.strip() for l in demo_fasta().splitlines() if not l.startswith(">"))
    res = orf.TOOL.run({"min_aa": 30}, {"sequence": demo_fasta()})
    ref = str(Seq(seq).translate(table=1))
    assert ref.endswith("*") and "*" not in ref[:-1]
    assert res["orfs"][0]["protein"] == ref[:-1]                  # initiator already M for ATG


def test_every_reported_orf_matches_biopython_on_random_sequences():
    pytest.importorskip("Bio.Seq")
    from Bio.Seq import Seq
    total = 0
    for seed in range(12):
        seq = random_dna(900, 20261223 + seed)
        # plant one complete forward ORF and its reverse complement so every seed has something to judge
        planted = "ATG" + "GCT" * 9 + "TAA"
        seq = seq[:200] + planted + seq[200:600] + rc(planted) + seq[600:]
        res = orf.find_orfs(seq, min_aa=10, genetic_code="1")
        assert res["n_orfs"] >= 2
        for o in res["orfs"]:
            total += 1
            nt = seq[o["start"] - 1: o["end"]]
            assert len(nt) == o["length_nt"] == 3 * (o["length_aa"] + 1)
            if o["strand"] == 1:
                coding = nt
                assert o["frame"] == f"+{((o['start'] - 1) % 3) + 1}"
            else:                                                 # reverse strand: the coding strand is the rc
                coding = rc(nt)
                assert o["frame"] == f"-{((len(seq) - o['end']) % 3) + 1}"
            assert coding[:3] == o["start_codon"] == "ATG"
            assert coding[-3:] == o["stop_codon"] in ("TAA", "TAG", "TGA")
            ref = str(Seq(coding).translate(table=1))
            assert ref.endswith("*") and "*" not in ref[:-1]
            assert o["protein"] == ref[:-1]                       # ATG -> M already, stop excluded
            assert len(o["protein"]) == o["length_aa"] and o["length_aa"] >= 10
    assert total > 100


def test_reverse_strand_orf_coordinates_map_back_to_the_forward_sequence():
    gene = "ATG" + "GCT" * 5 + "TAA"                              # 21 nt: M + 5 A, 6 aa
    seq = "AAAAA" + rc(gene) + "CCCC"
    res = orf.find_orfs(seq, min_aa=5, genetic_code="1")
    hits = [o for o in res["orfs"] if o["strand"] == -1]
    assert len(hits) == 1
    o = hits[0]
    assert (o["frame"], o["start"], o["end"]) == ("-2", 6, 26)
    assert seq[o["start"] - 1: o["end"]] == rc(gene)
    assert (o["start_codon"], o["stop_codon"], o["length_aa"]) == ("ATG", "TAA", 6)
    assert o["protein"] == "M" + "A" * 5
    assert o["length_nt"] == 21


def test_genetic_code_11_allows_gtg_and_ttg_starts_but_table_1_does_not():
    for start in ("GTG", "TTG"):
        seq = start + "GCT" * 5 + "TAA"
        assert orf.find_orfs(seq, 5, "1")["n_orfs"] == 0
        res = orf.find_orfs(seq, 5, "11")
        assert res["n_orfs"] == 1
        o = res["orfs"][0]
        assert (o["start_codon"], o["protein"], o["length_aa"]) == (start, "M" + "A" * 5, 6)
        assert res["start_codons"] == ["ATG", "GTG", "TTG"]
    # the same codons internally are V (GTG) and L (TTG): M is only for the initiator
    res = orf.find_orfs("ATG" + "GTGTTG" + "GCT" * 3 + "TAA", 5, "11")
    assert res["orfs"][0]["protein"] == "MVLA" + "A" * 2


def test_nested_orfs_in_one_frame_are_both_reported_longest_first():
    seq = "ATG" + "GCT" * 10 + "ATG" + "GCT" * 5 + "TAA"          # starts at codon 0 and 11, stop at 17
    res = orf.find_orfs(seq, min_aa=3, genetic_code="1")
    same = [o for o in res["orfs"] if o["frame"] == "+1"]
    assert [o["length_aa"] for o in same] == [17, 6]
    assert [o["start"] for o in same] == [1, 34]
    assert same[1]["protein"] in same[0]["protein"]
    assert orf.find_orfs(seq, min_aa=10, genetic_code="1")["n_orfs"] == 1
    assert orf.find_orfs(seq, min_aa=18, genetic_code="1")["n_orfs"] == 0


def test_ambiguous_codons_become_x_and_are_never_start_or_stop():
    res = orf.find_orfs("ATG" + "GCN" + "GCT" + "TAA", min_aa=2, genetic_code="1")
    assert res["n_orfs"] == 1 and res["orfs"][0]["protein"] == "MXA" and res["orfs"][0]["length_aa"] == 3
    assert any("ambiguous" in w for w in res["warnings"])
    assert orf.find_orfs("NTG" + "GCT" * 5 + "TAA", 5, "1")["n_orfs"] == 0
    assert orf.find_orfs("ATG" + "GCT" * 5 + "TRR", 5, "1")["n_orfs"] == 0   # ambiguous stop is not a stop


def test_partial_orfs_are_not_listed_and_no_orf_gives_a_warning():
    seq = "ATG" + "GCT" * 10                                   # starts, no stop before the end
    res = orf.find_orfs(seq, min_aa=5, genetic_code="1")
    assert res["n_orfs"] == 0 and res["longest"] is None and res["partial_frames"] >= 1
    assert any("partial" in w for w in res["warnings"])
    assert any("no complete ORF" in w for w in res["warnings"])
    short = orf.find_orfs("ATG" + "GCT" * 3 + "TAA", min_aa=30, genetic_code="1")
    assert short["n_orfs"] == 0 and any("no complete ORF" in w for w in short["warnings"])


def test_typed_errors_name_the_field():
    with pytest.raises(ToolError) as e:
        orf.TOOL.run({}, {"sequence": "   "})
    assert (e.value.code, e.value.field) == ("invalid_input", "sequence")
    with pytest.raises(ToolError) as e:
        orf.TOOL.run({}, {"sequence": ">x\nACGTZ"})
    assert (e.value.code, e.value.field) == ("invalid_input", "sequence")
    for params, field in (({"genetic_code": "9"}, "genetic_code"), ({"min_aa": 0}, "min_aa"),
                          ({"min_aa": "abc"}, "min_aa"), ({"min_aa": True}, "min_aa")):
        with pytest.raises(ToolError) as e:
            orf.TOOL.run(params, {"sequence": "ATG" + "GCT" * 5 + "TAA"})
        assert (e.value.code, e.value.field) == ("invalid_parameter", field), params


def test_table_evidence_and_determinism():
    res = orf.TOOL.run({"min_aa": 30}, {"sequence": demo_fasta()})
    assert res == orf.TOOL.run({"min_aa": 30}, {"sequence": demo_fasta()})
    head, rows = orf.TOOL.table(res)
    assert head == ["orf", "frame", "start", "end", "length_nt", "length_aa", "start_codon", "stop_codon", "protein"]
    assert len(rows) == 1 and rows[0][0] == "orf1" and rows[0][8] == res["orfs"][0]["protein"]
    ev = orf.TOOL.evidence_results(res)
    assert [(x["name"], x["value"]) for x in ev] == [("orf_count", 1), ("longest_aa", 94), ("longest_location", "+1:1-285")]
    env = orf.TOOL.envelope({}, res, [])
    assert env["schema"] == "localbench.native-result" and env["tool"] == "native.orf"


def test_ambiguous_dna_letters_other_than_iupac_are_refused_before_scanning():
    with pytest.raises(ToolError) as e:
        orf.TOOL.prepare({}, {"sequence": "ATG?GCT"})
    assert e.value.code == "invalid_input"


def test_runtime_crosscheck_translates_every_reported_orf_with_biopython():
    pytest.importorskip("Bio.Seq")
    prepared, _ = orf.TOOL.prepare({"min_aa": 30}, {"sequence": demo_fasta()})
    res = orf.TOOL.run({"min_aa": 30}, {"sequence": prepared["sequence"]})
    checks = crosscheck.orf(res, prepared)
    assert len(checks) == 1 and checks[0]["executed"] is True and checks[0]["agree"] is True
    assert checks[0]["name"] == "protein_translation" and "Biopython" in checks[0]["reference"]
    assert checks[0]["length_aa"] == 94 and checks[0]["checked_nt"] == 285
    # the cap keeps evidence bounded on a DNA with many ORFs
    fake = {"genetic_code": "1", "orfs": [dict(res["orfs"][0], id=f"orf{i}") for i in range(40)]}
    assert len(crosscheck.orf(fake, prepared)) == crosscheck.ORF_CHECK_CAP


def test_runtime_crosscheck_flags_a_wrong_protein():
    pytest.importorskip("Bio.Seq")
    prepared, _ = orf.TOOL.prepare({"min_aa": 30}, {"sequence": demo_fasta()})
    res = orf.TOOL.run({"min_aa": 30}, {"sequence": prepared["sequence"]})
    res["orfs"][0]["protein"] = "M" + res["orfs"][0]["protein"][1:-1] + "W"
    checks = crosscheck.orf(res, prepared)
    assert checks[0]["agree"] is False


def test_runtime_crosscheck_checks_minus_strand_orfs_on_the_reverse_complement():
    """A minus-strand ORF must be re-translated from the reverse complement, not from the forward slice.

    Coordinates are reported on the forward strand for both strands, so a reference that slices the forward
    sequence and translates it reads a minus-strand ORF in the wrong direction. That slice is almost always
    nonsense (internal stops, no initiator M), which makes the oracle report a disagreement on engine output
    that is in fact correct.
    """
    pytest.importorskip("Bio.Seq")
    gene = "ATG" + "GCT" * 10 + "TAA"                             # 36 nt: M + 10 A, 11 aa
    seq = "CCACCACCA" + rc(gene) + "CACCACCAC"
    prepared, _ = orf.TOOL.prepare({"min_aa": 10}, {"sequence": seq})
    res = orf.TOOL.run({"min_aa": 10}, {"sequence": prepared["sequence"]})
    minus = [o for o in res["orfs"] if o["strand"] == -1]
    assert len(minus) == 1 and minus[0]["protein"] == "M" + "A" * 10
    checks = crosscheck.orf(res, prepared)
    assert checks and all(c["executed"] for c in checks)
    assert all(c["agree"] for c in checks), [c for c in checks if not c["agree"]]
    on_minus = [c for c in checks if c["subject"].startswith(minus[0]["id"] + " (-")]
    assert len(on_minus) == 1
    assert on_minus[0]["reference_value"] == "M" + "A" * 10
    assert "Seq.reverse_complement().translate" in on_minus[0]["reference"]


def test_runtime_crosscheck_agrees_on_both_strands_over_random_sequences():
    """The oracle agrees with every reported ORF, and minus-strand ORFs are really among the ones checked.

    The second half matters as much as the first: an example with no minus-strand ORF leaves that path
    unexercised and lets a strand bug pass unnoticed.
    """
    pytest.importorskip("Bio.Seq")
    seen = {1: 0, -1: 0}
    for seed in range(12):
        prepared, _ = orf.TOOL.prepare({"min_aa": 10}, {"sequence": random_dna(1500, seed)})
        res = orf.TOOL.run({"min_aa": 10}, {"sequence": prepared["sequence"]})
        by_id = {o["id"]: o for o in res["orfs"][:crosscheck.ORF_CHECK_CAP]}
        for c in crosscheck.orf(res, prepared):
            if c["subject"] == "no ORFs reported":
                continue
            seen[by_id[c["subject"].split(" ")[0]]["strand"]] += 1
            assert c["executed"] is True
            assert c["agree"] is True, (seed, c["subject"], c["reference_value"], c["engine_value"])
    assert seen[1] > 20 and seen[-1] > 20, seen                   # neither strand may go unexercised
