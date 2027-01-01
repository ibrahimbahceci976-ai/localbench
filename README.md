# LocalBench — Herkes İçin Biyoinformatik

Tamamen **çevrimdışı** çalışan, yalnızca CPU kullanan moleküler biyoloji çalışma tezgâhı: plazmit haritası,
restriksiyon ve klonlama planlama, primer tasarımı ve kalite denetimi, PCR / Gibson / Golden Gate kurgusu,
Sanger izi okuma, hizalama, yerel BLAST ve protein analizi — hepsi kendi bilgisayarınızda.

Sunucu yalnızca `127.0.0.1` dinler, hiçbir dizi dışarı çıkmaz, hiçbir bulut servisi veya ücretli API
kullanılmaz. Bu bir tercih değil, **mimarinin kuralıdır**: ağ çağrısı yapan tek bir kod yolu yoktur.

> Bitirme projesi. Kodun tamamı bu depodadır; bilimsel sonuçları üreten yerleşik yazılımlar (EMBOSS,
> Biopython, pydna, Primer3, BLAST+) değiştirilmeden çalıştırılır ve sonuçları **her koşuda** bağımsız bir
> referansa karşı yeniden ölçülür.

![LocalBench tezgâhı: üst sırada dört yer, açık belgenin üstünde yalnız o belgeye uygulanabilen aletler, altta iki analiz sonucu](docs/img/tezgah.jpg)

Açık belgenin üstündeki sıra, **o belgeye uygulanabilen** aletleri gösterir: protein açıkken plazmit
haritası ekranda yoktur, DNA açıkken `pepstats` yoktur. Üst sıra yalnızca dört yer taşır —
Başlangıç, Tezgâh, Kanvas, Envanter. Ayrımın nesi nereye ait olduğu [Arayüz](#arayüz) bölümünde.

![İki sonucun kanıt kartı yan yana: soldaki "bağımsız kontrol: uyumlu", sağdaki "ikinci kontrol yok · yalnızca referans motor"](docs/img/kanit-karti.jpg)

Her sonucun altında bir kanıt kartı vardır ve **ne kadarının doğrulandığını olduğu gibi söyler**. Yukarıda
soldaki `pepstats` sonucu bağımsız bir motorla karşılaştırıldı ve uyuştu; sağdaki `iep` için karşılaştırılacak
ikinci bir motor yok, kart da bunu "yalnızca referans motor" diye yazıyor. Doğrulanmamış bir sayı hiçbir
yerde doğrulanmış gibi gösterilmez.

![Primer sonucunun yanında açılan "Neden?" çekmecesi: üç hazır sorudan ilki seçili, kuralın seçtiği altı kanıt satırı kimlikleriyle (R1–R6) birebir kartın metniyle listelenmiş, altta "kartın yapısından seçildi (model kullanılmadı) · 6 kanıt satırı gösterildi, 0 gösterilmedi"](docs/img/neden-asistani.png)

Her sonucun yanında bir **"Neden?"** çekmecesi açılır ve kartın hangi satırlarının soruyu cevapladığını
gösterir. Arayüzdeki üç hazır soru (*bu sonuç ne anlatıyor · ne kadar güvenilir · neyi ölçmüyor*) **modele
hiç sorulmaz**: satırları kartın yapısından kuralla seçilir, cevap 0 s'de gelir ve model kurulu olmasa da
çalışır. Çekmece cevabı kesmez — soruya düşen satırların hepsini gösterir. Ölçümdeki **6 / 6** bir isabet
oranı değildir: kural, beklenen satırları tanımı gereği seçer; sayı yalnız kuralın beklenen listeyle
tutarlı kaldığını gösteren bir **tutarlılık testidir**.

İsteğe bağlı **yerel** bir dil modeli (Ollama / llama-server, 3B Q4, ücretli API yok) kartın satırlarını
serbest metin sorularında da seçebilir; bu kol bugün **yalnız ölçümde** koşar, arayüzde ve `/api/why`'de
serbest soru yoktur. Model **cümle yazmaz**: yalnız kanıt satırı kimliği seçer (`R1, V1…`), ekranda görünen
satırları kod karttan birebir kopyalar. Bu yüzden uydurulmuş bir sayı, birim ya da yargı ekrana yapısal
olarak çıkamaz. Geriye kalan yanılma payı **seçimdedir**: model soruyla ilgisiz ama gerçek bir satırı
gösterebilir (ölçümde 4 vaka) ya da cevabı kartta dururken "KANIT YOK" diyebilir (1 vaka) — bu makinede
serbest metin sorularında ölçülen sonuç **7 / 12**'dir. Aynı üç hazır soru modele sorulsaydı **2 / 6** idi
ve geçen iki vaka prompt'un içindeki çözülmüş örneğin kendisiydi; kural kolu bu yüzden var. Ölçülen
sonuçlar: [`validation/ai_eval/REPORT.md`](validation/ai_eval/REPORT.md). Katman yalnız `127.0.0.1`
konuşur, yönlendirme izlemez ve `-cloud` etiketli (makine dışında cevaplanan) model adlarını reddeder.

## Ölçülen durum

| | |
|---|---|
| Kendi araçlarımız | **15** (`native.*`) |
| EMBOSS geçiş araçları | **5** (`pepstats`, `iep`, `pepinfo`, `needle`, `water`) |
| Dondurulmuş beklenti (golden) | **844**, 13 dosyada |
| EMBOSS karşılaştırma durumu | **23** |
| Otomatik test | **1548** (`tools/make_poster_pack.py`, 1 Oca 2027) |
| Her işte bağımsız motorla karşılaştırılan araç | **13 / 15** |
| Dış ağ çağrısı | **0** |

Bu sayılar elle yazılmadı: `tools/make_poster_pack.py` depoyu okuyup ölçer ve
[`reports/poster/`](reports/poster/) altına yazar. Araç araç doğruluk tablosu:
[`reports/poster/dogruluk-tablosu.md`](reports/poster/dogruluk-tablosu.md).

## Kanıt kartı — projenin omurgası

Her iş sonucu bir **kanıt kartı** ile birlikte döner (`GET /api/jobs/<id>/evidence`). Kart bir mühür değildir;
karşılaştırmanın **sonucunu** taşır:

* `verification.status = cross-checked` → bağımsız motor bu iş için gerçekten çalıştı ve sonuç uyuştu.
* `verification.status = reference-only` → bağımsız motor bu iş için çalışmadı; karşılaştırma yalnızca
  dondurulmuş beklenti dosyasında durur. Kart bunu `executed: false` diye yazar, uyumlu göstermez.

Beş aşamalı zincirin çalıştırılmış hâli: [`reports/poster/kanit-zinciri.md`](reports/poster/kanit-zinciri.md).

Hangi aracın hangi bağımsız referansa karşı ölçüldüğü (özet):

| Araç | Bağımsız referans |
|---|---|
| Primer tasarımı, primer QC, mutagenez | Biopython `MeltingTemp.Tm_NN` (0,05 °C içinde), primer3 2.4.0 |
| PCR, Gibson, Golden Gate, ligasyon | pydna 5.5.7 (`Anneal`, `Assembly`, `restriction_ligation_assembly`) |
| Restriksiyon haritası | `Bio.Restriction` (Biopython 1.85) |
| ORF, kodon, accession, Sanger | Biopython 1.85 (`translate`, `SeqIO` `abi`/`genbank`/`swiss`) |
| Çoklu hizalama | `Bio.Align.PairwiseAligner` (her yaprak çifti) |
| Korunum | Jalview 2.11.5.3 (`jalview.analysis.Conservation`) |
| Yapı süperpozisyonu | PyMOL open-source 3.1.0 (başsız) |
| Protein araçları | EMBOSS 6.6.0 resmî ikilileri |
| Yerel BLAST | BLAST+ referans uygulamasının kendisi |

Ticari yazılımlarla (SnapGene, Geneious) karşılaştırma **kurulmadı**: karşılaştırmalar yalnız açık kaynak
araçlarla yapılır. Gerekçe: [`library/adr/`](library/adr/).

## Arayüz

Tek sayfa, vanilla JavaScript, derleme adımı yok. Her bölüm hem **Rehberli** hem **Uzman** modda çalışır ve
ikisi de aynı API'yi kullanır.

Arayüz üç şeyi birbirinden ayırır, çünkü hepsini tek bir düğme sırasına dizmek onsekiz eş düğme üretiyordu:

**Yerler** — gidip kaldığınız dört ekran, üst sırada:

> Başlangıç · Tezgâh · Kanvas · Envanter

**Aletler** — açık belge üzerinde çalışırlar, bu yüzden belge olmadan anlamsızdırlar; yerleri tezgâhın
üstündeki alet sırasıdır. Tezgâh **yalnızca o belgeye uygulanabilen aletleri** gösterir: DNA açıkken
plazmit haritası vardır ve `pepstats` yoktur, protein açıkken tersi geçerlidir. Hangi aleti
kullanabileceğinizi aramazsınız; tezgâh söyler.

> DNA: Harita · PCR / Kurgu · Mutagenez · Primer QC · Kodon · Sanger · Dönüştür
> Protein: Profil · pI · Tara
> İkisi de: İkili hizala (needle/water) · Çoklu hizala · BLAST · Kırp · Kanvas

**Alanlar** — girdisini kendi ekranında alır, açık belgeye bakmazlar; Başlangıç'tan açılırlar:

> Kes-yapıştır klonlama · Karşılaştır · Accession denetimi · Laboratuvar hesapları ·
> Yapı süperpozisyonu · Protein korunumu · Protokol

Bu ayrımı [`tests/test_bench_layout.py`](tests/test_bench_layout.py) denetler: üst sıraya bir alet
eklenirse, bir alet var olmayan bir görünüme işaret ederse ya da bir görünüme hiçbir yerden
ulaşılamıyorsa test düşer.

Gizlilik kuralı: DNA ve primer dizileri tarayıcı belleğinde kalır, `localStorage`'a **yazılmaz**; orada
yalnızca görünüm tercihleri (etkin araç, yoğunluk, renk şeması gibi) ve dizi taşımayan araç parametreleri
(eşik, döngü sayısı, zincir kimliği gibi) durur. Dizi alan her parametre — yapı, hizalama, kalıp DNA,
mutagenezde `new_bases` — girdi sayılır ve kalıcı belleğe hiç uğramaz. Bunun
sonucu açıktır: sayfayı yenilediğinizde açık belgeler ve yapıştırdığınız girdiler gider, işler sunucuda
kalır. Protokol görünümü tek istisnadır; oradaki dizi, tarayıcı oturumu bitince silinen `sessionStorage`'da
tutulur ve bunu panelin kendisi de söyler. Kural testlerle denetlenir: [`tests/test_app_storage.py`](tests/test_app_storage.py)
gerçek `app.js`'i sahte bir depolama üzerinde çalıştırıp yazılanı okur, panellerin kendi testleri de aynısını
yapar; eski bir sürümün bıraktığı dizi, sayfa açılırken silinir.

## Kurulum ve çalıştırma

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # pytest + Biopython
.venv\Scripts\python.exe -m pip install -r requirements-lib.txt   # klonlama/primer araçları (isteğe bağlı)
.venv\Scripts\python.exe applications/web/server.py
```

Ardından http://127.0.0.1:8770 (veya `LocalBench.bat`).

Sunucu yalnızca standart kütüphaneyi kullanır. Bilimsel kütüphaneler (Biopython, pydna, primer3-py,
DNA Chisel, PyMOL …) yalnız ilgili araç çağrıldığında yüklenir; kurulu değilse o araç `unavailable` der ve
HTTP 503 döner, sunucu çalışmaya devam eder.

EMBOSS ikilileri boyut nedeniyle depoda değildir; yeniden derlemek için:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/msys.ps1 "bash tools/build_emboss.sh"
```

Kaynak sürümleri `sources/LOCK.json` içinde sha256 ile kilitlidir.

### Kurulum gerektirmeyen taşınabilir paket

```powershell
.venv\Scripts\python.exe -X utf8 tools/build_full_portable.py
```

`exports/LocalBench_tasinabilir_tam.zip` üretir: gömülü Python 3.11, bütün bilimsel kütüphaneler, EMBOSS
ikilileri ve örnek veriler. Başka bir Windows makinesinde açıp `LocalBench.bat` çalıştırmak yeterlidir.
Paket kendi kendini sınar: `python\python.exe -s tools\portable_check.py` → bileşen bileşen rapor.
Paket üretimi, içine kişisel veri veya lisansı belirsiz veri tabanı sızmadığını denetler ve bulgu varsa durur.

## Test

```powershell
.venv\Scripts\python.exe -m pytest          # 1548 test, 4–7 dakika (makine yüküne göre)
.venv\Scripts\python.exe -m pytest tests/test_native_primer.py -q
```

Testler üç katmanı birden tutar: motor (altın dosyalara karşı), HTTP API (gerçek sunucuya karşı) ve panel
JavaScript'i (Node ile gerçek panel kaynağı yüklenerek; Node yoksa atlanır).
`tests/test_license_boundary.py` GPL lisanslı modüllerin `engine/` ve `applications/` içine sızmasını
engeller.

## Klasör yapısı

| Klasör | İçerik |
|---|---|
| `engine/localbench` | Motor: iş yöneticisi, araç kaydı, kanıt kartı, çapraz denetim, CLI |
| `engine/localbench/native` | Kendi 15 aracımız (`base.py` araç sözleşmesini tanımlar) |
| `applications/web` | Sunucu (yalnız stdlib) ve arayüz |
| `tests` | 1548 pytest testi |
| `references/golden` | Dondurulmuş beklentiler (altın çıktılar) |
| `reports/poster` | Depodan ölçülen doğruluk tablosu ve kanıt zinciri |
| `library/adr` | Mimari karar kayıtları (neden böyle yapıldı) |
| `tools` | Paketleme, altın küme üretimi, poster paketi, EMBOSS derlemesi |
| `examples` | Hocanın deneyebileceği hazır veri setleri |

Depoya girmeyenler: `.venv`, `toolchains`, `sources/emboss`, `references/emboss-*`, `exports`,
`applications/jobs`.

## Sınırlar (açıkça)

* Bilimsel algoritmaların çoğu bizim değildir; EMBOSS, Biopython, pydna, Primer3 ve BLAST+'a aittir. Bizim
  katkımız **güvenilir entegrasyon, bağımsız doğrulama ve kullanılabilirlik** katmanıdır.
* Restriksiyon haritası ve korunum araçlarında bağımsız motor her işte çalışmaz; kartları bunu söyler.
* pLannotate (plazmit otomatik etiketleme) kuruldu ve doğrulandı. **Temel** taşınabilir pakette yoktur;
  **tam** taşınabilir pakette vardır ve GPL-3 gereği lisans metni ile karşılık gelen kaynak arşivi yanında
  taşınır. Dört arama veri tabanından yalnızca açık lisanslı ikisi (Swiss-Prot CC BY 4.0, Rfam CC0)
  pakettedir; lisansı belirtilmemiş SnapGene ve FPbase derlemeleri konmamıştır, bu yüzden anotasyon tam
  kurulumdan daha az özellik bulur. Dağıtım kararının gerekçesi: [`ADR-005`](library/adr/ADR-005-plannotate-gpl3-dagitim-karari.md).
* Accession araçları **hiçbir adrese bağlanmaz**; biçim denetimi, indirme planı ve indirilmiş kaydın
  denetimini yapar ([`ADR-004`](library/adr/ADR-004-accession-kayit-masasi-canli-getirme-yok.md)).
* Biyolojik doğruluğun uzmanca değerlendirilmesi ayrı bir iştir ve bu depodaki tabloların kapsamında
  değildir.
* Referans derleme ve paket Windows x64'te doğrulandı; Linux kapsayıcı tarifi hazırdır ama çalıştırılmadı.

## Lisans ve kaynaklar

LocalBench'in **kendi** kaynak kodu [MIT Lisansı](LICENSE) ile yayımlanır.

Bu yalnızca bu depoda yazılmış kodu kapsar. Birlikte kullanılan ya da paketlenen üçüncü taraf
bileşenler kendi lisanslarında kalır ve bazıları copyleft'tir (EMBOSS GPL-2.0, primer3-py
GPL-2.0-or-later, pLannotate ve DIAMOND GPL-3.0). Bir dağıtım paketi bu bileşenlerden birini
içeriyorsa, o bileşenin lisans metnini ve kaynak yükümlülüklerini de taşımak zorundadır; MIT bu
yükümlülükleri ortadan kaldırmaz. Ayrıntı ve bileşen bazında durum:
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
Bilimsel temel ve kaynakça: [`SCIENTIFIC_GUIDE.md`](SCIENTIFIC_GUIDE.md).
Doğrulama raporu: [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md).
Mimari: [`library/ARCHITECTURE.md`](library/ARCHITECTURE.md).
