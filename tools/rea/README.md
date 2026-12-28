# REA (Reverse Engineer Anything) ile ilişki

Kaynak: `D:\rea-main.zip` = github.com/morluto/rea, `rea-agents` 7.0.0, commit `dc9d6d3fe95c…`,
zip sha256 `402afc783b279209dfd3a8c523d581dbaa7187ccba88d8046210383f7460c03f`. Lisans: MIT (zip içindeki `LICENSE`).

## Ne olduğu
REA, kodlama ajanlarına (Claude Code, Codex, Cursor…) MCP sunucusu + CLI olarak bağlanan bir **tersine mühendislik**
aracıdır: ikili dosyaları, Electron/JavaScript uygulamalarını, .NET derlemelerini ve web sitelerini inceler, her
sonucu kanıt kaydıyla (Evidence: authority, limitations, coverage, unknowns) döndürür. Biyoinformatik aracı değildir.

## LocalBench'e nasıl entegre edildi (2026-12-06)
1. **Kanıt katmanı tasarımı (P1).** `engine/rea/evidence.py` REA'nın kanıt disiplinini biyoinformatiğe uyarlar:
   her analizde araç/sürüm, girdi hash'i, parametreler, birimli sonuçlar, uyarılar, sınırlılıklar, bilinmeyenler ve
   **yalnızca gerçekten yürütülmüş** bağımsız kontrollere dayanan doğrulama durumu. Alan adları ve kurallar LocalBench'e
   özgüdür; REA'dan **kod kopyalanmadı**.
2. **Alan muhasebesi (P0).** REA'nın `rea-artifact-format` rehberindeki "gözlenen / çıkarılan / bilinmeyen alanları ayır,
   sınırlı oku, opak baytları adlandırma" ilkesi, `engine/rea/formats.py` içindeki korunan/desteklenmeyen/bilinmeyen/
   kaybolan raporuna ve SnapGene paket yürüyücüsünün sınır denetimlerine uygulandı.
3. **Ürüne eklenmedi.** REA çalışma zamanı LocalBench paketine girmez: LocalBench'in görevi biyolojik dizi analizi; REA ise
   yazılım incelemesi içindir.

## Neden REA CLI/MCP bu turda kurulmadı
- Zip derlenmiş `dist/` içermiyor; derleme yüzlerce npm bağımlılığı ve yerel bir eklenti (MinGW, GPL-3 çalışma zamanı
  istisnası) gerektiriyor.
- `package.json` → `engines.node`: `^22.23.4 || ^24.22.1 || >=26.12.1`; bu makinede Node **24.13.0** var (uygun değil).
- Görev emri: "MCP arayüzünü yol haritasına yaz, bu turda kurma" ve "ticari rakiplerin kapalı kodunu kullanma".
  REA'yı SnapGene/Benchling gibi kapalı ürünleri incelemek için kullanmak bu kuralı ihlal eder; **yapılmamalı**.

## İsterseniz (geliştirici aracı olarak, kendi kararınızla)
Node'u ≥ 24.22.1 sürümüne yükseltip REA'yı **LocalBench deposunun dışında** bir klasörden kurabilirsiniz:

```powershell
npx rea-agents@7.0.0 setup
```

Uygun kullanım örnekleri: LocalBench'in kendi derlenmiş EMBOSS ikililerini (`references/emboss-6.6.0/bin/*.exe`) veya
Mol* paketini (`applications/web/static/vendor/molstar/molstar.js`) incelemek — yani yalnızca açık kaynak ve kendi
derlediğiniz yazılım. Kurulum ajan yapılandırmanızı değiştirir; önce yedek alır.
