# ADR-005: pLannotate (GPL-3.0) — Dağıtım Kararı ve Arayüze Bağlanmama Gerekçesi

- **Durum:** **Kabul edildi — Seçenek 1 (28 Ara 2026, İbrahim Bahçeci).** pLannotate, DIAMOND ve açık
  lisanslı iki veri tabanı tam taşınabilir pakette dağıtılır; `tools/plannotate_win.py` birleşik yapıt
  olduğu için GPL-3.0 altında çıkar. Aşağıdaki "Karar (öneri)" bölümü Seçenek 2'yi öneriyordu ve tarihsel
  kayıt olarak olduğu gibi duruyor: gerekçesi yazıldığı gün geçerliydi, sonradan geçersiz kaldı
  (bkz. "Önerinin neden geçersiz kaldığı").
- **Uygulamadaki durum (26 Ara 2026 yayın denetimi, olgu kaydı):** Bu ADR Seçenek 2'yi
  (pakette pLannotate yok) öneriyor, ama `tools/build_full_portable.py` fiilen **Seçenek 1'i uyguluyor**:
  tam taşınabilir pakette pLannotate, DIAMOND ve açık lisanslı iki veri tabanı (Swiss-Prot CC BY 4.0,
  Rfam CC0) bulunuyor; lisansı belirsiz SnapGene/FPbase derlemeleri hem paketten hem kaynak arşivinden
  çıkarılıyor ve paket yazıldıktan sonra denetleniyor. GPL-3'ün istediği lisans metni ve karşılık gelen
  kaynak arşivi pakete konuyor (`toolchains/plannotate/licenses`, `.../source`). **Temel** paket (`tools/build_portable.py`)
  pLannotate içermiyor. Yani uygulama bu ADR'nin önerisinin ilerisine geçmişti; 28 Aralık 2026'da verilen
  karar kodun fiilî davranışını onayladı, böylece ikisi arasındaki çelişki kapandı.
- **Tarih:** 2026-12-25
- **Paket:** P1-5 "pLannotate otomatik plazmit anotasyonu" — **bu pakette kod yazılmadı, bilerek.**
- **İlgili kayıtlar:** `THIRD_PARTY_NOTICES.md` ("Ürün kararı bekleyen"), `library/adr/ADR-002`
  (madde 22 Ara 2026 denetimi), `tests/test_license_boundary.py`, `tools/plannotate_win.py`,
  `tools/setup_plannotate.py`

## Bağlam: elimizde ne var

pLannotate 1.2.5 bu makinede kurulu ve çalışıyor. Kurulum `toolchains/plannotate/` altında,
git-ignore'lu; `tools/setup_plannotate.py` her indirmeyi sabit sürüm ve özetle kuruyor.
Çalıştırma pLannotate'in **kendi yorumlayıcısıyla**:

```
toolchains\plannotate\venv\Scripts\python.exe tools\plannotate_win.py plazmit.fa cikti_klasoru
```

Doğrulama (10 Aralık 2026, danışman özeti v3): pLannotate'in kendi 10 örnek plazmidi, geliştiricilerin
Linux'ta kaydettiği beklenen anotasyonlarla **10/10 birebir** — koordinat, özdeşlik yüzdesi, dizi, ad.
Dört arama motoru da kapsandı (SnapGene/blastn, Swiss-Prot ve FPbase/DIAMOND, Rfam/Infernal). Ağ
bağlantısı denemesi: 0. Windows'ta dört uyumsuzluk pLannotate koduna dokunulmadan, kendi
sarmalayıcımızda giderildi (kilitli geçici dosyalar, `shlex` ters eğik çizgileri, araç yolları, 8191
karakterlik komut satırı sınırını aşan Swiss-Prot ad araması).

Yani **teknik iş bitmiş durumda.** Kalan tek engel hukuki, ve iki ayrı engel var; sık sık birbirine
karıştırılıyor.

## Birbirine karıştırılan üç soru

**A. Kendi makinemizde kullanmak.** GPL-3 serbest bırakır: dağıtım yoksa yükümlülük de yoktur. Bugünkü
durum budur ve hiçbir şey engellemiyor. Bitirme savunmasında anotasyon göstermek isteniyorsa, bu
makinede çalıştırıp çıktısını göstermek **bugün mümkün** ve hiçbir karara bağlı değil.

**B. Taşınabilir pakete koyup dağıtmak.** Burada GPL-3 yükümlülükleri doğar: dağıtılan sürümün tam
karşılık gelen kaynağı, lisans metni ve — asıl mesele — **`tools/plannotate_win.py`'nin kendisi.** Bu
dosya GPL-3 modüllerini aynı süreçte `import` ediyor ve iç ayrıntılarını yamalıyor; birleşik yapıttır.
22 Aralık denetiminin düzelttiği yanlış ifade tam buydu ("ayrı süreç, hiçbir şey gömülmedi" — motor
için doğru, o dosya için değil). Paket bu dosyayla birlikte dağıtılırsa, dosyanın GPL-3 altında
çıkması beklenir. LocalBench'in **motoru ve web uygulaması** bu sorunun dışında: `engine/` ve
`applications/` altında tek bir `import plannotate` yok ve `tests/test_license_boundary.py` bunu her
koşuda denetliyor. Sınır gerçek, yazılı ve test edilmiş durumda.

**C. Veri tabanlarını dağıtmak.** Bu soru GPL'den **bağımsızdır** ve B'ye "evet" densin ya da
denmesin yine önümüzde durur. Swiss-Prot CC BY 4.0, Rfam CC0 — ikisi de açık. Ama pLannotate'in
varsayılan veri tabanlarındaki **SnapGene ortak özellikler derlemesi ve FPbase derlemesinin lisansı
belirtilmemiş.** Lisansı belirsiz bir derlemeyi yeniden dağıtmak, GPL ne derse desin, yapılmaz.
Veri tabanı olmadan pLannotate hiçbir şey anote etmez; yani C çözülmeden B'nin pratik bir anlamı yok.

**Boyut, dördüncü ve sessiz engel:** `toolchains/plannotate/` diskte 2,5 GB (venv 1,4 GB, indirilenler
752 MB, derleme 195 MB, Infernal 28 MB). Taşınabilir paketin açılmış hali hâlihazırda ~1,8 GB ve
pLannotate'i içeriyor. Bir bitirme teslimi için bu, kendi başına gözden geçirilmesi gereken bir
maliyet (bkz. P0-4).

## Önerinin neden geçersiz kaldığı (28 Ara 2026)

Aşağıdaki öneri, Seçenek 1'i iki gerekçeyle eliyordu: veri tabanı sorunu (C) çözülemez, ve araç veri
tabanısız hiçbir şey anote etmez. İkisi de artık doğru değil:

- **C bölünerek çözüldü.** Lisansı belirsiz iki derleme (SnapGene ortak özellikler, FPbase) hem paketten
  hem pLannotate kaynak arşivinden çıkarıldı; pakete yalnızca açık lisanslı Swiss-Prot (CC BY 4.0) ve
  Rfam (CC0) kondu. `tools/build_full_portable.py` paketi yazdıktan sonra arşivlerin içi dahil denetliyor
  ve iki derlemeden biri bulunursa zip üretmiyor; `tests/test_portable_package.py` aynı kuralı sınıyor.
- **Araç bu iki veri tabanıyla çalışıyor.** 27 Aralık 2026 bileşen kontrolünde paketin kendi kopyası iki
  örnek plazmidi birebir anote etti. Dört veri tabanlı tam kurulum 30 özellik buluyor, pakete giren iki
  veri tabanıyla 16 — daha az, ama çalışır ve paket bunu kullanıcıya söylüyor.

Geriye tek bir gerçek soru kaldı, ve o hukuki: `tools/plannotate_win.py` pakete girdiği için GPL-3.0
altında çıkar. LocalBench'in motoru ve web uygulaması bunun dışında kalır — `engine/` ve `applications/`
altında tek bir `import plannotate` yoktur ve `tests/test_license_boundary.py` bunu her koşuda denetler.
**İbrahim Bahçeci 28 Aralık 2026'da Seçenek 1'i seçti.** Kararın kendisi yukarıdaki durum satırındadır;
aşağıdaki bölüm, o karardan önceki öneri olarak değişmeden duruyor.

## Karar (öneri — 25 Ara 2026, Seçenek 1 lehine aşıldı)

**Öneri: Seçenek 2 — isteğe bağlı, paketle dağıtılmayan dış araç.** Gerekçe: A zaten serbest ve
savunmada ihtiyacımız olan tek şey o; B ve C birlikte çözülmeden dağıtım yapılamaz; C'nin çözümü
bizde değil (SnapGene/FPbase derleme lisansları). Teslim takvimi, çözümü bizde olmayan bir engele
bağlanmamalı.

| Seçenek | Ne demek | Sonuç |
| --- | --- | --- |
| **1. Pakete koy, GPL-3'e uy (SEÇİLDİ, 28 Ara 2026)** | pLannotate + DIAMOND + `plannotate_win.py` dağıtılır, karşılık gelen kaynak sağlanır, sarmalayıcı GPL-3 altına çıkar | *25 Aralık'taki değerlendirme:* veri tabanı sorunu (C) çözülmez, araç veri tabanısız çalışmaz, paket büyür — "bugün uygulanamaz". *Düzeltme:* C bölünerek çözüldü, araç açık lisanslı iki veri tabanıyla çalışıyor; paketin %76'sı (403 MB) pLannotate'tir |
| **2. İsteğe bağlı dış araç (önerilen)** | Paket pLannotate içermez; `tools/setup_plannotate.py` depoda kalır, isteyen kendi makinesine kurar; LocalBench arayüzü anotasyon sunmaz | GPL-3 dağıtım yükümlülüğü doğmaz, birleşik yapıt dağıtılmaz, veri tabanı sorunu ortadan kalkar, paket küçülür. Savunmada araç bu makinede gösterilebilir |
| 3. Tamamen çıkar | Sarmalayıcı ve kurulum betiği de silinir | 10/10 doğrulanmış çalışan iş çöpe gider; hiçbir hukuki kazanç yok (dağıtılmayan kod yükümlülük doğurmaz) |
| 4. Kendi anotasyon aracımızı yaz | Açık lisanslı özellik derlemesi + `native.blast` | Gerçek çözüm ama bitirme kapsamı dışı; açık lisanslı bir plazmit-özellik derlemesi bulmak ayrı bir iştir |

### Bu paketin kod kararı

**`native.plannotate` aracı yazılmadı, arayüze düğme eklenmedi, `localbench.native.registry`'ye kayıt
girilmedi.** Bunu yapmak, kararı sessizce vermek olurdu: arayüzde görünen bir özellik, LocalBench'in
sunduğu şeyin parçasıdır; o noktadan sonra "isteğe bağlı dış araç" demek inandırıcı değildir. Ayrıca
bir `native.plannotate` sarmalayıcısı zorunlu olarak `engine/` içinde yaşardı ve bugün test edilen GPL
sınırını ya kırardı ya da sınırı anlamsızlaştıran bir alt süreç köprüsüne dönüşürdü.

### Karar verildi: ne yapıldı (28 Ara 2026)

Seçenek 1 seçildi. `THIRD_PARTY_NOTICES.md`'de pLannotate, DIAMOND ve veri tabanı satırları "dağıtım kararı
gerekir"den "dağıtılan pakete giriyor, GPL-3 yükümlülükleri karşılanıyor"a taşındı; açık soru listesinden
pLannotate/DIAMOND maddesi çıkarıldı. Paketleme tarafında değişiklik gerekmedi: lisans metinleri
(`toolchains/plannotate/licenses`, 47 dosya) ve karşılık gelen kaynak arşivi
(`toolchains/plannotate/source/pLannotate-fa77888-veri-cikarildi.tar.gz`, 27,2 MB, neyin neden çıkarıldığı
`KAYNAK-NOTU.txt`'de commit karmasıyla yazılı) zaten pakette. `native.plannotate` aracı hâlâ yazılmadı ve
arayüzde düğmesi yok; bu ayrı bir ürün kararıdır ve bu ADR onu kapsamaz.

### Diğer seçenekler seçilseydi ne yapılacaktı

- **2 seçilseydi:** `THIRD_PARTY_NOTICES.md`'de pLannotate/DIAMOND satırları "ürün kararı bekleyen"den
  "kurulu ama dağıtılmayan geliştirme aracı"na taşınır; `tools/package.py` bir testle
  `toolchains/plannotate` dışlandığını doğrular (P0-4'e madde); README'de kurulum isteğe bağlı bölümde
  anlatılır. Kod değişikliği bundan ibarettir.
- **4 seçilseydi:** yeni paket, yeni plan; bu ADR kapanırdı.

## Doğrulama

Bu ADR kod değiştirmiyor; dayandığı sınır şu testlerle korunuyor (28 Aralık 2026, `pytest -q` →
**1368 passed**):

- `tests/test_license_boundary.py::test_the_application_process_never_imports_a_gpl_tool` —
  `engine/` ve `applications/` altında `plannotate` veya `primer3` `import`'u yok.
- `...::test_files_that_do_import_a_gpl_tool_are_known_and_marked` — GPL modülü kendi sürecine alan
  dosyalar tam olarak dört tanedir; listeye yeni bir dosya eklenirse test düşer.
- `...::test_every_file_that_imports_a_gpl_tool_states_that_it_is_a_combined_work` — bu dört dosyanın
  her biri birleşik yapıt olduğunu kendi docstring'inde söylemek zorunda.
- `...::test_notices_do_not_claim_the_wrapper_embeds_nothing` — 22 Aralık'ta düzeltilen yanlış ifade
  geri gelemez.
