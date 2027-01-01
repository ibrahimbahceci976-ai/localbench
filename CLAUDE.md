# LocalBench — Ajan Talimatları

## Proje özeti
Yerel çalışan, CPU-only protein biyoinformatiği platformu (bitirme projesi). EMBOSS 6.6.0 referans arka uçtur
(pepstats, iep, pepinfo, needle, water). Python (yalnızca standart kütüphane; geliştirme: pytest).
- `engine/localbench`: işler (`jobs.py`), arka uç (`backends/emboss.py`), kayıt defteri (`registry/`), araştırma (`research/`), CLI (`cli.py`)
- `engine/localbench`: dosya okuma + alan raporu (`formats.py`), yapı meta verisi (`structure.py`), kanıt kaydı (`evidence.py`, `schemas/`), ikinci referans (`crosscheck.py`), proje (`project.py`), OpenCloning (`adapters/opencloning.py`)
- `applications/web`: web sunucusu (Rehberli + Uzman, tek API), yalnızca 127.0.0.1
- `engine/localbench/ai`: yerel dil modeli katmanı — OpenAI-uyumlu bağlayıcı (`connector.py`, yalnız loopback) ve
  kanıt kilitli "Neden?" açıklayıcısı (`why.py`). Model kaynak değil, kanıt kartının okuyucusudur.
- `references/golden`: doğrulama için golden çıktılar; `validation/`: karşılaştırma/benchmark

## Komutlar
- Kurulum: `python -m venv .venv` ; `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` (pytest + isteğe bağlı Biopython 1.85)
- Mol* (isteğe bağlı yapı görüntüleyici, git-ignore): `.venv\Scripts\python.exe tools/fetch_molstar.py`
- İsteğe bağlı DNA/klonlama kütüphaneleri (pydna, primer3-py, DNA Chisel, DNA Features Viewer, bcbio-gff): `.venv\Scripts\python.exe -m pip install -r requirements-lib.txt`; harita görüntüleyici SeqViz: `.venv\Scripts\python.exe tools/fetch_seqviz.py`. SeqViz kendiliğinden Google Fonts/NCBI'ye çıkabilir: yalnızca `labkit.js` `drawSeqMap` ile açılır (`Viewer`'ı doğrudan çağırma); sunucu CSP'si ikinci duvardır. Tam düzenleyici Open Vector Editor: `tools/fetch_ove.py` (yalnızca `drawSeqEditor`). OpenCloning backend ayrı ortamda: `requirements-opencloning.txt` (`.venv-oc`, Python 3.13; Windows'ta `edlib` önce `tools/build_edlib_windows.py` ile derlenir; `PYTHONUTF8=1`). pLannotate (GPL-3.0) ayrı ortamda: `python tools/setup_plannotate.py` kurar (`toolchains/plannotate`, ~1,3 GB), `toolchains\plannotate\venv\Scripts\python.exe tools/plannotate_win.py GİRDİ.fa ÇIKTI_KLASÖRÜ` çalıştırır. Çalışma kanıtı: `tests/test_third_party_libs.py`; lisanslar: `THIRD_PARTY_NOTICES.md` (primer3-py GPL-2.0+: dağıtımdan önce karar gerekir)
- Test: `.venv\Scripts\python.exe -m pytest` (2026-12-28: **1378 test, hepsi geçer, 0 atlandı**, 233–422 sn (yüke göre değişir). Bu makinede `.venv-oc` ve `toolchains/plannotate` kurulu olduğu için OpenCloning/pLannotate testleri de koşuyor; kurulu olmayan bir makinede kendiliğinden atlanırlar ve sayı düşer)
- CI: `.github/workflows/testler.yml` — her PR'da iki iş: EMBOSS'suz (hızlı, EMBOSS testleri atlanır) ve EMBOSS 6.6.0 resmî kaynaktan derlenerek (golden karşılaştırmaları burada koşar). OpenCloning/pLannotate testleri CI'da atlanır.
- Tam taşınabilir paket (her bileşen dahil, hedef makinede kurulum gerekmez): `.venv\Scripts\python.exe tools/build_full_portable.py` → `exports/LocalBench_tasinabilir_tam.zip`; paketteki `Bilesen-Kontrol.bat` = `tools/portable_check.py` (her bileşeni çalıştırıp bağımsız beklentiyle karşılaştırır)
- Yerel araçlar (`engine/localbench/native`, standart kütüphane): `native.superpose` (PyMOL 3.1.0 oracle), `native.conservation` (Jalview 2.11.5.3 oracle); golden: `references/golden/native`, rapor: `reports/NATIVE_TOOLS.md`. Golden dosyalar sessizce yeniden üretilmez. Arayüz: `applications/web/static/nativetools.js`; Başlangıç'taki "yapı ve hizalama araçları" kısayollarından açılır (açık belgeye bakmaz, kendi dosyalarını alır).
- Yerel dil modeli katmanı (isteğe bağlı, `config/ai.json`): Ollama kurulur, `ollama pull qwen2.5:3b-instruct-q4_K_M` ile profil modeli indirilir (`OLLAMA_MODELS` ile model dizini taşınabilir); **`OLLAMA_NO_CLOUD=1`** ayarlanır (Ollama'nın `-cloud` etiketleri yerel API üzerinden istenir ama makine dışında, hesaba karşı cevaplanır; bağlayıcı bu adları zaten reddeder, bu değişken ikinci duvardır). Durum: `GET /api/ai/status`. Eval: `.venv\Scripts\python.exe tools/run_ai_eval.py` → `validation/ai_eval/results.json` + `REPORT.md` (model yoksa uydurmadan exit 2). Katman yalnızca loopback'e çıkar, yönlendirme izlemez, `Authorization` başlığı göndermez ve ortam değişkeni okumaz; bunlar `tests/test_ai_connector.py` ile sınanır. Model cümle yazmaz, yalnız kanıt satırı kimliği seçer; ekrana çıkan satırları `why.compose` karttan birebir kopyalar.
- Çalıştır: `.venv\Scripts\python.exe applications/web/server.py` → http://127.0.0.1:8770
- CLI: `PYTHONPATH=engine`, sonra `python -m localbench.cli status`
- EMBOSS ikilileri repoda yok; derleme: `tools/msys.ps1 "bash tools/build_emboss.sh"`

## Kurallar
- `main`'e doğrudan yazılmaz. Gece işleri `gece/<tarih>-<konu>` dalında yapılır.
- Küçük ve geri alınabilir değişiklikler; her değişiklikte testler çalıştırılır.
- Gizli anahtar asla commit edilmez (`ABLITERATION_API_KEY` yalnızca ortam değişkeni). `.env*` ignore'dadır.
- PR açılır, merge edilmez.
- `paid_calls_enabled` değiştirilmez; ücretli API çağrısı yapılmaz.
- `baselines/` write-once/read-only'dir; dokunma.
- 100 MB üstü dosya veya araç zinciri/derleme çıktısı commit edilmez.

## Alan kuralları
Biyolojik hesaplar (Tm, GC, pI, restriksiyon bölgeleri, hizalama skorları vb.) değiştirilirse EMBOSS referans
çıktısı (golden) ile karşılaştırma notu PR açıklamasına eklenir; golden dosyalar sessizce yeniden üretilmez.
