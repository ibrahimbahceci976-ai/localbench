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

Sınır vakaları artık **eğitim kaydıdır** (`meta.sinir = "vaka"`), gerekçeleri kayıtla birlikte taşınır. Karar
mekanizması yerinde duruyor: hedefi boş bırakılan yeni bir vaka eğitime hiç girmez, `--check` onu "karar
bekliyor" diye listeler (`tests/test_router_dataset.py` bunu sınar).

**Düzeltme (2 Oca 2027, Şef onayıyla):** sınır vakaları başta araçlarla aynı "her dilin son cümlesi geliştirme
kümesine" kuralından geçiyordu. Sıra `accession → primerqc → needle → ligation` olduğu için **"İnserti plazmite
sok → `native.ligation`" kararı iki dilde de geliştirme tarafına düşüyor, eğitimde hiç görünmüyordu** — yani
karar ölçülüyor ama öğretilmiyordu. Sınır grubu artık **bölünmez**, dördü de eğitimdedir; ölçüm, çeşitleme
üreticisi geldiğinde aynı vakanın **farklı söylenişiyle** yapılacak. Bir test bunu sabitliyor
(`test_every_decision_ibrahim_gave_is_trained_on_not_only_measured`).

Etiketi doğru olduğu hâlde başka bir araca kayabilen tohum cümleleri `sinir_isaretleri` ile işaretlenir
(araç girdisinde `{"tr": {"<cümle>": "<ikinci aday>"}}`); kayıt `meta.sinir = "isaret"` taşır, **etiketi
değişmez**. Bugün bir işaret var: `water` etiketli "Bu iki dizide ortak olan korunmuş parçayı bulabilir misin?"
cümlesinde "korunmuş" sözcüğü modeli `native.conservation`'a çekebilir (aşağıda, İbrahim'in bakacağı maddeler).

## Setin bugünkü hâli

`validation/router/tohum-cumleler.json` — 20 araç (5 EMBOSS + 15 yerel) × (10 TR + 10 EN) = **400** cümle,
artı **50** kapsam dışı cümle (doğru cevabı `ARAÇ YOK`; 25 TR + 25 EN, 2 Oca 2027'de 10 + 10'dan büyütüldü),
artı **8** sınır kaydı (4 vaka × 2 dil). Toplam **458 kayıt: 416 eğitim / 42 geliştirme**, her dilde yarı
yarıya (tr=208/21, en=208/21). Her araç iki kümede de var. Araç listesi kayıt defterinden okunur: yeni araç
eklenip sete yazılmazsa test düşer.

Denetim (model ve ağ yok, ~1 sn):

```
.venv\Scripts\python.exe tools/make_router_dataset.py --check
.venv\Scripts\python.exe tools/make_router_dataset.py --ornek
.venv\Scripts\python.exe -m pytest tests/test_router_dataset.py -q      # 21 test
.venv\Scripts\python.exe -m pytest tests/test_router_variants.py -q     # 19 test (çeşitleme)
```

## Hedef boyut ve üretim yöntemi (İbrahim, 1 Oca 2027)

**10 TR + 10 EN yalnız elle yazılan tohum sayısıdır, setin boyutu değil.** Hedef toplam **~1.000–1.500 kayıt**,
**en az yarısı Türkçe**, hiçbirinde dizi yok:

| Bölüm | Hedef kayıt | Kaynağı | Bugünkü |
|---|---|---|---|
| `route` (araç seçimi) | **~800–1.000** | 400 tohum + 8 sınır kaydı, deterministik çeşitleme | 408 |
| `ARAÇ YOK` | **~150** | 50 kapsam dışı tohum, aynı çeşitleme | 50 |
| `rows` (doğru satır seçme) | **~200–300** | gerçek kanıt kartları, motor koşusuyla | 0 |

**Çeşitleme yöntemi** (`route` ve `ARAÇ YOK`): tohum başına ~2–3 varyant, **deterministik** — sabit tohum, aynı
girdi aynı çıktıyı verir, rastgelelik yok, koşu tekrarlanabilir. Dört eksen:

1. **İfade:** soru ↔ emir kipi, nezaket eki/hitap (aynı isteğin günlük laboratuvar dilindeki karşılıkları).
   **Cümle kırpılmaz** — gerekçesi aşağıda, "Denetçi'nin bulguları".
2. **Parametre:** cümledeki değerin kapalı listeden değişmesi — enzim (EcoRI ↔ BamHI), konak (E. coli ↔ Pichia),
   derişim (50 mM ↔ 100 mM), eşik (300 baz ↔ 500 baz). Yalnız **araç etiketini değiştirmeyen** değerler.
3. **Yazım hatası:** gerçek kullanıcı hataları — Türkçe karakter düşmesi (ı/i, ş/s, ğ/g, ç/c), tek harf
   düşmesi/ikizlenmesi, noktalama eksikliği. Amaç: arayüzde acele yazılmış cümlede de doğru aracı seçmek.
4. **Kısaltma:** kısaltma ↔ açık yazım (Tm ↔ erime sıcaklığı, MSA ↔ çoklu dizi hizalaması, ORF ↔ açık okuma
   çerçevesi, pI ↔ izoelektrik nokta).

**Her üretilen cümle el yazısı cümleyle aynı denetimden geçer:** dizi bloğu yok, ≤ 300 karakter, aynı cümle iki
araçta olamaz. Denetimi geçmeyen varyant **sete girmez** ve sessizce düzeltilmez. Varyantın etiketi tohumunun
etiketidir; çeşitleme araç değiştirmez, yeni araç icat etmez.

**Geliştirme kümesi çeşitlemeye hiç girmez.** Geliştirme cümleleri (bugün 42 kayıt) eğitim cümlelerinin varyantı
değil, **ayrı yazılmış cümlelerdir**; bir eğitim cümlesinin yazım varyantı geliştirme tarafında çıkarsa ölçülen
şey genelleme değil ezber olur.

**Bugünkü durum:** çeşitleme üreticisi **yazıldı** — `tools/router_variants.py`, `--cesitle` bayrağıyla
devreye girer. `rows` kayıtları gerçek kart (yani motor koşusu) gerektirdiği için ölçüm penceresinden sonra
üretilecek; o satırdaki "hedef" hâlâ plandır, ölçüm ya da sonuç değildir.

### Çeşitleme üreticisinin gerçek çıktısı (2 Oca 2027)

`tools/make_router_dataset.py --check --cesitle` bugün şunu veriyor:

| | Tohum | Varyantla | Hedef |
|---|---|---|---|
| Toplam `route` kaydı | 458 | **922** | ~800–1.000 ✔ |
| Bunun Türkçesi | 229 | **461** (yarıdan çok) | en az yarısı ✔ |
| `ARAÇ YOK` | 50 | **146** | ~150 ✔ |
| Eğitim / geliştirme | 416 / 42 | **880 / 42** | geliştirme sabit ✔ |

Eksen dağılımı (464 varyant): ifade 211, yazım 221, kısaltma 20, parametre 12 — bu sayılar artık
`tests/test_router_variants.py` içinde çakılı, üretici değişirse test düşer. Parametre ve kısaltma eksenleri
ancak cümlede enzim/konak/derişim ya da kısaltma geçiyorsa aday üretebildiği için seyrek; bu yüzden üretici,
aday üretebildiklerinde **bu iki ekseni öne alır** (yoksa bütçe 1 iken hiç giremezlerdi).

**`ARAÇ YOK` katmanı nasıl hedefe oturdu (2 Oca 2027):** önce 20 el yazısı cümleden dört eksenle yalnız 76
kayıt çıkıyordu, hedefin yarısı; tohum başına bütçeyi büyütmek işe yaramadı, çünkü aynı cümleden deterministik
olarak üretilebilecek varyant sayısı sınırlı (bütçe 4'te 41 tohumda "varyant bütçesi dolmadı" satırı çıkıyordu).
Çözüm çeşitlemeyi zorlamak değil **yeni el yazısı cümle** oldu: 15 TR + 15 EN gerçekçi laboratuvar isteği
(stok/sipariş, cihaz rezervasyonu, istatistik/grafik, görüntü analizi, literatür özeti, protokol yazdırma,
laboratuvar yönetimi) eklendi; 50 tohum × 2 varyant = **146 kayıt**, bütçe eksiksiz doluyor. Sayı
`tests/test_router_variants.py` içinde 140 ≤ n ≤ 160 olarak sınanıyor ki iyileşince de bozulunca da görünsün.

### Denetçi'nin bulguları ve düzeltmeleri (2 Oca 2027)

Üretici incelemeye verildi; kritik kusur çıkmadı, üç bulgu düzeltildi (hepsi `tools/router_variants.py`):

1. **Sızıntı anahtarı sandığı kadar geniş değildi.** `fold_key` önce Türkçe karakterleri katlayıp sonra
   küçültüyordu; o sırada büyük `I` en sonda `ı` oluyor ve bir daha katlanmıyordu, yani "Inserti…" ile
   "İnserti…" **ayrı** anahtara düşüyordu (bugünkü sette 10 çift; gerçek sızıntı doğmamıştı). Sıra ters
   çevrildi: önce küçültme, sonra katlama. Test: `test_the_leak_key_folds_turkish_capitals_before_it_strips…`.
2. **Bir cümlede etiketin dayanağı uçuyordu.** İfade ekseni çok cümleli tohumu ilk cümlesine kırpıyordu;
   "İki dizi arasında kaç fark var? Uçtan uca karşılaştır." tohumunda `needle`ı haklı çıkaran tek ipucu ikinci
   cümledeydi, kırpılmış hâli `water`a da uyuyordu. Hangi yarının ipucu taşıdığı makinece bilinemediği için
   **kırpma kaldırıldı**; karşılığı birkaç tohumda dolmayan varyant bütçesi, o da raporlanıyor.
   Test: `test_variation_never_shortens_a_multi_sentence_seed_to_its_first_sentence`.
3. **Özet kararları iki katı sayıyordu** ("sınır vakası: 16", oysa 4 karar × 2 dil = 8): varyantlar tohumun
   `meta.sinir`/`meta.karar` alanlarını devralıyordu. Gerekçe İbrahim'in cümlesine aittir, makinenin
   söylenişine değil — varyantta bu iki alan düşürüldü, `meta.ikinci_aday` (aracın bilgisi) kaldı. Veri zaten
   doğruydu, yalnız sayı şişikti. Test: `test_the_summary_counts_each_decision_once_even_with_variation`.

İkinci bulgunun testi dördüncü bir kusuru açığa çıkardı: cümle bölücü **"E. coli"nin noktasını cümle sonu
sayıyordu**, bu yüzden "Bu geni E. coli için kodon optimize et." iki cümle görünüyor ve tek cümlelik eksenler
(Acaba…/Lütfen…) o tohumlarda hiç çalışmıyordu. Bölücü kısaltma farkındalı hâle getirildi (`split_sentences`);
toplam kayıt değişmedi, eksenler arası dağılım değişti.

**Bölücünün ikinci turu (aynı gün, Denetçi'nin doğrulaması).** İlk çözüm kısaltma *listesi* tutuyordu ve
ölçümde dört girdide yanlış sonuç verdi: "tek büyük harf + nokta" kolu `Sıcaklığı 37 °C. Sonra jelde koş.` ve
`Plan B. Şimdi uygula.` gibi **gerçek** cümle sonlarını yutuyor, `\bno\.` İngilizce "no" sözcüğünü kısaltma
sanıyor, küçük harfli `bkz|vb|örn` kolları ise cümle başındaki "Bkz./Vb." hâlini kaçırıyordu — aynı regex hem
fazla hem eksik tutuyordu. Liste kaldırıldı, yerine tek kural geldi: **noktadan sonraki sözcük küçük harfle
başlıyorsa cümle bitmemiştir.** Tür adı ve kısaltma hep küçük harfle sürer (`E. coli`, `bkz. şekil`), gerçek
cümle büyük harfle başlar; dört girdinin dördü de düzeldi. Kalan tek yanlış pozitif rakamla devam eden nokta
("et al. 2020 ile.") ve hatanın yönü güvenli: cümle **çok** sayılınca tek cümlelik eksenler susar, bozuk cümle
üretilmez. Ayrıca iki küçük bulgu kapatıldı: üretilen kayıtların `meta.ikinci_aday` alanı artık üretimden sonra
da denetleniyor (`record_problems`; devralınan değer yalnız tohum üzerinde doğrulanmıştı) ve `--check`,
`expand()`'in "varyant bütçesi dolmadı" listesini gerçekten basıyor — `main` o listeyi `summary`'ye hiç
geçirmiyordu (bugünkü sette liste boş).

**Varyant kaydı neye benzer:** tohumla aynı `target`/`lang`/`split`, kimliği tohumdan türer ve meta'sı
nereden geldiğini söyler — `{"kaynak": "cesitleme", "varyant": "yazim", "tohum": "rt004"}`. Örnekler:
`Acaba bu proteinin izoelektrik noktası kaç?` (ifade), `Izoelektrik odaklama jelinde hangi banda denk gelir?`
(yazım), `Bu üç parçayı Golden Gate ile birleştirsem ürün ne olur?` (parametre, tohumda Gibson),
`Mutasyondan sonra pI kaç birim kaydı?` (kısaltma).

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
 "meta": {"sinir": "vaka", "ikinci_aday": "native.primer",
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
- **Karar verilmiş her sınır vakası eğitimdedir.** Sınır grubu kuyruk kuralından geçmez; bir karar yalnız
  geliştirme kümesinde kalırsa ölçülür ama öğretilmez. Test: `test_every_decision_ibrahim_gave_is_trained_on…`.
- **Sınır işareti etiket değiştirmez:** `sinir_isaretleri` yalnız `meta.ikinci_aday` doldurur; işaretlenen cümle
  sette gerçekten bulunmak zorundadır ve ikinci aday aracın kendisi olamaz (ikisi de denetleniyor).
- Bu iş sırasında ağ, ücretli API, model indirme ve ölçüm yok; çalışan tek şey standart kütüphane.

## İbrahim'in bakması istenen yerler (son onay için)

1. **Cümleler doğru laboratuvar dili mi?** Özellikle `native.assembly` ↔ `native.ligation` ve
   `native.primer` ↔ `native.primerqc` sınırındaki cümleler; yanlış etiketlenmiş bir cümle modele doğrudan
   yanlış refleks öğretir.
2. **Kapsam dışı liste yeterli mi?** Şu an 25 + 25 (yapı tahmini, doklama, literatür, sipariş/stok, cihaz
   rezervasyonu, tez yazımı, kütle spektrometresi ham verisi, istatistik/grafik, jel ve mikroskop görüntüsü
   ölçümü, protokol yazdırma, laboratuvar yönetimi vb.). Sık gelen başka bir "bizde yok" isteği varsa eklenmeli;
   buradaki cümlelerin **hiçbiri** aslında bir aracın işi olmamalı — yanlış yerdeki bir cümle modele "bu işi
   reddet" diye öğretir.
3. **İkinci aday arayüzde nasıl görünecek?** Veri hazır (`meta.ikinci_aday`), ama arayüzün "şunu mu demek
   istediniz" davranışı henüz tasarlanmadı; bu ayrı bir iş.
4. **`water`'daki "korunmuş" cümlesi** — "Bu iki dizide ortak olan korunmuş parçayı bulabilir misin?" etiketi
   `water` (iki dizi → yerel hizalama), ama "korunmuş" sözcüğü `native.conservation`'ı çağrıştırıyor. Şimdilik
   etiket korundu ve cümle sınır olarak işaretlendi. İki seçenek: böyle kalsın (modelin "iki dizi" ipucunu
   öğrenmesi istenir) ya da cümle "ortak en uzun benzer parça" gibi sadeleştirilsin. **Senin kararın.**

## İnce ayar sonrası ölçüm nasıl raporlanacak (Şef, 2 Oca 2027 — tasarım notu)

İnce ayarın kazancı tek bir sayıya sıkıştırılmayacak, çünkü kazancın bir kısmı modelden değil **çevreden**
gelir: sistem istemi, araç listesinin biçimi, çıktı şeması, `ARAÇ YOK` kuralı. Rapor bu yüzden en az üç kol
tutacak, toplanmayacak (bugünkü `validation/ai_eval/REPORT.md`'nin "kural kolu / model kolu" ayrımıyla aynı
mantık):

| Kol | Ne ölçer |
|---|---|
| Ham model + bizim istem/şemamız | ince ayarsız modelin, yalnız harness'la ne kadarını başardığı |
| İnce ayarlı model + aynı istem/şema | eğitimin üstüne kattığı |
| Fark | eğitimin **net** katkısı (harness payı düşülmüş) |

Dayanağı dışarıdan bir gözlem: Şef'in aktardığına göre PewDiePie'nin Ajax Router kartında
(`huggingface.co/pewdsiepie/Ajax-Router`) Qwen3.5 0.8B + LoRA (r=16, 509 adım) 48 istekte 46 doğru veriyor ve
**kazancın yarısı harness'tan** geliyor. Bu rakamlar burada doğrulanmadı, bizim ölçümümüz değildir; yalnız
raporun neden üç kollu tasarlandığını açıklar. Bu gece yalnız **ham modeller** ölçülüyor (02:00 penceresi),
yani ilk kolun temel çizgisi; ince ayar ve ikinci kol, set onay aldıktan sonra.

## Açık kalan (bu dalda bilerek yapılmadı)

- `rows` görevinin kayıtları (gerçek kart gerektirir, makine boşalınca).
- `README.md` ve poster paketindeki toplam test sayısı (1553) bu 40 yeni testi içermiyor; güncellemek tüm takımı
  koşturmayı gerektirdiği için makine boşaldığında yapılacak.
- Ölçüm yok: bu dosyadaki hiçbir sayı bir model performansı değildir.
