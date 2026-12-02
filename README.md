# REA-Lab — Herkes İçin Biyoinformatik

Yerel çalışan (local-first), yalnızca CPU kullanan protein biyoinformatiği çalışma alanı. Referans arka uç
olarak resmi kaynaktan derlenen **EMBOSS 6.6.0** kullanılır; aynı yürütme motoru hem **Rehberli** hem de
**Uzman** arayüzüne hizmet eder.

## Özellikler
- EMBOSS araçları: `pepstats`, `iep`, `pepinfo`, `needle`, `water`
- Web arayüzü (yalnızca 127.0.0.1 dinler): Rehberli + Uzman mod, tek API
- Araç kayıt defteri (ACD/Galaxy'den), doğrulama (golden çıktılar), kontrol noktaları, kaynak kilidi
- CLI: durum, devam, araştırma (Abliteration) akışı; ücretli çağrı varsayılan olarak kapalı

## Kurulum
1. Python 3.9+ → `python -m venv .venv` → `.venv\Scripts\python.exe -m pip install pytest`
2. EMBOSS ikili dosyaları repoda yoktur (boyut). Yeniden derlemek için (MSYS2 proje içinde kurulur):
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File tools/msys.ps1 "bash tools/build_emboss.sh"
   ```
   Kaynak sürümü `sources/LOCK.json` içinde kilitlidir.

## Çalıştırma
```powershell
.venv\Scripts\python.exe applications/web/server.py
```
Ardından http://127.0.0.1:8770 (veya `REA-Lab.bat`).

## Test
```powershell
.venv\Scripts\python.exe -m pytest
```
65 testin 34'ü derlenmiş EMBOSS ikililerini gerektirir (`emboss_bin` işareti); ikililer yoksa atlanır.
İkilisiz alt küme (31 test) yine de araç kataloğunun okuduğu 5 ACD dosyasına ihtiyaç duyar. Temiz bir
klonda bunları kilitli EMBOSS 6.6.0 arşivinden (SHA-256 `sources/LOCK.json` ile doğrulanarak) çıkarmak için:
```powershell
.venv\Scripts\python.exe tools/fetch_emboss_acd.py      # veya: --tarball yol/EMBOSS-6.6.0.tar.gz
.venv\Scripts\python.exe -m pytest -m "not emboss_bin"
```
Bir test, `datafile` doğrulaması için EMBOSS veri dizinindeki matrisleri de ister: ikililer derlenmemişse
`--data-prefix .ci-emboss` ile `EBLOSUM62`/`EDNAFULL` çıkarılır ve `REA_EMBOSS_PREFIX=.ci-emboss` ayarlanır.
CI (GitHub Actions, `.github/workflows/tests.yml`) bu ikilisiz alt kümeyi Python 3.11 / Linux'ta çalıştırır;
`emboss_bin` testleri yerelde çalıştırılmaya devam etmelidir.

## Klasör yapısı
| Klasör | İçerik |
|---|---|
| `engine/rea` | Çekirdek: işler, arka uçlar, kayıt defteri, araştırma, kontrol noktası, CLI |
| `applications/web` | Web sunucusu ve arayüz |
| `tests` | pytest testleri |
| `validation` | Golden çıktı üretimi, kıyaslama |
| `references/golden` | Referans (golden) çıktılar |
| `library`, `reports`, `research` | Mimari/bulgular, raporlar, araştırma durumu |
| `config` | Ayarlar (`abliteration.json`: API anahtarı ortam değişkeninden okunur) |
| `tools`, `deployment` | Yardımcı betikler, Dockerfile |

Repoya girmeyenler: `.venv`, `toolchains`, `sources/emboss`, `references/emboss-*`, `exports`, `applications/jobs`.

## Yol haritası
- Abliteration araştırma turu ve araç başına doğrulama (`validated`/`fixed` aşamaları)
- Yeni araçların kayıt defterine eklenmesi
- Plazmit/primer tasarımı ve klonlama planlama modüllerinin eklenmesi

Ayrıntı: `PROJECT_STATUS.md`, `FINAL_REPORT.md`, `library/ARCHITECTURE.md`.
