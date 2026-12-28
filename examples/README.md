# Örnek veri setleri (akademik değerlendirme için)

Bu klasördeki her dosya uygulamaya yapıştırılabilir ya da sürükle-bırak ile yüklenebilir.
Aşağıdaki "beklenen" değerler elle yazılmadı: `tools/make_examples.py` dosyaları LocalBench motorundan
(EMBOSS 6.6.0 referans arka ucu) geçirip sonucu `EXPECTED.json` dosyasına kaydetti. Aynı komut yeniden
çalıştırıldığında aynı sayılar çıkmalıdır:

```
.venv/Scripts/python.exe -I tools/make_examples.py
```

## Kitaplık kaydı: `manifest.json`

Dosyaların yanında `manifest.json` duruyor (şema `localbench.examples`). Uygulama örnek listesini oradan
okuyor: başlangıç ekranındaki hazır örnekler, Protokol sekmesindeki örnek seçicisi ve protokol
paketinin adımları hep aynı kayda bakıyor. **Yeni örnek eklemek için** dosyayı bu klasöre koymak ve
manifest'e bir kayıt yazmak yeterli; arayüzde ya da sunucuda değişiklik gerekmiyor. Kaydın alanları:
`id`, `label`, `kind` (`protein`/`dna`/`mixed`), `inputs` (araç girdisi → dosya yolu), `source`,
`synthetic`, `starter` (başlangıç ekranında görünsün mü), `scenario` (bilerek bozuk girdi mi), `note`.

Protokol paketi (`library/protocols/referans.json`) bu manifest ile `EXPECTED.json`'dan üretiliyor:

```
.venv/Scripts/python.exe -I tools/make_protocol_pack.py
```

Paket, üretildiği `EXPECTED.json` dosyasının `sha256` özetini saklıyor; beklenen değerler değişip paket
yenilenmezse testler bunu yakalıyor (`tests/test_protocols.py`).

## 1. Protein (gerçek UniProt dizileri)

| Dosya | Kaynak | Önerilen araç | Beklenen sonuç |
|---|---|---|---|
| `protein/01_lizozim_insan.fasta` | UniProt P61626, öncül, 148 aa | pepstats | MW 16537,02 Da · pI 9,3229 · A280 36440 (indirgenmiş) / 36940 (sistin) |
| | | iep | pI 9,3229 |
| | | pepinfo (pencere 9) | 9 kalıntı sınıfı + 3 hidropati grafiği; Kyte-Doolittle değeri 5–144. pozisyonlarda (ilk değer 2,1667) |
| `protein/02_lizozim_tavuk.fasta` | UniProt P00698, 147 aa | needle (insan ile) | EBLOSUM62 · uzunluk 148 · özdeşlik %56,8 · benzerlik %75,0 · boşluk %0,7 · skor 476,0 |
| | | water (insan ile) | uzunluk 146 · özdeşlik %57,5 · benzerlik %75,3 · skor 477,0 |
| `protein/03_ubikuitin_insan.fasta` | olgun ubikuitin, 76 aa | pepstats | MW 8564,84 Da (ExPASy ProtParam ile aynı) · pI 7,0114 |
| `protein/04_coklu_protein.fasta` | yukarıdaki üç dizi | pepstats | her dizi için ayrı sonuç (insan lizozim, tavuk lizozim 16238,65 Da, ubikuitin) |

## 2. DNA / RNA (yapay — biyolojik veri DEĞİL)

| Dosya | İçerik | Önerilen işlem | Beklenen sonuç |
|---|---|---|---|
| `dna/01_demo_orf_yapay.fasta` | 285 nt yapay açık okuma çerçevesi (arayüzdeki demo dizisi) | Dönüştür → çeviri | 94 aa + `*`, `MASKGEELFTGVVPILVELDGDV…MPEGYV*` (EMBOSS transeq ile aynı) |
| | | Dönüştür → ters tümleyen | `TTACACATAGCC…TTTGCTAGCCAT` (EMBOSS revseq ile aynı) |
| `dna/02_demo_orf_varyant_yapay.fasta` | aynı dizi, 30/90/150/210. bazlarda transisyon | needle (01 ile) | EDNAFULL matrisi · 285 nt · özdeşlik %98,6 (281/285) · skor 1389,0 |
| | | çeviri | 01 ile **aynı protein**: dört değişikliğin dördü de kodonun 3. pozisyonunda (eş anlamlı/sessiz değişim) |
| `dna/03_demo_orf_rna_yapay.fasta` | aynı dizinin U'lu yazımı | çeviri | 01 ile aynı protein; RNA olarak tanınır |
| `dna/04_iupac_belirsiz_yapay.fasta` | R, Y, N içeren dizi | çeviri | tek anlamlı belirsiz kodonlar çevrilir, diğerleri `X` olur |

## 3. Hata ve uyarı senaryoları (uygulamanın doğru reddettiğini göstermek için)

| Dosya / durum | Araç | Beklenen davranış |
|---|---|---|
| `hatali/01_gecersiz_karakter.fasta` | pepstats | **Reddedilir**: geçersiz karakterler `-?` |
| `hatali/02_bos_kayit.fasta` | pepstats | **Reddedilir**: dizi boş |
| `hatali/03_ic_stop_kodonu.fasta` | pepstats | Çalışır + **uyarı**: içte `*` var, EMBOSS onu kalıntı sayar |
| `hatali/04_belirsiz_aminoasit.fasta` | pepstats | Çalışır + **uyarı**: 4 belirsiz kalıntı (B/Z/J/X), değerler yaklaşık |
| `hatali/05_pepinfo_icin_kisa.fasta` (5 aa) | pepinfo, pencere 9 | **Reddedilir**: pencere diziden uzun |
| insan lizozim + `dna/01…` | needle | **Reddedilir**: DNA ile protein hizalanamaz |
| `dna/01…` | pepstats | Çalışır + **uyarı**: dizi DNA/RNA gibi görünüyor, protein bekleniyor |

## Primer tasarımı örnekleri

Primer tasarımı ayrı SequenceLab uygulamasındadır (**yayımlanmamış ayrı depo**); örnekleri `../sequencelab-validation/examples/`
klasöründe (`ornek1_basit`, `ornek2_hedefli`, `ornek3_dislanan_bolge`).
