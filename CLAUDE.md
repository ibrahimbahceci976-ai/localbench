# REA-Lab — Ajan Talimatları

## Proje özeti
Yerel çalışan, CPU-only protein biyoinformatiği platformu (bitirme projesi). EMBOSS 6.6.0 referans arka uçtur
(pepstats, iep, pepinfo, needle, water). Python (yalnızca standart kütüphane; geliştirme: pytest).
- `engine/rea`: işler (`jobs.py`), arka uç (`backends/emboss.py`), kayıt defteri (`registry/`), araştırma (`research/`), CLI (`cli.py`)
- `applications/web`: web sunucusu (Rehberli + Uzman, tek API), yalnızca 127.0.0.1
- `references/golden`: doğrulama için golden çıktılar; `validation/`: karşılaştırma/benchmark

## Komutlar
- Kurulum: `python -m venv .venv` ; `.venv\Scripts\python.exe -m pip install pytest`
- Test: `.venv\Scripts\python.exe -m pytest` (65 test geçmeli)
- Çalıştır: `.venv\Scripts\python.exe applications/web/server.py` → http://127.0.0.1:8770
- CLI: `PYTHONPATH=engine`, sonra `python -m rea.cli status`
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
