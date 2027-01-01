"""The router seed set and its generator must stay honest about what they contain.

The dataset is training material for a later phase, which is exactly the kind of file nobody re-reads: it is
written once, approved, and then a model is fitted to it. These tests guard the four ways that quietly breaks:

  * a tool is added to the registry and the seed set never learns about it, so the router can never pick it;
  * a pasted sequence sneaks into a sentence, teaching the model "ACGT means primer" instead of reading intent;
  * a tool ends up in only one half of the split, so it is either untrained or unmeasured;
  * the generator writes a dataset while the seed set is still marked a draft, i.e. before İbrahim approved it.

No model, no network and no job run here; the generator is pure text work over one JSON file.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench.native import registry  # noqa: E402
from localbench.registry.catalog import EMBOSS_TOOLS  # noqa: E402


def _load_generator():
    path = ROOT / "tools" / "make_router_dataset.py"
    spec = importlib.util.spec_from_file_location("make_router_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MRD = _load_generator()
SEEDS = MRD.load_seeds()
IDS = MRD.tool_ids()
RECORDS = MRD.route_records(SEEDS, IDS)


def test_the_tool_list_comes_from_the_registry_and_holds_all_twenty_tools():
    assert IDS == list(EMBOSS_TOOLS) + list(registry.ids())
    assert len(IDS) == 20
    assert len(set(IDS)) == len(IDS)


def test_every_tool_has_seed_sentences_in_both_languages():
    missing = []
    for tool_id in IDS:
        entry = SEEDS["tools"].get(tool_id)
        if entry is None:
            missing.append(f"{tool_id}: sette yok")
            continue
        for lang in MRD.LANGS:
            if len(entry.get(lang) or []) < MRD.MIN_PER_LANG:
                missing.append(f"{tool_id} [{lang}]: {len(entry.get(lang) or [])}")
    assert missing == []


def test_the_seed_set_passes_its_own_validation():
    report = MRD.validate(SEEDS, IDS)
    assert report["hatalar"] == []
    assert report["uyarilar"] == []


def test_no_seed_sentence_carries_a_sequence_and_the_check_would_catch_one():
    for record in RECORDS:
        sentence = record["messages"][1]["content"]
        assert not MRD.sequence_like(sentence), sentence
    assert MRD.sequence_like("Bu primerin Tm'i ne: GATCGATCGATGCATGCAGC")
    assert not MRD.sequence_like("3' ucunda GC kenedi var mı?")     # kısa kısaltmalar cümlede kalabilir


def test_the_validation_reports_a_planted_duplicate_and_a_planted_sequence():
    seeds = json.loads(json.dumps(SEEDS))
    seeds["tools"]["native.primer"]["tr"].append(seeds["tools"]["native.primerqc"]["tr"][0])
    seeds["tools"]["native.orf"]["en"].append("Translate GATCGATCGATGCATGCAGC for me")
    problems = MRD.validate(seeds, IDS)["hatalar"]
    assert any("aynı cümle" in p for p in problems)
    assert any("dizi bloğu" in p for p in problems)


def test_an_unknown_tool_in_the_seed_set_is_an_error_not_a_label():
    seeds = json.loads(json.dumps(SEEDS))
    seeds["tools"]["native.foldit"] = {"girdiler": [], "tr": ["Katla"], "en": ["Fold it"]}
    assert any("kayıt defterinde yok" in p for p in MRD.validate(seeds, IDS)["hatalar"])


def test_every_record_targets_a_known_tool_or_the_refusal():
    allowed = set(IDS) | {MRD.NO_TOOL}
    assert {r["target"] for r in RECORDS} == allowed
    assert len({r["id"] for r in RECORDS}) == len(RECORDS)
    for record in RECORDS:
        assert record["task"] == "route"
        assert record["lang"] in MRD.LANGS
        assert record["target"] == record["meta"]["tool"]


def test_out_of_scope_sentences_are_labelled_as_no_tool():
    refusals = [r for r in RECORDS if r["target"] == MRD.NO_TOOL]
    assert len(refusals) >= 6
    for lang in MRD.LANGS:
        assert any(r["lang"] == lang for r in refusals)


def test_every_tool_appears_in_both_halves_of_the_split():
    for split in ("train", "dev"):
        tools = {r["meta"]["tool"] for r in RECORDS if r["split"] == split}
        assert tools == set(IDS) | {MRD.NO_TOOL}, f"{split}: eksik {set(IDS) - tools}"


def test_the_split_is_deterministic_and_the_dev_half_is_the_tail_of_each_language():
    assert RECORDS == MRD.route_records(SEEDS, IDS)
    primer_tr = [r for r in RECORDS if r["meta"]["tool"] == "native.primer" and r["lang"] == "tr"]
    assert [r["split"] for r in primer_tr] == ["train"] * (len(primer_tr) - 1) + ["dev"]


def test_the_prompt_names_every_tool_and_the_exact_refusal_string():
    prompts = {r["messages"][0]["content"] for r in RECORDS}
    assert len(prompts) == 1
    prompt = prompts.pop()
    for tool_id in IDS:
        assert f"- {tool_id}" in prompt
    assert MRD.NO_TOOL in prompt


def test_the_borderline_cases_are_reported_for_a_decision_and_never_trained_on():
    report = MRD.validate(SEEDS, IDS)
    assert len(report["karar_bekleyen"]) >= 3
    sentences = {r["messages"][1]["content"] for r in RECORDS}
    for case in report["karar_bekleyen"]:
        assert case["cumle"] not in sentences
        assert len(case["aday"]) >= 2 and case["soru"]


def test_the_rows_task_refuses_rather_than_inventing_a_card():
    with pytest.raises(NotImplementedError) as err:
        MRD.rows_records()
    assert "uydurma" in str(err.value).lower()


def test_the_rows_example_cites_only_ids_its_own_card_holds():
    card = MRD.ROWS_ORNEK["messages"][1]["content"]
    expected = MRD.ROWS_ORNEK["meta"]["beklenen_kimlikler"]
    assert expected, "örnek hedefsiz"
    for claim_id in expected:
        assert f"[{claim_id}]" in card
    assert MRD.ROWS_ORNEK["target"] == ", ".join(expected)


def test_a_draft_seed_set_is_not_written_out_without_being_asked(tmp_path, capsys):
    assert SEEDS["durum"].upper().startswith("TASLAK")       # onay gelince bu alan güncellenecek
    out = tmp_path / "router-veri.jsonl"
    assert MRD.main(["--out", str(out)]) == 2
    assert not out.exists()
    assert MRD.main(["--out", str(out), "--taslak"]) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["_damga"].startswith("TASLAK")
    assert len(lines) == len(RECORDS) + 1
    capsys.readouterr()
