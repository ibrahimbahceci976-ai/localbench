"""The size benchmark must not be able to flatter a model.

`tools/ai_size_bench.py` compares several local models on the router's dev split. The whole point of the file
is a table someone will later quote in a report, so the ways it could quietly lie are the ways that matter:

  * a model answers with the right tool id wrapped in a code fence, and the "valid JSON" column counts it as
    clean output (the schema arm exists precisely to measure that difference);
  * a model answers with a tool id that is not in the registry list and it is scored as a near miss instead of
    an unusable answer;
  * a request times out and its latency silently drops out of the "worst case" column, making a model that
    hangs look faster than one that answers slowly;
  * the acceptance verdict is read off the median instead of the worst case, so one model in three that blows
    the 30 s budget still shows "accepted";
  * the dev split used for the measurement is not the dev split (i.e. the model is graded on sentences it was
    trained on).

No model, no network and no Ollama process are involved here: every function under test is pure text work.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))


def _load(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def bench():
    return _load("ai_size_bench")


@pytest.fixture(scope="module")
def answers(bench):
    gen = bench.load_generator()
    return list(gen.tool_ids()) + [gen.NO_TOOL]


def _row(**kw) -> dict:
    row = {"pass": False, "json_valid": False, "repaired": None, "target": "native.primer",
           "tool": None, "latency_s": 1.0, "timeout": False, "lang": "tr", "sentence": "örnek cümle",
           "id": "dev001", "note": "deneme", "raw": '{"arac": "native.primer"}', "error": ""}
    row.update(kw)
    return row


# ---------------------------------------------------------------- cevabın okunması
def test_clean_json_object_is_valid_and_scored(bench, answers):
    out = bench.parse_answer('{"arac": "native.primer"}', answers)
    assert out["json_valid"] is True
    assert out["tool"] == "native.primer"


def test_fenced_json_is_not_valid_json_but_is_recoverable(bench, answers):
    """Kod çitli cevap geçerli JSON değildir; kimliği doğruysa yalnız 'onarımla kurtulan' sütununa yazılır."""
    out = bench.parse_answer('```json\n{"arac": "native.primer"}\n```', answers)
    assert out["json_valid"] is False
    assert out["tool"] is None, "biçimi bozuk cevap doğru sayılamaz"
    assert out["repaired"] == "native.primer"


def test_prose_around_the_object_is_not_valid_json(bench, answers):
    out = bench.parse_answer('Tabii! İşte cevap: {"arac": "native.primer"} umarım yardımcı olur.', answers)
    assert out["json_valid"] is False
    assert out["repaired"] == "native.primer"


def test_bare_tool_id_is_recoverable_but_not_json(bench, answers):
    out = bench.parse_answer("native.primerqc", answers)
    assert out["json_valid"] is False
    assert out["repaired"] == "native.primerqc"


def test_tool_id_outside_the_registry_is_not_recoverable(bench, answers):
    """Listede olmayan kimlik bir yakın ıska değil, kullanılamaz cevaptır: sunucu onu çalıştıramaz."""
    out = bench.parse_answer('{"arac": "primer3"}', answers)
    assert out["json_valid"] is True
    assert out["tool"] is None
    assert out["repaired"] is None
    assert "listede yok" in out["note"]


def test_no_tool_answer_is_a_legal_answer(bench, answers):
    gen = bench.load_generator()
    out = bench.parse_answer('{"arac": "%s"}' % gen.NO_TOOL, answers)
    assert out["tool"] == gen.NO_TOOL


def test_object_without_the_answer_key_is_not_valid(bench, answers):
    out = bench.parse_answer('{"tool": "native.primer"}', answers)
    assert out["json_valid"] is False
    assert out["tool"] is None


def test_empty_answer_is_reported_not_crashed(bench, answers):
    out = bench.parse_answer("", answers)
    assert out["tool"] is None and out["repaired"] is None
    assert out["note"]


# ---------------------------------------------------------------- karar
def test_judge_separates_wrong_tool_from_broken_format(bench, answers):
    case = {"target": "native.primer"}
    ok, note = bench.judge(case, bench.parse_answer('{"arac": "native.primerqc"}', answers))
    assert not ok and "yanlış araç" in note
    ok2, note2 = bench.judge(case, bench.parse_answer('```\n{"arac": "native.primer"}\n```', answers))
    assert not ok2 and "biçim" in note2


# ---------------------------------------------------------------- sayılar
def test_timeout_does_not_improve_the_latency_columns(bench):
    """Asılı kalan istek, yavaş cevap verenden hızlı görünemez: süresi ortancaya girmez, kabul düşer."""
    rows = [_row(latency_s=2.0), _row(latency_s=3.0), _row(latency_s=bench.TIMEOUT_S, timeout=True)]
    c = bench.stats(rows)
    assert c["median_s"] == 2.5, "zaman aşımı süre dağılımına karışmamalı"
    assert c["timeouts"] == 1
    assert c["accepted"] is False, "zaman aşımı olan bir model kabul edilemez"


def test_acceptance_is_decided_on_the_worst_case_not_the_median(bench):
    rows = [_row(latency_s=2.0), _row(latency_s=2.0), _row(latency_s=bench.ACCEPT_S + 5)]
    c = bench.stats(rows)
    assert c["median_s"] == 2.0
    assert c["over_limit"] == 1
    assert c["accepted"] is False


def test_all_fast_answers_are_accepted(bench):
    c = bench.stats([_row(latency_s=1.0), _row(latency_s=2.0)])
    assert c["accepted"] is True and c["over_limit"] == 0


def test_recoverable_is_counted_only_when_the_case_failed(bench):
    failed = _row(repaired="native.primer", target="native.primer")                     # biçim bozuktu
    passed = _row(target="native.primer", tool="native.primer", repaired="native.primer",
                  json_valid=True, **{"pass": True})
    c = bench.stats([failed, passed])
    assert c["recoverable"] == 1, "geçen vaka 'onarımla kurtulan' sayılmaz"


def test_languages_are_counted_apart(bench):
    rows = [_row(lang="tr", **{"pass": True}), _row(lang="en"), _row(lang="en", **{"pass": True})]
    out = bench.by_lang(rows)
    assert out["tr"]["correct"] == 1 and out["tr"]["cases"] == 1
    assert out["en"]["correct"] == 1 and out["en"]["cases"] == 2


# ---------------------------------------------------------------- ölçülen küme
def test_the_measured_cases_are_the_dev_split_only(bench):
    """Model, eğitimde görülen cümleyle sınanamaz. Küme geliştirme yarısıdır ve iki dili de taşır."""
    gen = bench.load_generator()
    cases, answers_ = bench.dev_cases(gen)
    assert cases, "geliştirme kümesi boş olamaz"
    assert all(c["split"] == "dev" for c in cases)
    assert {c["lang"] for c in cases} == {"tr", "en"}
    assert all(c["target"] in answers_ for c in cases), "hedefi geçerli cevap listesinde olmayan vaka var"
    assert gen.NO_TOOL in answers_


def test_every_tool_the_router_can_pick_is_an_allowed_answer(bench):
    gen = bench.load_generator()
    _, answers_ = bench.dev_cases(gen)
    assert set(gen.tool_ids()) <= set(answers_)
    assert len(answers_) == len(set(answers_)), "cevap listesi tekrar içeremez (şema enum'u bozulur)"


def test_the_json_contract_is_added_to_the_seed_prompt(bench):
    """Sözleşme üç kolda da aynı olmalı; fark yalnız `format` ve liste biçimidir."""
    for arm in bench.ARMS:
        out = bench.ask_prompt("TEMEL ISTEM", arm, {})
        assert out.startswith("TEMEL ISTEM")
        assert bench.ANSWER_KEY in out


def test_only_the_described_arm_carries_tool_purposes(bench):
    """Açıklamalı kolun tek farkı araç satırları olmalı: istemin kuralları değişirse kollar kıyaslanamaz."""
    base = "Araçlar:\n- iep\n- needle\n\nKurallar:\n1. Yalnız tek bir araç kimliği yaz."
    purposes = {"iep": "Calculate the isoelectric point of proteins", "needle": "Global alignment"}
    plain = bench.ask_prompt(base, "sema", purposes)
    described = bench.ask_prompt(base, "aciklamali", purposes)
    assert "isoelectric" not in plain
    assert "- iep — Calculate the isoelectric point of proteins" in described
    assert "1. Yalnız tek bir araç kimliği yaz." in described
    assert described.count("Kurallar:") == 1


def test_every_tool_has_a_purpose_read_from_the_registry(bench):
    """Açıklamalı kol kayıt defterinden beslenir; bir araç açıklamasız kalırsa o kol sessizce eksik ölçer."""
    gen = bench.load_generator()
    purposes = bench.tool_purposes(gen)
    assert set(purposes) == set(gen.tool_ids())
    missing = [t for t, p in purposes.items() if not p]
    assert not missing, f"açıklaması olmayan araç: {missing}"
    assert purposes["iep"].lower().startswith("calculate the isoelectric point")


def test_the_memory_measurement_looks_at_the_model_runner(bench):
    """Ağırlıklar `ollama.exe`'de değil, ayrı koşucu sürecinde durur. İlk koşuda bu liste eksikti ve bellek
    sütunu her model için ~62 MB (yalnız sunucu) yazdı; sayı yanlış değil, **yanıltıcıydı**."""
    assert "llama-server" in bench.RUNNER_PROCESSES
    assert "ollama" in bench.RUNNER_PROCESSES


def test_the_memory_watcher_can_be_stopped(bench):
    """`Thread._stop` bir metottur: aynı adı alan bir alan `join`'u çökertir (2 Oca 2027'de oldu)."""
    w = bench.RssWatcher(gap=0.05)
    w.start()
    peak = w.stop()
    assert not w.is_alive()
    assert peak >= 0


def test_a_case_every_model_fails_is_reported_as_a_dataset_problem(bench):
    """Bütün modellerin aynı yanlış aracı seçtiği cümle, modelin değil setin sorunudur: ayrı tabloya düşmeli."""
    def arm(tool):
        return {"rows": [_row(target="native.conservation", tool=tool, json_valid=True,
                              **{"pass": tool == "native.conservation"})]}

    res = {"models": {"a": {"arms": {"aciklamali": arm("native.mutagenesis")}},
                      "b": {"arms": {"aciklamali": arm("native.mutagenesis")}}}}
    hard = bench.hardest_cases(res)
    assert len(hard) == 1
    assert hard[0]["target"] == "native.conservation"
    assert hard[0]["answers"][0] == ("native.mutagenesis", 2)


def test_a_case_one_model_gets_right_is_not_a_dataset_problem(bench):
    def arm(tool):
        return {"rows": [_row(target="native.conservation", tool=tool, json_valid=True,
                              **{"pass": tool == "native.conservation"})]}

    res = {"models": {"a": {"arms": {"aciklamali": arm("native.mutagenesis")}},
                      "b": {"arms": {"aciklamali": arm("native.conservation")}}}}
    assert bench.hardest_cases(res) == []


def test_every_markdown_table_has_a_matching_separator_row(bench):
    """Ayraç satırı başlıktan bir sütun fazlaysa tablo hiç tablo olarak görünmez (2 Oca 2027'de oldu)."""
    rows = [_row(lang="tr", tool="native.primer", json_valid=True, **{"pass": True}),
            _row(lang="en", tool="pepstats")]
    arm = {"rows": rows, "counts": bench.stats(rows), "by_lang": bench.by_lang(rows),
           "cpu_load_before_pct": 9.0, "cpu_load_after_pct": 8.0, "ollama_peak_rss_mb": 1200.0,
           "model_size_in_memory_mb": 1100.0, "busy": False}
    res = {"run_at": "2027-01-02T00:00:00", "host": "127.0.0.1:11434", "accept_limit_s": 30.0,
           "request_timeout_s": 120.0, "machine": {"cpu": "test", "cores": 4, "threads": 8, "ram_gb": "16"},
           "dataset": {"source": "x.json", "cases": 2, "answers": 21, "by_lang": {"tr": 1, "en": 1},
                       "note": "deneme"},
           "models": {"m:1b": {"info": {"parameter_size": "1B", "quantisation": "Q4_K_M",
                                        "capabilities": ["completion"], "licence_head": "Apache"},
                               "arms": {"sema": arm}}},
           "skipped": {}}
    text = bench.report(res)
    header, sep = None, None
    for line in text.split("\n"):
        if line.startswith("|") and set(line.replace("|", "").replace(" ", "")) == {"-"}:
            sep = line
            assert header is not None, "ayraç satırından önce başlık yok"
            assert header.count("|") == sep.count("|"), f"sütun sayısı tutmuyor:\n{header}\n{sep}"
        elif line.startswith("|"):
            header = line
    assert sep is not None, "raporda hiç tablo yok"


def test_the_endpoint_must_be_loopback(bench):
    with pytest.raises(SystemExit):
        bench.main(["--host", "10.0.0.5:11434", "--limit", "1"])
