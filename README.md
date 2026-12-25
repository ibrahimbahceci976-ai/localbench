# REA-Lab — Herkes İçin Biyoinformatik

Tamamen **çevrimdışı** çalışan, yalnızca CPU kullanan moleküler biyoloji çalışma tezgâhı: plazmit haritası,
restriksiyon ve klonlama planlama, primer tasarımı ve kalite denetimi, PCR / Gibson / Golden Gate kurgusu,
Sanger izi okuma, hizalama, yerel BLAST ve protein analizi — hepsi kendi bilgisayarınızda.

Sunucu yalnızca `127.0.0.1` dinler, hiçbir dizi dışarı çıkmaz, hiçbir bulut servisi veya ücretli API
kullanılmaz. Bu bir tercih değil, **mimarinin kuralıdır**: ağ çağrısı yapan tek bir kod yolu yoktur.

> Bitirme projesi. Kodun tamamı bu depodadır; bilimsel sonuçları üreten yerleşik yazılımlar (EMBOSS,
> Biopython, pydna, Primer3, BLAST+) değiştirilmeden çalıştırılır ve sonuçları **her koşuda** bağımsız bir
> referansa karşı yeniden ölçülür.

## Ölçülen durum

| | |
|---|---|
| Kendi araçlarımız | **15** (`native.*`) |
| EMBOSS geçiş araçları | **5** (`pepstats`, `iep`, `pepinfo`, `needle`, `water`) |
| Dondurulmuş beklenti (golden) | **843**, 14 dosyada |
| EMBOSS karşılaştırma durumu | **23** |
| Otomatik test | **1340** (`pytest -q`, tamamı geçiyor) |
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
ikisi de aynı API'yi kullanır:

Başlangıç · Tezgâh · Kanvas · Harita · Klonlama · Yapı & hizalama · Protokol · Karşılaştır · Hesaplar ·
Envanter · Kodon · Primer QC · Mutagenez · Sanger · PCR / Kurgu · Hizalama · BLAST · Accession

Gizlilik kuralı: DNA ve primer dizileri tarayıcı belleğinde kalır, `localStorage`'a **yazılmaz**; orada
yalnızca birkaç görünüm tercihi durur (her panelin testi bunu doğrular).

## Kurulum ve çalıştırma

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # pytest + Biopython
.venv\Scripts\python.exe -m pip install -r requirements-lib.txt   # klonlama/primer araçları (isteğe bağlı)
.venv\Scripts\python.exe applications/web/server.py
```

Ardından http://127.0.0.1:8770 (veya `REA-Lab.bat`).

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

`exports/REA-Lab_tasinabilir_tam.zip` üretir: gömülü Python 3.11, bütün bilimsel kütüphaneler, EMBOSS
ikilileri ve örnek veriler. Başka bir Windows makinesinde açıp `REA-Lab.bat` çalıştırmak yeterlidir.
Paket kendi kendini sınar: `python\python.exe -s tools\portable_check.py` → bileşen bileşen rapor.
Paket üretimi, içine kişisel veri veya lisansı belirsiz veri tabanı sızmadığını denetler ve bulgu varsa durur.

## Test

```powershell
.venv\Scripts\python.exe -m pytest          # 1340 test, ~4 dakika
.venv\Scripts\python.exe -m pytest tests/test_native_primer.py -q
```

Testler üç katmanı birden tutar: motor (altın dosyalara karşı), HTTP API (gerçek sunucuya karşı) ve panel
JavaScript'i (Node ile gerçek panel kaynağı yüklenerek; Node yoksa atlanır).
`tests/test_license_boundary.py` GPL lisanslı modüllerin `engine/` ve `applications/` içine sızmasını
engeller.

## Klasör yapısı

| Klasör | İçerik |
|---|---|
| `engine/rea` | Motor: iş yöneticisi, araç kaydı, kanıt kartı, çapraz denetim, CLI |
| `engine/rea/native` | Kendi 15 aracımız (`base.py` araç sözleşmesini tanımlar) |
| `applications/web` | Sunucu (yalnız stdlib) ve arayüz |
| `tests` | 1340 pytest testi |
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
* pLannotate (plazmit otomatik etiketleme) kuruldu ve doğrulandı ama **pakete konmadı**: GPL-3 dağıtım
  yükümlülükleri ve veri tabanı lisansı belirsizliği nedeniyle ([`ADR-005`](library/adr/ADR-005-plannotate-gpl3-dagitim-karari.md)).
* Accession araçları **hiçbir adrese bağlanmaz**; biçim denetimi, indirme planı ve indirilmiş kaydın
  denetimini yapar ([`ADR-004`](library/adr/ADR-004-accession-kayit-masasi-canli-getirme-yok.md)).
* Biyolojik doğruluğun uzmanca değerlendirilmesi ayrı bir iştir ve bu depodaki tabloların kapsamında
  değildir.
* Referans derleme ve paket Windows x64'te doğrulandı; Linux kapsayıcı tarifi hazırdır ama çalıştırılmadı.

## Lisans ve kaynaklar

Üçüncü taraf bileşenlerin lisansları ve dağıtım durumu: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
Bilimsel temel ve kaynakça: [`SCIENTIFIC_GUIDE.md`](SCIENTIFIC_GUIDE.md).
Doğrulama raporu: [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md).
Mimari: [`library/ARCHITECTURE.md`](library/ARCHITECTURE.md).
