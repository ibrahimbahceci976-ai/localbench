"""native.blast: the local BLAST+ interface, its verification of every HSP, and the frozen golden.

What is asserted here, and what is deliberately not
---------------------------------------------------
BLAST+ is the reference implementation of its own search. There is no second program in this package that
could be asked "did you find the right hits?", because a seed-based heuristic has no ground truth: a real
but weak similarity that never produces a word seed is simply never reported. So this file never asserts
that a hit *exists* for an arbitrary input, and never asserts an E-value against an expected number.

What it does assert:

* **Planted answers.** The example set is synthetic and built so that the right answer is known by
  construction: an exact slice of a library sequence must be found at its own coordinates on the plus
  strand, the reverse complement of a slice must be found on the minus strand, and an unrelated sequence's
  correct answer is "no hit". Those three are checked as facts, not as statistics.
* **The runtime verification itself.** Every reported HSP's aligned strings, with gaps removed, must be the
  input residues at the reported coordinates (reverse complement for minus strand), and identity, length
  and mismatches must survive a recount. A hit that fails this must be *flagged*, not silently kept: a
  deliberately corrupted result is run through the engine's own checker and through the cross-check oracle.
* **Refusals.** A mixed alphabet, a program that does not match the alphabet, an out-of-range or
  impossible word size, too many or too long records and duplicate names are refused with the documented
  error code and field, before any process starts.
* **Method properties, as properties.** megablast's 28 nt word cannot seed a 22 nt query, so forcing that
  task must *lose* the short query and raise the ``short_query_task`` risk. ``strand=plus`` must lose the
  minus-strand hit. Filters must drop hits after the search and say how many.
* **The frozen golden** (``references/golden/native/blast_recount.json``): the coordinates, strands,
  identities and recounts of 22 HSPs over 8 cases as BLAST+ 2.17 reported them on this machine, each one
  checked against a Biopython oracle at generation time. The replay is skipped when BLAST+ is absent, but
  the golden's own internal consistency (engine recount vs oracle recount) is replayed without it.

Everything that touches a BLAST+ process is skipped when no local BLAST+ is installed; the parsing,
shaping, verification and golden-consistency tests run everywhere.
"""
import json

import pytest

from localbench import crosscheck, evidence
from localbench.backends import blast as backend
from localbench.fsutil import ROOT
from localbench.native import blast
from localbench.native.base import ToolError

GOLDEN = ROOT / "references" / "golden" / "native" / "blast_recount.json"

has_blast = backend.available("blastn") and backend.available("blastp") and backend.available("makeblastdb")
needs_blast = pytest.mark.skipif(not has_blast, reason="no local NCBI BLAST+ (blastn/blastp/makeblastdb)")


def examples(kind="nucleotide"):
    from localbench.native import examples_data
    if kind == "protein":
        return {"query": examples_data.blast_protein_query_fasta(),
                "subject": examples_data.blast_protein_subject_fasta()}
    return {"query": examples_data.blast_query_fasta(),
            "subject": examples_data.blast_subject_fasta()}


def run(params=None, kind="nucleotide", inputs=None):
    return blast.TOOL.run(params or {}, inputs or examples(kind))


def records(fasta, field="query"):
    limits = {"query": (blast.MAX_QUERIES, blast.MAX_QUERY_LENGTH, blast.MAX_QUERY_TOTAL),
              "subject": (blast.MAX_SUBJECTS, blast.MAX_SUBJECT_LENGTH, blast.MAX_SUBJECT_TOTAL)}[field]
    return {r["label"]: r["sequence"] for r in blast.parse_fasta(fasta, field, *limits)}


def hit_of(result, query_id):
    return [h for h in result["hits"] if h["query"] == query_id]


# ---------------------------------------------------------------- parsing, with no process started
def test_fasta_parsing_keeps_the_first_word_as_the_name_blast_will_report():
    recs = blast.parse_fasta(">omurga parça 1 | uzun başlık\nACGTACGTAC\n", "query", 10, 100, 1000)
    assert len(recs) == 1
    assert recs[0]["label"] == "omurga" and recs[0]["name"] == "omurga parça 1 | uzun başlık"
    assert recs[0]["sequence"] == "ACGTACGTAC" and recs[0]["length"] == 10


def test_bare_lines_without_a_header_become_numbered_records():
    recs = blast.parse_fasta("acgtacgtac\nttttgggg\n", "query", 10, 100, 1000)
    assert [r["label"] for r in recs] == ["dizi1", "dizi2"]
    assert recs[0]["sequence"] == "ACGTACGTAC", "lower case must be folded, not refused"


def test_gaps_dots_and_stops_are_stripped_so_an_alignment_can_be_pasted_in():
    recs = blast.parse_fasta(">a\nACGT--ACGT..N*\n", "query", 10, 100, 1000)
    assert recs[0]["sequence"] == "ACGTACGTN"


@pytest.mark.parametrize("text,code,field", [
    ("", "invalid_input", "query"),
    (">a\n\n", "invalid_input", "query"),
    (">a\nACGT\n>a\nTTTT\n", "invalid_input", "query"),
])
def test_unusable_input_is_refused_with_the_documented_code(text, code, field):
    with pytest.raises(ToolError) as e:
        blast.parse_fasta(text, field, 10, 100, 1000)
    assert e.value.code == code and e.value.field == field


def test_the_caps_are_resource_errors_not_crashes():
    many = "".join(f">q{i}\nACGTACGTAC\n" for i in range(11))
    with pytest.raises(ToolError) as e:
        blast.parse_fasta(many, "query", 10, 100, 1000)
    assert e.value.code == "resource" and "at most 10" in e.value.message

    with pytest.raises(ToolError) as e:
        blast.parse_fasta(">long\n" + "A" * 101 + "\n", "query", 10, 100, 1000)
    assert e.value.code == "resource" and "the limit for 'query' is 100" in e.value.message

    with pytest.raises(ToolError) as e:
        blast.parse_fasta("".join(f">q{i}\n{'A' * 90}\n" for i in range(9)), "query", 10, 100, 500)
    assert e.value.code == "resource" and "the limit is 500" in e.value.message


def test_alphabet_detection_separates_nucleotide_from_protein():
    assert blast.detect_type([{"sequence": "ACGTACGTNNRY"}]) == "nucl"
    assert blast.detect_type([{"sequence": "MKWVTFISLLLLFSSAYS"}]) == "prot"
    # one protein record in a nucleotide set is enough to make the whole set protein: a mixed database
    # cannot be built, and guessing would produce a silently wrong search
    assert blast.detect_type([{"sequence": "ACGTACGTAC"}, {"sequence": "MKWVTFISLLLLFSSAYS"}]) == "prot"


def test_a_mixed_alphabet_is_refused_before_any_process_starts():
    q = blast.parse_fasta(">q\n" + "ACGT" * 20, "query", 10, 500, 5000)
    s = blast.parse_fasta(">s\nMKWVTFISLLLLFSSAYSRGVFRR\n", "subject", 10, 500, 5000)
    with pytest.raises(ToolError) as e:
        blast.parse_conditions({}, q, s)
    assert e.value.code == "invalid_input" and e.value.field == "subject"
    assert "nucleotide database" in e.value.message


def test_blastp_refuses_a_nucleotide_query_instead_of_translating_it():
    q = blast.parse_fasta(">q\n" + "ACGT" * 20, "query", 10, 500, 5000)
    s = blast.parse_fasta(">s\nMKWVTFISLLLLFSSAYSRGVFRR\n", "subject", 10, 500, 5000)
    with pytest.raises(ToolError) as e:
        blast.parse_conditions({"program": "blastp"}, q, s)
    assert e.value.code == "invalid_input" and e.value.field == "query"
    assert "blastp expects protein queries" in e.value.message


# ---------------------------------------------------------------- task and word size decisions
@pytest.mark.parametrize("lengths,task", [
    ((300, 400, 500), "megablast"),      # all long: the fast near-identical path
    ((300, 22), "blastn"),               # mixed: word 11 still seeds 22 nt and scores the long ones properly
    ((22, 25), "blastn-short"),          # every query short: the retuned task
])
def test_auto_picks_the_task_from_the_shortest_and_the_longest_query(lengths, task):
    text = "".join(f">q{i}\n{('ACGTTGCA' * 100)[:n]}\n" for i, n in enumerate(lengths))
    q = blast.parse_fasta(text, "query", 10, 5000, 50000)
    s = blast.parse_fasta(">s\n" + "ACGTTGCA" * 200, "subject", 10, 5000, 50000)
    assert blast.parse_conditions({}, q, s)["task"] == task


def test_blastp_ignores_the_blastn_task_and_the_strand():
    q = blast.parse_fasta(">q\nMKWVTFISLLLLFSSAYSRGVFRR\n", "query", 10, 500, 5000)
    s = blast.parse_fasta(">s\nMKWVTFISLLLLFSSAYSRGVFRRMKW\n", "subject", 10, 500, 5000)
    cfg = blast.parse_conditions({"program": "blastp", "task": "megablast", "strand": "minus"}, q, s)
    assert cfg["task"] == "blastp" and cfg["strand"] == "both" and cfg["db_type"] == "prot"


@pytest.mark.parametrize("program,word,ok", [
    ("blastn", 2, False), ("blastn", 4, True), ("blastn", 64, True),
    ("blastp", 1, False), ("blastp", 3, True), ("blastp", 8, False),
])
def test_word_size_is_checked_against_the_programs_own_limits(program, word, ok):
    letters = "ACGTTGCA" * 20 if program == "blastn" else "MKWVTFISLLLLFSSAYSRGVFRR" * 4
    q = blast.parse_fasta(f">q\n{letters}\n", "query", 10, 500, 5000)
    s = blast.parse_fasta(f">s\n{letters}\n", "subject", 10, 500, 5000)
    if ok:
        assert blast.parse_conditions({"program": program, "word_size": word}, q, s)["word_size"] == word
    else:
        with pytest.raises(ToolError) as e:
            blast.parse_conditions({"program": program, "word_size": word}, q, s)
        assert e.value.code == "invalid_parameter" and e.value.field == "word_size"
        floor, ceiling = blast.WORD_LIMITS[program]
        assert f"between {floor} and {ceiling}" in e.value.message


def test_a_word_longer_than_the_shortest_query_can_never_seed_and_is_refused():
    q = blast.parse_fasta(">short\nACGTACGTAC\n", "query", 10, 500, 5000)
    s = blast.parse_fasta(">s\n" + "ACGTTGCA" * 50, "subject", 10, 500, 5000)
    with pytest.raises(ToolError) as e:
        blast.parse_conditions({"word_size": 16}, q, s)
    assert e.value.code == "invalid_parameter" and "no seed could ever match" in e.value.message


@pytest.mark.parametrize("params,field", [
    ({"evalue": "çok"}, "evalue"),
    ({"evalue": float("nan")}, "evalue"),
    ({"max_targets": 0}, "max_targets"),
    ({"max_targets": 2.5}, "max_targets"),
    ({"max_targets": True}, "max_targets"),
    ({"min_identity": 101}, "min_identity"),
    ({"min_coverage": -1}, "min_coverage"),
    ({"program": "blastx"}, "program"),
    ({"task": "tblastn"}, "task"),
    ({"strand": "ileri"}, "strand"),
])
def test_out_of_range_parameters_name_the_field_they_came_from(params, field):
    q = blast.parse_fasta(">q\n" + "ACGTTGCA" * 20, "query", 10, 5000, 50000)
    s = blast.parse_fasta(">s\n" + "ACGTTGCA" * 50, "subject", 10, 5000, 50000)
    with pytest.raises(ToolError) as e:
        blast.parse_conditions(params, q, s)
    assert e.value.code == "invalid_parameter" and e.value.field == field


def test_the_command_line_is_built_without_a_single_network_option():
    q = blast.parse_fasta(">q\n" + "ACGTTGCA" * 20, "query", 10, 5000, 50000)
    s = blast.parse_fasta(">s\n" + "ACGTTGCA" * 50, "subject", 10, 5000, 50000)
    cfg = blast.parse_conditions({"task": "blastn", "strand": "plus", "word_size": 11}, q, s)
    args = blast.command_line(cfg, blast.COLUMNS_NUCL)
    assert "-query" in args and "-db" in args and "-num_threads" in args
    assert args[args.index("-strand") + 1] == "plus"
    assert args[args.index("-word_size") + 1] == "11"
    assert args[args.index("-dust") + 1] == "yes"
    for bad in backend.NETWORK_FLAGS:
        assert bad not in args
    assert "-outfmt" in args and args[args.index("-outfmt") + 1].startswith("6 qseqid")


def test_low_complexity_masking_can_be_switched_off_per_program():
    q = blast.parse_fasta(">q\n" + "ACGTTGCA" * 20, "query", 10, 5000, 50000)
    s = blast.parse_fasta(">s\n" + "ACGTTGCA" * 50, "subject", 10, 5000, 50000)
    cfg = blast.parse_conditions({"filter_low_complexity": False}, q, s)
    assert "no" == blast.command_line(cfg, blast.COLUMNS_NUCL)[-1]
    p = blast.parse_fasta(">q\nMKWVTFISLLLLFSSAYSRGVFRR\n", "query", 10, 500, 5000)
    pcfg = blast.parse_conditions({"program": "blastp", "filter_low_complexity": False}, p, p)
    pargs = blast.command_line(pcfg, blast.COLUMNS_PROT)
    assert pargs[pargs.index("-seg") + 1] == "no" and "-dust" not in pargs and "-strand" not in pargs


# ---------------------------------------------------------------- the verification, without BLAST
def test_the_recount_counts_columns_matches_mismatches_and_gap_runs():
    r = blast.recount("ACGT--ACGTAC", "ACGTTTACGAAC")
    assert r["columns"] == 12 and r["gap_columns"] == 2 and r["gap_opens"] == 1
    assert r["matches"] == 9 and r["mismatches"] == 1
    assert r["identity_percent"] == round(9 * 100 / 12, 3)
    two = blast.recount("AC-GT-AC", "ACTGTTAC")
    assert two["gap_columns"] == 2 and two["gap_opens"] == 2, "two separate runs are two gap opens"


def test_the_reverse_complement_handles_every_ambiguity_letter():
    assert blast.reverse_complement("ACGT") == "ACGT"
    assert blast.reverse_complement("AAAGGG") == "CCCTTT"
    assert blast.reverse_complement(blast.reverse_complement("ACGTRYSWKMBDHVN")) == "ACGTRYSWKMBDHVN"


def test_a_hit_whose_letters_are_not_the_input_letters_fails_the_check():
    qseq, sseq = "ACGTACGTACGTACGT", "TTACGTACGTACGTACGTTT"
    hit = {"q_start": 1, "q_end": 16, "s_start": 3, "s_end": 18, "strand": "plus",
           "query_aligned": qseq, "subject_aligned": qseq, "identity": 100.0, "length": 16,
           "mismatches": 0, "recount": blast.recount(qseq, qseq)}
    assert all(blast.check_hit(hit, qseq, sseq).values())
    moved = dict(hit, s_start=1, s_end=16)
    assert blast.check_hit(moved, qseq, sseq)["subject_letters_match_input"] is False
    lying = dict(hit, identity=95.0)
    assert blast.check_hit(lying, qseq, sseq)["identity_recount_agrees"] is False


def test_a_minus_strand_hit_is_checked_against_the_reverse_complement():
    # deliberately not self-reverse-complementary: with a palindrome the plus reading would also pass
    sseq = "TTTT" + "ACGTTTGCAAGGGTCAT" + "GGGG"
    assert blast.reverse_complement(sseq[4:21]) != sseq[4:21]
    region = blast.reverse_complement(sseq[4:21])
    hit = {"q_start": 1, "q_end": 17, "s_start": 21, "s_end": 5, "strand": "minus",
           "query_aligned": region, "subject_aligned": region, "identity": 100.0, "length": 17,
           "mismatches": 0, "recount": blast.recount(region, region)}
    checks = blast.check_hit(hit, region, sseq)
    assert checks["subject_letters_match_input"] is True
    # the same coordinates read as plus strand must fail: the strand is not cosmetic
    assert blast.check_hit(dict(hit, strand="plus"), region, sseq)["subject_letters_match_input"] is False


# ---------------------------------------------------------------- live search: the planted answers
@needs_blast
def test_the_exact_slice_is_found_at_its_own_coordinates_on_the_plus_strand():
    res = run()
    subject = records(examples()["subject"], "subject")
    full = hit_of(res, "ornek_sorgu_tam")
    assert full, "an exact 300 nt slice of a library sequence must be found"
    best = min(full, key=lambda h: h["evalue"])
    assert best["identity"] == 100.0 and best["length"] == 300
    assert best["strand"] == "plus" and best["mismatches"] == 0
    assert best["query_coverage"] == 100.0
    assert subject[best["subject"]][best["s_start"] - 1:best["s_end"]] == best["subject_aligned"]


@needs_blast
def test_the_reverse_complement_query_is_found_on_the_minus_strand():
    res = run()
    rev = hit_of(res, "ornek_sorgu_ters")
    assert rev, "the reverse complement of a slice must still be found"
    best = min(rev, key=lambda h: h["evalue"])
    assert best["strand"] == "minus" and best["identity"] == 100.0
    assert best["s_end"] < best["s_start"], "minus-strand coordinates run backwards"
    assert best["verified"] is True


@needs_blast
def test_a_primer_length_query_is_found_and_an_unrelated_query_is_not():
    res = run()
    short = hit_of(res, "ornek_sorgu_kisa")
    assert short and short[0]["length"] == 22 and short[0]["identity"] == 100.0
    assert "ornek_sorgu_ilgisiz" in res["queries_without_hit"]
    assert not hit_of(res, "ornek_sorgu_ilgisiz")
    assert [r["type"] for r in res["risks"]] == ["no_hit"]
    assert res["risks"][0]["message"] and "sezgisel" in res["risks"][0]["message"]


@needs_blast
def test_every_reported_hit_of_the_example_run_survives_its_own_verification():
    for kind in ("nucleotide", "protein"):
        res = run(kind=kind)
        assert res["n_hits"] and res["n_verified_hits"] == res["n_hits"]
        assert all(h["verified"] and all(h["verification"].values()) for h in res["hits"])
        assert all(h["recount"]["columns"] == h["length"] for h in res["hits"])


@needs_blast
def test_the_protein_search_runs_blastp_and_reports_a_clean_result():
    res = run({"program": "blastp"}, kind="protein")
    assert res["program"] == "blastp" and res["task"] == "blastp" and res["db_type"] == "prot"
    assert res["n_hits"] >= 3 and res["clean"] is True and res["risks"] == []
    best = max(res["hits"], key=lambda h: h["bitscore"])
    assert best["identity"] == 100.0, "the query is a slice of one family member"
    assert all(h["strand"] == "plus" for h in res["hits"]), "protein hits have no strand"


# ---------------------------------------------------------------- live search: method properties
@needs_blast
def test_megablast_cannot_seed_a_short_query_and_the_run_says_so():
    res = run({"task": "megablast"})
    assert res["task"] == "megablast"
    assert not hit_of(res, "ornek_sorgu_kisa"), "a 28 nt word cannot seed a 22 nt query"
    kinds = [r["type"] for r in res["risks"]]
    assert "short_query_task" in kinds
    note = next(r["message"] for r in res["risks"] if r["type"] == "short_query_task")
    assert "blastn-short" in note


@needs_blast
def test_plus_strand_only_loses_the_minus_strand_hit():
    both, plus = run(), run({"strand": "plus"})
    rev_both = hit_of(both, "ornek_sorgu_ters")
    assert any(h["strand"] == "minus" and h["identity"] == 100.0 for h in rev_both)
    assert all(h["strand"] == "plus" for h in plus["hits"])
    # the planted full-length minus hit is gone; a weaker plus-strand fragment of the same query may stay,
    # which is exactly what '-strand plus' means: the query itself is not reverse complemented
    assert not any(h["identity"] == 100.0 and h["length"] >= 300 for h in hit_of(plus, "ornek_sorgu_ters"))
    assert plus["conditions"]["strand"] == "plus"


@needs_blast
def test_the_filters_drop_hits_after_the_search_and_report_how_many():
    wide = run()
    narrow = run({"min_coverage": 50.0})
    assert narrow["n_hits"] < wide["n_hits"]
    assert narrow["dropped_by_filter"] == wide["n_hits"] - narrow["n_hits"]
    assert all(h["query_coverage"] >= 50.0 for h in narrow["hits"])
    assert any("eşiklerinin altında" in a for a in narrow["advisories"])


@needs_blast
def test_max_targets_truncates_the_list_and_raises_the_risk():
    res = run({"program": "blastp", "max_targets": 1}, kind="protein")
    assert res["conditions"]["max_targets"] == 1
    assert "truncated_target_list" in [r["type"] for r in res["risks"]]


@needs_blast
def test_hit_ids_are_renumbered_after_filtering_and_the_order_is_reproducible():
    a, b = run(), run()
    assert [h["id"] for h in a["hits"]] == [f"H{i}" for i in range(1, len(a["hits"]) + 1)]
    assert [(h["query"], h["subject"], h["q_start"]) for h in a["hits"]] == \
           [(h["query"], h["subject"], h["q_start"]) for h in b["hits"]]


@needs_blast
def test_the_e_value_advisory_always_names_the_database_that_was_searched():
    res = run()
    tail = res["advisories"][-1] if not res["dropped_by_filter"] else res["advisories"][-2]
    assert "E-değeri veri tabanı boyutuna bağlıdır" in tail
    assert f"{res['n_subjects']} diziden" in tail
    assert res["usage_report"] == "disabled" and res["network"] == "none"


@needs_blast
def test_the_run_records_the_exact_commands_it_executed():
    res = run()
    assert res["command"].startswith("blastn -query query.fasta -db realdb -outfmt 6 qseqid")
    assert res["makeblastdb_command"].startswith("makeblastdb -in subject.fasta -dbtype nucl")
    assert "-remote" not in res["command"] and "-entrez_query" not in res["command"]
    assert res["blast_version"]


@needs_blast
def test_a_bad_option_reaching_blast_is_reported_as_a_parameter_error_not_a_bug():
    """``-word_size 4`` passes the engine's own check for blastn but blastp would reject 4 as too large.

    The path tested is the mapping of BLAST+'s own "query/options error" onto ``invalid_parameter``: a
    user-fixable condition must not surface as ``internal``."""
    q = blast.parse_fasta(">q\nMKWVTFISLLLLFSSAYSRGVFRR\n", "query", 10, 500, 5000)
    cfg = blast.parse_conditions({"program": "blastp"}, q, q)
    cfg["word_size"] = 40                          # bypasses parse_conditions on purpose
    with pytest.raises(ToolError) as e:
        blast.search(q, q, cfg)
    assert e.value.code == "invalid_parameter"


# ---------------------------------------------------------------- contract, spec and prepare
def test_the_memory_estimate_takes_one_argument_and_grows_with_the_input():
    small = blast.TOOL.estimate_mem_mb({"query": "ACGT" * 10, "subject": "ACGT" * 10})
    big = blast.TOOL.estimate_mem_mb({"query": "A" * 200_000, "subject": "A" * 5_000_000})
    assert 90.0 < small < 100.0 and big > small


@needs_blast
def test_prepare_normalises_the_input_and_states_the_privacy_conditions():
    inputs, warnings = blast.TOOL.prepare({}, examples())
    assert set(inputs) == {"query", "subject"}
    assert inputs["query"].startswith(">ornek_sorgu_tam\n")
    blob = " ".join(warnings)
    assert "BLAST_USAGE_REPORT=false" in blob and "no network mode" in blob
    assert "database built for this run" in blob


@needs_blast
def test_prepare_warns_before_a_task_that_cannot_seed_the_shortest_query():
    _, warnings = blast.TOOL.prepare({"task": "megablast"}, examples())
    assert any("megablast may seed nothing" in w for w in warnings)


def test_unavailable_is_reported_as_unavailable_not_as_a_crash(monkeypatch):
    monkeypatch.setattr(backend, "available", lambda program: False)
    with pytest.raises(ToolError) as e:
        blast.TOOL.run({}, examples())
    assert e.value.code == "unavailable" and "not installed" in e.value.message
    with pytest.raises(ToolError) as e:
        blast.TOOL.prepare({}, examples())
    assert e.value.code == "unavailable" and "REA_BLAST_PREFIX" in e.value.message


def test_the_spec_declares_its_validation_its_scope_and_its_sources():
    spec = blast.TOOL.spec
    assert spec.id == "native.blast" and set(spec.groups) == {"nucleotide", "protein"}
    assert blast.TOOL.validation["golden"] == "references/golden/native/blast_recount.json"
    assert blast.TOOL.validation["test"] == "tests/test_native_blast.py"
    assert "Biopython" in blast.TOOL.validation["oracle"]
    assert len(blast.TOOL.references) >= 6
    assert any("Camacho" in r for r in blast.TOOL.references)
    assert {o["name"] for o in spec.outputs} == {"result.json", "hits.tsv", "alignments.txt", "command.txt"}
    assert spec.resources["timeout_s"] == int(blast.TIMEOUT_S)
    assert "BLAST_USAGE_REPORT=false" in spec.status["network"]
    names = [p.name for p in spec.params]
    assert names[:2] == ["query", "subject"]
    assert "remote" not in names and "database" not in names


@needs_blast
def test_the_evidence_row_reports_hits_verified_hits_and_the_version():
    res = run()
    rows = blast.TOOL.evidence_results(res)
    names = [r["name"] for r in rows]
    assert names == ["hits", "verified_hits", "queries_without_hit", "best_bitscore", "blast_version"]
    assert all(set(r) >= {"name", "value", "unit", "subject"} for r in rows)
    assert rows[0]["value"] == res["n_hits"] and rows[1]["value"] == res["n_verified_hits"]
    assert str(rows[4]["value"]).startswith("2.")


@needs_blast
def test_the_table_and_the_files_carry_the_engines_own_rows():
    res = run()
    head, rows = blast.TOOL.table(res)
    assert head[0] == "hit" and "verified" in head and len(rows) == res["n_hits"]
    assert all(r[-1] == "yes" for r in rows)
    files = blast.TOOL.files({}, examples(), res)
    assert set(files) == {"hits.tsv", "alignments.txt", "command.txt"}
    assert files["hits.tsv"].startswith("# qseqid\tsseqid")
    assert len(files["hits.tsv"].strip().splitlines()) == res["n_hits"] + 1
    assert "BLAST_USAGE_REPORT=false" in files["command.txt"]
    assert res["makeblastdb_command"] in files["command.txt"]
    for h in res["hits"]:
        assert h["query_aligned"] in files["alignments.txt"]
    assert "|" in files["alignments.txt"], "the midline marks the identities"


def test_the_published_limitations_match_the_engines_own_caps():
    lims = evidence.NATIVE_LIMITATIONS["native.blast"]
    assert len(lims) == 6
    blob = " ".join(lims)
    assert "heuristic" in blob and "evidence that no similarity exists" in blob
    assert "BLAST_USAGE_REPORT=false" in blob and "-remote" in blob
    assert f"{blast.MAX_QUERIES} queries of {blast.MAX_QUERY_LENGTH:,} residues" in blob
    assert f"{blast.MAX_SUBJECTS} subjects of {blast.MAX_SUBJECT_LENGTH:,} residues" in blob
    assert f"{int(blast.TIMEOUT_S)} second limit" in blob
    for absent in ("blastx", "tblastn", "psiblast"):
        assert absent in blob, "the programs that are NOT wired up must be named"
    assert "recount_disagreement" in blob


# ---------------------------------------------------------------- the runtime cross-check oracle
@needs_blast
def test_the_cross_check_re_derives_every_hit_with_biopython():
    pytest.importorskip("Bio")
    inputs = examples()
    res = run(inputs=inputs)
    checks = crosscheck.blast(res, {}, inputs)
    assert [c["name"] for c in checks] == ["hit_letters", "hit_identity"]
    assert all(c["executed"] and c["agree"] for c in checks)
    assert "reverse_complement" in checks[0]["reference"], "the example set has a minus-strand hit"
    assert all(c["engine_value"] == c["reference_value"] for c in checks)


@needs_blast
def test_the_cross_check_catches_a_coordinate_slip_and_a_miscount():
    pytest.importorskip("Bio")
    inputs = examples()
    res = run(inputs=inputs)
    moved = json.loads(json.dumps(res))
    moved["hits"][0]["s_start"] += 7
    moved["hits"][0]["s_end"] += 7
    letters = [c for c in crosscheck.blast(moved, {}, inputs) if c["name"] == "hit_letters"][0]
    assert letters["agree"] is False and moved["hits"][0]["id"] in letters["detail"]

    lying = json.loads(json.dumps(res))
    lying["hits"][0]["identity"] = 71.5
    ident = [c for c in crosscheck.blast(lying, {}, inputs) if c["name"] == "hit_identity"][0]
    assert ident["agree"] is False and "71.5" in ident["detail"]


def test_the_cross_check_claims_nothing_when_there_is_no_hit_to_verify():
    checks = crosscheck.blast({"hits": []}, {}, {"query": ">q\nACGT\n", "subject": ">s\nACGT\n"})
    assert len(checks) == 1 and checks[0]["executed"] is False and checks[0]["agree"] is None
    assert "nothing to verify" in checks[0]["reason"]


@needs_blast
def test_the_job_level_dispatch_reaches_the_blast_oracle():
    pytest.importorskip("Bio")
    inputs = examples()
    res = run(inputs=inputs)
    job = {"tool": "native.blast", "status": "done", "params": {}}
    checks = crosscheck.for_job(job, {"results": res}, inputs)
    assert checks and all(c["executed"] and c["agree"] for c in checks)
    assert crosscheck.for_job({**job, "status": "running"}, {"results": res}, inputs) == []


# ---------------------------------------------------------------- the frozen golden
def test_the_golden_is_internally_consistent_without_blast_or_biopython():
    """Replayable everywhere: the engine's recount and the Biopython oracle's recount must match per hit."""
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["schema"] == "localbench.blast-golden" and doc["schema_version"] == 1
    assert doc["oracle"]["name"] == "Biopython" and "reverse_complement" in doc["oracle"]["call"]
    assert doc["summary"]["disagreements"] == []
    assert doc["summary"]["engine_version"] == blast.TOOL.spec.version
    assert doc["blast_version"].startswith("2.")
    assert "heuristic" in doc["note"] and "not evidence" in doc["note"]
    assert doc["tolerances"]["which_hits_are_found"].startswith("not compared")
    assert len(doc["cases"]) == 8 and doc["summary"]["hits"] >= 20

    seen = 0
    for case in doc["cases"]:
        for h in case["hits"]:
            eng, orc = h["engine_recount"], h["oracle"]
            assert h["agree"] is True and h["verified"] is True
            assert eng["columns"] == orc["columns"] == h["length"]
            assert eng["mismatches"] == orc["mismatches"] == h["mismatches"]
            assert eng["matches"] == orc["matches"]
            assert abs(eng["identity_percent"] - orc["identity_percent"]) <= 0.1
            assert abs(float(h["identity"]) - orc["identity_percent"]) <= 0.1
            assert orc["query_letters_match_input"] and orc["subject_letters_match_input"]
            # the aligned strings must be consistent with the counts they were derived from
            assert len(h["query_aligned"]) == len(h["subject_aligned"]) == h["length"]
            assert (h["s_end"] < h["s_start"]) == (h["strand"] == "minus")
            seen += 1
    assert seen == doc["summary"]["hits"]


def test_the_golden_pins_the_method_properties_it_was_built_to_show():
    cases = {c["name"]: c for c in json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]}
    assert cases["nucleotide_mixed_queries"]["task"] == "blastn"
    assert cases["nucleotide_mixed_queries"]["queries_without_hit"] == ["ornek_sorgu_ilgisiz"]

    mixed_short = {h["query"] for h in cases["nucleotide_mixed_queries"]["hits"]}
    mega_short = {h["query"] for h in cases["nucleotide_megablast_misses_short"]["hits"]}
    assert "ornek_sorgu_kisa" in mixed_short and "ornek_sorgu_kisa" not in mega_short
    assert "short_query_task" in cases["nucleotide_megablast_misses_short"]["risks"]

    assert all(h["strand"] == "plus" for h in cases["nucleotide_plus_strand_only"]["hits"])
    assert any(h["strand"] == "minus" for h in cases["nucleotide_mixed_queries"]["hits"])

    assert cases["nucleotide_coverage_filter"]["dropped_by_filter"] >= 1
    assert all(h["query_coverage"] >= 50.0 for h in cases["nucleotide_coverage_filter"]["hits"])

    assert cases["protein_family_slice"]["program"] == "blastp"
    assert cases["protein_family_slice"]["db_type"] == "prot"
    assert all(h["identity"] >= 90.0 for h in cases["protein_strict_identity"]["hits"])
    assert "truncated_target_list" in cases["protein_one_target"]["risks"]


@needs_blast
def test_the_frozen_golden_is_reproduced_by_the_engine_today():
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if not (backend.version("blastn") or "").startswith(doc["blast_version"].split("+")[0]):
        pytest.skip(f"golden was frozen with BLAST+ {doc['blast_version']}; hits may differ by version")
    for case in doc["cases"]:
        kind = "protein" if case["name"].startswith("protein") else "nucleotide"
        res = run(case["params"], kind=kind)
        assert res["task"] == case["task"], case["name"]
        assert res["n_hits"] == case["n_hits"], case["name"]
        assert res["queries_without_hit"] == case["queries_without_hit"], case["name"]
        assert [r["type"] for r in res["risks"]] == case["risks"], case["name"]
        assert res["command"] == case["command"], case["name"]
        for now, then in zip(res["hits"], case["hits"]):
            assert now["query"] == then["query"] and now["subject"] == then["subject"], case["name"]
            assert now["q_start"] == then["q_start"] and now["q_end"] == then["q_end"], case["name"]
            assert now["s_start"] == then["s_start"] and now["s_end"] == then["s_end"], case["name"]
            assert now["strand"] == then["strand"] and now["length"] == then["length"], case["name"]
            assert abs(now["identity"] - then["identity"]) <= 0.1, case["name"]
            assert now["query_aligned"] == then["query_aligned"], case["name"]
            assert now["subject_aligned"] == then["subject_aligned"], case["name"]
