"""The wall in front of the tool router, and the floor under it.

Phase 3.5 lets the assistant say *which* tool should run. That is the first time a model's answer reaches
something that executes, so two things are tested here and nothing else matters as much:

  * **The wall.** ``router.validate`` re-checks every field against the registry, server-side. A model that
    names a tool nobody wrote, fills a ``sequence`` parameter with bases it made up, invents a parameter, asks
    for a page that does not exist, or slips a number or an experimental verdict into the sentence shown next
    to the proposal, is refused -- each with its own code, so the evaluation can count *why*, and with its own
    Turkish sentence, so the interface never shows a code.
  * **The floor.** ``router.route_by_rule`` answers from keywords alone. It is arm A of the evaluation plan and
    the fallback when no model is installed, so its accuracy on the **held-out development split** of
    ``validation/router/tohum-cumleler.json`` is pinned below. The number may move when the keyword table is
    edited -- it may not move *silently*.

Honesty note about that pinned number: the keyword phrases were written from the training split and from the
three ambiguous cases already published in ``validation/ai_eval/SIZE_BENCH.md``. The development sentences were
printed once, before the table was enriched, while measuring the baseline; no phrase was taken from them, so
the split is still held out, but it has been *seen*. Next measurement should use fresh variants
(``tools/router_variants.py``) rather than this split alone.

No model is started and no network call is made by this file: ``validate``, ``parse`` and ``route_by_rule`` are
pure functions over text.
"""
from __future__ import annotations

import importlib.util
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench.ai import router  # noqa: E402
from localbench.native import registry  # noqa: E402
from localbench.registry.catalog import EMBOSS_TOOLS  # noqa: E402


def _load_generator():
    """The dataset generator owns the train/dev split; the rule arm is measured against *that* split."""
    path = ROOT / "tools" / "make_router_dataset.py"
    spec = importlib.util.spec_from_file_location("make_router_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MRD = _load_generator()
RECORDS = MRD.route_records(MRD.load_seeds(), MRD.tool_ids(), dev_per_lang=1)


def call(**over) -> dict:
    """A well-formed call, overridable field by field."""
    base = {"schema": router.SCHEMA, "schema_version": router.SCHEMA_VERSION, "action": "run_job",
            "tool": "native.restriction", "view": None, "inputs_from": ["active_document"],
            "params": {"enzymes": "EcoRI,BamHI"}, "params_from_model": ["enzymes"],
            "say": "Bu iş için aracı hazırlıyorum.", "confidence": "high", "alternatives": []}
    base.update(over)
    return base


# ---------------------------------------------------------------- the tool list the router may name
def test_the_router_names_exactly_the_twenty_registry_tools():
    ids = router.tool_ids()
    assert ids == sorted([f"emboss.{n}" for n in EMBOSS_TOOLS] + list(registry.ids()))
    assert len(ids) == 20
    assert router.tool_ids() == ids                      # cached, but a copy: the caller cannot mutate it
    ids.append("native.invented")
    assert "native.invented" not in router.tool_ids()


def test_every_tool_has_a_purpose_line_and_the_prompt_carries_all_of_them():
    prompt = router.system_prompt()
    for tool in router.tool_ids():
        assert router.purpose(tool), f"{tool}: kayıt defterinde amaç satırı yok"
        assert f"- {tool}: {router.purpose(tool)}" in prompt
    assert router.NO_TOOL in prompt                      # "no matching tool" is an allowed answer
    assert "hesap yapmazsın" in prompt


def test_the_bare_emboss_name_is_the_same_tool():
    assert router.normalize_tool("needle") == "emboss.needle"
    assert router.normalize_tool(" EMBOSS.Needle ") == "emboss.needle"
    assert router.normalize_tool('"native.pcr"') == "native.pcr"
    assert router.normalize_tool("gibson") is None
    assert router.normalize_tool(None) is None
    assert router.normalize_tool("") is None


# ---------------------------------------------------------------- reading a model's reply
def test_a_reply_wrapped_in_prose_or_a_code_fence_still_parses():
    fenced = 'Tabii, işte çağrı:\n```json\n{"action": "run_job", "tool": "native.pcr"}\n```\n'
    assert router.parse(fenced)["tool"] == "native.pcr"
    assert router.parse("") == {}
    assert router.parse("Merhaba, nasıl yardımcı olabilirim?") == {}
    assert router.parse("{bu json değil}") == {}


def test_the_no_tool_answer_is_a_call_not_a_failure():
    answer = router.parse(router.NO_TOOL)
    assert answer["action"] == "none"
    assert answer["tool"] is None
    assert router.validate(answer)["ok"] is True


def test_a_well_formed_call_is_accepted_and_normalised():
    checked = router.validate(call(tool="NEEDLE", action="run_job", params={}, params_from_model=[],
                                   inputs_from=["selection"]))
    assert checked["problems"] == []
    assert checked["ok"] is True
    assert checked["call"]["tool"] == "emboss.needle"
    assert checked["call"]["schema"] == router.SCHEMA
    assert checked["call"]["params"] == {}
    assert set(router.FIELDS) >= set(checked["call"])


def test_a_model_may_fill_a_declared_non_sequence_parameter():
    checked = router.validate(call())
    assert checked["ok"] is True, checked["problems"]
    assert checked["call"]["params"] == {"enzymes": "EcoRI,BamHI"}
    assert checked["call"]["params_from_model"] == ["enzymes"]


# ---------------------------------------------------------------- the wall: one case per rejection code
REJECTIONS = [
    ("not_json", "Bir araç çağrısı yazamıyorum."),
    ("bad_schema", call(schema="localbench.ai.baskasi")),
    ("bad_schema", call(schema_version="2.0.0")),
    ("unknown_action", call(action="delete_job")),
    ("missing_tool", call(tool=None)),
    ("unknown_tool", call(tool="Gibson Assembly")),
    ("missing_view", call(action="open_view", tool=None, view=None, params={}, params_from_model=[])),
    ("unknown_view", call(action="open_view", tool=None, view="billing", params={}, params_from_model=[])),
    ("unknown_field", call(temperature=58.2)),
    ("unknown_param", call(params={"host": "e_coli"}, params_from_model=["host"])),
    ("unknown_param", call(params={}, params_from_model=["enzymes"])),          # promised, never delivered
    ("sequence_param_from_model", call(params={"sequence": "ATGGTGAGCAAGGGC"}, params_from_model=["sequence"])),
    ("unknown_input_source", call(inputs_from=["clipboard"])),
    ("bad_inputs_from", call(inputs_from="active_document")),
    ("bad_params", call(params=["enzymes"], params_from_model=[])),
    ("bad_params_from_model", call(params_from_model={"enzymes": True})),
    ("too_many_params", call(tool="native.primerqc", params_from_model=[], params={
        "assay": "standard", "temp_c": 1, "na_mm": 1, "dnac1_nm": 1, "dnac2_nm": 1, "min_stem_bp": 1,
        "min_loop_nt": 1, "hairpin_dg_limit": 1, "dimer_dg_limit": 1})),
    ("number_in_say", call(say="Bu dizide 3 kesim bölgesi buldum.")),
    ("number_in_say", call(say="Bu dizide iki kesim bölgesi buldum.")),
    ("verdict_in_say", call(say="Bu primer çifti qPCR için uygun.")),
    ("verdict_in_say", call(say="Bu primerler birbirine bağlanmaz.")),
    ("say_too_long", call(say="Kesim " * 40)),
    ("unknown_confidence", call(confidence="belki")),
    ("bad_alternatives", call(alternatives="native.pcr")),
    ("unknown_tool", call(alternatives=["gibson"])),
]


@pytest.mark.parametrize("code,bad", REJECTIONS, ids=[f"{c}-{i}" for i, (c, _) in enumerate(REJECTIONS)])
def test_the_validator_refuses_and_says_why(code, bad):
    checked = router.validate(bad)
    assert checked["ok"] is False
    codes = {p.split(":", 1)[0] for p in checked["problems"]}
    assert code in codes, checked["problems"]
    for problem in checked["problems"]:                  # no code ever reaches the screen raw
        assert router.problem_text(problem) != "Araç çağrısı reddedildi."
        assert router.problem_text(problem).endswith((".", "!"))


def test_every_rejection_code_in_the_validator_has_turkish_text():
    source = (ROOT / "engine" / "localbench" / "ai" / "router.py").read_text(encoding="utf-8")
    written = set(re.findall(r'problems\.append\(f?"([a-z_]+)', source))
    written |= set(re.findall(r'problems \+= \[f"([a-z_]+)', source))
    written |= {"not_json", "say_too_long", "number_in_say", "verdict_in_say"}
    assert written, "reddetme kodları bulunamadı (kaynak tarayıcısı bozuldu)"
    assert written <= set(router.REJECT_TEXT), sorted(written - set(router.REJECT_TEXT))


def test_no_parameter_of_a_blocked_type_can_ever_be_filled_by_a_model():
    """Not one tool, all of them: whatever the registry calls data, the model may not write it."""
    for tool in router.tool_ids():
        for name, kind in router.tool_params(tool).items():
            if kind not in router.BLOCKED_PARAM_TYPES:
                continue
            checked = router.validate(call(tool=tool, params={name: "ACGTACGTACGT"},
                                           params_from_model=[name]))
            assert checked["ok"] is False
            assert f"sequence_param_from_model:{name}" in checked["problems"], (tool, name)


def test_an_unknown_tool_does_not_let_parameters_through_with_it():
    checked = router.validate(call(tool="native.invented", params={"sequence": "ACGT"},
                                   params_from_model=["sequence"]))
    assert checked["ok"] is False
    assert "unknown_tool" in checked["problems"]
    assert "unknown_param:sequence" in checked["problems"]


def test_the_views_are_the_ones_the_interface_actually_has():
    """``VIEWS`` is a copy of a list that lives in JavaScript; the copy must not drift."""
    source = (ROOT / "applications" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    body = source.split("function nav(where)", 1)[1].split("function renderJobsInd", 1)[0]
    in_interface = set(re.findall(r'where === "([a-z]+)"', body))
    assert in_interface, "app.js nav() okunamadı"
    assert set(router.VIEWS) == in_interface, sorted(set(router.VIEWS) ^ in_interface)


# ---------------------------------------------------------------- the floor: the rule-based arm
def test_the_rule_arm_never_invents_inputs_or_parameters():
    for record in RECORDS:
        answer = router.route_by_rule(record["messages"][1]["content"])
        assert answer["params"] == {}
        assert answer["params_from_model"] == []
        assert router.validate(answer)["ok"] is True, answer
        assert answer["inputs_from"] in ([], ["active_document"])


def test_a_keyword_matches_a_turkish_suffix_but_not_the_inside_of_another_word():
    assert router.matcher("kodon").search("kodonları") is not None
    assert router.matcher("kesim").search("kesimlerini") is not None
    assert router.matcher("kodon").search("bikodon") is None       # a suffix is forgiven, a prefix is not
    assert router.matcher("orf").search("bu orf nerede") is not None
    assert router.matcher("orf").search("orfanlık") is None        # short keyword: both ends are boundaries
    assert router.matcher("pi").search("pipet") is None
    assert router.matcher("tm").search("atmosfer") is None


def test_out_of_scope_requests_get_no_tool():
    for sentence in ("Haftalık toplantı için slaytları hazırla.",
                     "Please book a meeting room for Thursday."):
        answer = router.route_by_rule(sentence)
        assert answer["action"] == "none"
        assert answer["tool"] is None
        assert answer["reason"] == "no_matching_tool"


def test_a_page_request_opens_the_page_and_runs_nothing():
    answer = router.route_by_rule("Laboratuvar hesap makinesini aç.")
    assert answer["action"] == "open_view"
    assert answer["view"] == "calc"
    assert answer["tool"] is None


def test_a_close_call_is_offered_as_low_confidence_with_a_second_candidate():
    """A cut-then-religate question is genuinely two tools; the arm proposes one and names the other."""
    answer = router.route_by_rule("Tek enzimle kesip yeniden bağlarsam kaç farklı ürün çıkar?")
    assert answer["action"] == "run_job"
    assert answer["confidence"] == "low"
    assert answer["alternatives"]
    assert answer["alternatives"][0] in router.tool_ids()
    assert answer["alternatives"][0] != answer["tool"]
    assert {answer["tool"], answer["alternatives"][0]} == {"native.restriction", "native.ligation"}


# Measured on 2 Jan 2027 with the project venv (Python 3.11.9) over the whole seed set, open_view counted as
# "no tool" because the seed set's target is which *tool* runs. Raise these when the table improves; never
# lower them without saying so in the pull request.
RULE_ARM = {"train": 387, "dev": 31}
SPLIT_SIZE = {"train": 416, "dev": 42}


@pytest.mark.parametrize("split", sorted(RULE_ARM))
def test_the_rule_arm_keeps_its_measured_accuracy(split):
    part = [r for r in RECORDS if r["split"] == split]
    assert len(part) == SPLIT_SIZE[split]
    correct = 0
    for record in part:
        answer = router.route_by_rule(record["messages"][1]["content"])
        got = router.normalize_tool(answer.get("tool")) or router.NO_TOOL
        want = router.normalize_tool(record["target"]) or record["target"]
        correct += got == want
    assert correct >= RULE_ARM[split], f"{split}: {correct}/{len(part)}, beklenen >= {RULE_ARM[split]}"
