"""Deterministic variation may only grow the training half, and never quietly leak into the dev half.

The variation step turns ~400 hand-written seed sentences into the ~900 records the router fine-tune needs.
That is the step where a dataset silently rots: a generated sentence can drift to another tool's label, a typo
variant of a training sentence can collide with a development sentence (so the score measures memorisation,
not generalisation), or a variant can sneak past the checks the hand-written sentences had to pass. These
tests hold those three doors shut, plus the boring one that matters for reproducibility: the same seed set
must always produce the same variants.

No model, no network, no job run: this is text work over one JSON file.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))


def _load(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


RV = _load("router_variants")
MRD = _load("make_router_dataset")

SEEDS = MRD.load_seeds()
IDS = MRD.tool_ids()
RECORDS = MRD.route_records(SEEDS, IDS)
# Bütçe betiğin kendi varsayılanından okunur; test ile CLI ayrı sayı tutmasın diye sabit tek yerde.
VARIANTS, SHORTFALL = RV.expand(RECORDS, problems=MRD.sentence_problems, per_seed=1,
                                per_label={MRD.NO_TOOL: MRD.NO_TOOL_VARIANT_BUDGET})


def test_the_same_seed_set_always_produces_the_same_variants():
    again, again_shortfall = RV.expand(RECORDS, problems=MRD.sentence_problems, per_seed=1,
                                       per_label={MRD.NO_TOOL: MRD.NO_TOOL_VARIANT_BUDGET})
    assert [r["messages"][1]["content"] for r in again] == [r["messages"][1]["content"] for r in VARIANTS]
    assert [r["id"] for r in again] == [r["id"] for r in VARIANTS]
    assert again_shortfall == SHORTFALL


def test_variation_never_changes_the_tool_the_sentence_routes_to():
    seeds_by_id = {r["id"]: r for r in RECORDS}
    assert VARIANTS, "hiç varyant üretilmedi"
    for variant in VARIANTS:
        seed = seeds_by_id[variant["meta"]["tohum"]]
        assert variant["target"] == seed["target"] == variant["meta"]["tool"]
        assert variant["lang"] == seed["lang"]
        assert variant["task"] == "route"
        assert variant["meta"]["kaynak"] == "cesitleme"
        assert variant["meta"]["varyant"] in RV.AXES


def test_the_dev_half_is_never_varied_and_every_variant_stays_in_training():
    dev_ids = {r["id"] for r in RECORDS if r["split"] == "dev"}
    for variant in VARIANTS:
        assert variant["split"] == "train"
        assert variant["meta"]["tohum"] not in dev_ids


def test_no_variant_collides_with_a_dev_sentence_even_after_typos_are_folded_away():
    """Asıl kural: bir eğitim cümlesinin yazım varyantı geliştirme cümlesine denk düşerse ezber ölçülür."""
    dev_keys = {RV.fold_key(r["messages"][1]["content"]) for r in RECORDS if r["split"] == "dev"}
    assert dev_keys
    for variant in VARIANTS:
        assert RV.fold_key(variant["messages"][1]["content"]) not in dev_keys


def test_a_variant_that_would_hit_a_dev_sentence_is_dropped_rather_than_relabelled():
    """Çakışmayı bilerek kuruyoruz: eğitim cümlesinin Türkçe karakteri düşmüş hâli = geliştirme cümlesi."""
    train = next(r for r in RECORDS if r["lang"] == "tr" and r["split"] == "train")
    sentence = train["messages"][1]["content"]
    planted = dict(train, id="dev-plant", split="dev",
                   messages=[train["messages"][0],
                             dict(train["messages"][1], content=sentence.translate(RV._FOLD))])
    produced, _ = RV.expand([train, planted], problems=MRD.sentence_problems, per_seed=4)
    planted_key = RV.fold_key(planted["messages"][1]["content"])
    assert produced, "çakışma dışındaki eksenler de susmamalı"
    for variant in produced:
        assert RV.fold_key(variant["messages"][1]["content"]) != planted_key


def test_every_generated_sentence_passes_the_checks_the_handwritten_ones_passed():
    seen = {RV.exact_key(r["messages"][1]["content"]) for r in RECORDS}
    for variant in VARIANTS:
        sentence = variant["messages"][1]["content"]
        assert MRD.sentence_problems(sentence) == []
        assert not MRD.sequence_like(sentence)
        assert len(sentence) <= MRD.MAX_SENTENCE_CHARS
        key = RV.exact_key(sentence)
        assert key not in seen, sentence                 # ne tohumla ne başka varyantla aynı
        seen.add(key)
    assert len({r["id"] for r in VARIANTS}) == len(VARIANTS)


def test_a_sentence_the_check_rejects_is_never_emitted():
    train = [r for r in RECORDS if r["split"] == "train"][:5]
    produced, shortfall = RV.expand(train, problems=lambda s: ["denetim reddetti"], per_seed=2)
    assert produced == []
    assert len(shortfall) == len(train)                  # susmak değil, raporlamak


def test_all_four_axes_actually_produce_sentences_on_the_real_seed_set():
    counts = RV.axis_counts(VARIANTS)
    assert set(counts) == set(RV.AXES)
    for axis, n in counts.items():
        assert n > 0, f"{axis} ekseni hiç varyant üretmedi"
    assert sum(counts.values()) == len(VARIANTS)


def test_the_axes_do_what_their_names_say():
    assert "Acaba bu proteinin izoelektrik noktası kaç?" in RV.variants_for(
        "Bu proteinin izoelektrik noktası kaç?", "tr")["ifade"]
    assert any("BamHI" in v for v in RV.variants_for("EcoRI ile kesim haritası çıkar.", "tr")["parametre"])
    assert "Bu primerin Tm'si kac?" in RV.variants_for("Bu primerin Tm'si kaç?", "tr")["yazim"]
    assert any("erime sıcaklığı" in v for v in RV.variants_for("Bu primerin Tm değeri ne?", "tr")["kisaltma"])
    assert any("Could you" in v for v in RV.variants_for("Can you align these two?", "en")["ifade"])


def test_the_expansion_reaches_the_target_band_and_keeps_turkish_at_half():
    """İbrahim'in hedefi: `route` ~800-1.000 kayıt, en az yarısı Türkçe (`rows` hariç, o ayrı iş)."""
    full = RECORDS + VARIANTS
    assert 800 <= len(full) <= 1000
    assert sum(1 for r in full if r["lang"] == "tr") >= len(full) / 2
    assert all(not MRD.sequence_like(r["messages"][1]["content"]) for r in full)


def test_the_refusal_pool_lands_on_the_hundred_fifty_asked_for():
    """`ARAÇ YOK` hedefi ~150. 20 el yazısı cümleyle çeşitleme bunu tutturamıyordu (76'da kalmıştı);
    2 Oca 2027'de 15 TR + 15 EN cümle daha yazıldı, 50 tohum x 2 varyant katmanı hedefe oturttu.

    Bant hedefe göre değil ölçüme göre: sayı bozulursa da iyileşirse de test düşsün, doküman öyle güncellensin.
    """
    refusals = [r for r in RECORDS + VARIANTS if r["target"] == MRD.NO_TOOL]
    assert 140 <= len(refusals) <= 160
    assert len(refusals) > sum(1 for r in RECORDS if r["target"] == MRD.NO_TOOL)
    for lang in MRD.LANGS:                              # iki dil de katmanın üçte birinden az kalmasın
        assert sum(1 for r in refusals if r["lang"] == lang) >= len(refusals) / 3
    assert not [s for s in SHORTFALL if MRD.NO_TOOL in s]   # varsayılan bütçe artık tohum başına tamamen doluyor


def test_the_cli_only_varies_when_asked_and_says_how_many_it_made(tmp_path, capsys):
    out = tmp_path / "router-veri.jsonl"
    assert MRD.main(["--check"]) == 0
    plain = capsys.readouterr().out
    assert MRD.main(["--check", "--cesitle"]) == 0
    varied = capsys.readouterr().out
    assert "varyant:" not in plain and "varyant:" in varied
    assert int(plain.split("kayıt:")[1].split()[0]) < int(varied.split("kayıt:")[1].split()[0])
    assert MRD.main(["--out", str(out), "--cesitle", "--taslak"]) == 0
    capsys.readouterr()
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(RECORDS) + len(VARIANTS) + 1        # + TASLAK damgası
