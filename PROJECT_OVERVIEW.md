# REA-Lab — Proje Genel Bakışı

_Bitirme projesi · son güncelleme 2026-11-29 · bu belge Türkçe özet belgesidir; ayrıntılı teknik kayıtlar
`FINAL_REPORT.md`, `PROJECT_STATUS.md` ve `reports/` altındadır._

## 1. Amaç

REA-Lab, protein ve nükleotit dizileri için **yerel çalışan, doğrulanabilir bir biyoinformatik çalışma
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
| 1. SequenceLab | Yapay zekâ (Abliteration API) ile Primer3'ten türetilen Python primer tasarım kodu bağımsız olarak çalıştırıldı, kaynaktan derlenen Primer3 2.6.1 ile karşılaştırıldı; 15 kod hatası ve 7 test hatası belgelendi ve düzeltildi | `../sequencelab-validation/reports/DEFECTS.md`, `COMPARISON_REPORT.md` |
| 2. REA-Lab altyapısı | EMBOSS 6.6.0 resmî kaynak arşivinden (sha256 kilitli) proje içi MSYS2 ile derlendi; Windows x64 için 1 platform yaması yazıldı | `library/FINDINGS.md`, `references/emboss-patches/` |
| 3. Araç çerçevesi | ACD (EMBOSS parametre tanımı) ayrıştırıcısı, araç kaydı, iş yöneticisi, çıktı ayrıştırıcıları, belirleyici dışa aktarım | `engine/rea/` |
| 4. Doğrulama | 23 altın referans vakası, Galaxy tools-iuc test değerleriyle çapraz kontrol, kaynak tüketimi ölçümü | `reports/EMBOSS_VALIDATION.md`, `reports/BENCHMARK.md` |
| 5. Arayüz | "Living Laboratory" arayüzü (Rehberli/Uzman mod, odak düzenleyici, araştırma kanvası), ardından görsel iyileştirme | `UI_DESIGN_REPORT.md`, `UI_REFINEMENT_REPORT.md` |
| 6. Teknik denetim (bu sürüm) | Uç durum girdileri sistematik olarak denendi; 6 bilimsel tutarsızlık düzeltildi; özel demo için dağıtım hazırlığı | `VALIDATION_REPORT.md` §5, `tests/test_input_audit.py` |

Bağımsız (EMBOSS'tan bağımsız) uygulamalar için hazırlanan araştırma isteği **gönderilmedi**: ücretli API
harcaması onaylanmadı, harcama 0,00 $.

## 3. Mimari

```
Tarayıcı (applications/web/static)          Python sunucu (applications/web/server.py, yalnızca stdlib)
  index.html + app.js + app.css  ──HTTP/JSON──▶  /api/jobs  /api/tools  /api/jobs/<id>/export/<fmt>
  seqtools.js  (DNA dönüşümleri, tarayıcıda)            │
                                                        ▼
                                      engine/rea  (uygulama motoru)
                                       ├─ registry/acd.py      ACD → ToolSpec (parametre, sınır, varsayılan)
                                       ├─ seqio.py             FASTA ayrıştırma, alfabe ve tür denetimi
                                       ├─ jobs.py              doğrulama, kaynak sınırları, iş kuyruğu
                                       ├─ backends/emboss.py   EMBOSS komut satırı, yalıtılmış ortam
                                       └─ parsers.py           EMBOSS metin çıktısı → yapılandırılmış veri
                                                        │
                                                        ▼
                                  EMBOSS 6.6.0 programları (pepstats, iep, pepinfo, needle, water)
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
| DNA / RNA | Tür tanıma, ters tümleyen, çeviri (standart kod), bileşim | REA-Lab `seqtools.js` (kendi kodumuz) | EMBOSS revseq/transeq ile 131/131 vaka; 8 bilinçli fark belgeli |
| DNA | Primer tasarımı (Tm, öz-tamamlayıcılık, çift seçimi) | SequenceLab (ayrı uygulama) | Primer3 2.6.1 ile birebir (hairpin/dimer Python modeli hariç) |
| Genel | Girdi denetimi, uyarılar, belirleyici CSV/JSON/HTML/ZIP dışa aktarım, sürüm geçmişi, kanvas | REA-Lab | Testli (65 otomatik test) |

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

**Özgün katkı olarak iddia edilmeyenler:** yeni bir bilimsel algoritma, yeni bir biyolojik bulgu veya
EMBOSS'tan daha doğru bir hesap. Katkı, **güvenilir entegrasyon, doğrulama ve kullanılabilirlik**
katmanındadır.

## 6. Sınırlılıklar

* **Bağımsız uygulama yok:** Beş protein aracı için EMBOSS'tan bağımsız bir uygulama yazılmadı. Tüm
  protein sonuçları EMBOSS'a aittir.
* **Araç kapsamı dar:** EMBOSS'un 41 protein uygulamasından 5'i entegre edildi.
* **ACD ifadeleri kısmen değerlendiriliyor.** Bilinen eksik: iep `-report` anahtarı; diğerleri spec
  dosyalarında `unsupported` olarak listeli. pepinfo pencere sınırı bu sürümde motor tarafından uygulanıyor.
* **EMBOSS sürüm farkları:** EMBOSS 5.0 ile 6.6.0 arasında pI farkı (belgeli pKa değişikliği) ve
  0,12 Da'lık açıklanamamış MW farkı var.
* **Platform:** Referans derleme Windows'ta doğrulandı. Linux kapsayıcı derlemesi hazırlandı ama
  **henüz çalıştırılmadı** (bu makinede Docker yok).
* **SequenceLab ayrı uygulama:** Primer tasarımı REA-Lab arayüzüne bağlanmadı; hairpin/dimer Tm için
  Python modeli yaklaşıktır ve varsayılan olarak kapalıdır.
* **Grafikler:** EMBOSS "data" çıktısından arayüzde çizilir; EMBOSS'un kendi PNG/PS sürücüleri derlenmedi.
* **Erişilebilirlik:** Ekran okuyucu ve gerçek dokunmatik cihaz testi yapılmadı.

## 7. Nasıl çalıştırılır

* Bu makinede: `REA-Lab.bat`, ardından http://127.0.0.1:8770 adresi.
* Başka bir Windows bilgisayarda: `exports/REA-Lab_portable.zip` (kurulum gerekmez: Python 3.11.9 zip içinde gömülü gelir).
* Özel web demosu: `deployment/DEPLOYMENT.md`.
* Testler: `.venv/Scripts/python.exe -m pytest` (65 test).

İlgili belgeler: `SCIENTIFIC_GUIDE.md` (araçların bilimsel temeli), `VALIDATION_REPORT.md` (doğrulama),
`examples/README.md` (hocanın deneyebileceği veri setleri).
