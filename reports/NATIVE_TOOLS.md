# Yerel (native) araçlar: süperpozisyon/RMSD ve AMAS korunumu

Tarih: 2026-12-06 · Dal: `gece/2026-12-06-rea-next` · Kaynak: `REA-Research/` raporları ve doğrulama kanıtları.
Yeni araçlar yalnızca Python standart kütüphanesini kullanır. Hiçbir ayrıştırılmış (decompile edilmiş) kod ve
hiçbir üçüncü taraf kaynak kodu ürüne eklenmedi. PyMOL ve Jalview yalnızca **oracle** olarak, yani doğrulama
sırasında, ürün dışında çalıştırıldı.

## 1. Eklenen özellikler

| Araç | Kimlik | Yöntem | Doğrulama oracle'ı |
|---|---|---|---|
| Yapı süperpozisyonu + RMSD | `native.superpose` | Horn birim kuaterniyon en küçük kareler, Jacobi özdeğer çözücü; PyMOL'ün `align`/`fit` aykırı nokta eleme döngüsü (mesafe/RMSD > cutoff) | PyMOL open-source 3.1.0 `_cmd.pyd`, headless çalıştırıldı |
| AMAS korunumu | `native.conservation` | Livingstone & Barton (1993), 10 fizikokimyasal özellik (Taylor 1986) | Jalview 2.11.5.3 `Conservation` sınıfı, jar çalıştırıldı |

**Süperpozisyon:**
- PDB ve mmCIF girdisi okunur, yalnızca model 1 kullanılır.
- Atom seçimi: CA, omurga, ağır atomlar veya tüm atomlar. Zincir seçilebilir.
- Atom eşleştirme: kalıntı numarası + ekleme kodu + atom adı ya da dosya sırası.
- altloc ve HETATM işlenir (Ca²⁺ iyonu varsayılan olarak hariç tutulur). Mutasyon uyarısı verilir.
- Çıktılar: rotasyon ve öteleme, çift başına mesafe, reddetme günlüğü, `mobile_superposed.pdb`.
- Dejenere geometri (nokta, doğrusal, düzlemsel, 2 nokta, 180°) özel bir geri dönüş yolu gerektirmez. Kuaterniyon yöntemi yansıma üretmez ve matris tersi almaz. Dejenere durum ayrıca raporlanır (`fitted_shape`) ve kullanıcıya uyarı gösterilir.

**Korunum:**
- Sütun başına sembol (`0-9`, `+`, `*`, `-`), skor (0-10), korunan özellikler, boşluk yüzdesi ve özdeşlik bilgisi.
- Boşluklar `-` veya `.` olabilir. Uzunlukları farklı dizilerde, kısa dizinin bitişinden sonraki konumlar boşluk sayılır.
- Belirsiz kalıntılar Jalview'deki gibi işlenir. B, Z, J, O, U, X ve `*` için yöntem notu modülün içinde yer alıyor.

**Altyapı (UGENE'den esinlenen kısımlar):**
- `localbench.native.registry`: araçların tek kayıt yeri.
- `NativeTool` sözleşmesi: `prepare`, `run`, `files`, `evidence_results`, `table`, `estimate_mem_mb`.
- Tipli hata: `ToolError{code, message, field}`. Kodlar: `invalid_input`, `invalid_parameter`, `numerical`, `resource`, `internal`.
- Sonuç zarfı: `localbench.native-result 1.0.0`.
- `localbench.scheduler.ResourceGate`: CPU slotu ve bellek bütçesi denetimi. Hiçbir zaman sığmayacak bir iş beklemeden "resource" hatasıyla düşer.
- `JobManager` aynı iş yolunu kullanır. Yapılandırma hash'i, Guided ve Expert modlarda aynıdır ve parametre varsayılanlarını da kapsar.
- Dışa aktarma (json/csv/html/zip) ve kanıt kaydı (`localbench.evidence`) yerel araçları da destekler.

## 2. Test sonuçları
- Toplam: **388 başarılı, 1 atlanan.** Değişiklik öncesinde 115 başarılı ve 1 atlanan test vardı; EMBOSS golden testlerinin hepsi korunuyor.
- `tests/test_native_superpose.py`, 145 test:
  - PyMOL `fit` ile 111 koordinat durumu.
  - Ondalık cutoff için PyMOL `align` ile 19 durum.
  - 4 PDB yapı durumu.
  - Analitik özellikler: uygun rotasyon, simetri, minimumluk.
  - Hata türleri, altloc/HETATM/mutasyon işleme, mmCIF ile PDB eşdeğerliği.
- `tests/test_native_conservation.py`: **104/104** Jalview durumu birebir eşleşiyor. Bunlara araştırmanın 10 durumu (10/10 korundu), eşik sınırları, boşluk sınırları, B/Z/J/O/U/X/* ve 40 rastgele hizalama dahil.
- `tests/test_native_integration.py`, 13 test:
  - Kayıt defteri sözleşmesi.
  - İş motoru: varsayılanlar, aynı yapılandırmada aynı bayt çıktı, tipli hatalar.
  - Kaynak kapısı: bekleme, reddetme, düşük bellek.
  - HTTP uç noktaları, tekrarlanabilir JSON/ZIP dışa aktarma.
  - Biopython SVD çapraz kontrolü ile `cross-checked` kanıt kaydı.

## 3. Sayısal doğruluk

**Süperpozisyon**, LocalBench'e karşı PyMOL 3.1.0, toplam 129 çalıştırma:
- |ΔRMSD| en fazla **8.0e-5 Å**, medyan 4.0e-8 Å.
- Taşınan koordinatlarda en büyük sapma 9.1e-5 Å.
- En büyük farklar orijinden +1000 Å uzaktaki durumda görülüyor. PyMOL koordinatları float32 olarak sakladığı için bu beklenen bir sonuç.
- Reddetme günlüğü, yani her döngüde reddedilen atom sayısı, tüm durumlarda PyMOL ile birebir aynı.

**Korunum:** sembol dizileri tam eşleşiyor (104/104).

**Performans** (Python, tek iş parçacığı):

| İş | Süre |
|---|---|
| Süperpozisyon, 1 000 atom | 0.03 s |
| Süperpozisyon, 10 000 atom, 5 döngü | 0.45 s |
| Korunum, 1 000 dizi × 1 000 sütun | 0.67 s |

## 4. Bulunan ve belgelenen sapmalar
- **PyMOL 3.1.0 `fit`/`rms` cutoff'u tam sayıya kırpıyor.** Kaynakta `ExecutiveFit(..., int cutoff, ...)` olarak tanımlı; `align` ise ondalık değeri koruyor. Çalıştırarak da doğrulandı: `fit(cutoff=1.5)` ile `fit(cutoff=1.0)` aynı sonucu veriyor. LocalBench ondalık değeri kullanıyor (`align` semantiği). Testler `fit` oracle'ını PyMOL'ün etkin cutoff değerinde, `align` oracle'ını ise ondalık cutoff ile karşılaştırıyor.
- **Jalview B kalıntısı:** Özellik tablosunda B için satır yok ve B oy sırasında standart kalıntılardan sonra geliyor. Bu yüzden sütunda B'nin yanında başka bir kalıntı türü varsa tüm özellikler "korunmamış" sayılıyor ve skor 0 oluyor. Bytecode (`recordConservation`, `ResidueCount.AAS`) ve 44 sondalık bir deney bunu doğruladı. Araştırmadaki kör model bu durumu kaçırmıştı (2/79 rastgele durumda fark çıkmıştı). LocalBench Jalview ile uyumlu davranıyor ve bunu belgeliyor.

## 5. Kalan sınırlamalar
- Süperpozisyon katı cisim süperpozisyonudur. Dizi tabanlı eşleştirme (PyMOL `align`'ın hizalama adımı) ve esnek hizalama **eklenmedi**: PyMOL'ün hizalama puanlaması doğrulanmadı.
- Ağırlıklı fit eklenmedi, çünkü PyMOL'ün ağırlıklı yolu oracle ile doğrulanmadı.
- Yerel araçlar iş parçacığı içinde çalışır. Çalışan bir iş öldürülemez; iptal yalnızca başlamadan önce etkili olur. Süre, girdi sınırlarıyla kontrol altında tutulur: en fazla 500 000 atom, en fazla 5 000 000 hizalama hücresi.
- `mobile_superposed.pdb` yalnızca PDB girdisi için üretilir; mmCIF yazılmaz.
- Jalview'in "yalnız pozitif" (posOrNeg) seçeneği ve konsensüs ek açıklamasının sayısal değerleri (11/10) doğrulanmadığı için dahil edilmedi.
- Süperpozisyon için bağımsız çapraz kontrol yalnızca son fit'i kapsıyor (Biopython SVD). Reddetme döngüsünü bu kontrol değil, sürüm doğrulaması (PyMOL golden) kapsıyor.
- UGENE'den yalnızca kayıt defteri ve kaynak semaforu fikri alındı. Eklenti mimarisi ve iş başına iş parçacığı modeli bilinçli olarak eklenmedi (gereksiz yeniden yazım olurdu).

## 6. API

`/api/tools` listesi aynen EMBOSS araçlarını döndürmeye devam ediyor; yerel araçlar ayrı uç noktadan gelir.

| Uç nokta | Açıklama |
|---|---|
| `GET /api/tools/native` | ToolSpec + `method`, `references`, `validation`, `interface`. Parametreler EMBOSS araçlarıyla aynı şemada (`label`, `level`, `default`, `minimum`/`maximum`, `choices`, `help`). |
| `GET /api/native/examples` | Hazır sentetik girdiler: heliks, dimer, hizalama. |
| `POST /api/jobs` | `{tool:"native.superpose", params:{...}, inputs:{mobile:"<PDB/mmCIF metni>", target:"..."}}` veya `{tool:"native.conservation", inputs:{alignment:"<hizalı FASTA>"}}`. Hata durumunda 400 döner: `{error, code, field}`. `field`, UI'nin işaretleyeceği alanın adıdır. |
| `GET /api/jobs/<id>` | `results`, sonuç zarfının `result` bölümüdür. Süperpozisyon için: `rmsd`, `n_atoms`, `n_pairs`, `rejections[]`, `rotation`, `translation`, `pairs[]{mobile,target,distance,kept}`, `fitted_shape`. Korunum için: `symbols`, `columns[]{column,symbol,score,conserved_properties,gap_pct,identical}`. Ayrıca `evidence` (kanıt kaydı). |
| `GET /api/jobs/<id>/export/{json,csv,html,zip}` | Aynı yapılandırma için bayt olarak aynı dosyalar. |
| `GET /api/resources` | Kaynak kapısının durumu. |
| `GET /api/jobs/<id>/file/<ad>` | İşin kaydında adı geçen tek bir girdi/çıktı dosyası (ör. `mobile_superposed.pdb`, `target.cif`, `alignment.fasta`). Başka hiçbir ad sunulmaz (404). |

Parametre aralık/tip hataları da artık tipli döner: `{"error": "cutoff: must be <= 100.0", "code": "invalid_parameter", "field": "cutoff"}`.

Mol* görüntüleyici için: `mobile_superposed.pdb` iş çıktısıdır ve `pairs[].distance` alanı atomları renklendirmek için kullanılabilir.

## 7. Yeniden üretim
- Golden dosyaları ürün dışında üretilir; PyMOL ve Jalview LocalBench bağımlılığı değildir. Komutlar:

```
python -I validation/native/make_golden_superpose.py <REA-Research/validation/pymol>
python -I validation/native/make_golden_conservation.py <jalview-all-2.11.5.3-j1.8.jar> <jdk/bin>
```

- Oracle ikililerinin SHA-256 değerleri golden JSON dosyalarının içinde saklanır.
- Örnek veriler `examples/native/` klasöründe. Hepsi sentetiktir ve `python -m localbench.native.examples_data <dizin>` komutuyla yeniden üretilebilir.

## 8. Arayüz entegrasyonu (2026-12-06, ikinci tur)

**Eklenenler** (`applications/web/static/nativetools.js`, tek modül; `app.js`'e yalnızca 7 küçük kanca eklendi, görsel tema değişmedi):
- Kendi görünümü var: başlangıç ekranında "yapı ve hizalama araçları" altında iki kısayol, komut paletinde iki komut (Ctrl+K). Üst gezinmede düğmesi yoktur — bu araçlar açık belgeye değil kendilerine verilen dosyalara baktığı için tezgâh aleti değil, Başlangıç'tan açılan bir alandır (bkz. `tests/test_bench_layout.py`).
- Araçlar `GET /api/tools/native` ile keşfedilir; formlar spesifikasyondan üretilir. Rehberli mod: temel + standart parametreler, Türkçe açıklamalar, gizli ileri ayarların değerleri tek satırda. Uzman modu: tüm parametreler düzeylerine göre gruplanmış, ek KPI'lar, ham sonuç sekmesi, yapılandırma hash'i, İngilizce hata kodu/metni.
- Girdiler: dosya seçme, yapıştırma, sentetik örnekler (DEMO etiketli). İstemci önizlemesi (atom sayısı, zincirler, dizi/sütun sayısı) yalnızca bilgi amaçlıdır; doğrulama sunucudadır. Zincir alanı, dosyadaki zincirleri öneri listesi olarak sunar.
- Süperpozisyon sonucu: son/ilk fit RMSD, kullanılan/eşleşen/elenen çift, döngü; eleme geçmişi tablosu; atom çifti tablosu (uzaklık çubuğu, sıralama, "yalnız elenenler"); dönüşüm matrisi; taşınmış PDB indirme; Mol* içinde hedef + taşınmış yapı üst üste (iki yapı farklı renkte).
- Korunum sonucu: hizalama ızgarası, altında sembol ve skor çubuğu (Uzman: boşluk %); sütuna tıklayınca korunan özellikler ("hepsinde var" / "hiçbirinde yok" / karışık), boşluk %, özdeşlik; sütun tablosu; "Semboller ne demek?" açıklaması (*, +, 0–9, -, %3 oy kuralı, boşluk oyu). Geniş hizalamalar 100 sütunluk sayfalarla gösterilir.
- Ortak: iş durumu (kuyrukta/çalışıyor/tamamlandı/başarısız/iptal), kuyrukta iptal, hata alanının formda işaretlenmesi (gönderimde 400 ve çalışma anında `error_detail.field`), kaynak sınırı durumu (kapı durumu ile), uyarıların Türkçe karşılığı (İngilizce metin `title` içinde), CSV/JSON/HTML/ZIP dışa aktarma, kanıt kartı, yöntem/doğrulama/sınırlamalar bölümü, önceki işler listesi. Durum `localStorage`'da (`localbench-native-v1`) tutulur; iş sonuçları sunucudan yeniden okunur.

**Bu turda düzeltilen hatalar:**
- Yerel araç uyarıları iki kez raporlanıyordu (`prepare` ve `run` aynı girdiyi ayrıştırıyor) → `jobs.py` sırayı koruyarak tekilleştiriyor.
- Parametre aralık hataları (`cutoff=500`) alan bilgisi olmadan genel 400 dönüyordu → `ToolError("invalid_parameter", …, field)`.
- Kanıt kartı yerel işlerin girdisini "undefined kayıt" olarak gösteriyordu → bayt sayısı gösteriliyor (`labkit.js`).
- `nativetools.js` `app.js`'ten sonra yüklenince ilk çizimde görünmüyordu (yarış) → `app.js`'ten önce yükleniyor.
- Arayüz: alan hatası temizlenirken girdi özeti de siliniyordu; dar ekranda araç sekmeleri taşıyordu.

**Tarayıcı testleri** (yerleşik tarayıcı, http://localhost:8771): örnekler (heliks, dimer, hizalama); `cutoff=1` ile 5 döngülük eleme (tablo ve 30 çiftin tamamı API ile birebir); dimer B→A zinciri; mmCIF hedef (RMSD PDB ile aynı 1.647294) ve mmCIF hareketli (PDB indirme devre dışı); özel yükleme (farklı uzunluk + B/X); geçersiz girdiler (FASTA değil, geçersiz karakter, koordinatsız metin, olmayan zincir, `cutoff=500`, 51 MB dosya); `max_gap_pct` 0 ve 100; dört dışa aktarma biçimi (200, doğru içerik türü ve dosya adı); Mol* üst üste gösterim (PDB ve mmCIF hedef); Rehberli ↔ Uzman; sayfa yenileme ve sunucu yeniden başlatma sonrası durumun geri gelmesi; 375 px genişlik; EMBOSS akışı (ubikuitin → pepstats, kanıt "cross-checked"). Kaynak sınırı ve kuyruk görünümleri gerçek bir iş kaydı biçimi enjekte edilerek çizildi (sunucuda bu durumu oluşturmak için bellek bütçesini doldurmak gerekir; arka uç davranışı `test_failed_admission_is_reported_in_job` ile test ediliyor).

**Otomatik testler:** 394 test (393 geçer, 1 atlanır). Yeni: tipli parametre hatası, uyarı tekilleştirme, `/file/` uç noktasının yalnız kayıtlı dosyaları sunması, modülün `app.js`'ten önce yüklenmesi, istemci yardımcıları (node).

**Kalan konular:**
- Mol* görünümünde elenen atomlar işaretlenmiyor (renklendirme için Mol* eklenti API'si gerekir); tablo bu bilgiyi veriyor.
- Çalışmaya başlamış yerel iş durdurulamaz (arka uç sınırlaması); iptal düğmesi bu durumda devre dışı.
- Uçtan uca tarayıcı testleri elle/aracıyla yapıldı; depoda tarayıcı otomasyonu (Playwright vb.) yok.
- `research/state.db` sunucu testleri tarafından değiştiriliyor (önceden var olan durum); commit'e alınmadı.

## 9. Bağımsız kullanılabilirlik incelemesine göre düzeltmeler (2026-12-06, üçüncü tur)

Kaynak: dış inceleme ("LocalBench | Bağımsız ürün ve kullanılabilirlik incelemesi", 1366 × 768 ve 390 × 740). Görsel tema değişmedi, animasyon eklenmedi, bilimsel hesap değişmedi.

| # | Bulgu | Düzeltme |
|---|---|---|
| 1 | Girdi değişince eski sonuç güncelmiş gibi duruyor | Her iş kaydı girdi adını ve form parmak izini (girdiler + etkin parametreler) saklar. Form değişince sonuç "Önceki sonuç · <ad>" bandıyla soluklaşır, "Yeni girdiyle çalıştır" düğmesi çıkar. Sonuç başlığında "Girdi: <ad> · ayar özeti". |
| 2 | Üst çubuk dar ekranda taşıyor | ≤860 px'de ikincil eylemler "Menü" açılır listesinde (Esc / dışarı tıklama kapatır). 360 ve 390 px'de tüm eylemler erişilebilir, yatay taşma yok. |
| 3 | Çalıştır ve iş durumu görünmüyor | Çalıştır çubuğu formun altına yapışkan; altında iş durumu, girdi adı, ana değer ve dar ekranda "Sonuca git". 1366 × 768'de kaydırmadan görünür. |
| 4 | Kanvas düğmesi belirsiz, kapanınca yanlış bildirim | Geniş ekranda göster/gizle anahtarı (`aria-pressed`, "açık/kapalı"); gizleyince "Kanvas gizlendi · N nesne korunuyor." |
| 5 | Kanıt kartı ne kontrol edildiğini söylemiyor | "Bu çalışmada ne kontrol edildi?" cümlesi: yöntem, kapsam, girdi adı; "yalnızca referans" durumunda ikinci kontrol olmadığı açıkça yazılı. |
| 6 | Tek sonuç dar sütunda, grafik klavyeyle okunamıyor | Tek sonuç tam genişlik; bileşim çubukları Tab ile seçilir, ad ve değer grafiğin altında okunur (`aria-live`). |
| 7 | "3B karşılaştır" indirmeler arasında | RMSD değerlerinin hemen altına taşındı; dışa aktarma satırında yalnız PDB indirme kaldı. |
| 8 | Rehberli form motor sürümüyle başlıyor | Rehberli modda görev başlığı ("İki yapıyı karşılaştır" / "Hizalamadaki korunumu puanla") ve "1 · Girdiler / 2 · Ayarlar" adımları; sürüm ve parametre anahtarları "Yöntem" içindeki teknik ayrıntılara taşındı. |
| 9 | Dosya önizlemesinde 3B aç ile tezgâha alma karışıyor | "3B aç (Mol*)" (seçim gerekmez) ile "Seçili zincirleri tezgâha al" ayrıldı; uzunluk sütununun nasıl sayıldığı not edildi. |
| 10 | Kanvas açılıp kapanınca okuma konumu kayboluyor | Seçimin (ya da ilk görünen kalıntının) satır konumu ve sayfa kaydırması yeniden çizimde korunur. |
| – | AMAS hücreleri küçük, puanlanmamış sütun belirsiz | Hücreler 18 × 20 px (dokunmatikte 24 × 26); puanlanmamış sütunlar ayrı biçimde ve açıklamalı; sütun üzerine gelince vurgulanır. |

**Testler:** 395 test (394 geçer, 1 atlanır); yeni: sonucun girdiye bağlanması (parmak izi, etiket, eski kayıtlar). Tarayıcı: 1366 × 768, 390 × 740, 360 × 740 (menü, Kanvas anahtarı, konum koruma, eski sonuç bandı, grafik odağı, PDB önizleme, AMAS); konsol hatası yok.
