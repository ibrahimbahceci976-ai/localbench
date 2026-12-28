# ADR-004: Accession Kayıt Masası — Canlı Getirme Yok, Yalnız Biçim Denetimi + Plan Metni

- **Durum:** Kabul (uygulandı, 25 Aralık 2026)
- **Tarih:** 2026-12-25
- **Paket:** P1-8 "Accession ile kayıt çekme"
- **Etkilenen modüller:** `engine/localbench/native/accession.py`, `engine/localbench/native/registry.py`,
  `engine/localbench/native/examples_data.py`, `engine/localbench/crosscheck.py`, `engine/localbench/evidence.py`,
  `applications/web/server.py`, `applications/web/static/accession.js`, `app.js`, `app.css`,
  `index.html`, `inventory.js`, `tools/make_accession_fixtures.py`, `tools/make_accession_golden.py`,
  `references/golden/native/accession_records.json`, `tests/test_native_accession.py`,
  `tests/test_accession_panel.py`

## Bağlam

İstenen özellik "accession numarası yaz, kaydı getir" idi: SnapGene ve Benchling'in NCBI/UniProt
indirme kutusu. Bu, LocalBench'in iki sabit kuralıyla doğrudan çatışıyor:

1. **Dizi verisi makineden çıkmaz.** LocalBench tamamen çevrimdışıdır; hiçbir araç dış ağ çağrısı yapmaz.
   Bir accession numarası da veridir: hangi geni araştırdığınızı anlatır. "Yalnız kimlik gidiyor, dizi
   gitmiyor" savunulabilir bir sınır değil.
2. **NCBI E-utilities kullanım politikası kimlik ister.** Program yoluyla erişim `tool=` ve `email=`
   parametrelerini bekler (NCBI 2024, Entrez Programming Utilities Help). Bu, kullanıcının e-posta
   adresini her istekte dışarıya yazmak demektir. LocalBench'in kişisel veri sınırı buna izin vermiyor.
   Parametreleri boş bırakmak da politikayı ihlal eder; yani "sessizce indirme" seçeneği yok.

Üçüncü bir teknik gerçek: canlı indirme **tekrarlanabilir değildir**. Aynı accession yarın farklı bir
sürüm döndürebilir; sonuç zarfı aynı girdiyle aynı çıktıyı vermez. Bu, projenin kanıt zinciri
(`localbench.evidence`, golden dosyaları, çapraz denetim) iddiasını kökünden bozar.

## Karar

Araç ağa çıkmaz. `native.accession` üç iş yapar:

1. **Biçim denetimi.** Yayımlanmış kimlik kurallarına göre sınıflandırma — RefSeq (nükleotid/protein),
   INSDC (GenBank/ENA/DDBJ ortak uzayı), UniProtKB accession ve giriş adı, PDB ve genişletilmiş `pdb_`
   kimliği. Sekiz desen, yalnız motorda; tarayıcıda tek bir *aday önerme* kalıbı var (`AC_TOKEN`),
   hüküm vermez. Belirsiz kimlikler (örn. `P04637` hem UniProt hem INSDC protein kuralına uyar)
   belirsiz olarak işaretlenir, tek bir veri tabanına zorlanmaz.
2. **Plan metni.** Her aday için resmî indirme adresi, `curl` komutu, dosya adı ve sağlayıcının kullanım
   politikası **metin olarak** üretilir. Panel bu adresi hem düz metin hem `rel="noopener noreferrer"`
   bağlantı olarak basar. İsteği yapan, tıklayan kullanıcıdır; LocalBench değil.
3. **Kullanıcının kendi indirdiği kaydın denetimi.** Kullanıcı dosyayı kendi tarayıcısıyla indirip
   panele bırakır. Araç dosyayı ayrıştırır (GenBank, FASTA, UniProt düz dosyası, PDB/mmCIF başlığı),
   accession'ı istekle karşılaştırır, sürüm uyuşmazlığını bildirir, dosyanın **kendi iddialarını**
   yeniden hesaplar (UniProt `SQ` satırındaki CRC64, `LOCUS` uzunluğu) ve köken bloğu (SHA-256, bayt
   sayısı, kayıt başına dizi özeti) yazar.

### Sınırlar (bilerek)

50 accession, kimlik başına 40 karakter, 8.000.000 karakter kayıt metni, 200 kayıt, kayıt başına
2.000.000 nt/aa. Bunlar motorda sabit, panelde aynı sayılarla kopya, testte eşitlikleri doğrulanıyor.

### Kullanıcıya açıkça söylenenler

`AC_LIMITS` (panelde) ve `evidence.NATIVE_LIMITATIONS["native.accession"]` (kanıt kartında) yedi madde
taşır, en önemlisi: **biçim geçerliliği, kaydın var olduğunu göstermez.** `NM_999999.1` kuralına uyar
ama NCBI'da yoktur. Araç "bu kimlik gerçek" demez, "bu kimlik yazım kurallarına uyuyor" der.

## Değerlendirilen alternatifler

| Seçenek | Neden reddedildi |
| --- | --- |
| E-utilities ile canlı getirme (`tool=`/`email=` dolu) | Kullanıcının e-postasını her istekte dışarıya yazar; çevrimdışı kuralını kırar |
| E-utilities, parametreler boş | NCBI politikasını ihlal eder; engellenme riski; yine ağ çağrısı |
| Yerel NCBI aynası (BLAST veri tabanları gibi) | RefSeq tam aynası yüzlerce GB; taşınabilir pakete sığmaz, bitirme kapsamı dışı |
| Tarayıcıdan `fetch` (sunucu değil, istemci indirsin) | Aynı veri yine dışarı gider; CSP `connect-src 'self'` zaten engelliyor; sınırı kılıf değiştirerek aşmak olurdu |
| Hiç yapmamak | Kullanıcı yine de dosyayı elle indirip açıyor; kimlik yazım hatası ve sürüm karışıklığı en sık klonlama hatalarından. Denetim kısmı gerçek değer üretiyor |

## Sonuçlar

**Olumlu:** Çevrimdışı ve kişisel veri sınırları bozulmadı. Sonuç tekrarlanabilir: zarfta zaman damgası
yok, iki koşu birebir aynı (test edildi). Kanıt zinciri Biopython oracle'ıyla kuruldu
(`references/golden/native/accession_records.json`: 25 kimlik, 3 kayıt kümesi, 5 kayıt, 0 uyuşmazlık),
CRC64 `Bio.SeqUtils.CheckSum.crc64` ile birebir. Çapraz denetim `crosscheck.accession` iki kontrol
çalıştırıyor (`record_fields`, `record_crc64`), kanıt kartı `cross-checked` durumuna geçiyor.

**Olumsuz:** Kullanıcı iki adım atıyor — indir, sonra bırak. Rakip yazılımlarda bu tek tık. Panel bunu
gizlemiyor, planın başında "hiçbir şey indirilmedi" yazıyor.

**Değişirse:** Dış ağ kuralı bir gün gevşerse, `plan_for`/`fetch_plans` zaten tam URL'yi üretiyor;
getirme katmanı bunun üzerine eklenir, ayrıştırma ve denetim kodu aynen kalır. O karar bu ADR'yi
günceller, kendiliğinden gelmez.

## Doğrulama

- `tests/test_native_accession.py` — 34 test. Ağsızlık iki yoldan: kaynak taraması
  (`urlopen|urlretrieve|create_connection|getaddrinfo|Session|HTTPSConnection` yok) ve koşu sırasında
  `socket.socket` mayını. Ayrıca dondurulmuş 25 kimlik sınıflandırması, kayıt kümelerinin
  Biopython'suz yeniden oynatılması, bozuk CRC64, sürüm uyuşmazlığı (katı/gevşek), determinizm.
- `tests/test_accession_panel.py` — 22 test. Panel kaynağında hiç `http(s)://` yok; her `fetch`
  yerel bir `/api/` ucu; tarayıcıda accession deseni yok; motor sabitleri birebir kopya; XSS kaçışı;
  `localStorage`'a yalnız üç tercih (accession listesi ve kayıt metni asla); çift gönderim kilidi;
  canlı sunucuda uçtan uca koşu (201 → `done` → `cross-checked`).
- Tam paket: `pytest -q` → **1308 passed in 219.76s** (25 Aralık 2026).
