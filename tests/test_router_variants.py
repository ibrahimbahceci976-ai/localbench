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


def test_the_leak_key_folds_turkish_capitals_before_it_strips_them():
    """Sıra hatası: önce katlanıp sonra küçültülürse büyük ``I`` en sonda ``ı`` olur ve bir daha katlanmaz,
    yani "Inserti…" ile "İnserti…" ayrı anahtara düşer ve sızıntı kontrolü o çifti göremez."""
    assert RV.fold_key("Inserti plazmite sok.") == RV.fold_key("İnserti plazmite sok.") == "insertiplazmitesok"
    assert RV.fold_key("Bu Iki diziyi hizala.") == RV.fold_key("Bu iki diziyi hizala.") == "buikidiziyihizala"
    # Gerçek sette de tek bir büyük harf anahtarı bölmesin: katlanmış hâl her zaman aynı anahtarda kalmalı.
    for r in RECORDS:
        s = r["messages"][1]["content"]
        assert RV.fold_key(s) == RV.fold_key(s.translate(RV._FOLD)) == RV.fold_key(s.upper())


def test_variation_never_shortens_a_multi_sentence_seed_to_its_first_sentence():
    """Kırpma etiketin dayanağını uçurabiliyor: "İki dizi arasında kaç fark var? Uçtan uca karşılaştır."
    tohumunda ``needle``ı haklı çıkaran ipucu ikinci cümlede, ilk cümle tek başına ``water``a da uyuyor."""
    produced = {RV.exact_key(v["messages"][1]["content"]) for v in VARIANTS}
    coklu = [r for r in RECORDS if not RV._single_sentence(r["messages"][1]["content"])]
    assert coklu, "çok cümleli tohum kalmadı; test dayanaksız kaldı"
    for seed in coklu:
        ilk = RV.split_sentences(seed["messages"][1]["content"])[0]
        assert RV.exact_key(ilk) not in produced, ilk
        for axis_sentences in RV.variants_for(seed["messages"][1]["content"], seed["lang"]).values():
            assert all(not RV._single_sentence(v) for v in axis_sentences), ilk


def test_a_variant_does_not_inherit_the_decision_ibrahim_wrote_for_the_seed():
    """Gerekçe İbrahim'in cümlesine aittir, makinenin söylenişine değil: varyant ``meta.sinir``/``meta.karar``
    taşırsa özet kararları birden çok sayar. ``ikinci_aday`` kalır, o cümlenin değil aracın bilgisi."""
    sinirli = [r for r in RECORDS if r["meta"].get("sinir")]
    assert sinirli, "sınır işaretli/vakalı tohum yok"
    for variant in VARIANTS:
        assert "sinir" not in variant["meta"] and "karar" not in variant["meta"], variant["id"]
    # Sınır işaretli bir tohumun varyantı üretilebiliyor ve ikinci adayı koruyor (işaret etiket değiştirmez).
    isaretli = [r for r in RECORDS if r["meta"].get("sinir") == "isaret" and r["split"] == "train"]
    uretilen, _ = RV.expand(isaretli, problems=MRD.sentence_problems, per_seed=4)
    assert uretilen, "sınır işaretli tohumdan hiç varyant çıkmadı"
    for variant in uretilen:
        assert variant["meta"]["ikinci_aday"] == isaretli[0]["meta"]["ikinci_aday"]
        assert variant["target"] == isaretli[0]["target"]


def test_the_summary_counts_each_decision_once_even_with_variation(capsys):
    """Denetçi'nin bulgusu: rapor 8 kararı 16 gösteriyordu. Sayı veriden değil ``meta``dan geliyor."""
    kararlar = len(SEEDS["sinir_vakalar"]) * len(MRD.LANGS)
    assert MRD.main(["--check", "--cesitle"]) == 0
    out = capsys.readouterr().out
    satir = next(s for s in out.splitlines() if "sınır vakası" in s)
    assert int(satir.split(":")[1].split()[0]) == kararlar == 8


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


def test_the_variant_count_is_pinned_so_the_documents_cannot_drift():
    """Belgeler (``ORNEK-VERI.md``, iki modül docstring'i) varyant sayısını rakam rakam yazıyor; o sayı hiçbir
    testte sabit olmayınca üretici değişince belge sessizce eskiyordu (Denetçi'nin açık maddesi, 2 Oca 2027).
    Burada çakılıyor: bu test düşerse belgelerdeki sayı da güncellenecek demektir.
    """
    eksenler = {"ifade": 211, "parametre": 12, "yazim": 221, "kisaltma": 20}
    assert RV.axis_counts(VARIANTS) == eksenler
    assert len(VARIANTS) == sum(eksenler.values()) == 464
    assert len(RECORDS) == 458 and len(RECORDS) + len(VARIANTS) == 922
    assert not SHORTFALL, SHORTFALL[:3]                   # bütçe tamamen doluyor; dolmazsa belge de söylesin


def test_a_record_carrying_an_unknown_second_candidate_is_caught_after_generation():
    """``validate()`` tohum setini okur, varyantı değil: devralınan ``meta.ikinci_aday`` üretimden sonra bir
    daha denetlenmiyordu. ``record_problems`` her kayıtta koşar."""
    assert MRD.record_problems(RECORDS + VARIANTS, IDS) == []
    bozuk = [dict(r, meta=dict(r["meta"], ikinci_aday="native.yokboylearac")) for r in VARIANTS[:1]]
    kendisi = [dict(r, meta=dict(r["meta"], ikinci_aday=r["target"])) for r in VARIANTS[:1]]
    assert any("tanınmayan ikinci aday" in p for p in MRD.record_problems(bozuk, IDS))
    assert any("ikinci aday hedefin aynısı" in p for p in MRD.record_problems(kendisi, IDS))


def test_all_four_axes_actually_produce_sentences_on_the_real_seed_set():
    counts = RV.axis_counts(VARIANTS)
    assert set(counts) == set(RV.AXES)
    for axis, n in counts.items():
        assert n > 0, f"{axis} ekseni hiç varyant üretmedi"
    assert sum(counts.values()) == len(VARIANTS)


def test_an_abbreviation_dot_is_not_read_as_the_end_of_a_sentence():
    """"Bu geni E. coli için kodon optimize et." tek cümledir; iki sayılınca tek cümlelik eksenler susuyordu.

    Son dört vaka Denetçi'nin ölçümünden (2 Oca 2027): kısaltma *listesi* tutan eski kural bunlarda gerçek
    cümle sonunu yutuyordu — "tek büyük harf + nokta" kolu "37 °C." ve "Plan B."yi, `\\bno\\.` İngilizce "no"yu
    bastırıyor, küçük harfli "bkz" kolu ise cümle başındaki "Bkz."i kaçırıyordu. Ölçü artık sonraki sözcüğün
    baş harfi.
    """
    assert RV.split_sentences("Bu geni E. coli için kodon optimize et.") == [
        "Bu geni E. coli için kodon optimize et."]
    assert RV.split_sentences("İki dizi arasında kaç fark var? Uçtan uca karşılaştır.") == [
        "İki dizi arasında kaç fark var?", "Uçtan uca karşılaştır."]
    assert "Lütfen bu geni E. coli için kodon optimize et." in RV.variants_for(
        "Bu geni E. coli için kodon optimize et.", "tr")["ifade"]
    for cumle, beklenen in (("Sıcaklığı 37 °C. Sonra jelde koş.", 2),
                            ("Is the answer no. Tell me why.", 2),
                            ("Plan B. Şimdi uygula.", 2),
                            ("Bkz. şekil iki. Sonra yorumla.", 2)):
        assert len(RV.split_sentences(cumle)) == beklenen, cumle
        assert not RV._single_sentence(cumle), cumle       # tek cümle sanılırsa "Acaba …" kolu bozuk üretir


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
