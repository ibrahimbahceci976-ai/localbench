"""The evidence lock of the "Neden?" explainer.

A language model asked about a primer will invent a melting temperature if nothing stops it. Here the model is
a reader of one document, and the tests are about what happens to a sentence that leaves that document: an
uncited sentence, a sentence citing an id the card does not contain, a paragraph hidden behind one citation and
a sentence stating a number the cited rows never mention are all *dropped*, with the reason reported.

No model is started by this file. ``check`` is a pure function over an answer string, so the invented answers
below are exactly the failure modes the evaluation set (validation/ai_eval) scores against a real model.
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


def small_card():
    """A minimal card whose claim ids are predictable, for the checker's own tests."""
    return evidence.make(
        tool={"id": "native.primer", "version": "1.0.0", "engine": "LocalBench native"},
        inputs={"primers": {"sha256": "c" * 64, "bytes": len(FASTA)}},
        parameters={"salt_mm": 50.0},
        results=[{"name": "tm_c", "value": 59.83, "unit": "°C", "subject": "forward_primer"},
                 {"name": "gc_percent", "value": 50.0, "unit": "%", "subject": "forward_primer"}],
        warnings=["forward_primer: 3' end has no GC clamp"],
        limitations=["Tm is a nearest-neighbour prediction, not a measured melting temperature."],
        verification={"status": "cross-checked",
                      "checks": [{"name": "tm_c", "executed": True, "agree": True,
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
    assert all(c["text"] and len(c["text"]) <= why.MAX_CLAIM_CHARS + 2 for c in cl)
    tm = [c for c in cl if c["kind"] == "result" and c["name"] == "tm_c"]
    assert tm and isinstance(tm[0]["value"], float) and tm[0]["unit"] == "°C"
    assert "forward_primer" in tm[0]["text"]


def test_a_result_row_keeps_the_name_the_interface_shows():
    cl = why.claims(small_card())
    assert cl[0]["text"].startswith("tm_c = 59.83 °C")          # a citation can be followed by eye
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
    not_run = why.claims({"verification": {"status": "reference-only",
                                           "checks": [{"name": "tm_c", "executed": False, "agree": None}]}})
    assert "0 bağımsız kontrol çalıştı" in not_run[0]["text"]    # a check counts only if it was executed


def test_a_long_limitation_is_cut_at_a_sentence_end():
    long = ("Tm is a prediction. " * 30).strip()
    text = why.claims({"limitations": [long]})[0]["text"]
    assert len(text) <= why.MAX_CLAIM_CHARS and text.endswith(".")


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


def test_the_rules_in_the_system_prompt_are_the_rules_the_checker_enforces():
    assert "[R1]" in why.SYSTEM_PROMPT and why.NO_EVIDENCE in why.SYSTEM_PROMPT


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


# ---------------------------------------------------------------- the lock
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
    assert flagged and word in flagged[0].split(":", 1)[1].split(",")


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


# ---------------------------------------------------------------- explain
def test_explain_returns_the_checked_text_with_the_measured_latency():
    card = small_card()
    m = FakeModel("tm_c 59,83 °C'dir [R1]. Bu değer bağımsız olarak doğrulandı [V1].")
    out = why.explain(card, model=m)
    assert out["status"] == "ok" and out["kept"] == 2 and out["dropped"] == 0
    assert out["latency_s"] == 1.23 and out["model"] == "fake:3b"
    assert out["evidence_id"] == card["evidence_id"] and out["tool"] == "native.primer"
    assert out["claims"] and out["raw_text"].startswith("tm_c")


def test_explain_refuses_a_card_from_a_tool_this_button_is_not_wired_to():
    card = small_card()
    card["tool"]["id"] = "native.superpose"
    out = why.explain(card, model=FakeModel("anything [R1]."))
    assert out["status"] == "unsupported" and out["reason"] == "tool_not_allowed"
    assert "native.primer" in out["message"]


def test_primerqc_is_wired_too_because_the_dimer_numbers_live_there():
    assert set(why.ALLOWED_TOOLS) == {"native.primer", "native.primerqc"}
    card = primer_card("native.primerqc")
    names = {c["name"] for c in why.claims(card) if c["kind"] == "result"}
    assert {"self_dimer_dg_kcal", "hairpin_dg_kcal"} <= names
    out = why.explain(card, model=FakeModel(why.NO_EVIDENCE))
    assert out["status"] == "no_evidence"


@pytest.mark.parametrize("reason", ["not_running", "model_missing", "timeout", "not_configured", "refused"])
def test_a_missing_model_degrades_gracefully_and_never_raises(reason):
    m = FakeModel(error=connector.AIError(reason, "no model here"))
    out = why.explain(small_card(), model=m)
    assert out["status"] == "unavailable" and out["reason"] == reason
    assert out["message"] == "no model here" and out["text"] == "" and out["claims"]


def test_no_configuration_at_all_is_also_graceful(monkeypatch, tmp_path):
    monkeypatch.setattr(connector, "CONFIG", tmp_path / "absent.json")
    out = why.explain(small_card())
    assert out["status"] == "unavailable" and out["reason"] == "not_configured"


def test_explain_hands_the_model_the_card_and_nothing_else():
    m = FakeModel("KANIT YOK")
    why.explain(primer_card(), question="eksik", model=m)
    blob = "".join(x["content"] for x in m.messages)
    assert "GATCGATC" not in blob and why.QUESTIONS["eksik"] in blob
