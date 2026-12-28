# REA_NEXT_STATUS — 2026-12-06

Dal: `gece/2026-12-06-rea-next` (temel: `main` e7d5182). `main` ve 7 Aralık gösterim sürümü **değiştirilmedi**.
Push / PR / ücretli çağrı yapılmadı. Diğer dallar (`gece/2026-12-02-ci-pytest`, `gece/2026-12-04-protparam-xcheck`) dokunulmadı.

## 0. Başlangıç
- Depo: tek commit (`LocalBench ilk yükleme`), çalışma ağacı temiz. Başlangıç testi: **65 geçti / 0 kaldı** (25 s).
- Görev emri ile depo arasındaki fark: emirde geçen **Primer3, "Molecular Workbench", "Research Canvas"** bu depoda
  yok. Mevcut: EMBOSS 6.6.0 (pepstats, iep, pepinfo, needle, water), "Living Laboratory" arayüzü (tezgâh + kanvas,
  Adaptive Focus = `F.op`). Primer3 çalışması olmadığı için ona dokunulmadı; EMBOSS golden testleri korundu.
- `D:\rea-main.zip` = **REA: Reverse Engineer Anything** (morluto/rea, MIT, v7.0.0). Biyoinformatik değil, ajanlar için
  tersine mühendislik aracı. Kanıt kaydı tasarımı için kullanıldı, ürüne gömülmedi; CLI/MCP kurulamadı (dist yok,
  Node ≥24.22.1 gerekiyor, makinede 24.13.0). Ayrıntı: `tools/rea/README.md`.

## P0 — Güvenli dosya deneyimi ✅
Bulunan ve düzeltilen hatalar (Python + tarayıcı):
1. Türkçe noktasız **'ı'** `upper()` ile **'I'** oluyordu → geçersiz harf sessizce geçerli kalıntıya dönüşüyordu. ASCII-yalnız büyütme.
2. Eski Mac **CR** satır sonları satırları birleştiriyordu (`>x\rACGT` başlık oluyordu). Normalize edildi.
3. Python tarafında **UTF-8 BOM** FASTA'yı bozuyordu.
4. Tarayıcı çoklu FASTA'da **boş kayıtları sessizce atıyordu** → artık önizlemede hata olarak gösteriliyor.
5. (Önceden var olan) Windows'ta `job.json` okunurken `os.replace` "Erişim engellendi" → biten iş **"başarısız"** görünüyordu (tam takımda ~1/3 sıklıkla). Yeniden deneme eklendi; 5/5 tam çalıştırma temiz.

Yeni: `engine/localbench/formats.py` — FASTA (çoklu, yinelenen başlık → `ad__2`, boş/bozuk/ön metin, DNA/RNA/protein/**belirsiz** ayrımı),
GenBank okuma/yazma (stdlib), SnapGene `.dna` (Biopython salt-okunur + sınır denetimli paket yürüyücü), ikili dosya tespiti.
Her içe/dışa aktarım **korunan / desteklenmeyen / bilinmeyen / kaybolan** raporu ve orijinal dosyanın SHA-256'sını döndürür;
orijinal dosyaya yazılmaz. Arayüz: dosya bırakınca önizleme penceresi (kayıt seçimi, Türkçe uyarılar, alan raporu).

## P1 — Kanıt ve proje katmanı ✅
- `localbench.evidence` 1.0 (`engine/localbench/evidence.py`, `schemas/evidence-1.0.schema.json`): araç/sürüm, girdi sha256, parametreler,
  birimli sonuçlar, uyarı, sınırlılık, bilinmeyenler, doğrulama durumu, kaynak. İçerik tabanlı `evidence_id`.
  Durumlar: `cross-checked` / `disagreement` / `reference-only` / `not-run`. Yürütülmemiş kontrolle "doğrulandı" denemez
  (şema bunu reddeder); derleme zamanı golden testleri yalnızca bağlam olarak yazılır.
- `localbench.project` 1.0 (`project.py`, `schemas/project-1.0.schema.json`): DNA/RNA/protein/yapı varlıkları, kanıt, bağlantılar,
  `extensions`. `loads(dumps(p)) == p` (protein dahil kayıpsız, testli).
- OpenCloning adaptörü (`adapters/opencloning.py`, şema 2.0.1): DNA ⇄ TextFileSequence(GenBank); bilinmeyen kaynak/primer/dizi
  türleri olduğu gibi saklanıp geri yazılır; protein/kanıt "kaybolan" olarak raporlanır. Dışa aktarım **resmi
  opencloning-linkml 2.0.1 pydantic modelini geçti** (ayrı sanal ortamda). OpenCloning uygulamasında açma test edilmedi.
- Uçtan uca: `pepstats` (protein) ve `needle`/`water` (DNA) → kanıt kartı arayüzde, bilimsel sonuçtan ayrı blokta;
  `GET /api/jobs/<id>/evidence`. Tarayıcıda denendi: iki kart da "bağımsız kontrol: uyumlu".

## P2 — Protein öncelikli genişleme (küçük prototip) ✅
- Kapsam/eksik sıralaması: `library/PROTEIN_COVERAGE.md`.
- Mol* 5.13.1: yalnızca yapı açılınca yüklenir, ağdan değil yerelden (`tools/fetch_molstar.py`, sha512 sabit, git-ignore).
  PDB/mmCIF meta verisi, zincir dizilerini tezgâhta açma. Güven ölçütü **yalnızca** ModelCIF `_ma_qa_metric` beyanı varsa
  (anlamıyla birlikte); PDB B-faktörü asla güven diye gösterilmez. Yapı tahmini yok. SeqViz: ertelendi, mevcut görünüm korundu.

## P3 — Doğrulama ✅ (kapsam sınırlı)
İkinci referans Biopython 1.85: pepstats MW (göreli tol. 1e-3; ölçülen fark 1,0e-5) ve kalıntı sayısı (tam), needle/water
skoru (mutlak tol. 0,05; 5/5 tam eşit), GenBank okuma. pI bilerek karşılaştırılmadı (farklı pK setleri).
TR/EN yerel ayarı, Unicode dosya adı, cp1254 başlık, Windows satır sonu testleri eklendi.

## Değişen dosyalar
Değişen: `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `applications/web/server.py`, `static/app.css`, `static/app.js` (4 kanca),
`static/index.html`, `static/seqtools.js`, `engine/localbench/fsutil.py`, `jobs.py`, `seqio.py`, `sources/LOCK.json`.
Yeni: `engine/localbench/{formats,structure,evidence,crosscheck,project}.py`, `engine/localbench/adapters/`, `engine/localbench/schemas/`,
`applications/web/static/labkit.js`, `tests/test_{files_p0,evidence_project,structure_server,locale_unicode}.py`, `tests/fixtures/`
(sentetik), `tools/fetch_molstar.py`, `tools/rea/README.md`, `validation/bench_next.py`, `validation/results/bench_next.json`,
`THIRD_PARTY_NOTICES.md`, `library/PROTEIN_COVERAGE.md`, `library/BACKLOG_NEXT.md`, `requirements-dev.txt`.

## Test komutları ve sonuçlar
| Komut | Sonuç |
|---|---|
| `.venv\Scripts\python.exe -m pytest` | **115 geçti, 0 kaldı, 1 atlandı** (23 s) |
| `$env:REA_OC_PYTHON="<opencloning-linkml 2.0.1 kurulu python>"; .venv\Scripts\python.exe -m pytest` | **116 geçti** |
| Biopython engellenmiş çalıştırma (çekirdek bağımsızlığı) | 109 geçti, 7 atlandı |
| Başlangıç (`main`) | 65 geçti |
| Kararlılık: tam takım 5 kez art arda | 5/5 temiz |

Test edilemeyen: Linux/macOS, Python ≠ 3.11.9, Chrome/Edge/Firefox (yalnız Claude masaüstü tarayıcı paneli),
OpenCloning uygulamasının kendisi, gerçek SnapGene dosyaları (yalnızca sentetik), GitHub Actions CI.

## Performans (ölçülen; bu makine = hedef: Win10 19045, 16 GB, i7-4702HQ, Quadro K1100M / HD 4600)
`validation/results/bench_next.json` (tracemalloc açıkken, 3 tekrarın en iyisi): 10 MB/1000 kayıt FASTA önizleme 725 ms
(tepe 20 MiB); 200 kb + 1000 özellikli GenBank 206 ms; proje gidiş-dönüş 236 ms; OpenCloning gidiş-dönüş 722 ms;
Biopython needle çapraz kontrolü 4,8 ms. Mol* ilk açılış (5 MB betik + sentetik yapı) tarayıcı panelinde **6,4 s**, tek ölçüm.
Ölçülmedi: tarayıcı bellek kullanımı, büyük yapılarda (>10⁵ atom) Mol* çizim hızı.

## Lisans kayıtları
`THIRD_PARTY_NOTICES.md` ve `sources/LOCK.json`: EMBOSS GPL-2 (ayrı süreç ≠ uyumluluk garantisi), Biopython (Biopython
License/BSD-3), NumPy, Mol* MIT (gömülü alt bağımlılıklar denetlenmedi), OpenCloning_LinkML MIT (yalnız doğrulama), REA MIT
(fikir kaynağı, kod yok). pydna/SeqViz kullanılmadı, lisansları kontrol edilmedi.

## Kalan backlog
`library/BACKLOG_NEXT.md` (MCP yol haritası dahil; MCP bu turda kurulmadı).

## Kesinleşmemiş ürün kararları (ayrı işaretli)
- **Karar:** fiyatlandırma / ücretli katman — belirlenmedi; bu turda tüm akış ücretsiz ve yerel.
- **Karar:** EMBOSS ikililerinin pakete dahil edilmesi (GPL-2).
- **Karar:** Mol* paketinin alt bağımlılık envanteri tamamlanmadan dağıtılması.
- **Karar:** kapsam — protein öncelikli; klonlama yalnızca OpenCloning değişim formatı düzeyinde.
