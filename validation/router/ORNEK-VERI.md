# Yönlendirici veri seti — örnek ve onay dosyası

**Durum: TASLAK.** İbrahim okuyup onaylayana kadar eğitim verisi üretilmez, ince ayar koşulmaz, model
indirilmez. `config/ai.json` varsayılanı bu işte değişmedi.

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

## Tohum setinin bugünkü hâli

`validation/router/tohum-cumleler.json` — 20 araç (5 EMBOSS + 15 yerel), araç başına **3 Türkçe + 3 İngilizce**
cümle, artı 12 kapsam dışı cümle (doğru cevabı `ARAÇ YOK`). Üretilen kayıt: **132** (90 eğitim / 42 geliştirme;
her araç iki kümede de var). Araç listesi kayıt defterinden okunur: yeni araç eklenip sete yazılmazsa test düşer.

Denetim (model ve ağ yok, ~1 sn):

```
.venv\Scripts\python.exe tools/make_router_dataset.py --check
.venv\Scripts\python.exe tools/make_router_dataset.py --ornek
.venv\Scripts\python.exe -m pytest tests/test_router_dataset.py -q      # 15 test
```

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

Cümlelerden birkaçı (tamamı JSON'da):

| Araç | Türkçe | İngilizce |
|---|---|---|
| `native.primer` | "İki primer arasındaki Tm farkı kabul edilebilir mi?" | "Recalculate the Tm at 50 mM salt." |
| `native.primerqc` | "3' ucunda kendi kendine bağlanma riski var mı?" | "Do my primers form hairpins or dimers?" |
| `native.restriction` | "Hangi enzimler bu dizide tek kesim yapıyor?" | "Show the digest fragments on a virtual gel." |
| `native.sanger` | "Kromatogramdaki fark gerçek mutasyon mu, gürültü mü?" | "Where does the trustworthy window of this .ab1 trace start?" |
| `ARAÇ YOK` | "Bu proteinin 3B yapısını tahmin eder misin?" | "Build a phylogenetic tree from these sequences." |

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

Bu görevin kayıtları **bu sürümde üretilmiyor**: her kayıt gerçek bir kanıt kartı ister, kart da gerçek bir iş
koşmakla çıkar. Betik uydurma kart yazmak yerine açık hata verir (`--task rows` → çıkış 2).

## Kurallar (koda bağlandı, yoruma bırakılmadı)

- **Cümlelerde dizi yok.** 12+ bazlık bir ACGT bloğu geçerse set reddedilir. Sebep: yönlendiricinin işi niyeti
  okumak, diziyi arayüz taşıyor; bir dizi bloğu modele "ACGT görürsem primer aracı" kısayolunu öğretir; ayrıca
  kullanıcı dizisi eğitim verisine girerse setin paylaşılabilirliği biter.
- **Onay kapısı.** `durum` alanı "TASLAK" ile başladığı sürece betik dosya yazmaz (`--taslak` ile bilerek
  yazılırsa çıktının ilk satırına damga düşer).
- **Aynı cümle iki araçta olamaz**, cümle 300 karakteri geçemez, sette olmayan araç etiketi kabul edilmez.
- Bu iş sırasında ağ, ücretli API, model indirme ve ölçüm yok; çalışan tek şey standart kütüphane.

## İbrahim'in kararını bekleyen maddeler

1. **"NCBI'dan bu kaydı indir."** → `native.accession` mı, `ARAÇ YOK` mu? Araç ağa çıkmaz, yalnız resmî indirme
   komutunu yazar. Araca yönlendirip "indirmem, komutu veririm" mi desin?
2. **"Primerlerimi bir kontrol et."** → `native.primer` mi `native.primerqc` mi? Yoksa yönlendirici iki aday
   birden döndürüp arayüz mü sorsun?
3. **"Bu iki diziyi hizala."** → global (`needle`) varsayılan mı, yoksa bu da iki adaylı mı?
4. **"İnserti plazmite sok."** → enzim adı geçmiyorsa `native.ligation` mı `native.assembly` mi?
5. **Hedef boyut:** onaydan sonra araç başına kaç cümle? (Şu an 3+3; önerim 10+10, yani ~420 kayıt — elle
   yazılır, üretilmez.)
6. **Tek araç mı, sıralı liste mi?** Bugünkü biçim tek kimlik döndürüyor; "en olası 2 araç" biçimine geçmek
   istenirse `target` alanı ve ölçüm ona göre değişir.

Sınır vakaları sete cevap olarak **girmedi**: `--check` onları "karar bekliyor" diye listeler ve eğitim kaydına
çevirmez.

## Açık kalan (bu dalda bilerek yapılmadı)

- `README.md` ve poster paketindeki toplam test sayısı (1553) bu 15 yeni testi içermiyor; güncellemek tüm takımı
  koşturmayı gerektirdiği için makine boşaldığında yapılacak.
- Ölçüm yok: bu dosyadaki hiçbir sayı bir model performansı değildir.
