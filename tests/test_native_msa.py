"""native.msa: the progressive aligner, its guide tree, its refusals, and the frozen Biopython golden.

What is asserted here, and what is deliberately not:

* The invariant that needs no oracle: every input sequence comes back unchanged once its gaps are removed.
  No alignment, optimal or not, may break this, so it is asserted on every case in this file.
* The *planted* answers of inputs built to have one: identical sequences must stay gap-free, a sequence with
  one internal deletion must get exactly one gap run, and a pair with two sequences must reach the optimal
  pairwise score (the progressive result for n=2 *is* the pairwise alignment).
* Agreement with Biopython on the one quantity both sides compute the same way: the optimal global score of a
  pair under the same matrix and the same affine gap model. The frozen golden
  (``references/golden/native/msa_biopython.json``) is replayed here; Biopython is *not* imported by the
  replay, so the comparison also stands where Biopython is absent.
* Determinism: the same input gives the same tree, the same columns and the same score, every time.
* That the engine refuses rather than guesses: too few, too many, too long, duplicate-named, empty or
  over-budget inputs, and a gap cost so cheap that the affine recursion's optimum would change.

No test here claims the progressive alignment is optimal for three or more sequences, and no test compares it
with MAFFT, MUSCLE, Clustal Omega or T-Coffee: none of them is bundled or called.
"""
import json

import pytest

from localbench import crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import examples_data, msa
from localbench.native.base import ToolError

GOLDEN = ROOT / "references" / "golden" / "native" / "msa_biopython.json"
PROT = {"seq_type": "protein", "matrix": "BLOSUM62", "gap_open": -11, "gap_extend": -1, "distance": "kmer"}
DNA = {"seq_type": "dna", "match": 5, "mismatch": -4, "gap_open": -10, "gap_extend": -1, "distance": "kmer"}


def fasta(pairs):
    out = []
    for name, seq in pairs:
        body = "\n".join(seq[i: i + 60] for i in range(0, len(seq), 60))
        out.append(f">{name}\n{body}\n")
    return "".join(out)


def run(pairs, **params):
    cfg = dict(PROT)
    cfg.update(params)
    text = pairs if isinstance(pairs, str) else fasta(pairs)
    return msa.TOOL.run(cfg, {"sequences": text})


def preserved(res, text, params):
    """The one invariant: gaps removed, every row is its input again (letters canonicalised the same way)."""
    recs = msa.parse_fasta(text)
    cfg = msa.parse_conditions(params, recs)
    letters = msa.substitution(cfg)[1]
    return all(s["aligned"].replace("-", "") == msa.canonical(r["sequence"], letters, cfg["seq_type"])
               for r, s in zip(recs, res["sequences"]))


# ---------------------------------------------------------------- the invariant
def test_every_input_sequence_survives_the_alignment():
    for text, params in ((examples_data.msa_protein_fasta(), {"seq_type": "auto", "matrix": "BLOSUM62"}),
                         (examples_data.msa_dna_fasta(), dict(DNA, distance="alignment"))):
        res = msa.TOOL.run(params, {"sequences": text})
        assert preserved(res, text, params)
        assert all(len(s["aligned"]) == res["n_columns"] for s in res["sequences"])


def test_identical_sequences_get_no_gap_at_all():
    seq = examples_data.msa_dna_family()[0][1]
    res = run(fasta([("a", seq), ("b", seq), ("c", seq)]), **DNA)
    assert res["n_columns"] == len(seq)
    assert res["gap_free_columns"] == len(seq) and res["fully_conserved_columns"] == len(seq)
    assert res["mean_identity"] == 100.0 and res["min_identity"] == 100.0
    assert all(s["gaps"] == 0 for s in res["sequences"])


def test_one_internal_deletion_is_one_gap_run_not_many():
    full = examples_data.msa_protein_family()[0][1]
    cut = full[:40] + full[70:]
    res = run([("ata", full), ("delesyon", cut)])
    row = res["sequences"][1]["aligned"]
    assert row.count("-") == 30
    assert "-" * 30 in row and "-" * 31 not in row                                   # exactly one run
    assert res["sequences"][0]["gaps"] == 0 and res["n_columns"] == len(full)


def test_a_sequence_type_is_detected_and_reported():
    res = msa.TOOL.run({"seq_type": "auto"}, {"sequences": examples_data.msa_dna_fasta()})
    assert res["seq_type"] == "dna" and res["matrix"] is None
    _, warns = msa.TOOL.prepare({"seq_type": "auto"}, {"sequences": examples_data.msa_dna_fasta()})
    assert any("detected as dna" in w for w in warns)
    res = msa.TOOL.run({"seq_type": "auto"}, {"sequences": examples_data.msa_protein_fasta()})
    assert res["seq_type"] == "protein" and res["matrix"] == "BLOSUM62"


# ---------------------------------------------------------------- the planted examples
def test_the_protein_example_aligns_its_family_in_distance_order():
    text = examples_data.msa_protein_fasta()
    res = msa.TOOL.run({"seq_type": "auto"}, {"sequences": text})
    assert res["n_sequences"] == 5 and res["seq_type"] == "protein"
    # examples_data mutates one ancestor at rising rates, so the closest pair must merge first and the most
    # distant sequence must be the last one joined
    assert [m["left"] for m in res["merges"]][0] == "S1"
    assert res["merges"][0]["right"] == "S2"
    assert res["merges"][-1]["left"] == "S5"
    ids = [s["id"] for s in res["sequences"]]
    assert ids == ["S1", "S2", "S3", "S4", "S5"]
    # identity must fall away from the ancestor, pair by pair
    row = res["identity_matrix"][0]
    assert row[1] > row[2] > row[3] > row[4]
    assert preserved(res, text, {"seq_type": "auto"})


def test_the_dna_example_uses_alignment_distances_when_asked():
    text = examples_data.msa_dna_fasta()
    params = dict(DNA, distance="alignment")
    res = msa.TOOL.run(params, {"sequences": text})
    assert res["n_sequences"] == 4 and res["conditions"]["distance"] == "alignment"
    # one distance per pair, every one from a real pairwise alignment
    assert len(res["distance_pairs"]) == 6
    ids = {r["id"] for r in msa.parse_fasta(text)}
    for p in res["distance_pairs"]:
        assert p["i"] in ids and p["j"] in ids and p["i"] != p["j"]
        assert isinstance(p["score"], float) and 0.0 <= p["identity_percent"] <= 100.0
    _, warns = msa.TOOL.prepare(params, {"sequences": text})
    assert any("6 pairwise alignments" in w for w in warns)
    assert preserved(res, text, params)


def test_the_guide_tree_is_a_merge_order_with_short_node_names():
    res = msa.TOOL.run({"seq_type": "auto"}, {"sequences": examples_data.msa_protein_fasta()})
    nodes = [m["node"] for m in res["merges"]]
    assert nodes == ["N1", "N2", "N3", "N4"]
    # every merge joins names that exist already: leaves S#, or an earlier node
    known = {s["id"] for s in res["sequences"]}
    for m in res["merges"]:
        assert m["left"] in known and m["right"] in known
        known.add(m["node"])
    assert res["guide_tree_newick"].endswith(";") and res["guide_tree_newick"].count("(") == 4


def test_column_marks_follow_the_engines_own_scale():
    res = run([("a", "MKTAYIAKQRQ"), ("b", "MKTAYIAKQRQ"), ("c", "MKTAYIAKQRK")])
    assert res["symbols"][:10] == "*" * 10          # the first ten columns are identical in all three
    assert res["symbols"][10] in ":." and res["n_columns"] == 11
    assert "Clustal" in res["symbol_scale"]
    # a column with a gap is always blank, never a dot
    res2 = run([("a", "MKTAYIAKQRQ"), ("b", "MKTAYAKQRQ")])
    gapcol = res2["sequences"][1]["aligned"].index("-")
    assert res2["symbols"][gapcol] == " "


def test_consensus_only_reports_a_majority_letter():
    res = run([("a", "MKTAYIAKQRQ"), ("b", "MKTAYIAKQRQ"), ("c", "WWWWWWWWWWW")])
    # two of three agree everywhere, so the consensus is the shared sequence, not the odd one out
    assert res["consensus"] == "MKTAYIAKQRQ"


# ---------------------------------------------------------------- determinism and resources
def test_the_same_input_gives_the_same_alignment_every_time():
    text = examples_data.msa_protein_fasta()
    a = msa.TOOL.run(dict(PROT), {"sequences": text})
    b = msa.TOOL.run(dict(PROT), {"sequences": text})
    assert a == b


def test_prepare_normalises_input_and_strips_gaps():
    text = ">a\nMKT-AYI AKQ\n>b\nMKTAYIAK-Q\n"
    norm, warns = msa.TOOL.prepare(dict(PROT), {"sequences": text})
    assert norm["sequences"] == ">a\nMKTAYIAKQ\n>b\nMKTAYIAKQ\n"
    assert isinstance(warns, list)


def test_memory_estimate_grows_with_the_longest_sequence():
    short = msa.TOOL.estimate_mem_mb({"sequences": fasta([("a", "MKTA" * 10), ("b", "MKTA" * 10)])})
    long = msa.TOOL.estimate_mem_mb({"sequences": fasta([("a", "MKTA" * 300), ("b", "MKTA" * 300)])})
    assert 0 < short < long
    assert msa.TOOL.estimate_mem_mb({"sequences": "not a fasta"}) == 64.0


# ---------------------------------------------------------------- refusals
def test_too_few_sequences_is_refused():
    with pytest.raises(ToolError) as e:
        run([("a", "MKTAYIAKQRQ")])
    assert e.value.code == "invalid_input" and e.value.field == "sequences"


def test_too_many_sequences_is_refused():
    pairs = [(f"s{i}", "MKTAYIAKQRQ") for i in range(msa.MAX_SEQUENCES + 1)]
    with pytest.raises(ToolError) as e:
        run(pairs)
    assert e.value.code == "resource" and str(msa.MAX_SEQUENCES) in e.value.message


def test_a_too_long_sequence_is_refused():
    with pytest.raises(ToolError) as e:
        run([("a", "M" * (msa.MAX_LENGTH + 1)), ("b", "MKTAYIAKQRQ")])
    assert e.value.code == "resource" and f"{msa.MAX_LENGTH:,}" in e.value.message


def test_duplicate_names_are_refused_rather_than_silently_merged():
    with pytest.raises(ToolError) as e:
        run([("a", "MKTAYIAKQRQ"), ("a", "MKTAYIAKQRK")])
    assert e.value.code == "invalid_input" and "a" in e.value.message


def test_an_empty_record_is_refused():
    with pytest.raises(ToolError) as e:
        run([("a", "MKTAYIAKQRQ"), ("b", "")])
    assert e.value.code == "invalid_input"


def test_a_gap_cheaper_than_the_worst_column_is_refused():
    # gap_open + gap_extend must not be lighter than the worst aligned column, or the affine model's ban on
    # adjacent insertion+deletion would silently change the optimum
    with pytest.raises(ToolError) as e:
        run([("a", "ACGTACGTAC"), ("b", "ACGTACGTAG")], **dict(DNA, gap_open=-1, gap_extend=-1))
    assert e.value.code == "invalid_parameter" and e.value.field == "gap_open"


def test_unknown_parameters_are_refused_by_name():
    for bad, field in (({"seq_type": "rna"}, "seq_type"), ({"matrix": "PAM250"}, "matrix"),
                       ({"distance": "neighbour-joining"}, "distance")):
        with pytest.raises(ToolError) as e:
            run([("a", "MKTAYIAKQRQ"), ("b", "MKTAYIAKQRK")], **bad)
        assert e.value.code == "invalid_parameter" and e.value.field == field


def test_an_oversized_set_is_refused_before_it_runs():
    # two sequences at the length cap are fine; the per-merge cell budget is what stops a longer one
    n = msa.MAX_LENGTH
    assert n * n <= msa.MAX_CELLS
    recs = msa.parse_fasta(fasta([("a", "M" * n), ("b", "M" * n)]))
    cfg = msa.parse_conditions(dict(PROT), recs)
    assert cfg["estimated_cells"] == n * n
    # fifty sequences at the cap would blow the whole-run budget
    many = msa.parse_fasta(fasta([(f"s{i}", "M" * n) for i in range(msa.MAX_SEQUENCES)]))
    with pytest.raises(ToolError) as e:
        msa.parse_conditions(dict(PROT), many)
    assert e.value.code == "resource" and "limit" in e.value.message


# ---------------------------------------------------------------- scoring table
def test_ambiguous_bases_score_zero_against_everything_including_themselves():
    cfg = msa.parse_conditions(dict(DNA), msa.parse_fasta(fasta([("a", "ACGT"), ("b", "ACGT")])))
    sub, letters = msa.substitution(cfg)
    assert sub["N"]["N"] == 0 and sub["N"]["A"] == 0 and sub["A"]["N"] == 0
    assert sub["A"]["A"] == cfg["match"] * msa.SCALE and sub["A"]["C"] == cfg["mismatch"] * msa.SCALE
    assert sub["T"]["U"] == cfg["match"] * msa.SCALE          # the same base, written for RNA


def test_the_bundled_matrices_are_the_published_blosum_tables():
    assert msa.MATRIX_NAMES == ["BLOSUM45", "BLOSUM62", "BLOSUM80"]
    for name in msa.MATRIX_NAMES:
        m = msa.MATRICES[name]
        assert len(m["alphabet"]) == 24 and len(m["scores"]) == 24 * 24
        assert m["scores"]["WW"] > 0 and m["scores"]["AW"] < 0
    assert msa.MATRICES["BLOSUM62"]["scores"]["AA"] == 4           # the published value
    assert msa.MATRICES["BLOSUM62"]["scores"]["WW"] == 11
    # the tables are not ours: the bundle says where they came from and the tool cites the paper
    assert "NCBI" in msa.MATRIX_SOURCE and "Biopython" in msa.MATRIX_SOURCE
    assert any("Henikoff" in r for r in msa.TOOL.references)


def test_a_protein_letter_outside_the_matrix_is_scored_as_x_and_said_so():
    _, warns = msa.TOOL.prepare(dict(PROT), {"sequences": fasta([("a", "MKTAYIAKQRQ"), ("b", "MKTAYIAKQRU")])})
    assert any("selenocysteine" in w for w in warns)


# ---------------------------------------------------------------- advisories
def test_distant_sequences_raise_the_twilight_zone_flag():
    a = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEKAVQVKVKALPDAQFEVVHSLAKWKRQTLGQHDFSAGEGLYTHMKALRPDEDRLSPLHSVYVDQWDWERVMGDGERQFSTLKSTVEAIWAGIKATEAAVSEEFGLAPFLPDQIHFVHSQELLSRYPDLDAKGRERAIAKDLGAVFLVGIGGKLSDGHRHDVRAPDYDDWSTPSELGHAGLNGDILVWNPVLEDAFELSSMGIRVDADTLKHQLALTGDEDRLELEWHQALLRGEMPQTIGGGIGQSRLTMLLLQLPHIGQVQAGVWPAAVRESVPSLL"
    b = "MSEYQNVAIIGAGPAGLSAAYELTKRGHQVTVFEKNEKVGGLSQSFTFKNGAKYDIGGHRFFSKSEEVNQFWKDILGDDLIYRPRLSRIYYQGKFFDYPLKPFNALMNLGFIKSAICFLSYFFTKYFKPRKDTSFEDWVTTRFGKRLYEIFFKDYTEKVWGVPCSELSADWAAQRIKNLSLKKAILNAISGRGKKSNAVIDEFLYPKFGPGQLYEKMANQIQDHGGEVFLNSEVKQIISQDNRVAAVHTAEGEEYAADYYISSMPLPELVKGLDSSPPAEVLDAAHSLQYRDFITVSLMVKQKQLFPDNWIYIHDPAVKVGRIQNFKNWSPYMVKDSDTCLGLEYFCFEDDELWSMSDQDLVDLALKELAELNLIEKSDIVDSFVVRMPKAYPIYDLGYQKNLDTIRHFLDSFSNLQTVGRNGMHRYNNQDHSMLTAMLAAKNILGEKEDIWQVNTDAHYEE"
    res = run([("kisa", a[:200]), ("uzak", b[:200])])
    kinds = [r["type"] for r in res["risks"]]
    assert "twilight_zone" in kinds
    hit = next(r for r in res["risks"] if r["type"] == "twilight_zone")
    assert hit["severity"] in ("high", "medium") and hit["value"] < 30.0
    # the machine-readable risk and its Turkish sentence travel together
    assert "%" in hit["message"] and "alacakaranl" in hit["message"]
    assert hit["message"] in res["advisories"]
    assert res["clean"] is False and res["n_risks"] == len(res["risks"])


def test_a_half_length_member_raises_the_length_spread_flag():
    prot = examples_data.msa_protein_family()
    res = run([prot[0], prot[1], (prot[2][0] + "_yarim", prot[2][1][:60])])
    assert "length_spread" in [r["type"] for r in res["risks"]]


def test_the_kmer_route_says_it_is_an_estimate():
    res = msa.TOOL.run({"seq_type": "auto"}, {"sequences": examples_data.msa_protein_fasta()})
    assert any("k-tuple" in a for a in res["advisories"])
    assert any("Progressive" in a and "en iyi hizalama değildir" in a for a in res["advisories"])


# ---------------------------------------------------------------- outputs
def test_the_four_files_are_written_and_agree_with_the_result():
    text = examples_data.msa_dna_fasta()
    res = msa.TOOL.run(dict(DNA), {"sequences": text})
    files = msa.TOOL.files(dict(DNA), {"sequences": text}, res)
    assert set(files) == {"alignment.fasta", "alignment.txt", "tree.nwk", "identity.csv"}
    # the FASTA holds exactly the result's rows
    lines = [l for l in files["alignment.fasta"].splitlines() if not l.startswith(">")]
    assert lines == [s["aligned"] for s in res["sequences"]]
    assert files["tree.nwk"].strip() == res["guide_tree_newick"]
    assert files["identity.csv"].splitlines()[0].startswith("name,")
    assert len(files["identity.csv"].strip().splitlines()) == res["n_sequences"] + 1
    assert res["symbol_scale"] in files["alignment.txt"]


def test_table_and_evidence_results_describe_the_run():
    res = msa.TOOL.run(dict(DNA), {"sequences": examples_data.msa_dna_fasta()})
    head, rows = msa.TOOL.table(res)
    assert head[0] == "id" and len(rows) == res["n_sequences"]
    assert all(r[3] == res["n_columns"] for r in rows)
    names = [e["name"] for e in msa.TOOL.evidence_results(res)]
    assert names == ["columns", "mean_identity", "fully_conserved_columns", "sum_of_pairs", "guide_tree"]


def test_the_spec_declares_its_validation_and_its_scope():
    spec = msa.TOOL.spec
    assert spec.id == "native.msa" and "alignment" in spec.groups
    assert msa.TOOL.validation["golden"] == "references/golden/native/msa_biopython.json"
    assert "PairwiseAligner" in msa.TOOL.validation["oracle"]
    assert len(msa.TOOL.references) >= 8
    assert {o["name"] for o in spec.outputs} == {"result.json", "alignment.fasta", "alignment.txt",
                                                 "tree.nwk", "identity.csv"}


def test_the_published_limitations_match_the_engines_own_caps():
    lims = evidence.NATIVE_LIMITATIONS["native.msa"]
    assert len(lims) == 6
    blob = " ".join(lims)
    for tool in ("MAFFT", "MUSCLE", "Clustal Omega", "T-Coffee"):
        assert tool in blob
    assert f"{msa.MIN_SEQUENCES}-{msa.MAX_SEQUENCES} sequences" in blob
    assert f"{msa.MAX_LENGTH:,} residues" in blob
    assert f"{msa.MAX_CELLS:,}" in blob and f"{msa.MAX_TOTAL_CELLS:,}" in blob
    assert "not claimed" in blob or "not a provably optimal" in blob


# ---------------------------------------------------------------- the runtime oracle
def test_the_runtime_crosscheck_scores_leaf_pairs_against_biopython():
    pytest.importorskip("Bio")
    text = examples_data.msa_dna_fasta()
    res = msa.TOOL.run(dict(DNA), {"sequences": text})
    checks = crosscheck.msa(res, dict(DNA), {"sequences": text})
    kept = [c for c in checks if c["name"] == "pairwise_score"]
    assert len(kept) == 6 and all(c["executed"] and c["agree"] for c in kept)
    assert all("PairwiseAligner" in c["reference"] for c in kept)
    inv = [c for c in checks if c["name"] == "sequences_preserved"]
    assert len(inv) == 1 and inv[0]["executed"] and inv[0]["agree"]


def test_the_oracle_refuses_to_claim_a_pair_it_cannot_score():
    pytest.importorskip("Bio")
    dna = examples_data.msa_dna_family()
    amb = dna[1][1][:30] + "NNNNN" + dna[1][1][35:]
    text = fasta([dna[0], (dna[1][0] + "_N", amb)])
    res = msa.TOOL.run(dict(DNA), {"sequences": text})
    checks = crosscheck.msa(res, dict(DNA), {"sequences": text})
    skipped = [c for c in checks if c["name"] == "pairwise_score" and not c["executed"]]
    assert len(skipped) == 1 and "no Biopython equivalent" in skipped[0]["reason"]
    assert all(c["agree"] is None for c in skipped)


def test_the_oracle_catches_a_broken_alignment():
    pytest.importorskip("Bio")
    text = examples_data.msa_dna_fasta()
    res = msa.TOOL.run(dict(DNA), {"sequences": text})
    broken = json.loads(json.dumps(res))
    row = broken["sequences"][0]["aligned"]
    broken["sequences"][0]["aligned"] = row[:-1] + ("A" if row[-1] != "A" else "C")
    checks = crosscheck.msa(broken, dict(DNA), {"sequences": text})
    bad = [c for c in checks if c["name"] == "sequences_preserved" and c["agree"] is False]
    assert bad, "a changed residue must be reported, not ignored"


def test_the_job_level_dispatch_reaches_the_msa_oracle():
    pytest.importorskip("Bio")
    text = examples_data.msa_dna_fasta()
    res = msa.TOOL.run(dict(DNA), {"sequences": text})
    job = {"tool": "native.msa", "status": "done", "params": dict(DNA)}
    checks = crosscheck.for_job(job, {"results": res}, {"sequences": text})
    assert checks and all(c["executed"] for c in checks)
    assert crosscheck.for_job({**job, "status": "running"}, {"results": res}, {"sequences": text}) == []


# ---------------------------------------------------------------- the frozen golden
def test_the_frozen_golden_is_replayed_without_biopython():
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["schema"] == "localbench.msa-golden"
    assert doc["oracle"]["name"] == "Biopython"
    assert doc["summary"]["disagreements"] == []
    assert doc["summary"]["engine_version"] == msa.TOOL.spec.version
    assert len(doc["cases"]) >= 10
    for case in doc["cases"]:
        res = msa.TOOL.run(case["params"], {"sequences": case["sequences"]})
        eng = case["engine"]
        assert [s["aligned"] for s in res["sequences"]] == eng["aligned"], case["name"]
        assert res["n_columns"] == eng["n_columns"] and res["sum_of_pairs"] == eng["sum_of_pairs"]
        assert res["guide_tree_newick"] == eng["guide_tree_newick"], case["name"]
        assert res["identity_matrix"] == eng["identity_matrix"], case["name"]
        assert res["symbols"] == eng["symbols"] and res["consensus"] == eng["consensus"]
        assert case["agreement"]["sequences_preserved"] is True
        assert case["agreement"]["pairwise_kernel_equal"] is True
        # the engine's own pairwise score must still equal the frozen Biopython score, pair by pair
        recs = msa.parse_fasta(case["sequences"])
        cfg = msa.parse_conditions(case["params"], recs)
        sub, letters = msa.substitution(cfg)
        bare = [msa.canonical(r["sequence"], letters, cfg["seq_type"]) for r in recs]
        by_label = {r["label"]: s for r, s in zip(recs, bare)}
        for p in case["oracle"]["pairwise"]:
            a, b = p["pair"].split(" vs ")
            assert msa.pairwise_score(by_label[a], by_label[b], cfg, sub) == p["biopython_score"], case["name"]


def test_the_two_sequence_cases_reach_the_optimum():
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    pairs = [c for c in doc["cases"] if c["engine"]["n_sequences"] == 2 and "optimum" in c["oracle"]]
    assert len(pairs) >= 4
    for case in pairs:
        o = case["oracle"]
        assert o["engine_alignment_is_optimal"] is True
        assert o["engine_alignment_score"] == o["optimum"], case["name"]
