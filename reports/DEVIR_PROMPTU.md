# Devir promptu — LocalBench'in bağımsız denetimi ve yayına hazırlığı

Bu dosyanın altındaki **"Prompt"** bölümü olduğu gibi kopyalanıp başka bir Claude Code oturumuna (tercihen en
yüksek model) yapıştırılmak içindir. Oturumun hiçbir geçmişi olmadığı varsayılır; prompt kendi başına yeter.

Üstteki bu bölüm **senin** içindir (notlar, neden böyle yazıldı).

---

## Devirden önce bilinmesi gerekenler

* Dal: `gece/2026-12-25-primer-qc`. `main` dalına bu gece **dokunulmadı**; dal `main`'in 221 dosya /
  ~60.000 satır önündedir. Birleştirme kararı sana aittir.
* Paket durumu: P0-1 … P0-5 ve P1-1 … P1-8 kapandı. Kod yazılmayan tek paket P1-5'tir (pLannotate) ve bu
  bilinçlidir: karar `library/adr/ADR-005-plannotate-gpl3-dagitim-karari.md` içinde durur ve **senin hukuki
  onayını bekler**.
* Yayın öncesi tek gerçek eksik: depoda **LICENSE dosyası yok**. Hangi lisansla yayınlanacağı senin kararın;
  ben seçmedim. Prompt bunu denetçiye "önce sor" maddesi olarak veriyor.
* Taşınabilir paket `exports/` altındadır ve `.gitignore` nedeniyle depoya girmez; GitHub'a yüklenecekse
  Release eki olarak yüklenir (538 MB, GitHub'ın 2 GB release eki sınırının altında).

## Prompt

```
Sen LocalBench adlı bitirme projesini bağımsız olarak denetleyeceksin. Amaç: projeyi herkese açık yayına
(public GitHub) çıkarmadan önce, iddia edilen her şeyin gerçekten doğru olduğunu kendi ellerinle
doğrulamak ve yalan ya da abartı varsa bulmak. Benim için "geçti" demen değil, denemen önemli.

## Proje nedir

LocalBench tamamen çevrimdışı çalışan bir moleküler biyoloji çalışma tezgâhıdır: plazmit haritası,
restriksiyon haritası ve sanal jel, kesim-ligasyon klonlama, Gibson ve Golden Gate kurgusu, in-silico PCR,
primer tasarımı ve primer kalite denetimi, bölgeye yönelik mutagenez, kodon optimizasyonu, ORF bulma,
Sanger (.ab1) izi okuma, çoklu dizi hizalaması, korunum skoru, yapı süperpozisyonu, yerel BLAST arayüzü,
accession kayıt denetimi ve beş EMBOSS protein aracı. Arayüz tek sayfa vanilla JavaScript, sunucu yalnızca
Python standart kütüphanesi ile yazılmıştır ve sadece 127.0.0.1 dinler.

Projenin iddiası şudur: her bilimsel sonuç, bağımsız bir açık kaynak referansa (Biopython, pydna, primer3,
BLAST+, EMBOSS, PyMOL, Jalview) karşı ölçülür ve her iş sonucunun yanında bu karşılaştırmanın sonucunu
taşıyan makine okunur bir "kanıt kartı" döner. Denetlemen gereken asıl şey bu iddiadır.

## Yer ve ortam (Windows)

* Depo: D:\Claude\claude-code\bitirme\LocalBench
* Dal: gece/2026-12-25-primer-qc  (main dalına DOKUNMA, merge etme, push etme)
* Sanal ortam: .venv (Python 3.11; Biopython 1.85, pydna 5.5.7, primer3-py 2.4.0, DNA Chisel 3.2.16)
* İkinci ortam: .venv-oc (Python 3.13; OpenCloning 3.0.0)
* Sunucu: .venv\Scripts\python.exe applications/web/server.py  →  http://127.0.0.1:8770
* Türkçe çıktı için python'u -X utf8 ile çağır. Bash kullanıyorsan her komutta cd ile depoya gir.
* Panel testleri node gerektirir; node yoksa atlanırlar (atlanmışlarsa bunu rapor et).

## Kesin kurallar

1. main dalına push veya merge YAPMA. Yeni iş gerekirse yeni dal aç.
2. Çalıştırmadığın hiçbir testi "geçti" diye yazma. Her iddianı komut çıktısıyla birlikte ver.
3. Yeni GPL bağımlılığı EKLEME. primer3 (GPL-2.0-or-later) yalnız tools/ altındaki betiklerde import
   edilebilir; engine/ ve applications/ içinde asla. Bunu tests/test_license_boundary.py denetler.
4. Dış ağ çağrısı EKLEME. Proje bilinçli olarak çevrimdışıdır.
5. Ticari yazılımlarla (SnapGene, Geneious) karşılaştırma kurma, kapalı ikili dosya çözme.
6. DNA/primer dizileri localStorage'a yazılmaz; panel testleri bunu doğrular, bu kuralı gevşetme.
7. Büyük mimari değişikliği kendin uygulama; öner ve bana sor.

## Yapmanı istediğim denetim

### A. Tabanı kur ve her şeyi çalıştır

* `.venv\Scripts\python.exe -m pytest -q` (beklenen: 1378 passed, 4–7 dakika). Sayı tutmuyorsa farkı açıkla.
* Testlerden kaçının atlandığını (skip) ve nedenini listele.
* `node --check` ile applications/web/static altındaki her .js dosyasını söz dizimi denetiminden geçir.

### B. İddiaları tek tek sına (asıl iş bu)

Aşağıdaki her madde için kendi bağımsız doğrulamanı yap; kodun ne dediğine değil, ne yaptığına bak.

1. **Kanıt kartı dürüst mü?** Sunucuyu çalıştır, farklı araçlardan en az 6 iş gönder
   (POST /api/jobs, yanıt 201), bitince GET /api/jobs/<id>/evidence ile kartı al. Kartta
   verification.status alanının cross-checked / reference-only değerinin gerçekten o işte bağımsız motorun
   çalışıp çalışmadığını yansıttığını doğrula. Beklenen: native.restriction ve native.conservation
   işlerinde reference-only, diğerlerinde cross-checked. Kart "uyumlu" derken karşılaştırma yapılmamış bir
   durum bulursan bu KRİTİK bulgudur.
2. **Sayılar doğru mu?** `.venv\Scripts\python.exe -X utf8 tools/make_poster_pack.py` çalıştır ve
   reports/poster/ altındaki tabloyu, README.md'deki sayılarla ve kendi saydıklarınla karşılaştır
   (15 araç, 844 dondurulmuş beklenti, 13 altın dosya, 1378 test, 23 EMBOSS durumu, 13/15 canlı çapraz
   denetim). Bir sayı şişirilmişse bul.
3. **Bağımsız referanslar gerçekten çalışıyor mu?** En az üç araçta (örneğin native.primer,
   native.pcr, native.sanger) referansı kendin çağır (Biopython MeltingTemp.Tm_NN, pydna Anneal/pcr,
   Bio.SeqIO 'abi') ve LocalBench'in verdiği sonuçla karşılaştır. Toleransların (0,05 °C gibi) gerçekten
   tutup tutmadığına bak.
4. **Altın dosyalar gerçek mi?** references/golden/native altındaki dosyalardan ikisini seç, içindeki
   beklentilerin bugünkü kütüphane sürümüyle hâlâ üretilebildiğini doğrula (dosyalar üreten betikler
   tools/make_*_golden.py adındadır).
5. **Çevrimdışılık gerçek mi?** Depoda ağ çağrısı arayan bir tarama yap (socket, urllib, requests,
   http.client, fetch, XMLHttpRequest, http(s):// literalleri) ve engine/ ile applications/ içinde
   kullanıcı verisini dışarı gönderebilecek tek bir yol olmadığını göster. Varsa tam yerini ver.
   (Beklenen: sunucunun kendi dinleyicisi ve testlerin localhost çağrıları dışında yol yok.)
6. **Gizlilik gerçek mi?** Arayüzün localStorage'a ne yazdığını çalıştırarak kontrol et (panel testleri
   bunu yapıyor, ama sen de bir tarayıcıda ya da node ile bak). Dizi verisi sızıyorsa KRİTİK bulgudur.
7. **Girdi denetimi sağlam mı?** Bilerek bozuk girdiler gönder: boş dizi, 5 MB dizi, DNA yerine protein,
   IUPAC belirsizlik harfleri, çok büyük parametreler, aynı anda çift tıklama, yanlış Origin başlığı,
   Content-Type eksikliği, path traversal denemesi. Beklenen: anlaşılır hata (400/422/503), çökme yok,
   sunucu ayakta kalıyor. Çökerse veya 500 dönerse bulgudur.
8. **Lisans sınırı sağlam mı?** tests/test_license_boundary.py'nin gerçekten iş gördüğünü, engine/ içine
   bilerek bir primer3 importu ekleyip testin kırmızı olduğunu görerek doğrula ve sonra geri al.

### C. Yayın öncesi kapı denetimi

1. **LICENSE dosyası yok.** Depo herkese açık yayınlanacaksa lisans şarttır. Bana (projenin sahibine)
   hangi lisansı istediğimi SOR; kendi başına seçme. Seçenekleri ve sonuçlarını kısaca açıkla
   (ör. MIT: en serbest, atıf yeter; Apache-2.0: patent maddesi var; GPL-3: türev işler de açık kalır;
   akademik kullanım için CC-BY-NC gibi seçenekler koda uygun değildir).
2. **Sızıntı denetimi.** git ls-files çıktısını tarayıp depoya girmiş olabilecek kişisel veri, e-posta
   adresi, API anahtarı, parola, yerel makine yolu, lisansı belirsiz veri tabanı veya ticari yazılımdan
   türetilmiş veri ara. Bulduklarını listele. (Benim e-posta adresim ya da kişisel bilgilerim hiçbir yere,
   hiçbir dış servise yazılmamalı.)
3. **Lisans kaydı tam mı?** THIRD_PARTY_NOTICES.md içindeki her bileşenin gerçekten kullanılıp
   kullanılmadığını ve lisansının doğru yazıldığını örnekleme yaparak denetle. Eksik bileşen varsa söyle.
4. **Belgeler dürüst mü?** README.md, PROJECT_OVERVIEW.md, VALIDATION_REPORT.md ve
   reports/poster/dogruluk-tablosu.md içindeki iddiaları koda karşı denetle. Özellikle "sınırlar"
   bölümlerinin gerçekten eksikleri söyleyip söylemediğine bak. Abartı bulursan düzelt teklif et.
5. **Taşınabilir paket.** `.venv\Scripts\python.exe -X utf8 tools/build_full_portable.py` (yaklaşık 10
   dakika, ~538 MB zip üretir). Üretim sırasında denetim adımı kişisel veri ve lisansı belirsiz veri
   tabanı arar; bulgu varsa paket üretilmez. Sonra paketi ayrı bir klasöre açıp
   `python\python.exe -s tools\portable_check.py` çalıştır (beklenen: 8/8 bileşen) ve paketin içinden
   sunucuyu başka bir portta açıp en az bir iş çalıştır.

### D. Rapor

Sonunda bana şunları ver:

* Bulgular: Kritik / Önemli / Küçük olarak sınıflandırılmış, her biri dosya:satır ve yeniden üretme adımı
  ile birlikte.
* Doğrulanan iddialar: hangi iddiayı nasıl sınadın, komut ve çıktı özeti.
* Yayına hazır mı: evet/hayır ve hayırsa kapatılması gereken maddeler.
* Önerdiğin yayın adımları (LICENSE eklendikten sonra): dalın main'e birleştirilmesi, GitHub Release ve
  taşınabilir paketin eke yüklenmesi, depo açıklaması ve konu etiketleri.

Birleştirme ve yayın adımlarını BENİM onayım olmadan uygulama. Önce denetle, raporla, sor.
```
