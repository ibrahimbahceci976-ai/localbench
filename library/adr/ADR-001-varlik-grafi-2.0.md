# ADR-001: Kanonik Varlık Grafı (`localbench.project` 2.0)

- **Durum:** Öneri (Uygulama öncesi onay / Faz 1.1)
- **Tarih:** 2026-12-22
- **Etkilenen modüller:** `engine/localbench/project.py`, `engine/localbench/schemas/project-1.0.schema.json` → `project-2.0.schema.json`, `engine/localbench/adapters/opencloning.py`, `applications/web/server.py`

## Bağlam
Mevcut `localbench.project` 1.0 (`engine/localbench/project.py`) `dna`, `rna`, `protein`, `structure` varlıklarını, `evidence` listesini ve 5 ilişki türünü (`derived_from`, `translated_from`, `chain_of`, `analysed_by`, `aligned_with`) destekliyor. Kurulu DNA/klonlama motorları (SeqViz, OVE, OpenCloning 3.0, pydna, primer3-py, `.ab1` Sanger, pLannotate) ve yerel AI eklendiğinde primer çiftleri, kromatogram izleri, çoklu hizalamalar, klonlama adımları ve model tahminlerinin aynı proje grafında kayıpsız taşınması gerekiyor.

## Karar (Öneri)
1. **Geriye dönük uyumlu şema genişletmesi (`localbench.project` 2.0.0):**
   - Yeni varlık türleri (`KINDS`): `dna`, `rna`, `protein`, `structure`, **`primer`**, **`alignment`**, **`trace_ab1`**, **`cloning_step`**, **`model_prediction`**.
   - Her varlıkta sabit içerik özeti (`content_sha256`) tutulur; türetilmiş bağlantılarda (`links`) kaynak `content_sha256` saklanır.
   - Yeni ilişki türleri (`RELATIONS`): mevcut 5 ilişkiye ek olarak `amplifies`, `digests`, `ligates_into`, `annotates`, `validates_trace`, `predicts_for`, `maps_structure_to`.
2. **Güncellik (Staleness) Denetimi:**
   - Bir üst varlığın `content_sha256` değeri değişirse, ona `derived_from` veya `translated_from` ile bağlı alt varlıklar sessizce silinmez; yalnız `stale: true` bayrağıyla işaretlenir.
3. **1.0 → 2.0 Göç ve Kayıp Raporu:**
   - `project.load()` 1.0 dosyalarını bellek içinde kayıpsız 2.0'a yükseltir (`load(dump(p)) == p` kuralı korunur).
   - `adapters/opencloning.py` dışa aktarımda OpenCloning 2.0.1 şemasında karşılığı olmayan yeni türleri (`structure`, `model_prediction`, `evidence`) açık kayıp raporunda listeler.

## Küçük Uygulama Dilimleri
- **Dilim 1A:** `project.py` şema 2.0 + 1.0→2.0 otomatik göç + gidiş-dönüş testleri (mevcut 1.0 testleri kırılmaz).
- **Dilim 1B:** `DNA → ORF → Protein` tek tık türetme yardımcı işlevi + `staleness` testi.