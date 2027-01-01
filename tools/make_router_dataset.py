"""Yönlendirici (router) ince ayar veri setinin üreticisi — iskelet (Faz 3.5 hazırlığı).

    .venv\\Scripts\\python.exe tools/make_router_dataset.py --check
    .venv\\Scripts\\python.exe tools/make_router_dataset.py --check --cesitle
    .venv\\Scripts\\python.exe tools/make_router_dataset.py --ornek
    .venv\\Scripts\\python.exe tools/make_router_dataset.py --out validation/router/router-veri.jsonl --taslak

Ne işe yarar
------------
Projenin bugünkü model kullanımı tek yerde ve kanıt kilitlidir: bitmiş bir işin kanıt kartında hangi satırların
soruyu cevapladığını seçmek (``engine/localbench/ai/why.py``). Bir sonraki adımın sorusu farklı: kullanıcı kendi
cümlesini yazdığında **hangi aracın** çalıştırılacağına kim karar verecek? Bugün buna arayüzdeki paneli seçen
insan karar veriyor. Küçük bir yerel modelin bunu öğrenebilmesi için iki görevlik bir veri seti gerekir:

  1. ``route``  — serbest cümle  ->  araç kimliği (20 araçtan biri) ya da ``ARAÇ YOK``.
  2. ``rows``   — kanıt kartı + soru  ->  kanıt satırı kimlikleri ("doğru satır seçme"; bugünkü ``why.py``
     sözleşmesinin aynısı, çünkü ince ayarın ikinci amacı bu işi 3B modelden küçüğe indirebilmek).

Bu dosya o setin üreticisidir; **veri değil, üreticidir**. Cümleler elle yazılır
(``validation/router/tohum-cumleler.json``), bu betik onları denetler, eğitim biçimine çevirir ve
eğitim/geliştirme olarak böler. Model burada çalışmaz: indirme yok, ölçüm yok, ağ yok, yalnız standart kütüphane.

Sınır vakaları ve ikinci aday
-----------------------------
Belirsiz istekler (``sinir_vakalar``) ilk sürümde eğitim dışında, "karar bekliyor" listesinde duruyordu.
1 Oca 2027'de İbrahim hepsine bir hedef verdi; artık eğitim kaydına çevriliyorlar (``meta.sinir = "vaka"``).
Hedef her kayıtta **tek** araç kimliğidir — ``target`` biçimi değişmedi. Gerçekten belirsiz isteklerde ikinci
araç ``meta.ikinci_aday`` alanında taşınır: model onu öğrenmez, arayüz kullanıcıya sorabilir. Hedefi boş
bırakılmış yeni bir vaka eklenirse üretici onu eğitime katmaz, ``karar_bekleyen`` içinde raporlar; yani
"henüz karar verilmedi" hâli kaybolmadı, yalnız bugünkü vakaların hepsi karar almış durumda.

Sınır vakası grubu **bölünmez**: dördü de eğitim tarafındadır. Sebebi bir denetimde çıktı — grup da araçlar gibi
"son cümle geliştirmeye" kuralından geçtiğinde "İnserti plazmite sok -> native.ligation" kararı iki dilde de
geliştirme kümesine düşüyor, yani ölçülüyor ama öğretilmiyordu (2 Oca 2027, Şef onayıyla düzeltildi). Ölçüm,
çeşitleme üreticisi geldiğinde aynı vakanın **farklı söylenişiyle** yapılacak.

Etiketi doğru olduğu hâlde başka bir araca kayabilen tohum cümleleri ``sinir_isaretleri`` ile işaretlenir
(araç girdisinde ``{"tr": {"<cümle>": "<ikinci aday>"}}``). Böyle bir kayıt ``meta.sinir = "isaret"`` taşır;
etiketi değişmez, yalnız belirsizliği veride görünür kalır. Örnek: ``water`` etiketli "Bu iki dizide ortak olan
korunmuş parçayı bulabilir misin?" cümlesinde "korunmuş" sözcüğü ``native.conservation``'a kayabilir.

Tohum sayısı ile hedef boyut
----------------------------
Araç başına 10 TR + 10 EN yalnız **elle yazılan tohum** sayısıdır; ``ARAÇ YOK`` katmanı ayrıca 25 TR + 25 EN
cümle taşır, yani bu betik bugün 458 kayıt üretiyor. Setin hedef boyutu ~1.000-1.500 kayıttır (``route``
~800-1.000, ``ARAÇ YOK`` ~150, ``rows`` ~200-300) ve aradaki fark tohumlardan **deterministik çeşitlemeyle**
kapatılır: ifade, parametre, yazım hatası ve kısaltma eksenleri, sabit tohumla, her varyant aynı denetimden
(``sentence_problems``) geçerek. Üretici ``tools/router_variants.py`` içindedir ve ``--cesitle`` ile devreye
girer; bu bayrak olmadan set yalnız el yazısı tohumlardan oluşur (458).
``--cesitle`` ile bugün **922 kayıt** çıkar (464 varyant; ifade 211, yazım 221, kısaltma 20, parametre 12),
bunların 146'sı ``ARAÇ YOK``. Bu sayılar ``tests/test_router_variants.py`` içinde çakılıdır: üretici değişirse
test düşer ve buradaki rakamlar da güncellenir.
İki kural bağlayıcıdır ve ``tests/test_router_variants.py`` ile korunur: varyant tohumunun etiketini taşır
(çeşitleme araç değiştirmez) ve **geliştirme kümesi çeşitlemeye girmez** — eğitim cümlesinin yazım varyantı
geliştirme tarafında çıkarsa ölçülen şey genelleme değil ezber olur.

Neden cümlelerde dizi yok
-------------------------
Tohum cümlelerde DNA/protein dizisi geçmez ve ``sequence_like`` denetimi bunu zorunlu kılar. Sebebi üç katlı:
(1) yönlendiricinin işi niyeti okumaktır, diziyi arayüz zaten taşır; (2) bir dizi bloğu cümlenin anlamını
gölgeleyip modele "ACGT görürsem primer aracı" gibi bir kısayol öğretir; (3) eğitim verisine kullanıcı dizisi
girerse veri setinin paylaşılabilirliği biter. Aynı sebeple kart satırları da dizinin kendisini taşımaz
(``why.py``: kart girdiyi yalnız sha256 ve uzunlukla anar).

Onay kapısı
-----------
``tohum-cumleler.json`` içindeki ``durum`` alanı "TASLAK" ile başladığı sürece bu betik dosya **yazmaz**;
``--check`` ile denetler, ``--ornek`` ile biçimi gösterir. Taslağı bilerek üretmek için ``--taslak`` gerekir ve
çıktının başına "TASLAK" damgası yazılır. İnce ayarın kendisi (veri üretimi değil) İbrahim'in kararıdır ve bu
betiğin işi değildir; model indirme/ölçme de buraya girmez.

Ne yapmaz
---------
``rows`` görevinin kayıtlarını bu sürüm üretmez: her kayıt gerçek bir kanıt kartı ister, kart da gerçek bir iş
koşmakla çıkar (``tools/run_ai_eval.py`` bunu yapar). Biçimi ``ROWS_ORNEK`` içinde, gerçek bir karttan alınmış
hâliyle durur; üretimi, set onaylandıktan sonra aynı iş yöneticisi üzerinden eklenecektir. Uydurma kart yazmak
yerine açık bir hata vermek bilerek seçilmiş davranıştır.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))   # kardeş modül: router_variants

import router_variants  # noqa: E402  (yol yukarıda kuruluyor)

ROUTER_DIR = ROOT / "validation" / "router"
SEEDS = ROUTER_DIR / "tohum-cumleler.json"
DEFAULT_OUT = ROUTER_DIR / "router-veri.jsonl"

NO_TOOL = "ARAÇ YOK"                 # why.NO_EVIDENCE ile aynı mantık: cevap yoksa cevap uydurulmaz
MAX_SENTENCE_CHARS = 300             # why.MAX_QUESTION_CHARS ile aynı bütçe
MIN_PER_LANG = 10                    # araç başına en az cümle, dil başına (İbrahim'in kararı, 1 Oca 2027)
NO_TOOL_VARIANT_BUDGET = 2           # 50 el yazısı kapsam dışı cümle x 2 varyant -> katman ~150 hedefine oturur
LANGS = ("tr", "en")

# Bir cümlede dizi parçası aramak için: 12+ karakterlik kesintisiz nükleotid bloğu. Eşik 12, çünkü "GC" ya da
# "ATG" gibi sözcükleşmiş kısaltmalar cümlede geçebilir ve geçmelidir; 12 baz ise ancak yapıştırılmış dizidir.
_SEQ_BLOCK = re.compile(r"\b[ACGTUacgtu]{12,}\b")


def tool_ids() -> list:
    """Yönlendiricinin seçebileceği araçlar: 5 EMBOSS + 15 yerel. Liste koddan gelir, elle yazılmaz."""
    from localbench.native import registry
    from localbench.registry.catalog import EMBOSS_TOOLS
    return list(EMBOSS_TOOLS) + list(registry.ids())


def system_prompt(ids: list) -> str:
    """Modele giden kurallar. Araç listesi çalışma anında kayıt defterinden yazılır; kaymaz."""
    liste = "\n".join(f"- {t}" for t in ids)
    return ("Sen bir ARAÇ SEÇİCİSİSİN. Kullanıcının cümlesini okur, çalıştırılacak aracın kimliğini yazarsın.\n"
            "Cümle kurmazsın, hesap yapmazsın, sonucu tahmin etmezsin.\n\n"
            f"Araçlar:\n{liste}\n\n"
            "Kurallar:\n"
            "1. Yalnız tek bir araç kimliği yaz; açıklama, sayı ya da başlık yazma.\n"
            "2. Kimliği yukarıdaki listeden birebir kopyala.\n"
            f"3. Listede bu işi yapan araç yoksa sadece şunu yaz: {NO_TOOL}")


def sequence_like(text: str) -> bool:
    """Cümlede yapıştırılmış dizi var mı? (Tohum setinin 'dizi yok' kuralının zorlayıcısı.)"""
    return bool(_SEQ_BLOCK.search(text or ""))


def load_seeds(path: pathlib.Path = SEEDS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- denetim
def validate(seeds: dict, ids: list) -> dict:
    """Setin kendi kurallarına uyup uymadığı. Sayı değil, sebep döner: rapor sebebi gösterir.

    ``hatalar`` seti kullanılamaz yapar; ``uyarilar`` üretimi engellemez; ``karar_bekleyen`` sınır vakalardır
    (İbrahim'in cevaplayacağı sorular) ve bunlar eğitim kaydına hiç çevrilmez.
    """
    hatalar, uyarilar = [], []
    tools = seeds.get("tools") or {}
    bilinen = set(ids)

    for t in sorted(bilinen - set(tools)):
        hatalar.append(f"araç sette yok: {t}")
    for t in sorted(set(tools) - bilinen):
        hatalar.append(f"sette olan araç kayıt defterinde yok: {t}")

    gorulen: dict = {}
    for tid, entry in sorted(tools.items()):
        for lang in LANGS:
            cumleler = entry.get(lang) or []
            if len(cumleler) < MIN_PER_LANG:
                uyarilar.append(f"{tid} [{lang}]: {len(cumleler)} cümle (hedef en az {MIN_PER_LANG})")
            for s in cumleler:
                _check_sentence(s, f"{tid} [{lang}]", hatalar, gorulen)

    for tid, entry in sorted(tools.items()):
        for lang, esleme in (entry.get("sinir_isaretleri") or {}).items():
            if lang not in LANGS:
                hatalar.append(f"{tid}: sınır işareti tanınmayan dilde: {lang}")
                continue
            mevcut = {" ".join(str(s).split()) for s in (entry.get(lang) or [])}
            for cumle, ikinci in (esleme or {}).items():
                metin = " ".join(str(cumle).split())
                ikinci = str(ikinci or "").strip()
                if metin not in mevcut:
                    hatalar.append(f"{tid} [{lang}]: işaretli cümle sette yok: {metin[:50]}…")
                if ikinci not in bilinen and ikinci != NO_TOOL:
                    hatalar.append(f"{tid} [{lang}]: işaretin ikinci adayı tanınmıyor: {ikinci}")
                if ikinci == tid:
                    hatalar.append(f"{tid} [{lang}]: işaretin ikinci adayı aracın kendisi")

    dis = seeds.get("kapsam_disi") or {}
    for lang in LANGS:
        for s in dis.get(lang) or []:
            _check_sentence(s, f"kapsam_disi [{lang}]", hatalar, gorulen)
    if not any(dis.get(lang) for lang in LANGS):
        uyarilar.append("kapsam dışı (ARAÇ YOK) örneği yok: yönlendirici 'elimde yok' demeyi öğrenemez")

    karar = []
    for case in seeds.get("sinir_vakalar") or []:
        hedef = str(case.get("hedef") or "").strip()
        ikinci = str(case.get("ikinci_aday") or "").strip()
        etiket = case.get("cumle_tr") or case.get("cumle_en", "")
        if not hedef:                                  # karar verilmemiş vaka: eğitime girmez, sorulur
            karar.append({"cumle": etiket,
                          "aday": [a for a in (case.get("aday") or [ikinci]) if a],
                          "soru": case.get("soru", "")})
            continue
        if hedef not in bilinen and hedef != NO_TOOL:
            hatalar.append(f"sınır vakası tanınmayan hedefe bağlı: {etiket} -> {hedef}")
        if ikinci and ikinci not in bilinen and ikinci != NO_TOOL:
            hatalar.append(f"sınır vakasının ikinci adayı tanınmıyor: {etiket} -> {ikinci}")
        if ikinci and ikinci == hedef:
            hatalar.append(f"sınır vakasında ikinci aday hedefin aynısı: {etiket}")
        if not str(case.get("karar") or "").strip():
            uyarilar.append(f"sınır vakasının gerekçesi yazılmamış: {etiket}")
        for lang in LANGS:
            _check_sentence(case.get(f"cumle_{lang}", ""), f"sinir_vakalar [{lang}]", hatalar, gorulen)
    return {"hatalar": hatalar, "uyarilar": uyarilar, "karar_bekleyen": karar}


def sentence_problems(s: str) -> list:
    """Tek bir cümlenin kendi başına denetimi: boş mu, uzun mu, dizi taşıyor mu.

    Bağlam gerektiren denetim (aynı cümle iki yerde mi) burada değil ``_check_sentence`` içindedir. Bu ayrım
    çeşitleme için gerekli: üretilen varyant da el yazısı cümleyle **aynı** kurallardan geçsin diye
    ``router_variants.expand`` bu işlevi alır; kural iki yere kopyalanmaz.
    """
    metin = " ".join(str(s).split())
    if not metin:
        return ["boş cümle"]
    sorunlar = []
    if len(metin) > MAX_SENTENCE_CHARS:
        sorunlar.append(f"cümle {len(metin)} karakter (sınır {MAX_SENTENCE_CHARS})")
    if sequence_like(metin):
        sorunlar.append(f"cümlede dizi bloğu var (tohum setinde dizi olmaz): {metin[:60]}…")
    return sorunlar


def _check_sentence(s: str, nerede: str, hatalar: list, gorulen: dict) -> None:
    metin = " ".join(str(s).split())
    for sorun in sentence_problems(metin):
        hatalar.append(f"{nerede}: {sorun}")
    if not metin:
        return
    onceki = gorulen.get(metin.lower())
    if onceki and onceki != nerede:
        hatalar.append(f"{nerede}: aynı cümle {onceki} içinde de var")
    gorulen.setdefault(metin.lower(), nerede)


# ---------------------------------------------------------------- route görevi
def route_records(seeds: dict, ids: list, dev_per_lang: int = 1) -> list:
    """Tohum cümleleri ``route`` eğitim kaydına çevirir.

    Bölme deterministiktir ve araç başına yapılır: her dilin **son** ``dev_per_lang`` cümlesi geliştirme
    kümesine gider. Böylece her araç iki kümede de bulunur; rastgele bölme küçük sette bir aracı tamamen
    geliştirme tarafına atıp eğitimden düşürebilirdi. Kapsam dışı cümleler kendi grubu olarak aynı kuyruk
    kuralından geçer; **sınır vakaları geçmez**, onların tamamı eğitim tarafındadır (aşağıda gerekçesi).
    """
    sp = system_prompt(ids)
    out = []
    for tid, entry in sorted((seeds.get("tools") or {}).items()):
        isaretler = entry.get("sinir_isaretleri") or {}
        for lang in LANGS:
            isaret = {" ".join(str(k).split()): str(v or "").strip()
                      for k, v in (isaretler.get(lang) or {}).items()}
            cumleler = [" ".join(str(s).split()) for s in (entry.get(lang) or [])]
            sinir = len(cumleler) - dev_per_lang if dev_per_lang else len(cumleler)
            for i, s in enumerate(cumleler):
                meta = {"girdiler": list(entry.get("girdiler") or []),
                        "karistirilabilir": list(entry.get("karistirilabilir") or [])}
                if s in isaret:                      # etiketi doğru ama başka araca kayabilen cümle
                    meta.update(sinir="isaret", ikinci_aday=isaret[s])
                out.append(_record(sp, s, tid, lang, "train" if i < sinir else "dev", meta))
    dis = seeds.get("kapsam_disi") or {}
    for lang in LANGS:
        cumleler = [" ".join(str(s).split()) for s in (dis.get(lang) or [])]
        sinir = len(cumleler) - dev_per_lang if dev_per_lang else len(cumleler)
        for i, s in enumerate(cumleler):
            out.append(_record(sp, s, NO_TOOL, lang, "train" if i < sinir else "dev", {}))

    # Karar almış sınır vakaları. Hedefi boş olanlar bilerek atlanır: validate() onları "karar bekliyor"
    # diye raporlar ve böyle bir vaka eğitim verisine hiç girmez. Bu grup **bölünmez**: İbrahim'in verdiği her
    # karar eğitim tarafında en az bir kez görünmek zorunda (aksi hâlde karar ölçülür ama öğretilmez). Ölçüm,
    # çeşitleme üreticisi geldiğinde aynı vakanın farklı söylenişiyle yapılacak.
    kararlilar = [c for c in (seeds.get("sinir_vakalar") or []) if str(c.get("hedef") or "").strip()]
    for lang in LANGS:
        for case in kararlilar:
            cumle = " ".join(str(case.get(f"cumle_{lang}", "")).split())
            if not cumle:
                continue
            out.append(_record(sp, cumle, str(case["hedef"]).strip(), lang, "train",
                               {"sinir": "vaka", "ikinci_aday": str(case.get("ikinci_aday") or "").strip(),
                                "karar": str(case.get("karar") or "").strip()}))
    for i, r in enumerate(out, 1):
        r["id"] = f"rt{i:03d}"
    return out


def _record(sp: str, cumle: str, hedef: str, lang: str, split: str, meta: dict) -> dict:
    meta = dict(meta, tool=hedef, kaynak="tohum-cumleler.json")
    return {"task": "route", "id": "", "lang": lang, "split": split,
            "messages": [{"role": "system", "content": sp}, {"role": "user", "content": cumle}],
            "target": hedef, "meta": meta}


# ---------------------------------------------------------------- rows görevi (biçim)
# Gerçek bir karttan alınmıştır: native.primer, iki uyumlu primer (validation/ai_eval/questions.json
# "clean_pair"), kart kimliği ev-91d3cda3d10f661c7206, 1 Oca 2027 koşusu. Satır metinleri kartın kendisinden
# birebir kopyadır; hedef kimlikler kuralın seçtiği satırlardır (why.select_by_rule, "neden").
ROWS_ORNEK = {
    "task": "rows",
    "id": "rw001",
    "lang": "tr",
    "split": "train",
    "messages": [
        {"role": "system", "content": "<engine/localbench/ai/why.py: SYSTEM_PROMPT>"},
        {"role": "user", "content": "KANIT KARTI (kimlik ev-91d3cda3d10f661c7206)\n"
                                    "Araç: native.primer — LocalBench native\n\n"
                                    "[R1] tm_c = 54.32 °C — ornek_fwd (20 nt, forward)\n"
                                    "[R2] gc_percent = 55.0 percent — ornek_fwd (20 nt, forward)\n"
                                    "[R3] tm_c = 54.38 °C — ornek_rev (20 nt, reverse)\n"
                                    "[R4] gc_percent = 55.0 percent — ornek_rev (20 nt, reverse)\n"
                                    "[R5] pair_tm_diff_c = 0.07 °C — forward vs reverse primer Tm difference\n"
                                    "[R6] pair_within_tm_diff = evet — limit 5.0 °C (advisory)\n"
                                    "[P4] na_mm = 50.0\n"
                                    "[L1] Tm is a two-state nearest-neighbour estimate for a perfect duplex …\n"
                                    "[V1] doğrulama durumu = cross-checked; bu çalışmada 3 bağımsız kontrol "
                                    "çalıştı, 3 tanesi uyumlu; ikinci uygulama: Biopython\n"
                                    "\nSORU: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları "
                                    "seç.\nCEVAP:"},
    ],
    "target": "R1, R2, R3, R4, R5, R6",
    "meta": {"card": "clean_pair", "tool": "native.primer", "question": "neden",
             "beklenen_kimlikler": ["R1", "R2", "R3", "R4", "R5", "R6"],
             "kaynak": "why.select_by_rule (kural kolu) — üretim anında gerçek karttan"},
}


def rows_records(*_args, **_kwargs) -> list:
    """Henüz üretmez: her kayıt gerçek bir kanıt kartı, o da gerçek bir iş ister (bkz. modül başlığı)."""
    raise NotImplementedError(
        "rows görevi bu sürümde üretilmiyor: kayıtlar gerçek kanıt kartından çıkar (server.JOBS + "
        "job_evidence, tools/run_ai_eval.py'deki yol). Biçim ROWS_ORNEK içinde; üretim, tohum seti "
        "onaylandıktan sonra eklenecek. Uydurma kart yazılmaz.")


# ---------------------------------------------------------------- yazma / rapor
def write_jsonl(records: list, out: pathlib.Path, taslak: bool) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        if taslak:
            f.write(json.dumps({"_damga": "TASLAK — tohum seti onaylanmadan üretildi (--taslak)"},
                               ensure_ascii=False) + "\n")
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def record_problems(records: list, bilinen: set) -> list:
    """Üretilmiş kayıtların son denetimi: ``validate()`` tohum **setini** okur, bu ise çıkan **kayıtları**.

    Varyant tohumunun ``meta.ikinci_aday`` alanını devralır, ama o alan yalnız tohum cümlesi üzerinde
    doğrulanmıştı (Denetçi'nin küçük bulgusu, 2 Oca 2027): parametre ekseni bir gün sınır çiftine dokunan bir
    değeri değiştirirse sessizce yanlış ikinci aday taşınabilirdi. Kontrol artık her kayıtta koşuyor.
    """
    hatalar = []
    for r in records:
        if r["target"] != NO_TOOL and r["target"] not in bilinen:
            hatalar.append(f"{r['id']}: tanınmayan hedef: {r['target']}")
        ikinci = str(r["meta"].get("ikinci_aday") or "").strip()
        if ikinci and ikinci != NO_TOOL:
            if ikinci not in bilinen:
                hatalar.append(f"{r['id']}: tanınmayan ikinci aday: {ikinci}")
            if ikinci == r["target"]:
                hatalar.append(f"{r['id']}: ikinci aday hedefin aynısı: {ikinci}")
        for sorun in sentence_problems(r["messages"][1]["content"]):
            hatalar.append(f"{r['id']}: {sorun}")
    return hatalar


def summary(records: list, rapor: dict, eksik: list = None) -> str:
    araclar = sorted({r["meta"]["tool"] for r in records})
    satir = [f"kayıt: {len(records)}  araç/etiket: {len(araclar)}"]
    varyant = [r for r in records if r["meta"].get("kaynak") == "cesitleme"]
    if varyant:
        sayim = router_variants.axis_counts(varyant)
        satir.append(f"  tohum: {len(records) - len(varyant)}  varyant: {len(varyant)} ("
                     + ", ".join(f"{k}={v}" for k, v in sayim.items()) + ")")
    for split in ("train", "dev"):
        parca = [r for r in records if r["split"] == split]
        diller = {lang: sum(1 for r in parca if r["lang"] == lang) for lang in LANGS}
        satir.append(f"  {split}: {len(parca)} (" + ", ".join(f"{k}={v}" for k, v in diller.items()) + ")")
    for tur, baslik in (("vaka", "sınır vakası (karar alınmış, tamamı eğitimde)"),
                        ("isaret", "sınır işaretli tohum cümlesi (etiket doğru, kayma riski notlu)")):
        sinir = [r for r in records if r["meta"].get("sinir") == tur]
        if not sinir:
            continue
        satir.append(f"  {baslik}: {len(sinir)}")
        for r in sinir:
            ikinci = r["meta"].get("ikinci_aday") or "-"
            satir.append(f"    {r['lang']}/{r['split']}: {r['messages'][1]['content']} -> {r['target']}"
                         f" (ikinci aday: {ikinci})")
    for k, baslik in (("hatalar", "HATA"), ("uyarilar", "uyarı")):
        for m in rapor[k]:
            satir.append(f"  {baslik}: {m}")
    for c in rapor["karar_bekleyen"]:
        satir.append(f"  karar bekliyor: {c['cumle']} -> {' | '.join(c['aday'])}")
    for e in eksik or []:                 # bütçesi dolmayan tohumlar: saklanmaz, sayılır ve ilki gösterilir
        satir.append(f"  varyant bütçesi dolmadı: {e}")
    return "\n".join(satir)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Yönlendirici ince ayar veri seti (iskelet)")
    p.add_argument("--seeds", type=pathlib.Path, default=SEEDS)
    p.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT)
    p.add_argument("--task", choices=("route", "rows"), default="route")
    p.add_argument("--dev-per-lang", type=int, default=1, help="her araçta dil başına geliştirme cümlesi")
    p.add_argument("--cesitle", action="store_true",
                   help="tohumlardan deterministik varyant üret (yalnız eğitim kümesi)")
    p.add_argument("--varyant", type=int, default=1, help="tohum başına varyant sayısı (--cesitle ile)")
    p.add_argument("--varyant-arac-yok", type=int, default=NO_TOOL_VARIANT_BUDGET,
                   help="'ARAÇ YOK' tohumu başına varyant: 50 tohum x 2 ile katman ~150 hedefine oturur")
    p.add_argument("--check", action="store_true", help="yalnız denetle, dosya yazma")
    p.add_argument("--ornek", action="store_true", help="iki görevin kayıt biçimini yazdır, dosya yazma")
    p.add_argument("--taslak", action="store_true", help="tohum seti TASLAK iken de yaz (damga düşer)")
    a = p.parse_args(argv)

    ids = tool_ids()
    if a.task == "rows" and not a.ornek:
        print(rows_records.__doc__ or "", file=sys.stderr)
        try:
            rows_records()
        except NotImplementedError as e:
            print(f"rows: {e}", file=sys.stderr)
        return 2

    seeds = load_seeds(a.seeds)
    rapor = validate(seeds, ids)
    records = route_records(seeds, ids, dev_per_lang=a.dev_per_lang)

    eksik = []
    if a.cesitle:
        varyantlar, eksik = router_variants.expand(
            records, problems=sentence_problems, per_seed=a.varyant,
            per_label={NO_TOOL: a.varyant_arac_yok})
        records = records + varyantlar                # varyant kimliği tohumunkinden türer: rt007v1
        if len(eksik) > 5:                            # liste uzarsa ilk beşi göster, kalanını say
            eksik = eksik[:5] + [f"… ve {len(eksik) - 5} tohum daha"]

    if a.ornek:
        print(json.dumps(records[0], ensure_ascii=False, indent=1))
        ornek_sinir = next((r for r in records if r["meta"].get("sinir")), None)
        if ornek_sinir is not None:
            print(json.dumps(ornek_sinir, ensure_ascii=False, indent=1))
        print(json.dumps(ROWS_ORNEK, ensure_ascii=False, indent=1))
        return 0

    rapor["hatalar"] = rapor["hatalar"] + record_problems(records, ids)
    print(summary(records, rapor, eksik))
    if rapor["hatalar"]:
        print("\nHatalı set: dosya yazılmadı.", file=sys.stderr)
        return 2
    if a.check:
        return 0

    taslak = str(seeds.get("durum", "")).strip().upper().startswith("TASLAK")
    if taslak and not a.taslak:
        print("\nTohum seti TASLAK: veri yazılmadı. Onaydan sonra 'durum' alanını güncelle ya da bilerek "
              "üretmek için --taslak ver.", file=sys.stderr)
        return 2
    write_jsonl(records, a.out, taslak)
    try:                                              # depo dışına yazmak da geçerli (test, geçici dizin)
        nerede = a.out.resolve().relative_to(ROOT)
    except ValueError:
        nerede = a.out.resolve()
    print(f"\nyazıldı: {nerede}" + (" (TASLAK damgalı)" if taslak else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
