# LocalBench — Proje Genel Bakışı

_Bitirme projesi · son güncelleme 2026-12-25 · bu belge Türkçe özet belgesidir; ayrıntılı teknik kayıtlar
`FINAL_REPORT.md`, `PROJECT_STATUS.md` ve `reports/` altındadır. Depodan ölçülen güncel sayılar:
`reports/poster/dogruluk-tablosu.md`._

## 1. Amaç

LocalBench, protein ve nükleotit dizileri için **yerel çalışan, doğrulanabilir bir biyoinformatik çalışma
ortamıdır**. Temel soru şudur: yerleşik bilimsel yazılımların (EMBOSS, Primer3) sonuçlarını, kullanıcının
güvenebileceği ve tekrar üretebileceği biçimde, sade bir arayüzle sunabilir miyiz?

Projenin hedefleri:

1. Kabul görmüş referans yazılımları **kaynağından derleyip** değiştirmeden çalıştırmak.
2. Her sonucu **altın referans (golden) çıktılarla** otomatik olarak karşılaştırmak.
3. Girdi hatalarını (yanlış alfabe, boş dizi, DNA/protein karışıklığı) hesaplamadan **önce** yakalamak.
4. Aynı yapılandırmanın her zaman aynı çıktıyı vermesini (bayt düzeyinde) sağlamak.
5. Bütün bunları internet bağlantısı, bulut servisi veya ücretli API gerektirmeden yapmak.

## 2. Gelişim süreci (kronolojik)

| Aşama | Ne yapıldı | Kanıt |
|---|---|---|
| 1. SequenceLab | Yapay zekâ (Abliteration API) ile Primer3'ten türetilen Python primer tasarım kodu bağımsız olarak çalıştırıldı, kaynaktan derlenen Primer3 2.6.1 ile karşılaştırıldı; 15 kod hatası ve 7 test hatası belgelendi ve düzeltildi | `../sequencelab-validation/reports/DEFECTS.md`, `COMPARISON_REPORT.md` — **ayrı, yayımlanmamış depo; bu depodan doğrulanamaz** |
| 2. LocalBench altyapısı | EMBOSS 6.6.0 resmî kaynak arşivinden (sha256 kilitli) proje içi MSYS2 ile derlendi; Windows x64 için 1 platform yaması yazıldı | `library/FINDINGS.md`, `references/emboss-patches/` |
| 3. Araç çerçevesi | ACD (EMBOSS parametre tanımı) ayrıştırıcısı, araç kaydı, iş yöneticisi, çıktı ayrıştırıcıları, belirleyici dışa aktarım | `engine/localbench/` |
| 4. Doğrulama | 23 altın referans vakası, Galaxy tools-iuc test değerleriyle çapraz kontrol, kaynak tüketimi ölçümü | `reports/EMBOSS_VALIDATION.md`, `reports/BENCHMARK.md` |
| 5. Arayüz | "Living Laboratory" arayüzü (Rehberli/Uzman mod, odak düzenleyici, araştırma kanvası), ardından görsel iyileştirme | `UI_DESIGN_REPORT.md`, `UI_REFINEMENT_REPORT.md` |
| 6. Teknik denetim | Uç durum girdileri sistematik olarak denendi; 6 bilimsel tutarsızlık düzeltildi; özel demo için dağıtım hazırlığı | `VALIDATION_REPORT.md` §5, `tests/test_input_audit.py` |
| 7. Moleküler araçlar (Aralık 2026) | EMBOSS'tan bağımsız 15 kendi aracımız yazıldı (`engine/localbench/native`): plazmit haritası, restriksiyon, ligasyon, ORF, primer tasarımı, primer QC, mutagenez, kodon optimizasyonu, PCR/Gibson/Golden Gate, Sanger izi, çoklu hizalama, korunum, yapı süperpozisyonu, yerel BLAST, accession kayıt masası | `engine/localbench/native/`, `tests/test_native_*.py` |
| 8. Kanıt zinciri ve dağıtım (bu sürüm) | Her iş için kanıt kartı (`cross-checked` / `reference-only`), her araç için bağımsız açık kaynak referans, kurulum gerektirmeyen taşınabilir paket ve depodan ölçülen poster paketi | `engine/localbench/evidence.py`, `engine/localbench/crosscheck.py`, `reports/poster/` |

Bağımsız (EMBOSS'tan bağımsız) uygulamalar için hazırlanan araştırma isteği **gönderilmedi**: ücretli API
harcaması onaylanmadı, harcama 0,00 $.

## 3. Mimari

```
Tarayıcı (applications/web/static)          Python sunucu (applications/web/server.py, yalnızca stdlib)
  index.html + app.js + app.css  ──HTTP/JSON──▶  /api/jobs  /api/tools  /api/jobs/<id>/evidence
  18 panel (plasmid.js, primer.js, …)            /api/jobs/<id>/export/<fmt>
  seqtools.js  (DNA dönüşümleri, tarayıcıda)            │
                                                        ▼
                                      engine/localbench  (uygulama motoru)
                                       ├─ registry/acd.py      ACD → ToolSpec (parametre, sınır, varsayılan)
                                       ├─ seqio.py             FASTA ayrıştırma, alfabe ve tür denetimi
                                       ├─ jobs.py              doğrulama, kaynak sınırları, iş kuyruğu
                                       ├─ native/              kendi 15 aracımız (ortak sözleşme: base.py)
                                       ├─ crosscheck.py        bağımsız motorla her işte karşılaştırma
                                       ├─ evidence.py          kanıt kartı (cross-checked / reference-only)
                                       ├─ backends/emboss.py   EMBOSS komut satırı, yalıtılmış ortam
                                       └─ parsers.py           EMBOSS metin çıktısı → yapılandırılmış veri
                                                        │
                                     ┌──────────────────┴──────────────────┐
                                     ▼                                     ▼
            EMBOSS 6.6.0 programları                   Bağımsız referanslar (yalnız yerel kurulum):
            (pepstats, iep, pepinfo, needle, water)    Biopython, pydna, primer3, BLAST+, PyMOL, Jalview
```

Tasarım kararları:

* **Tek doğruluk kaynağı:** Her bilimsel sayı EMBOSS programından gelir; arayüz yalnızca gösterir.
* **Parametreler EMBOSS'un kendi tanımından okunur:** ACD dosyaları ayrıştırılır, varsayılan ve sınırlar
  elle kopyalanmaz.
* **Belirleyicilik:** Yapılandırma özeti (`config_hash`) arayüz modunu içermez. Rehberli ve Uzman modda
  aynı ayarlar bayt bayt aynı dışa aktarımı verir.
* **Yalıtım:** Her iş kendi klasöründe çalışır; `HOME` iş klasörüne ayarlanır; dosya adı parametreleri
  yalnızca EMBOSS veri klasöründeki adlarla sınırlıdır.
* **Kaynak koruması:** Hizalama 40 milyon dinamik programlama hücresiyle sınırlıdır (~600 MB ölçüldü);
  her işin zaman aşımı vardır.

## 4. Mevcut yetenekler

| Alan | Yetenek | Hesaplayan | Durum |
|---|---|---|---|
| Protein | Molekül ağırlığı, yük, pI, A280 sönüm katsayısı, bileşim, inklüzyon cismi olasılığı | EMBOSS pepstats | Doğrulandı (6 altın vaka) |
| Protein | pH'ye karşı yük eğrisi ve izoelektrik nokta | EMBOSS iep | Doğrulandı (5 vaka) |
| Protein | Kalıntı sınıfları, pencereli hidropati (Kyte-Doolittle, OHM, Consensus) | EMBOSS pepinfo | Doğrulandı (3 vaka) |
| Protein / DNA | Global hizalama (Needleman-Wunsch) | EMBOSS needle | Doğrulandı (5 vaka) |
| Protein / DNA | Yerel hizalama (Smith-Waterman) | EMBOSS water | Doğrulandı (4 vaka) |
| DNA / RNA | Tür tanıma, ters tümleyen, çeviri (standart kod), bileşim | LocalBench `seqtools.js` (kendi kodumuz) | EMBOSS revseq/transeq ile 131/131 vaka; 8 bilinçli fark belgeli |
| DNA | Restriksiyon haritası ve sanal jel | LocalBench `native.restriction` | `Bio.Restriction` (Biopython 1.85) ile 468 dondurulmuş vaka |
| DNA | Kesim-ligasyon klonlama, Gibson, Golden Gate, in-silico PCR | LocalBench `native.ligation`, `native.assembly`, `native.pcr` | pydna 5.5.7 ile her koşuda karşılaştırılıyor |
| DNA | Primer tasarımı, primer kalite denetimi (saç tokası, dimer, qPCR), bölgeye yönelik mutagenez | LocalBench `native.primer`, `native.primerqc`, `native.mutagenesis` | Biopython `MeltingTemp.Tm_NN` ile 0,05 °C içinde; primer3 2.4.0 altın kümesi |
| DNA | ORF bulma, kodon optimizasyonu ve CAI | LocalBench `native.orf`, `native.codon` | Biopython `translate`; Sharp & Li (1987) CAI; DNA Chisel |
| DNA | Sanger izi (`.ab1`) okuma, kalite kırpma, referansla karşılaştırma | LocalBench `native.sanger` | Biopython `SeqIO` `abi` ile iki gerçek cihaz izinde birebir |
| DNA / protein | Çoklu dizi hizalaması, korunum skoru, yerel BLAST, accession kayıt denetimi | LocalBench `native.msa`, `native.conservation`, `native.blast`, `native.accession` | `PairwiseAligner`, Jalview 2.11.5.3, BLAST+, Biopython `SeqIO` |
| Protein yapısı | Süperpozisyon, RMSD, döndürme matrisi | LocalBench `native.superpose` | PyMOL open-source 3.1.0 ile 115 vaka |
| Genel | Girdi denetimi, uyarılar, kanıt kartı, belirleyici CSV/JSON/HTML/ZIP dışa aktarım, sürüm geçmişi, kanvas, envanter, protokol kütüphanesi, laboratuvar hesapları | LocalBench | Testli (1378 otomatik test) |

## 5. Özgün katkı — neyi biz geliştirdik, neyi entegre ettik

Bu ayrım bilinçli olarak açık tutulmuştur.

**Entegre edilen (bizim algoritmamız değil):**

* EMBOSS 6.6.0'ın beş programındaki tüm bilimsel algoritmalar: molekül ağırlığı, pI, hidropati,
  Needleman-Wunsch, Smith-Waterman. Bunlar Rice, Longden ve Bleasby (2000) EMBOSS paketine aittir.
  Biz yalnızca **derledik, yamaladık (Windows x64 `va_list` hatası) ve doğruladık**.
* Primer3'ün algoritmaları. SequenceLab bunların Python'a aktarılmış hâlidir. İlk sürüm bir yapay zekâ
  servisiyle üretildi; hataları bizim tarafımızdan Primer3 kaynak koduna karşı bulunup düzeltildi.

**Bizim geliştirdiklerimiz:**

1. **Uygulama motoru:** ACD ayrıştırıcısı (EMBOSS parametre tanımlarını makinece okunur araç tanımına
   çevirir), parametre doğrulama, iş yöneticisi, kaynak sınırları.
2. **Girdi doğrulama kuralları:** alfabe denetimi; DNA/protein ayrımı (%90 kuralı); iç stop kodonu ve
   belirsiz kalıntı uyarıları; pencere > dizi uzunluğu reddi; DNA–protein hizalama reddi.
3. **Çıktı ayrıştırıcıları ve belirleyici dışa aktarım** (`# Rundate:` normalleştirmesi, mod bağımsız özet).
4. **pepinfo yer tutucu düzeltmesi:** EMBOSS'un pencere sığmayan uçlara yazdığı `0.00` değerlerinin gerçek
   ölçüm gibi gösterilmesi engellendi (`VALIDATION_REPORT.md` §5.1).
5. **İstemci tarafı DNA dönüşümleri** (`seqtools.js`): ters tümleyen, IUPAC belirsizlik çözümlemeli çeviri,
   tür tanıma. EMBOSS'a karşı otomatik çapraz testle doğrulandı.
6. **Doğrulama düzeneği:** altın referans üretici, karşılaştırma toleransları, Galaxy çapraz kontrolü,
   bağımsız uygulamalar için hazır karşılaştırma aracı (`validation/compare_impl.py`).
7. **Arayüz:** Rehberli/Uzman modlar, canlı önizlemeli düzenleme, araştırma kanvası.
8. **SequenceLab hata analizi ve düzeltmeleri:** 15 kod hatası, 7 test hatası, Primer3 parite testleri.
9. **Kendi 15 moleküler aracımız** (`engine/localbench/native`): restriksiyon kesimi, ligasyon ürünü, ORF, primer
   tasarımı ve kalite denetimi, mutagenez, kodon optimizasyonu, PCR/Gibson/Golden Gate kurgusu, Sanger izi
   okuma, aşamalı çoklu hizalama, korunum skoru, yapı süperpozisyonu, yerel BLAST arayüzü ve accession kayıt
   masası. Her biri ortak bir araç sözleşmesine (`native/base.py`) uyar: parametre doğrulama, kaynak tahmini,
   yöntem cümlesi, kaynakça, sınırlar ve zorunlu doğrulama kaydı.
10. **Kanıt kartı ve çapraz denetim** (`evidence.py`, `crosscheck.py`): her iş sonucunun yanında, bağımsız
    motorun o iş için çalışıp çalışmadığını ve uyuşup uyuşmadığını söyleyen makine okunur bir kart. Çalışmadıysa
    kart bunu `executed: false` olarak yazar; sonucu uyumlu göstermez.
11. **Doğrulama altyapısının ölçülebilirliği:** 844 dondurulmuş beklenti, 1378 test ve poster paketinin
    tamamı depodan ölçülerek üretilir (`tools/make_poster_pack.py`); elle yazılmış tek bir sayı yoktur.
12. **Kurulum gerektirmeyen taşınabilir paket** (`tools/build_full_portable.py`): gömülü Python, bütün
    bilimsel kütüphaneler ve kendi kendini sınayan bileşen kontrolü; üretim sırasında kişisel veri ve lisansı
    belirsiz veri tabanı denetimi yapılır ve bulgu varsa paket üretilmez.

**Özgün katkı olarak iddia edilmeyenler:** yeni bir bilimsel algoritma, yeni bir biyolojik bulgu veya
EMBOSS'tan daha doğru bir hesap. Katkı, **güvenilir entegrasyon, doğrulama ve kullanılabilirlik**
katmanındadır.

## 6. Sınırlılıklar

* **Protein araçlarında bağımsız uygulama yok:** Beş EMBOSS protein aracı (`pepstats`, `iep`, `pepinfo`,
  `needle`, `water`) için ayrı bir uygulama yazılmadı; o sonuçlar EMBOSS'a aittir. DNA tarafındaki 15 araç
  kendi kodumuzdur ve bağımsız açık kaynak motorlara karşı ölçülür.
* **Araç kapsamı dar:** EMBOSS'un 41 protein uygulamasından 5'i entegre edildi.
* **Her işte çapraz denetim 13/15:** Restriksiyon haritası ve korunum araçlarında bağımsız motor her iş için
  yeniden çalışmaz; karşılaştırma yalnız dondurulmuş beklenti dosyasında durur ve o işlerin kanıt kartı
  `reference-only` der.
* **Ticari yazılımlarla karşılaştırma yok:** SnapGene ve Geneious ile doğruluk karşılaştırması bilinçli olarak
  kurulmadı; karşılaştırmalar yalnız açık kaynak araçlarla yapılır.
* **pLannotate dağıtılmıyor:** Plazmit otomatik etiketleme kuruldu ve 10/10 birebir doğrulandı, ama GPL-3
  dağıtım yükümlülükleri ve veri tabanı lisansı belirsizliği nedeniyle pakete konmadı (`library/adr/ADR-005`).
* **Accession araçları ağa çıkmaz:** Kayıt indirmez; biçim denetimi, indirme planı ve indirilmiş kaydın
  denetimini yapar (`library/adr/ADR-004`).
* **ACD ifadeleri kısmen değerlendiriliyor.** Bilinen eksik: iep `-report` anahtarı; diğerleri spec
  dosyalarında `unsupported` olarak listeli. pepinfo pencere sınırı bu sürümde motor tarafından uygulanıyor.
* **EMBOSS sürüm farkları:** EMBOSS 5.0 ile 6.6.0 arasında pI farkı (belgeli pKa değişikliği) ve
  0,12 Da'lık açıklanamamış MW farkı var.
* **Platform:** Referans derleme Windows'ta doğrulandı. Linux kapsayıcı derlemesi hazırlandı ama
  **henüz çalıştırılmadı** (bu makinede Docker yok).
* **SequenceLab ayrı uygulama:** Primer tasarımı LocalBench arayüzüne bağlanmadı; hairpin/dimer Tm için
  Python modeli yaklaşıktır ve varsayılan olarak kapalıdır.
* **Grafikler:** EMBOSS "data" çıktısından arayüzde çizilir; EMBOSS'un kendi PNG/PS sürücüleri derlenmedi.
* **Erişilebilirlik:** Ekran okuyucu ve gerçek dokunmatik cihaz testi yapılmadı.

## 7. Nasıl çalıştırılır

* Bu makinede: `LocalBench.bat`, ardından http://127.0.0.1:8770 adresi.
* Başka bir Windows bilgisayarda: `exports/LocalBench_tasinabilir_tam.zip` (kurulum gerekmez: Python 3.11 ve
  bütün bilimsel kütüphaneler paketin içindedir). Paketi açtıktan sonra `LocalBench.bat`; bileşen kontrolü için
  `python\python.exe -s tools\portable_check.py`.
* Özel web demosu: `deployment/DEPLOYMENT.md`.
* Testler: `.venv/Scripts/python.exe -m pytest` (1378 test, 4–7 dakika).

İlgili belgeler: `SCIENTIFIC_GUIDE.md` (araçların bilimsel temeli), `VALIDATION_REPORT.md` (doğrulama),
`examples/README.md` (hocanın deneyebileceği veri setleri).
