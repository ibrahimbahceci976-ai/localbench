# Backlog — 2026-12-06 turundan kalanlar

Öncelik: P0 > P1 > P2 > P3. "Karar" etiketi: ürün sahibinin (İbrahim) kararı gerekir.

## P0 — dosya
- [ ] Büyük dosyalar: önizleme şu an tüm dosyayı tek POST ile yolluyor (20 MB sınır, base64). 20 MB üstü için akış/parça okuma.
- [ ] EMBL ve GFF3 okuyucu (OpenCloning de EMBL kabul ediyor).
- [ ] cp1254 (Windows Türkçe) başlıklar Latin-1 olarak okunuyor ve uyarı veriliyor; kodlama seçimi arayüzde sunulabilir.
- [ ] SnapGene paket türü adları topluluk belgelerinden; gerçek (izinli, açık lisanslı) örnek dosyalarla doğrulanmadı.
- [ ] Belirsiz (<20 harf, yalnızca ACGT) kayıtlar için önizlemede tür seçimi (şu an varsayılan olarak seçilmiyor).

## P1 — kanıt / proje
- [ ] `iep`, `pepinfo` için ikinci referans yok (pI bilerek yok). pepinfo hidropati için Kyte-Doolittle bağımsız hesap eklenebilir.
- [ ] Proje dosyası: yapı (structure) varlıkları için koordinat dosyasının projeye gömülmesi / referansla tutulması.
- [ ] Proje açılınca kanıt kayıtları kartlara bağlanmıyor (dosyada korunuyor, arayüzde ayrı liste yok).
- [ ] OpenCloning: TextFileSequence + ManuallyTypedSource birleşimi resmi pydantic modeli geçiyor; **OpenCloning uygulamasının
      kendisinde açılması test edilmedi**. UploadedFileSource ile kaynak dosya bilgisini taşımak değerlendirilmeli.
- [ ] Kanıt şeması için JSON Schema doğrulayıcı (jsonschema paketi) ile test — şu an Python yansıması + alan eşitliği testi var.

## P2 — protein öncelikli genişleme
- [ ] Yapı ↔ dizi eşleme (Mol* seçim olayları ↔ tezgâh seçimi).
- [ ] Çoklu hizalama görselleştirme (bkz. `library/PROTEIN_COVERAGE.md`).
- [ ] Alan/motif anotasyonu (önce `fuzzpro`; PROSITE verisi lisans incelemesi olmadan eklenmez).
- [ ] SeqViz değerlendirmesi: mevcut DNA görünümü korunuyor; lisans ve paket boyutu kontrolü yapılmadı.
- [ ] Mol*: tema (açık/koyu) ve LocalBench renkleriyle uyum; ilk yükleme ~6,4 s (bu makine) — önbellek/ön ısıtma seçeneği.
- [ ] Mol* paketindeki gömülü alt bağımlılıkların lisans envanteri (Karar: dağıtıma girmeden önce).

## P3 — doğrulama ve modülerlik
- [ ] pydna / OpenCloning backend ile klonlama işlevleri için ikinci referans (lisans + bağımlılık ağacı kontrolü sonrası).
- [ ] CI (dal `gece/2026-12-02-ci-pytest`, PR #1) bu daldaki yeni testleri ve Biopython'u içermiyor; birleştirmede güncellenmeli.
- [ ] `gece/2026-12-04-protparam-xcheck` (PR #2) ile çakışma yok, ancak iki ayrı MW çapraz kontrolü birleştirilmeli.
- [ ] Linux/macOS, Python 3.12+, farklı tarayıcılar (yalnız Claude masaüstü tarayıcı paneli denendi) test edilmedi.
- [x] `research/state.db` git'te izleniyor ve her test çalıştırmasında değişiyor — çözüldü: testler `REA_STATE_DB` ile ayrı dosyaya yazıyor (23 Ara 2026) ve veri tabanı git'in hiç izlemediği `var/state.db` yoluna taşındı.

## Yol haritası — MCP arayüzü (bu turda KURULMADI)
LocalBench motorunu ajanlara açan yerel bir MCP sunucusu: `list_tools`, `preview_file`, `run_analysis` (iş + kanıt kaydı
döndürür), `get_evidence`, `export_project`, `export_opencloning`. Kurallar: yalnızca 127.0.0.1/stdio, dosya erişimi
kullanıcının seçtiği klasörle sınırlı, ücretli çağrı yok, her sonuç `localbench.evidence` kaydıyla. REA (morluto/rea)
MCP tasarımı (kanıt kimliği ile referans, sayfalama) model alınabilir; bkz. `tools/rea/README.md`.

## Karar bekleyen (ürün stratejisi — kesinleşmemiş)
- **Karar:** Fiyatlandırma: "tam akış ücretsiz" ilkesi korunuyor; ücretli katman olup olmayacağı belirlenmedi.
- **Karar:** Kapsam: protein öncelikli (2026-11-30 kararı) + klonlama ikincil; OpenCloning uyumu yalnızca değişim formatı.
- **Karar:** EMBOSS (GPL-2) ikililerinin pakete dahil edilmesi.
