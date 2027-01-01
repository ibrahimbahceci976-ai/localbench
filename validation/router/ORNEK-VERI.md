# Yönlendirici veri seti — örnek ve onay dosyası

**Durum: TASLAK.** İbrahim'in 1 Oca 2027'de verdiği altı karar işlendi; set hâlâ TASLAK, çünkü son onay
İbrahim bu dosyayı ve cümleleri okuyunca gelecek. O zamana kadar eğitim verisi yazılmaz, ince ayar koşulmaz,
model indirilmez. `config/ai.json` varsayılanı bu işte değişmedi.

## Neden gerekiyor

Bugün modelin tek işi var ve kilitli: bitmiş bir işin kanıt kartında hangi satırların soruyu cevapladığını
seçmek (`engine/localbench/ai/why.py`; arayüzdeki üç hazır soruyu model değil kural cevaplıyor). Bir sonraki
adımın sorusu farklı: **kullanıcı kendi cümlesini yazdığında hangi araç çalışacak?** Bunu bugün paneli seçen
insan kararlaştırıyor. Küçük bir yerel modelin bunu öğrenmesi için iki görevlik veri gerekir; bu dosya o setin
biçimini ve kapsamını onaya sunar.

| | Görev | Girdi | Çıktı |
|---|---|---|---|
| 1 | `route` | kullanıcının cümlesi (TR/EN) | araç kimliği (20 araçtan biri) veya `ARAÇ YOK` |
| 2 | `rows` | kanıt kartı + soru | kanıt satırı kimlikleri (`R1, R2, …`) |

İkinci görev yeni bir sözleşme değil, bugünkü `why.py` sözleşmesinin aynısıdır: amacı, bu işi 3B modelden daha
küçüğüne indirip indiremeyeceğimizi ölçebilmek.

## İbrahim'in kararları (1 Oca 2027) ve nasıl işlendi

| | Karar | Nerede durduğu |
|---|---|---|
| 1 | "NCBI'dan bu kaydı indir" → `native.accession` | `sinir_vakalar[0].hedef`; araç ağa çıkmaz, kaydı doğrulayıp resmî indirme komutunu yazar |
| 2 | "Primerlerimi kontrol et" → `native.primerqc` | `sinir_vakalar[1]`; ikinci aday `native.primer` |
| 3 | "Bu iki diziyi hizala" → `needle` | `sinir_vakalar[2]`; ikinci aday `water` |
| 4 | "İnserti plazmite sok" → `native.ligation` | `sinir_vakalar[3]`; ikinci aday `native.assembly` |
| 5 | Araç başına 10 TR + 10 EN | `MIN_PER_LANG = 10`, cümleler elle yazıldı |
| 6 | Tek araç; belirsizse iki aday | `target` tek kimlik kaldı, ikinci araç `meta.ikinci_aday` alanında |

İki primer aracının sınırı 2. kararla netleşti ve cümleler ona göre yazıldı:
**`native.primer`** yeni tasarımın sayısal özellikleri (Tm, GC, çift uyumu, tuz/magnezyum düzeltmesi),
**`native.primerqc`** eldeki oligoların kusur taraması (hairpin, dimer, tek baz tekrarı, 3' kenedi).

Sınır vakaları artık **eğitim kaydıdır** (`meta.sinir = true`), gerekçeleri kayıtla birlikte taşınır. Karar
mekanizması yerinde duruyor: hedefi boş bırakılan yeni bir vaka eğitime hiç girmez, `--check` onu "karar
bekliyor" diye listeler (`tests/test_router_dataset.py` bunu sınar).

## Setin bugünkü hâli

`validation/router/tohum-cumleler.json` — 20 araç (5 EMBOSS + 15 yerel) × (10 TR + 10 EN) = **400** cümle,
artı **20** kapsam dışı cümle (doğru cevabı `ARAÇ YOK`, bir araç kadar bütçe), artı **8** sınır kaydı
(4 vaka × 2 dil). Toplam **428 kayıt: 384 eğitim / 44 geliştirme**, her dilde yarı yarıya (tr=192/22,
en=192/22). Her araç iki kümede de var. Araç listesi kayıt defterinden okunur: yeni araç eklenip sete
yazılmazsa test düşer.

Denetim (model ve ağ yok, ~1 sn):

```
.venv\Scripts\python.exe tools/make_router_dataset.py --check
.venv\Scripts\python.exe tools/make_router_dataset.py --ornek
.venv\Scripts\python.exe -m pytest tests/test_router_dataset.py -q      # 19 test
```

## Hedef boyut ve üretim yöntemi (İbrahim, 1 Oca 2027)

**10 TR + 10 EN yalnız elle yazılan tohum sayısıdır, setin boyutu değil.** Hedef toplam **~1.000–1.500 kayıt**,
**en az yarısı Türkçe**, hiçbirinde dizi yok:

| Bölüm | Hedef kayıt | Kaynağı | Bugünkü |
|---|---|---|---|
| `route` (araç seçimi) | **~800–1.000** | 400 tohum + 8 sınır kaydı, deterministik çeşitleme | 408 |
| `ARAÇ YOK` | **~150** | 20 kapsam dışı tohum, aynı çeşitleme | 20 |
| `rows` (doğru satır seçme) | **~200–300** | gerçek kanıt kartları, motor koşusuyla | 0 |

**Çeşitleme yöntemi** (`route` ve `ARAÇ YOK`): tohum başına ~2–3 varyant, **deterministik** — sabit tohum, aynı
girdi aynı çıktıyı verir, rastgelelik yok, koşu tekrarlanabilir. Dört eksen:

1. **İfade:** soru ↔ emir kipi, nezaket eki, kısa ↔ uzun biçim (aynı isteğin günlük laboratuvar dilindeki
   karşılıkları).
2. **Parametre:** cümledeki değerin kapalı listeden değişmesi — enzim (EcoRI ↔ BamHI), konak (E. coli ↔ Pichia),
   derişim (50 mM ↔ 100 mM), eşik (300 baz ↔ 500 baz). Yalnız **araç etiketini değiştirmeyen** değerler.
3. **Yazım hatası:** gerçek kullanıcı hataları — Türkçe karakter düşmesi (ı/i, ş/s, ğ/g, ç/c), tek harf
   düşmesi/ikizlenmesi, noktalama eksikliği. Amaç: arayüzde acele yazılmış cümlede de doğru aracı seçmek.
4. **Kısaltma:** kısaltma ↔ açık yazım (Tm ↔ erime sıcaklığı, MSA ↔ çoklu dizi hizalaması, ORF ↔ açık okuma
   çerçevesi, pI ↔ izoelektrik nokta).

**Her üretilen cümle el yazısı cümleyle aynı denetimden geçer:** dizi bloğu yok, ≤ 300 karakter, aynı cümle iki
araçta olamaz. Denetimi geçmeyen varyant **sete girmez** ve sessizce düzeltilmez. Varyantın etiketi tohumunun
etiketidir; çeşitleme araç değiştirmez, yeni araç icat etmez.

**Geliştirme kümesi çeşitlemeye hiç girmez.** Geliştirme cümleleri (bugün 44 kayıt) eğitim cümlelerinin varyantı
değil, **ayrı yazılmış cümlelerdir**; bir eğitim cümlesinin yazım varyantı geliştirme tarafında çıkarsa ölçülen
şey genelleme değil ezber olur.

**Bugünkü durum:** çeşitleme üreticisi **henüz yazılmadı** — bu dalda tohumlar, kararlar, denetim ve bu sayı
hedefi var. `rows` kayıtları gerçek kart (yani motor koşusu) gerektirdiği için ölçüm penceresinden sonra
üretilecek. Yani yukarıdaki "hedef" sütunu bir plandır, ölçüm ya da sonuç değildir.

## Örnek kayıt — `route`

```json
{"task": "route", "id": "rt001", "lang": "tr", "split": "train",
 "messages": [
   {"role": "system", "content": "Sen bir ARAÇ SEÇİCİSİSİN. … Araçlar:\n- pepstats\n- iep\n …\n
     Kurallar:\n1. Yalnız tek bir araç kimliği yaz …\n3. Listede bu işi yapan araç yoksa: ARAÇ YOK"},
   {"role": "user", "content": "Bu proteinin izoelektrik noktası kaç?"}],
 "target": "iep",
 "meta": {"girdiler": ["sequence"], "karistirilabilir": ["pepstats"], "tool": "iep",
          "kaynak": "tohum-cumleler.json"}}
```

Sınır vakası kaydı, ikinci adayıyla (aynı biçim, yalnız `meta` farklı):

```json
{"task": "route", "id": "rt422", "lang": "tr", "split": "train",
 "messages": [{"role": "system", "content": "…"},
              {"role": "user", "content": "Primerlerimi bir kontrol et."}],
 "target": "native.primerqc",
 "meta": {"sinir": true, "ikinci_aday": "native.primer",
          "karar": "İbrahim, 1 Oca 2027: 'kontrol et' eldeki oligoların kusur taramasıdır …",
          "tool": "native.primerqc", "kaynak": "tohum-cumleler.json"}}
```

Cümlelerden birkaçı (tamamı JSON'da):

| Araç | Türkçe | İngilizce |
|---|---|---|
| `native.primer` | "Bağlanma sıcaklığını kaç derece seçmeliyim?" | "Recalculate the Tm at 50 mM salt." |
| `native.primerqc` | "Boş bant almamın sebebi primer dimeri mi? Oligoları kontrol et." | "Do my primers form hairpins or dimers?" |
| `native.restriction` | "Klonumu doğrulamak için tanı kesimi planla." | "Which enzymes cut this sequence only once?" |
| `native.sanger` | "Kromatogramda çift tepe görüyorum; karışık popülasyon mu?" | "Trim the read ends by their quality scores." |
| `native.assembly` | "Çıkıntı uçları birbirine benzeyen parçalar var mı, kurgu karışır mı?" | "What is the final plasmid map after this four-part Gibson?" |
| `ARAÇ YOK` | "Tez metnimin giriş bölümünü yazar mısın?" | "Dock this small molecule into the binding site." |

## Örnek kayıt — `rows` ("doğru satır seçme")

Gerçek bir karttan alındı (`native.primer`, iki uyumlu primer, kart `ev-91d3cda3d10f661c7206`, 1 Oca 2027).
Hedef kimlikler kuralın seçtiği satırlardır (`why.select_by_rule`, "neden"); satır metinleri kartın kendisinden
birebir kopyadır:

```
KANIT KARTI (kimlik ev-91d3cda3d10f661c7206)
Araç: native.primer — LocalBench native

[R1] tm_c = 54.32 °C — ornek_fwd (20 nt, forward)
[R2] gc_percent = 55.0 percent — ornek_fwd (20 nt, forward)
[R3] tm_c = 54.38 °C — ornek_rev (20 nt, reverse)
[R4] gc_percent = 55.0 percent — ornek_rev (20 nt, reverse)
[R5] pair_tm_diff_c = 0.07 °C — forward vs reverse primer Tm difference
[R6] pair_within_tm_diff = evet — limit 5.0 °C (advisory)
[P4] na_mm = 50.0
[L1] Tm is a two-state nearest-neighbour estimate for a perfect duplex …
[V1] doğrulama durumu = cross-checked; bu çalışmada 3 bağımsız kontrol çalıştı, 3 tanesi uyumlu; …

SORU: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.
CEVAP:                                    ->   hedef: R1, R2, R3, R4, R5, R6
```

Bu görevin kayıtları **hâlâ üretilmiyor**: her kayıt gerçek bir kanıt kartı ister, kart da gerçek bir iş
koşmakla çıkar. Betik uydurma kart yazmak yerine açık hata verir (`--task rows` → çıkış 2). Üretimi, set onay
aldıktan ve makine boşaldıktan sonra aynı iş yöneticisi (`server.JOBS` + `job_evidence`) üzerinden eklenecek.

## Kurallar (koda bağlandı, yoruma bırakılmadı)

- **Cümlelerde dizi yok.** 12+ bazlık bir ACGT bloğu geçerse set reddedilir. Sebep: yönlendiricinin işi niyeti
  okumak, diziyi arayüz taşıyor; bir dizi bloğu modele "ACGT görürsem primer aracı" kısayolunu öğretir; ayrıca
  kullanıcı dizisi eğitim verisine girerse setin paylaşılabilirliği biter.
- **Onay kapısı.** `durum` alanı "TASLAK" ile başladığı sürece betik dosya yazmaz (`--taslak` ile bilerek
  yazılırsa çıktının ilk satırına damga düşer).
- **Aynı cümle iki araçta olamaz**, cümle 300 karakteri geçemez, sette olmayan araç etiketi kabul edilmez,
  sınır vakasının ikinci adayı hedefin aynısı olamaz.
- **Bölme deterministik:** her dilin son cümlesi geliştirme kümesine gider; rastgelelik yok, koşu tekrarlanır.
  Geliştirme cümleleri çeşitlemeye sokulmaz (ezber ölçülmesin diye; bkz. "Hedef boyut ve üretim yöntemi").
- Bu iş sırasında ağ, ücretli API, model indirme ve ölçüm yok; çalışan tek şey standart kütüphane.

## İbrahim'in bakması istenen yerler (son onay için)

1. **Cümleler doğru laboratuvar dili mi?** Özellikle `native.assembly` ↔ `native.ligation` ve
   `native.primer` ↔ `native.primerqc` sınırındaki cümleler; yanlış etiketlenmiş bir cümle modele doğrudan
   yanlış refleks öğretir.
2. **Kapsam dışı liste yeterli mi?** Şu an 10 + 10 (yapı tahmini, doklama, literatür, sipariş, cihaz rezervasyonu,
   tez yazımı, kütle spektrometresi ham verisi vb.). Sık gelen başka bir "bizde yok" isteği varsa eklenmeli.
3. **İkinci aday arayüzde nasıl görünecek?** Veri hazır (`meta.ikinci_aday`), ama arayüzün "şunu mu demek
   istediniz" davranışı henüz tasarlanmadı; bu ayrı bir iş.

## Açık kalan (bu dalda bilerek yapılmadı)

- **Çeşitleme üreticisi** (~800–1.000 `route` + ~150 `ARAÇ YOK` kaydına çıkaran deterministik adım): yöntemi
  yukarıda yazılı, kodu yazılmadı.
- `rows` görevinin kayıtları (gerçek kart gerektirir, makine boşalınca).
- `README.md` ve poster paketindeki toplam test sayısı (1553) bu 19 yeni testi içermiyor; güncellemek tüm takımı
  koşturmayı gerektirdiği için makine boşaldığında yapılacak.
- Ölçüm yok: bu dosyadaki hiçbir sayı bir model performansı değildir.
