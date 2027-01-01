"""The router seed set and its generator must stay honest about what they contain.

The dataset is training material for a later phase, which is exactly the kind of file nobody re-reads: it is
written once, approved, and then a model is fitted to it. These tests guard the four ways that quietly breaks:

  * a tool is added to the registry and the seed set never learns about it, so the router can never pick it;
  * a pasted sequence sneaks into a sentence, teaching the model "ACGT means primer" instead of reading intent;
  * a tool ends up in only one half of the split, so it is either untrained or unmeasured;
  * the generator writes a dataset while the seed set is still marked a draft, i.e. before İbrahim approved it;
  * a borderline request is trained on without anybody deciding what it should route to, or the decisions
    İbrahim made on 1 Jan 2027 quietly drift away from the seed set;
  * a decision ends up only in the dev half, i.e. it is measured but never taught (this actually happened on
    2 Jan 2027: the borderline group went through the same tail-split as the tools).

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
    assert MRD.MIN_PER_LANG == 10                       # İbrahim'in kararı (1 Oca 2027): araç başına 10 + 10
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
    assert len(refusals) >= 2 * MRD.MIN_PER_LANG       # "elimde yok" örnekleri bir araç kadar bütçe alır
    for lang in MRD.LANGS:
        assert sum(1 for r in refusals if r["lang"] == lang) >= MRD.MIN_PER_LANG


def test_the_record_count_is_exactly_what_the_seed_set_adds_up_to():
    """Sayı dokümana elle yazılıyor; araç ya da cümle eklenince hem bu test hem doküman düşsün diye bağlı."""
    expected = (sum(len(entry[lang]) for entry in SEEDS["tools"].values() for lang in MRD.LANGS)
                + sum(len(SEEDS["kapsam_disi"][lang]) for lang in MRD.LANGS)
                + len(MRD.LANGS) * len([c for c in SEEDS["sinir_vakalar"] if c["hedef"]]))
    assert len(RECORDS) == expected == 428             # 400 araç + 20 kapsam dışı + 8 sınır vakası


def test_every_tool_appears_in_both_halves_of_the_split():
    for split in ("train", "dev"):
        tools = {r["meta"]["tool"] for r in RECORDS if r["split"] == split}
        assert tools == set(IDS) | {MRD.NO_TOOL}, f"{split}: eksik {set(IDS) - tools}"


def test_the_split_is_deterministic_and_the_dev_half_is_the_tail_of_each_language():
    assert RECORDS == MRD.route_records(SEEDS, IDS)
    primer_tr = [r for r in RECORDS
                 if r["meta"]["tool"] == "native.primer" and r["lang"] == "tr"
                 and r["meta"].get("sinir") != "vaka"]
    assert [r["split"] for r in primer_tr] == ["train"] * (len(primer_tr) - 1) + ["dev"]


def test_the_prompt_names_every_tool_and_the_exact_refusal_string():
    prompts = {r["messages"][0]["content"] for r in RECORDS}
    assert len(prompts) == 1
    prompt = prompts.pop()
    for tool_id in IDS:
        assert f"- {tool_id}" in prompt
    assert MRD.NO_TOOL in prompt


def test_every_borderline_case_is_decided_and_carries_its_reason_into_the_data():
    """İbrahim 1 Oca 2027'de dördünü de karara bağladı: artık eğitim kaydı oluyorlar, gerekçeleriyle."""
    cases = SEEDS["sinir_vakalar"]
    assert len(cases) >= 4
    assert MRD.validate(SEEDS, IDS)["karar_bekleyen"] == []
    trained = {r["messages"][1]["content"]: r for r in RECORDS if r["meta"].get("sinir") == "vaka"}
    assert len(trained) == len(MRD.LANGS) * len(cases)
    for case in cases:
        assert case["hedef"] in IDS
        assert case["karar"].strip(), case["cumle_tr"]
        for lang in MRD.LANGS:
            record = trained[case[f"cumle_{lang}"]]
            assert record["target"] == case["hedef"]
            assert record["meta"]["ikinci_aday"] == case["ikinci_aday"] != record["target"]


def test_every_decision_ibrahim_gave_is_trained_on_not_only_measured():
    """2 Oca 2027: sınır grubu da kuyruk kuralından geçince 'İnserti plazmite sok' iki dilde de geliştirme
    kümesine düşüyor, yani karar ölçülüyor ama öğretilmiyordu. Grup artık bölünmez."""
    for case in SEEDS["sinir_vakalar"]:
        for lang in MRD.LANGS:
            splits = {r["split"] for r in RECORDS
                      if r["messages"][1]["content"] == case[f"cumle_{lang}"]
                      and r["meta"].get("sinir") == "vaka"}
            assert splits == {"train"}, f"{case[f'cumle_{lang}']}: {splits}"


def test_a_seed_sentence_can_be_flagged_as_borderline_without_changing_its_label():
    """`water` etiketli 'korunmuş' cümlesi gibi: etiket kalır, kayma riski `meta.ikinci_aday` ile görünür."""
    flagged = [r for r in RECORDS if r["meta"].get("sinir") == "isaret"]
    assert flagged, "sınır işareti olan tohum cümlesi yok"
    for record in flagged:
        tool_id = record["meta"]["tool"]
        ikinci = record["meta"]["ikinci_aday"]
        assert record["target"] == tool_id                      # işaret etiketi değiştirmez
        assert ikinci in IDS and ikinci != tool_id
        assert record["messages"][1]["content"] in [
            " ".join(s.split()) for s in SEEDS["tools"][tool_id][record["lang"]]]
    seeds = json.loads(json.dumps(SEEDS))
    seeds["tools"]["water"]["sinir_isaretleri"]["tr"]["Böyle bir cümle sette yok."] = "needle"
    seeds["tools"]["needle"]["sinir_isaretleri"] = {"tr": {SEEDS["tools"]["needle"]["tr"][0]: "needle"}}
    problems = MRD.validate(seeds, IDS)["hatalar"]
    assert any("işaretli cümle sette yok" in p for p in problems)
    assert any("ikinci adayı aracın kendisi" in p for p in problems)


def test_the_decisions_in_the_seed_set_are_the_ones_ibrahim_gave():
    decisions = {c["cumle_tr"]: (c["hedef"], c["ikinci_aday"]) for c in SEEDS["sinir_vakalar"]}
    assert decisions["NCBI'dan bu kaydı indirip getir."] == ("native.accession", "")
    assert decisions["Primerlerimi bir kontrol et."] == ("native.primerqc", "native.primer")
    assert decisions["Bu iki diziyi hizala."] == ("needle", "water")
    assert decisions["İnserti plazmite sok."] == ("native.ligation", "native.assembly")


def test_an_undecided_borderline_case_is_reported_and_never_trained_on():
    """Karar mekanizması duruyor: hedefi boş yeni bir vaka eğitime girmez, soru olarak listelenir."""
    seeds = json.loads(json.dumps(SEEDS))
    seeds["sinir_vakalar"].append({"cumle_tr": "Şunu bir halledebilir misin?",
                                   "cumle_en": "Can you just sort this out?",
                                   "hedef": "", "aday": ["native.pcr", MRD.NO_TOOL],
                                   "soru": "Hangi araç?"})
    report = MRD.validate(seeds, IDS)
    assert report["hatalar"] == []
    assert [c["cumle"] for c in report["karar_bekleyen"]] == ["Şunu bir halledebilir misin?"]
    sentences = {r["messages"][1]["content"] for r in MRD.route_records(seeds, IDS)}
    assert "Şunu bir halledebilir misin?" not in sentences
    assert "Can you just sort this out?" not in sentences


def test_a_borderline_decision_that_points_nowhere_is_an_error():
    seeds = json.loads(json.dumps(SEEDS))
    seeds["sinir_vakalar"][0]["hedef"] = "native.foldit"
    seeds["sinir_vakalar"][1]["ikinci_aday"] = seeds["sinir_vakalar"][1]["hedef"]
    seeds["sinir_vakalar"][2]["karar"] = ""
    report = MRD.validate(seeds, IDS)
    assert any("tanınmayan hedefe" in p for p in report["hatalar"])
    assert any("ikinci aday hedefin aynısı" in p for p in report["hatalar"])
    assert any("gerekçesi yazılmamış" in w for w in report["uyarilar"])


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
