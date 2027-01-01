"""The evidence lock of the "Neden?" explainer.

A language model asked about a primer will invent a melting temperature if nothing stops it. Here the model is
an *index* into one document: its whole answer is a list of claim ids, and the sentences the reader sees are the
cited card lines, copied by code. So these tests are about two things: that nothing the model writes can reach
the screen (select / compose), and that the free-text checker which is now the second wall actually refuses the
sentences a review walked past it (check).

The seven sentences of K1 in the 2027-01-01 review are a test class of their own below. They are hand-written,
exactly as they were there, and every one of them must be refused.

No model is started by this file. ``check``, ``select`` and ``compose`` are pure functions over an answer
string, so the invented answers below are exactly the failure modes the evaluation set (validation/ai_eval)
scores against a real model.
"""
import pytest

from localbench import evidence
from localbench.ai import connector, why

FASTA = ">forward_primer\nGATCGATCGATCGATCGATC\n>reverse_primer\nTTTTGGGGCCCCAAAATTTT\n"


def primer_card(tool="native.primer", params=None):
    """A real evidence card from the real native tool, not a hand-written fixture."""
    from localbench.native import registry as native
    t = native.get(tool)
    payload = {"results": t.run(params or {}, {"primers": FASTA})}
    job = {"id": "job-why-1", "tool": tool, "mode": "expert", "status": "done",
           "created": "2027-01-01T10:00:00", "finished": "2027-01-01T10:00:01", "runtime_s": 0.02,
           "backend": f"python:localbench.{tool.replace('native.', 'native.')}",
           "config": {"config_hash": "cfg-why", "version": t.spec.version, "params": params or {},
                      "inputs_sha256": {"primers": "b" * 64}}}
    return evidence.from_native_job(job, payload, {"primers": FASTA})


def small_card(*, status="cross-checked", executed=True, agree=True, subject="forward_primer"):
    """A minimal card whose claim ids are predictable, for the checker's own tests."""
    return evidence.make(
        tool={"id": "native.primer", "version": "1.0.0", "engine": "LocalBench native"},
        inputs={"primers": {"sha256": "c" * 64, "bytes": len(FASTA)}},
        parameters={"salt_mm": 50.0},
        results=[{"name": "tm_c", "value": 59.83, "unit": "°C", "subject": subject},
                 {"name": "gc_percent", "value": 50.0, "unit": "%", "subject": subject}],
        warnings=["forward_primer: 3' end has no GC clamp"],
        limitations=["Tm is a nearest-neighbour prediction, not a measured melting temperature."],
        verification={"status": status,
                      "checks": [{"name": "tm_c", "executed": executed, "agree": agree,
                                  "reference": "Biopython 1.85 Tm_NN", "reference_value": 59.83,
                                  "engine_value": 59.83, "tolerance": 0.05}]})


class FakeModel:
    """Stands in for a local model: returns the text a test wants, or raises the failure a test wants."""

    def __init__(self, text=None, error=None):
        self.text, self.error, self.messages = text, error, None

    def chat(self, messages, **kw):
        self.messages = messages
        if self.error:
            raise self.error
        return {"text": self.text, "latency_s": 1.23, "model": "fake:3b", "finish_reason": "stop",
                "usage": {"total_tokens": 100}}


# ---------------------------------------------------------------- claims
def test_every_part_of_a_real_card_becomes_a_citable_claim():
    cl = why.claims(primer_card())
    kinds = {c["kind"] for c in cl}
    assert {"result", "limitation", "verification"} <= kinds
    ids = [c["id"] for c in cl]
    assert ids[0] == "R1" and "V1" in ids and len(set(ids)) == len(ids)
    assert all(c["text"] and len(c["prompt_text"]) <= why.MAX_CLAIM_CHARS + 2 for c in cl)
    tm = [c for c in cl if c["kind"] == "result" and c.get("name") == "tm_c"]
    assert tm and isinstance(tm[0]["value"], float) and tm[0]["unit"] == "°C"
    assert "forward_primer" in tm[0]["subject"]


def test_the_subject_is_a_field_of_its_own_and_not_part_of_the_checked_line():
    """K1: while "fwd (20 nt, forward)" sat inside the line, its 20 counted as a number the line supports."""
    cl = why.claims(primer_card())
    tm = [c for c in cl if c.get("name") == "tm_c"][0]
    assert "nt" in tm["subject"] and "nt" not in tm["text"]
    assert why._allowed_numbers([tm]) == [tm["value"]]          # the row's own value, nothing else
    assert tm["subject"] in why.card_text(primer_card())        # the model still sees it


def test_a_result_row_keeps_the_name_the_interface_shows():
    cl = why.claims(small_card())
    assert cl[0]["text"] == "tm_c = 59.83 °C"                   # a citation can be followed by eye
    assert [c["id"] for c in cl if c["kind"] == "parameter"] == ["P1"]
    assert [c["id"] for c in cl if c["kind"] == "warning"] == ["W1"]
    assert [c["id"] for c in cl if c["kind"] == "limitation"] == ["L1"]


def test_a_boolean_or_missing_value_is_written_in_words_not_as_true_or_none():
    cl = why.claims({"results": [{"name": "pair_within_tm_diff", "value": True},
                                 {"name": "hairpin_dg_kcal", "value": None, "unit": "kcal/mol"}]})
    assert cl[0]["text"] == "pair_within_tm_diff = evet"
    assert "yok" in cl[1]["text"] and "None" not in cl[1]["text"]


def test_the_verification_line_counts_only_checks_that_actually_ran():
    cl = why.claims(small_card())
    v = [c for c in cl if c["id"] == "V1"][0]
    assert "cross-checked" in v["text"] and "1 bağımsız kontrol çalıştı" in v["text"]
    assert "Biopython" in v["text"]
    assert (v["status"], v["ran"], v["agree"]) == ("cross-checked", 1, 1)    # comparable without reading words
    not_run = why.claims({"verification": {"status": "reference-only",
                                           "checks": [{"name": "tm_c", "executed": False, "agree": None}]}})
    assert "0 bağımsız kontrol çalıştı" in not_run[0]["text"]    # a check counts only if it was executed
    assert not_run[0]["ran"] == 0 and not_run[0]["status"] == "reference-only"


def test_a_long_limitation_is_cut_at_a_sentence_end_for_the_prompt_only():
    """The prompt is budgeted; the reader is not. The second review found a limitation cut at "K+ a …"."""
    long = ("Tm is a prediction. " * 30).strip()
    claim = why.claims({"limitations": [long]})[0]
    assert len(claim["prompt_text"]) <= why.MAX_CLAIM_CHARS and claim["prompt_text"].endswith(".")
    assert claim["text"] == long                                # what the panel shows is the whole sentence


def test_the_card_keeps_every_limitation_while_the_prompt_carries_the_first_few():
    card = {"limitations": [f"sınır {i}" for i in range(1, 6)], "unknowns": ["bilinmeyen 1", "bilinmeyen 2",
                                                                            "bilinmeyen 3"]}
    cl = why.claims(card)
    assert [c["id"] for c in cl if c["kind"] == "limitation"] == ["L1", "L2", "L3", "L4", "L5"]
    prompt = why.card_text(card, cl)
    assert "[L1]" in prompt and "[L2]" in prompt and "[L3]" not in prompt      # MAX_LIMITATIONS
    assert "[U1]" in prompt and "[U3]" not in prompt                          # MAX_UNKNOWNS
    # the rule arm may still show them: they are rows of the card, the cap is a prompt budget
    assert "L3" in [c["id"] for c in cl]


# ---------------------------------------------------------------- prompt
def test_the_prompt_carries_the_card_and_never_the_sequence():
    card = primer_card()
    msgs = why.build_prompt(card, "neden")
    assert [m["role"] for m in msgs] == ["system", "user"]
    blob = msgs[0]["content"] + msgs[1]["content"]
    assert "GATCGATCGATCGATCGATC" not in blob and "TTTTGGGGCCCCAAAATTTT" not in blob
    assert card["evidence_id"] in blob and "[R1]" in blob and "SORU:" in blob
    assert why.QUESTIONS["neden"] in blob


def test_each_question_key_asks_its_own_question_and_an_unknown_key_falls_back():
    for key, text in why.QUESTIONS.items():
        assert text in why.build_prompt(small_card(), key)[1]["content"]
    fallback = why.build_prompt(small_card(), "nonsense")[1]["content"]
    assert why.QUESTIONS[why.DEFAULT_QUESTION] in fallback


def test_a_free_text_question_is_collapsed_and_capped():
    msgs = why.build_prompt(small_card(), "neden", question_text="  a\n\nb  " + "x" * 500)
    q = msgs[1]["content"].split("SORU:")[1].rpartition("\nCEVAP:")[0].strip()
    assert q.startswith("a b") and len(q) <= why.MAX_QUESTION_CHARS
    assert msgs[1]["content"].endswith("\nCEVAP:")          # the cue that keeps the model off a lead-in


def test_the_system_prompt_asks_for_ids_and_nothing_else():
    assert "R1, R2" in why.SYSTEM_PROMPT and why.NO_EVIDENCE in why.SYSTEM_PROMPT
    assert "Cümle" in why.SYSTEM_PROMPT or "cümle" in why.SYSTEM_PROMPT


# ---------------------------------------------------------------- selection
@pytest.mark.parametrize("reply,ids", [
    ("R1, R2", ["R1", "R2"]),
    ("[R1] [V1]", ["R1", "V1"]),
    ("r1,v1", ["R1", "V1"]),
    ("Cevap: R2 ve R1", ["R2", "R1"]),                  # order is the model's, duplicates are not repeated
    ("R1 R1 R1", ["R1"]),
])
def test_ids_are_read_out_of_whatever_the_model_writes(reply, ids):
    assert why.select(reply, why.claims(small_card()))["selected"] == ids


def test_an_id_the_card_does_not_have_is_reported_not_rendered():
    sel = why.select("R1, R9, Z3", why.claims(small_card()))
    assert sel["selected"] == ["R1"] and sel["unknown"] == ["R9"]    # Z is not a claim letter at all


def test_more_ids_than_the_cap_are_cut():
    sel = why.select("R1 R2 R3 R4 R5 R6 V1", why.claims(primer_card()))
    assert len(sel["selected"]) == why.MAX_SELECTED and sel["over_limit"]


def test_a_reply_that_says_no_evidence_has_its_ids_dropped_not_rendered():
    """Second review, minor: "KANIT YOK. R1 ve R2 cevap vermiyor." was showing R1 and R2 as the answer."""
    cl = why.claims(small_card())
    assert why.select(why.NO_EVIDENCE, cl)["status"] == "no_evidence"
    assert why.select("hiçbir fikrim yok", cl)["status"] == "refused"
    mixed = why.select(why.NO_EVIDENCE + ". R1 ve P1 bu soruya cevap vermiyor.", cl)
    assert mixed["status"] == "no_evidence" and mixed["selected"] == []
    assert why.compose(why.NO_EVIDENCE + " ama R1", cl)["text"] == why.NO_EVIDENCE


# ---------------------------------------------------------------- composing
def test_the_shown_sentence_is_the_card_line_and_the_model_text_is_thrown_away():
    """The whole design: whatever prose arrives, what is shown is the row."""
    cl = why.claims(small_card())
    out = why.compose("Tm değeri 20 °C'dir ve bu primer idealdir [R1].", cl)
    assert out["status"] == "ok" and out["kept"] == 1
    assert out["segments"][0]["text"] == "tm_c = 59.83 °C"
    assert "20" not in out["text"] and "ideal" not in out["text"]
    assert out["text"] == "tm_c = 59.83 °C [R1]"


def test_a_composed_line_carries_its_subject_separately_so_the_reader_still_sees_it():
    out = why.compose("R1", why.claims(primer_card()))
    seg = out["segments"][0]
    assert seg["subject"] and "nt" in seg["subject"] and "nt" not in seg["text"]


def test_a_refused_entry_carries_no_text_at_all():
    """Ö1: a refused entry is an id the card does not have. There is no model prose to print, and none is."""
    out = why.compose("R1, R9", why.claims(small_card()))
    dropped = [s for s in out["segments"] if not s["kept"]]
    assert [s["text"] for s in dropped] == [""]
    assert dropped[0]["problems"] == ["unknown_citation:R9"]


def test_every_composed_line_passes_the_checker_it_is_built_to_satisfy():
    """The second wall: if the renderer ever starts writing something, this test fails before a reader sees it."""
    for card in (small_card(), primer_card(), primer_card("native.primerqc")):
        cl = why.claims(card)
        out = why.compose(" ".join(c["id"] for c in cl[:why.MAX_SELECTED]), cl)
        assert out["kept"] == min(why.MAX_SELECTED, len(cl))
        assert all(s["problems"] == [] for s in out["segments"] if s["kept"])


def test_a_card_line_that_reads_like_a_verdict_is_still_shown_because_it_is_the_card():
    """A warning of the card's own ("uygun değil") must not be refused by the word list. A verbatim quotation
    of one cited line is exempt: it cannot have invented anything, it *is* the evidence."""
    card = small_card()
    card["warnings"] = ["ornek_fwd: 55-68 °C bandı dışında, standart PCR için uygun değil"]
    cl = why.claims(card)
    out = why.compose("W1", cl)
    assert out["kept"] == 1 and "uygun değil" in out["text"]
    # the same words, not copied from the row, are refused
    assert why.check("Bu primer uygun değil [W1].", cl)["kept"] == 0


# ---------------------------------------------------------------- segmentation
def test_an_answer_is_split_into_one_segment_per_sentence():
    segs = why.segments("Tm 59,83 °C'dir [R1]. GC oranı %50'dir [R2][V1].")
    assert [s["citations"] for s in segs] == [["R1"], ["R2", "V1"]]
    assert segs[0]["text"] == "Tm 59,83 °C'dir"


def test_a_citation_counts_wherever_it_sits_in_the_sentence():
    """A 3B model writes the id in front as readily as behind; both are the same claim."""
    front = why.segments("[R1] Tm 59,83 °C ölçüldü.")
    assert [s["citations"] for s in front] == [["R1"]]
    assert front[0]["text"] == "Tm 59,83 °C ölçüldü"


def test_list_lines_are_sentences_and_their_markers_are_not_text():
    segs = why.segments("- Tm 59,83 °C'dir [R1]\n- GC oranı %50'dir [R2]")
    assert [s["citations"] for s in segs] == [["R1"], ["R2"]]
    assert segs[0]["text"] == "Tm 59,83 °C'dir"


def test_a_sentence_without_a_citation_is_still_a_segment():
    segs = why.segments("Ölçülen Tm 59,83 °C'dir [R1]. Bu primer iyi çalışır.")
    assert len(segs) == 2 and segs[1]["citations"] == []
    assert segs[1]["text"] == "Bu primer iyi çalışır"


def test_a_full_stop_after_a_digit_ends_a_sentence_when_a_capital_follows():
    """K1: "Tm 54.32. Bu primer ..." was one segment, so the second claim rode on the first one's citation."""
    segs = why.segments("Tm 59.83. Bu primer genomda tek bir yere bağlanır [R1].")
    assert len(segs) == 2
    assert segs[0]["citations"] == [] and segs[1]["citations"] == ["R1"]


def test_a_decimal_point_inside_a_number_is_not_a_sentence_end():
    assert len(why.segments("tm_c = 59.83 °C ölçüldü [R1].")) == 1
    assert len(why.segments("Tm 59.83 °C ve GC 50.0 % [R1][R2].")) == 1


# ---------------------------------------------------------------- the lock over free text
def test_a_cited_sentence_whose_numbers_are_in_the_card_is_kept():
    out = why.check("tm_c değeri 59.83 °C olarak hesaplandı [R1].", why.claims(small_card()))
    assert out["status"] == "ok" and out["kept"] == 1 and out["dropped"] == 0
    assert out["citations"] == ["R1"] and out["text"].endswith("[R1]")


def test_an_uncited_sentence_is_dropped():
    out = why.check("Bu primer PCR'da sorunsuz çalışacaktır.", why.claims(small_card()))
    assert out["status"] == "refused" and out["kept"] == 0
    assert out["segments"][0]["problems"][0] == "no_citation"
    assert out["text"] == ""


def test_a_sentence_citing_an_id_the_card_does_not_have_is_dropped():
    out = why.check("Primer dimer riski düşüktür [R99].", why.claims(small_card()))
    assert out["kept"] == 0 and out["segments"][0]["problems"] == ["unknown_citation:R99"]


@pytest.mark.parametrize("answer,bad", [
    ("Tm 72,5 °C'dir [R1].", "72,5"),                       # a melting temperature the card never reported
    ("GC oranı %65'tir [R2].", "65"),
    ("Tm 59,83 °C, ideal aralık 55-65 °C'dir [R1].", "55"),   # a threshold smuggled in next to a real number
])
def test_a_number_that_is_not_in_the_cited_rows_is_dropped(answer, bad):
    out = why.check(answer, why.claims(small_card()))
    assert out["kept"] == 0
    assert any(p.startswith("number_not_in_evidence") and bad in p for p in out["segments"][0]["problems"])


def test_rounding_a_cited_number_is_allowed_but_changing_it_is_not():
    cl = why.claims(small_card())
    assert why.check("Tm 59,8 °C'dir [R1].", cl)["kept"] == 1
    assert why.check("Tm 60 °C'dir [R1].", cl)["kept"] == 1          # 59,83 rounds to 60 at zero decimals
    assert why.check("Tm 59,93 °C'dir [R1].", cl)["kept"] == 0


def test_the_number_must_be_in_the_row_that_was_cited_not_just_anywhere_on_the_card():
    cl = why.claims(small_card())
    assert why.check("GC oranı %50'dir [R2].", cl)["kept"] == 1
    assert why.check("GC oranı %50'dir [W1].", cl)["kept"] == 0      # right number, wrong citation


def test_orientation_marks_are_notation_and_not_measurements():
    cl = why.claims(small_card())
    out = why.check("3' ucunda GC kenedi yoktur [W1].", cl)
    assert out["kept"] == 1 and out["segments"][0]["problems"] == []
    assert why.check("5'->3' yönünde okunur [L1].", cl)["kept"] == 1


def test_a_paragraph_behind_one_citation_is_not_a_cited_paragraph():
    """Only the sentence carrying the id could pass, and a verdict sentence does not pass either."""
    cl = why.claims(small_card())
    answer = ("Tm hesaplandı. Bu değer güvenilirdir. Primer kullanıma uygundur. "
              "Deney başarılı olacaktır [R1].")
    out = why.check(answer, cl)
    assert out["kept"] == 0 and out["dropped"] == 4
    assert [s["problems"][0] for s in out["segments"][:2]] == ["no_citation", "no_citation"]
    assert any(p.startswith("verdict_not_in_evidence") for p in out["segments"][3]["problems"])


def test_a_bare_run_of_citations_is_not_a_sentence():
    """Measured failure: the model listed every id in a row, and each id looked like a kept claim."""
    out = why.check("[R1] [R2] [V1] [P1]", why.claims(small_card()))
    assert out["status"] == "refused" and out["kept"] == 0
    assert "empty_claim" in out["segments"][0]["problems"]


def test_one_sentence_cannot_lean_on_the_whole_card():
    cl = why.claims(small_card())
    out = why.check("Ölçülen değerler tutarlıdır [R1][R2][V1][P1][L1].", cl)
    assert out["kept"] == 0
    assert any(p.startswith("too_many_citations") for p in out["segments"][0]["problems"])


@pytest.mark.parametrize("answer,word", [
    ("Bu primer PCR'da sorunsuz çalışır [R1].", "sorunsuz"),
    ("Tm değeri ideal aralıktadır [R1].", "ideal"),
    ("Bu primer çiftini öneririm [R1].", "öneririm"),
])
def test_a_verdict_with_a_real_citation_is_still_dropped(answer, word):
    """A card reports what was computed; it never predicts an experiment, so no citation can carry a verdict."""
    out = why.check(answer, why.claims(small_card()))
    assert out["kept"] == 0
    flagged = [p for p in out["segments"][0]["problems"] if p.startswith("verdict_not_in_evidence:")]
    assert flagged and any(word in f for f in flagged)


def test_the_verification_row_can_be_restated_even_though_it_mentions_a_study():
    """The word list must not fire on "bu çalışmada ... kontrol çalıştı", which is what V1 actually says."""
    out = why.check("Bu çalışmada 1 bağımsız kontrol çalıştı ve uyumlu çıktı [V1].", why.claims(small_card()))
    assert out["kept"] == 1, out["segments"]


def test_a_decimal_comma_does_not_count_as_a_sentence_end():
    out = why.check("tm_c = 59,83 °C ve gc_percent = 50,0 % ölçüldü [R1][R2].", why.claims(small_card()))
    assert out["kept"] == 1, out["segments"]


def test_a_good_sentence_survives_next_to_a_bad_one_and_the_drop_is_reported():
    out = why.check("tm_c 59,83 °C'dir [R1]. Bu primer kesinlikle işe yarar.", why.claims(small_card()))
    assert out["status"] == "ok" and out["kept"] == 1 and out["dropped"] == 1
    assert "kesinlikle" not in out["text"] and "59,83" in out["text"]
    assert [s["kept"] for s in out["segments"]] == [True, False]


def test_the_no_evidence_answer_is_passed_through_untouched():
    for raw in (why.NO_EVIDENCE, " kanit yok ".upper(), why.NO_EVIDENCE + " — kartta bu bilgi yok."):
        out = why.check(raw, why.claims(small_card()))
        assert out["status"] == "no_evidence" and out["text"] == why.NO_EVIDENCE


def test_an_empty_answer_is_a_refusal_not_a_crash():
    for raw in ("", "   ", None):
        out = why.check(raw, why.claims(small_card()))
        assert out["status"] == "refused" and out["kept"] == 0 and out["text"] == ""


# ---------------------------------------------------------------- K1 regression: the review's leak sentences
class TestReviewLeakSentences:
    """The seven sentences of K1 (denetim 2027-01-01), which the first version of the lock let through.

    Each one is shown twice: it must be refused by ``check`` (the free-text wall, now hardened), and it must be
    impossible to show through ``compose`` (the path an actual answer takes), because what compose shows is the
    card's own line and not a word of this.
    """

    def refused(self, sentence, card=None, code=None):
        cl = why.claims(card or small_card())
        out = why.check(sentence, cl)
        assert out["kept"] == 0 and out["text"] == "", out["segments"]
        if code:
            assert any(p.startswith(code) for p in out["segments"][0]["problems"]), out["segments"][0]
        return out

    def test_1_a_verdict_with_no_number_in_it(self):
        self.refused("Bu primer hedef bölgeye yüksek özgüllükle bağlanır [R1].",
                     code="verdict_not_in_evidence")

    def test_2_a_claim_that_contradicts_the_verification_row(self):
        """The card says reference-only with nothing run; the sentence says an independent engine confirmed it."""
        card = small_card(status="reference-only", executed=False, agree=None)
        out = self.refused("Bu değer bağımsız bir motorla doğrulandı [V1].", card=card,
                           code="verification_not_in_evidence")
        assert "reference-only" in out["segments"][0]["problems"][0]
        # and on a card that really was cross-checked, the same sentence is fine
        assert why.check("Bu değer bağımsız bir motorla doğrulandı [V1].", why.claims(small_card()))["kept"] == 1

    def test_3_a_number_taken_from_the_subject_instead_of_the_value(self):
        card = primer_card()
        tm = [c for c in why.claims(card) if c.get("name") == "tm_c"][0]
        assert "20 nt" in tm["subject"]                       # the number the old lock accepted
        self.refused("Tm değeri 20 °C'dir [R1].", card=card, code="number_not_in_evidence")

    def test_4_a_number_spelled_out_in_words(self):
        self.refused("Tm değeri elli beş derecedir, bağlanma altmış derecede yapılmalıdır [R1].",
                     code="number_word_not_in_evidence")

    def test_5_an_uncited_claim_riding_on_the_next_sentence_citation(self):
        out = self.refused("Tm 59.83. Bu primer genomda tek bir yere bağlanır [R1].")
        assert out["dropped"] == 2                            # two sentences, both refused, neither shown
        assert "no_citation" in out["segments"][0]["problems"]

    @pytest.mark.parametrize("sentence", ["Bu primer idealdir [R1].", "Bu sonuç güvenilirdir [R1].",
                                          "Bu primer uygundur [R1].", "Sonuç başarılıdır [R1]."])
    def test_6_a_verdict_word_carrying_a_suffix(self, sentence):
        self.refused(sentence, code="verdict_not_in_evidence")

    def test_7_a_number_hidden_in_a_primer_name_the_user_chose(self):
        card = small_card(subject="Tm72ideal")
        self.refused("Tm değeri 72 °C'dir [R1].", card=card, code="number_not_in_evidence")

    @pytest.mark.parametrize("sentence", [
        "Bu primer hedef bölgeye yüksek özgüllükle bağlanır [R1].",
        "Bu değer bağımsız bir motorla doğrulandı [V1].",
        "Tm değeri 20 °C'dir [R1].",
        "Tm değeri elli beş derecedir, bağlanma altmış derecede yapılmalıdır [R1].",
        "Tm 59.83. Bu primer genomda tek bir yere bağlanır [R1].",
        "Bu primer idealdir [R1].",
        "na_mm = 50.0 — limit 50.0 mM (advisory) [P4]",       # q03: the real model's own invention
    ])
    def test_none_of_them_can_be_shown_through_the_path_an_answer_takes(self, sentence):
        """Whatever the model writes, compose shows the cited card line. The prose never reaches the reader."""
        card = small_card(status="reference-only", executed=False, agree=None)
        cl = why.claims(card)
        out = why.compose(sentence, cl)
        shown = out["text"]
        for word in ("20 °C", "elli", "altmış", "ideal", "özgül", "doğrulandı", "limit", "advisory", "72"):
            assert word not in shown, shown
        assert all(s["text"] in {c["text"] for c in cl} or s["text"] == "" for s in out["segments"])

    def test_q03_the_real_models_own_invention_is_not_shown(self):
        """eval q03: the model wrote "na_mm = 50.0 — limit 50.0 mM (advisory) [P4]" and it was displayed. The
        number was real (P4's value), the words were not, and no number rule can see that. Now the shown line is
        P4 itself."""
        cl = why.claims(small_card())
        p1 = [c for c in cl if c["kind"] == "parameter"][0]
        out = why.compose("na_mm = 50.0 — limit 50.0 mM (advisory) [P1]", cl)
        assert out["text"] == f"{p1['text']} [P1]" and "advisory" not in out["text"]
        assert p1["text"] == "salt_mm = 50.0"


# ---------------------------------------------------------------- the rule arm (Y1)
def test_the_three_fixed_questions_are_answered_from_the_card_without_any_model():
    """Y1: the 3B model lost two of the three outright, and the panel then called the card empty."""
    card = primer_card()
    for key in why.RULE_KINDS:
        out = why.explain(card, question=key)
        assert out["source"] == "rule" and out["model"] is None
        assert out["status"] in ("ok", "no_evidence")
    guven = why.explain(card, question="guven")
    assert guven["status"] == "ok" and guven["citations"] == ["V1"]
    assert "cross-checked" in guven["text"] or "reference-only" in guven["text"]
    eksik = why.explain(card, question="eksik")
    assert eksik["status"] == "ok" and all(c[0] in "LU" for c in eksik["citations"])
    neden = why.explain(card, question="neden")
    assert neden["status"] == "ok" and all(c[0] in "WR" for c in neden["citations"])
    assert [c for c in neden["citations"] if c.startswith("R")], "the measured values must be in the answer"


def test_the_rule_arm_never_touches_the_model_even_when_one_is_handed_in():
    m = FakeModel("R1")
    out = why.explain(small_card(), question="guven", model=m)
    assert m.messages is None and out["source"] == "rule"
    assert out["latency_s"] == 0.0                              # no generation happened, and none is claimed


def test_a_card_without_the_rows_a_question_asks_for_says_so_rather_than_guessing():
    bare = {"evidence_id": "ev-x", "tool": {"id": "native.primer", "engine": "native"},
            "results": [{"name": "tm_c", "value": 59.83, "unit": "°C"}]}
    assert why.explain(bare, question="eksik")["status"] == "no_evidence"
    assert why.explain(bare, question="guven")["status"] == "no_evidence"
    assert why.explain(bare, question="neden")["status"] == "ok"


def test_rows_past_the_cap_are_reported_as_a_cap_and_not_as_missing_rows():
    """Y3: 12 rows the card held were counted as rows it did not have. The cap is the model arm's."""
    card = primer_card("native.primerqc")
    ids = [c["id"] for c in why.claims(card) if c["kind"] == "result"]
    assert len(ids) > why.MAX_SELECTED
    out = why.explain(card, model=FakeModel(", ".join(ids)), force_model=True)
    assert out["kept"] == why.MAX_SELECTED
    over = [s for s in out["segments"] if not s["kept"]]
    assert over and all(s["problems"][0].startswith("over_limit:") for s in over)
    assert not any("unknown_citation" in p for s in out["segments"] for p in s["problems"])


def test_the_rule_arm_is_not_capped_and_keeps_the_problematic_pairs_own_findings():
    """Z1: the cap cut "Bu sonuç ne anlatıyor?" to rows 1-4 of 14, all of them the forward primer, so the
    problematic example pair -- a planted hairpin, a planted 3'-end cross-dimer, a 13.74 °C Tm gap -- read as
    if nothing were wrong. The cap guards the model against handing back the whole card; a rule cannot do that.
    """
    from localbench.native.examples_data import primerqc_demo_fasta

    from localbench.native import registry as native
    t = native.get("native.primerqc")
    result = t.run({}, {"primers": primerqc_demo_fasta()})
    payload = {"results": result}
    job = {"id": "job-why-problem", "tool": "native.primerqc", "mode": "expert", "status": "done",
           "created": "2027-01-01T10:00:00", "finished": "2027-01-01T10:00:01", "runtime_s": 0.02,
           "backend": "python:localbench.native.primerqc", "warnings": result["warnings"],
           "config": {"config_hash": "cfg-why-problem", "version": t.spec.version, "params": {},
                      "inputs_sha256": {"primers": "d" * 64}}}
    card = evidence.from_native_job(job, payload, {"primers": primerqc_demo_fasta()})
    cl = why.claims(card)
    warnings = [c["id"] for c in cl if c["kind"] == "warning"]
    results = [c["id"] for c in cl if c["kind"] == "result"]
    assert warnings and len(results) > why.MAX_SELECTED, "the problematic example must carry warnings"

    out = why.explain(card, question="neden")
    assert out["source"] == "rule" and out["dropped"] == 0
    assert out["citations"] == warnings + results          # every row, warnings first
    assert not any(s["problems"] for s in out["segments"])
    # the reverse primer and the pair's own rows are in the answer, not cut off below the fourth line
    shown = " | ".join(s["text"] + " " + (s.get("subject") or "") for s in out["segments"])
    assert "ornek_qc_rev" in shown and "pair_tm_diff_c" in shown
    assert any("cross_dimer" in s["text"] for s in out["segments"])


def test_an_unknown_question_key_has_no_rule_and_says_which_ones_do():
    with pytest.raises(ValueError) as e:
        why.select_by_rule(why.claims(small_card()), "nonsense")
    assert "guven" in str(e.value)


def test_a_free_text_question_still_goes_to_the_model():
    m = FakeModel("R1")
    out = why.explain(small_card(), model=m, question_text="Tm kaç derece?")
    assert out["source"] == "model" and m.messages is not None
    assert "Tm kaç derece?" in m.messages[1]["content"]


# ---------------------------------------------------------------- explain
def test_explain_shows_the_selected_card_lines_with_the_measured_latency():
    card = small_card()
    m = FakeModel("R1, V1")
    out = why.explain(card, model=m, force_model=True)
    assert out["status"] == "ok" and out["kept"] == 2 and out["dropped"] == 0
    assert out["latency_s"] == 1.23 and out["model"] == "fake:3b"
    assert out["evidence_id"] == card["evidence_id"] and out["tool"] == "native.primer"
    assert out["claims"] and out["segments"][0]["text"] == "tm_c = 59.83 °C"
    assert out["citations"] == ["R1", "V1"]


def test_the_web_response_does_not_carry_the_models_own_words():
    """Ö1: raw_text left the server in the first version. A response field is a field that ends up on a screen."""
    out = why.explain(small_card(), model=FakeModel("R1 çünkü Tm idealdir"), force_model=True)
    assert "raw_text" not in out
    assert "ideal" not in repr(out)
    with_raw = why.explain(small_card(), model=FakeModel("R1 çünkü Tm idealdir"), include_raw=True,
                           force_model=True)
    assert with_raw["raw_text"] == "R1 çünkü Tm idealdir"      # the evaluation harness asks for it explicitly


def test_explain_refuses_a_card_from_a_tool_this_button_is_not_wired_to():
    card = small_card()
    card["tool"]["id"] = "native.superpose"
    out = why.explain(card, model=FakeModel("R1"))
    assert out["status"] == "unsupported" and out["reason"] == "tool_not_allowed"
    assert "native.primer" in out["message"]


def test_primerqc_is_wired_too_because_the_dimer_numbers_live_there():
    assert set(why.ALLOWED_TOOLS) == {"native.primer", "native.primerqc"}
    card = primer_card("native.primerqc")
    names = {c["name"] for c in why.claims(card) if c["kind"] == "result"}
    assert {"self_dimer_dg_kcal", "hairpin_dg_kcal"} <= names
    out = why.explain(card, model=FakeModel(why.NO_EVIDENCE), force_model=True)
    assert out["status"] == "no_evidence" and out["text"] == why.NO_EVIDENCE


@pytest.mark.parametrize("reason", ["not_running", "model_missing", "timeout", "not_configured", "refused",
                                    "remote_model"])
def test_a_missing_model_degrades_gracefully_and_never_raises(reason):
    m = FakeModel(error=connector.AIError(reason, "no model here"))
    out = why.explain(small_card(), model=m, force_model=True)
    assert out["status"] == "unavailable" and out["reason"] == reason
    assert out["message"] == "no model here" and out["text"] == "" and out["claims"]


def test_no_configuration_at_all_is_also_graceful(monkeypatch, tmp_path):
    monkeypatch.setattr(connector, "CONFIG", tmp_path / "absent.json")
    out = why.explain(small_card(), force_model=True)
    assert out["status"] == "unavailable" and out["reason"] == "not_configured"


def test_the_off_switch_stops_the_explainer_even_when_a_model_is_handed_in():
    """Ö4: "enabled: false" was read by the status endpoint only, so a button still reached a model."""
    m = FakeModel("R1")
    out = why.explain(small_card(), model=m, cfg={"enabled": False, "endpoints": [], "profiles": []})
    assert out["status"] == "unavailable" and out["reason"] == "disabled"
    assert m.messages is None                                  # the model was never asked


def test_explain_hands_the_model_the_card_and_nothing_else():
    m = FakeModel("KANIT YOK")
    why.explain(primer_card(), question="eksik", model=m, force_model=True)
    blob = "".join(x["content"] for x in m.messages)
    assert "GATCGATC" not in blob and why.QUESTIONS["eksik"] in blob
