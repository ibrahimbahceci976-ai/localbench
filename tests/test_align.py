"""localbench.native.align: the affine-gap Gotoh aligner, against Biopython and against its own invariants.

``Bio.Align.PairwiseAligner`` is the oracle for the *score*, which is the one quantity a second implementation
can confirm exactly: with the same match/mismatch and the same affine gap model, the optimal score is a number
both sides must agree on. The chosen path is not an oracle - several alignments can share the optimal score,
so the reported one is pinned by this module's own tie-break rule (diagonal first) and the number of ties is
reported, not hidden.

The invariant tests are the important ones for a hand-written dynamic programme: the two aligned rows must
rebuild the inputs exactly, the coordinates must slice the inputs, the CIGAR must cover every column, and the
difference list must describe the same edits the rows show.
"""
import random

import pytest

from localbench.native import align


def bio_score(query, target, mode, match, mismatch, gap_open, gap_extend):
    """The same problem posed to Biopython. 'glocal' = query anchored end to end, reference ends free."""
    Align = pytest.importorskip("Bio.Align")
    a = Align.PairwiseAligner()
    a.mode = "local" if mode == "local" else "global"
    a.match_score = float(match)
    a.mismatch_score = float(mismatch)
    a.open_gap_score = float(gap_open)
    a.extend_gap_score = float(gap_extend)
    if mode == "glocal":
        a.query_end_gap_score = 0.0
    return float(a.score(target, query))


def random_dna(rng, n):
    return "".join(rng.choice("ACGT") for _ in range(n))


def mutate(rng, seq, subs=0, dels=0, ins=0):
    s = list(seq)
    for _ in range(subs):
        i = rng.randrange(len(s))
        s[i] = rng.choice([b for b in "ACGT" if b != s[i]])
    for _ in range(dels):
        if len(s) > 10:
            del s[rng.randrange(len(s))]
    for _ in range(ins):
        s.insert(rng.randrange(len(s) + 1), rng.choice("ACGT"))
    return "".join(s)


# ---------------------------------------------------------------- textbook cases
def test_identical_sequences_score_every_column_as_a_match():
    a = align.align_pair("ACGTACGT", "ACGTACGT")
    assert a["score"] == 8 * 5 and a["identity_percent"] == 100.0 and a["cigar"] == "8M"
    assert a["matches"] == 8 and a["mismatches"] == 0 and a["gaps"] == 0 and a["gap_openings"] == 0
    assert a["query_aligned"] == a["target_aligned"] == "ACGTACGT"
    assert align.differences(a) == []


def test_one_substitution_is_one_difference_with_its_coordinates():
    a = align.align_pair("ACGTTCGT", "ACGTACGT")
    assert a["mismatches"] == 1 and a["cigar"] == "8M"
    d = align.differences(a)
    assert d == [{"type": "substitution", "target_position": 5, "query_position": 5,
                  "reference": "A", "observed": "T", "length": 1}]


def test_an_affine_gap_is_opened_once_and_extended():
    """Four missing bases must cost one opening plus four extensions, not four openings."""
    q, t = "ACGTACGT", "ACGTAAAACGT"
    a = align.align_pair(q, t, gap_open=-10, gap_extend=-1)
    assert a["gaps"] == 3 and a["gap_openings"] == 1
    assert a["score"] == 8 * 5 + (-10) + 2 * (-1)        # open + two extensions for a 3 nt gap
    d = align.differences(a)
    assert len(d) == 1 and d[0]["type"] == "deletion" and d[0]["length"] == 3


def test_adjacent_gap_columns_are_one_event_not_many():
    a = align.align_pair("ACGTACGT", "ACGTGGGGGACGT")
    d = align.differences(a)
    assert [x["type"] for x in d] == ["deletion"] and d[0]["length"] == 5
    assert d[0]["reference"] == "GGGGG" and d[0]["observed"] == ""


def test_local_mode_finds_the_island_and_ignores_the_flanks():
    core = "ACGTACGTACGTACGT"
    a = align.align_pair("TTTTTT" + core + "TTTTTT", "GGGGGGGGGG" + core + "GGGGGGGGGG", mode="local")
    assert a["query_aligned"] == a["target_aligned"] == core
    assert a["score"] == len(core) * 5
    assert a["query_start"] == 6 and a["query_end"] == 6 + len(core)
    assert a["target_start"] == 10 and a["target_end"] == 10 + len(core)


def test_glocal_anchors_the_short_read_inside_the_long_reference():
    ref = random_dna(random.Random(7), 600)
    read = ref[120:420]
    a = align.align_pair(read, ref, mode="glocal")
    assert a["score"] == 300 * 5 and a["identity_percent"] == 100.0 and a["cigar"] == "300M"
    assert (a["target_start"], a["target_end"]) == (120, 420)
    assert (a["query_start"], a["query_end"]) == (0, 300)
    # the reference ends cost nothing in glocal, so the score equals that of the bare window
    assert a["score"] == align.align_pair(read, read)["score"]


def test_n_is_neutral_and_never_counted_as_a_match_or_a_mismatch():
    assert align.score_pair("N", "A", 5, -4) == 0
    assert align.score_pair("A", "n", 5, -4) == 0
    a = align.align_pair("ACNTACGT", "ACGTACGT")
    assert a["score"] == 7 * 5 + 0
    # the ambiguous column is neither a match nor a mismatch: the counter must agree with the score
    assert (a["matches"], a["mismatches"], a["ambiguous"]) == (7, 0, 1)
    assert a["matches"] + a["mismatches"] + a["ambiguous"] + a["gaps"] == a["columns"]
    assert [d["type"] for d in align.differences(a)] == ["ambiguous"]


def test_an_empty_input_is_refused_not_silently_scored():
    for q, t in (("", "ACGT"), ("ACGT", ""), ("", "")):
        with pytest.raises(ValueError):
            align.align_pair(q, t)


def test_an_oversized_problem_is_refused_before_allocating():
    big = "A" * 6000
    with pytest.raises(ValueError) as e:
        align.align_pair(big, "A" * 6000)
    assert "büyük" in str(e.value) or "large" in str(e.value).lower()


def test_a_gap_cheaper_than_a_mismatch_is_refused_instead_of_scored_wrongly():
    """gap_open + gap_extend above the mismatch score lets the true optimum jump insertion->deletion, a
    transition the three-matrix recursion forbids; this implementation would then sit one or two points below
    Biopython's optimum (verified: -2/-1 gives 366 where PairwiseAligner gives 367). Refused, not returned."""
    with pytest.raises(ValueError) as e:
        align.align_pair("ACGTACGT", "ACGTACGT", gap_open=-2, gap_extend=-1)
    assert "affine" in str(e.value)
    align.align_pair("ACGTACGT", "ACGTACGT", gap_open=-6, gap_extend=-6)     # equal costs are fine


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        align.align_pair("ACGT", "ACGT", mode="semiglobal")


# ---------------------------------------------------------------- against Biopython
@pytest.mark.parametrize("mode", ["global", "glocal", "local"])
def test_the_score_equals_biopython_over_many_random_pairs(mode):
    """120 random pairs per mode, with substitutions and indels, scored by both implementations."""
    rng = random.Random(20261225)
    for i in range(120):
        ref = random_dna(rng, rng.randrange(80, 260))
        start = rng.randrange(0, max(1, len(ref) - 60))
        read = ref[start:start + rng.randrange(40, min(120, len(ref) - start) + 1)]
        read = mutate(rng, read, subs=rng.randrange(0, 4), dels=rng.randrange(0, 3), ins=rng.randrange(0, 3))
        if not read:
            continue
        params = dict(match=5, mismatch=-4, gap_open=-10, gap_extend=-1)
        a = align.align_pair(read, ref, mode=mode, **params)
        expect = bio_score(read, ref, mode, **params)
        assert a["score"] == pytest.approx(expect), f"{mode} case {i}: {read!r} vs {ref!r}"


@pytest.mark.parametrize("gap_open,gap_extend", [(-10, -1), (-6, -6), (-20, -2), (-12, -3), (-30, -1)])
def test_the_score_equals_biopython_under_other_gap_models(gap_open, gap_extend):
    rng = random.Random(99)
    for _ in range(40):
        ref = random_dna(rng, 150)
        read = mutate(rng, ref[30:110], subs=2, dels=2, ins=1)
        a = align.align_pair(read, ref, mode="glocal", gap_open=gap_open, gap_extend=gap_extend)
        assert a["score"] == pytest.approx(bio_score(read, ref, "glocal", 5, -4, gap_open, gap_extend))


# ---------------------------------------------------------------- invariants
@pytest.mark.parametrize("mode", ["global", "glocal", "local"])
def test_every_alignment_rebuilds_its_inputs_and_its_cigar_covers_every_column(mode):
    rng = random.Random(4242)
    for _ in range(80):
        ref = random_dna(rng, rng.randrange(60, 200))
        read = mutate(rng, ref[20:90], subs=rng.randrange(0, 3), dels=rng.randrange(0, 3),
                      ins=rng.randrange(0, 3))
        a = align.align_pair(read, ref, mode=mode)
        qa, ta = a["query_aligned"], a["target_aligned"]
        assert len(qa) == len(ta) == a["columns"]
        # the rows, with gaps removed, are exactly the slices the coordinates name
        assert qa.replace("-", "") == read[a["query_start"]:a["query_end"]]
        assert ta.replace("-", "") == ref[a["target_start"]:a["target_end"]]
        # the counters add up to the column count
        assert a["matches"] + a["mismatches"] + a["ambiguous"] + a["gaps"] == a["columns"]
        # the CIGAR covers every column exactly once
        total, i = 0, 0
        while i < len(a["cigar"]):
            j = i
            while a["cigar"][j].isdigit():
                j += 1
            total += int(a["cigar"][i:j])
            i = j + 1
        assert total == a["columns"]
        # differences describe the same edits the rows show
        for d in align.differences(a):
            assert d["length"] >= 1
            if d["type"] == "substitution":
                assert ref[d["target_position"] - 1] == d["reference"]
                assert read[d["query_position"] - 1] == d["observed"]


def test_tie_breaking_is_deterministic_and_reported():
    """A homopolymer offers several equally scoring placements; the choice must be stable and counted."""
    a = align.align_pair("ACGAAAAACGT", "ACGAAAAAACGT")
    b = align.align_pair("ACGAAAAACGT", "ACGAAAAAACGT")
    assert (a["query_aligned"], a["target_aligned"]) == (b["query_aligned"], b["target_aligned"])
    assert a["ties"] > 0                       # the tool must admit the placement was not unique
    assert align.differences(a)[0]["type"] == "deletion"


def test_format_alignment_shows_three_rows_per_block_and_marks_mismatches():
    a = align.align_pair("ACGTTCGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGT",
                         "ACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGTACGT")
    lines = align.format_alignment(a, 30, query_label="okuma", target_label="referans")
    assert any("okuma" in ln for ln in lines) and any("referans" in ln for ln in lines)
    assert len([ln for ln in lines if "okuma" in ln]) == 3        # 64 columns in blocks of 30
    middle = [ln for ln in lines if set(ln.strip()) <= {"|", ".", " ", "-"} and ln.strip()]
    assert any("." in ln for ln in middle)                        # the substitution is marked


def test_differences_can_report_one_based_positions_against_an_offset_reference():
    a = align.align_pair("ACGTTCGT", "ACGTACGT")
    d = align.differences(a, target_offset=101)
    assert d[0]["target_position"] == 105
