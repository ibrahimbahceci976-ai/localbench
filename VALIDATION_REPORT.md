# LocalBench — Doğrulama Raporu

_2026-11-29 · tüm sayılar bu tarihte yeniden çalıştırılan testlerden ve depodaki kanıt dosyalarından alınmıştır._

## 0. Özet

| Bileşen | Doğrulama türü | Sonuç |
|---|---|---|
| EMBOSS referans arka ucu (5 araç) | 23 altın vaka regresyonu + dış kaynak değerleri + Galaxy çapraz kontrolü | 23/23 birebir; dış değerler tutarlı; 2 belgeli sürüm farkı |
| LocalBench girdi denetimi | 26 uç durum senaryosu (denetim) + otomatik testler | 6 bilimsel tutarsızlık bulundu ve **düzeltildi** |
| LocalBench DNA dönüşümleri (`seqtools.js`) | EMBOSS revseq/transeq ile 131 vaka | 131/131 uyumlu, 8 bilinçli fark belgeli |
| SequenceLab (primer tasarımı) | Primer3 2.6.1 ile bileşen ve uçtan uca karşılaştırma | Hairpin/dimer Python modeli dışında birebir |
| Otomatik testler | `pytest` | LocalBench **65/65**, SequenceLab **74/74** geçti |
| Linux kapsayıcı derlemesi | — | **Doğrulanmadı** (Docker yok; doğrulama adımı hazır) |

**Ne doğrulanmadı:** EMBOSS'tan bağımsız protein uygulamaları yoktur. Bu nedenle "LocalBench'in kendi pI
hesabı doğrudur" gibi bir iddia yapılmaz; protein sonuçlarının doğruluğu EMBOSS'un doğruluğuna eşittir.

## 1. Referans yazılımlar

| Referans | Sürüm ve kaynak | Kullanım |
|---|---|---|
| EMBOSS | 6.6.0, resmî arşiv (sha256 `7184a763…c6e`), proje içinde derlendi, 1 Windows yaması | 5 aracın hesaplayıcısı ve DNA dönüşümleri için karşılaştırma (revseq/transeq) |
| Galaxy tools-iuc `emboss_5` | commit `d3654730` (EMBOSS 5.0 test beklentileri) | Bağımsız çapraz kontrol |
| UniProt / ExPASy ProtParam | P61626 (lizozim), ubikuitin | Dış MW değerleri |
| Primer3 | 2.6.1, sağlanan kaynaktan derlendi (upstream testleri: oligotm 76/76, primer3_core 74/74) | SequenceLab referansı |

## 2. Karşılaştırmalı testler — beklenen ve gerçekleşen

### 2.1 Altın referans regresyonu (EMBOSS arka ucu)

Her vaka LocalBench motorundan geçirilip çıktı, depolanmış referansla karşılaştırılır (`tests/test_emboss.py::test_golden_regression`).
Tolerans: tek değişken satır olan `# Rundate:` normalleştirildikten sonra **tam metin eşitliği**.

| Araç | Vakalar | Beklenen | Gerçekleşen |
|---|---|---|---|
| pepstats | dipeptide, lysozyme_chicken_mono, lysozyme_default, multi_notermini, odd_residues, ubiquitin_default | birebir | 6/6 birebir |
| iep | lysozyme_default, lysozyme_ss4_step005, modified, multi, ubiquitin_step01 | birebir | 5/5 |
| pepinfo | lysozyme_default, lysozyme_nogeneral, ubiquitin_hw19 | birebir | 3/3 |
| needle | blosum45, lysozymes_default, lysozymes_go5_ge1, one_vs_many, random_endweight | birebir | 5/5 |
| water | lysozymes_default, one_vs_many, pam250, random_go20 | birebir | 4/4 |

*Sınır:* Altın çıktılar bizim derlememizle üretildi. Bu test **tekrar üretilebilirliği ve gerilemeyi**
gösterir, tek başına dış doğruluğu kanıtlamaz. Dış doğruluk için §2.2 ve §2.3 kullanılır.

### 2.2 Dış kaynak değerleri

| Büyüklük | Beklenen (dış kaynak) | Gerçekleşen | Sonuç |
|---|---|---|---|
| Ubikuitin MW | 8564,84 Da (ExPASy ProtParam) | 8564,84 Da | birebir |
| İnsan lizozim C öncülü MW | 16 537 Da (UniProt P61626) | 16537,02 Da | uyumlu |
| Lizozim ε280 | 5W×5500 + 6Y×1490 = 36440; + 4×125 = 36940 (Pace 1995 katsayıları) | 36440 / 36940 | birebir |
| Lizozim KD hidropati, 5. pozisyon | (1,9−3,9+1,8+3,8+4,5+4,2+3,8−0,4+3,8)/9 = 2,1667 | 2,166667 | birebir |

### 2.3 Galaxy tools-iuc çapraz kontrolü (EMBOSS 5.0 beklentileri)

| Araç | Galaxy (EMBOSS 5.0) | LocalBench (EMBOSS 6.6.0) | Sonuç |
|---|---|---|---|
| needle skor | 604,5 | 604,5 | birebir |
| water skor | 610,5 | 610,5 | birebir |
| pepstats yük / inklüzyon | 0,0 / 0,52 | 0,0 / 0,52 | birebir |
| pepstats / iep pI | 5,0278 | 5,0095 | **fark** (§3) |
| pepstats MW | 48582,66 | 48582,78 | **fark** 0,12 Da (§3) |

### 2.4 DNA dönüşümleri (LocalBench kodu vs EMBOSS)

`validation/ui_transforms_xcheck.py`: 11 sabit uç durum + 120 tohumlu rastgele dizi (ACGT ve tam IUPAC
alfabesi, 0–400 nt, eksik son kodonlar dahil). Sonuç: **131/131**. revseq tamamen aynı; transeq çerçeve 1
aynı, yalnızca birden fazla anlamlı belirsiz kodonlarda belgeli fark var (§3).

### 2.5 SequenceLab — Primer3 2.6.1

| Hesap | Sonuç |
|---|---|
| Tm (9 yöntem × tuz, 5 koşul) | 2262/2262 birebir |
| Primer Tm, GC, 3′ ΔG | 111/111 birebir |
| Öz-/çift tamamlayıcılık (dpal) | 111/111, 60/60 birebir; fuzz 450/450 |
| Tam primer çifti seçimi | 8/8 şablonda ilk-5 liste aynı; 16/16 farklı ayar senaryosu birebir |
| Hairpin / dimer Tm (Python modeli) | **68/100 ve 34/100 hatalı** → yaklaşık etiketli, varsayılan kapalı; kesin yol (`ntthal`) golden ile 1e-6 içinde |

Kaynak: `../sequencelab-validation/reports/COMPARISON_REPORT.md` — **ayrı, yayımlanmamış depo; bu tablodaki SequenceLab satırları bu depodan doğrulanamaz.**

## 3. Bilinen farklılıklar

| Fark | Açıklama | Durum |
|---|---|---|
| pI 5,0278 (EMBOSS 5.0) → 5,0095 (6.6.0) | EMBOSS 6.6.0 değişiklik kaydında pKa tablosunun değiştiği belirtilir | Açıklandı |
| MW +0,12 Da (6.6.0) | Kütle tablosu farkı olması muhtemel; **neden belirlenmedi** | Açık |
| Galaxy needle çıktısında hedef dizi konumu 20190 / 20196 | Skor aynı; ham satırdaki konum farklı | Belgelendi, incelenmedi |
| transeq: ATS, MGN, TRR, YTN | EMBOSS tek amino asit yazar; kodon birden fazla amino asit kodlayabildiği için LocalBench `X` yazar | Bilinçli (temkinli) |
| transeq: ATW, MGA, MGR, YTA | EMBOSS `X` yazar; tüm açılımlar aynı amino asidi verdiği için LocalBench o amino asidi yazar | Bilinçli |
| pepinfo uç pozisyonları | EMBOSS `0.00` yazar; LocalBench bunları yer tutucu sayıp göstermez/dışa aktarmaz (ham metin aynı kalır) | Bilinçli (§5.1) |

## 4. Hata senaryoları

Aşağıdaki davranışlar `tests/test_input_audit.py` ve `examples/hatali/` ile tekrar üretilebilir.

| Girdi | Beklenen | Gerçekleşen |
|---|---|---|
| `MKV-LA?GIW` (boşluk/soru işareti) | red | red: geçersiz karakterler `-?` |
| Türkçe `İ` içeren dizi | red | red |
| Boş giriş / yalnızca başlık | red | red: "empty" / "is empty" |
| Küçük harf, rakam, boşluk, CRLF satır sonu | temizlenip kabul | kabul, sonuç büyük harfli girişle aynı |
| B/Z/J/X içeren protein | hesap + uyarı | MW hesaplanır; "4 ambiguous residue(s)" uyarısı |
| U (selenosistein), O (pirolizin) | kabul | kabul |
| Sonda `*` | kabul, uyarısız | kabul |
| İçte `*` | hesap + uyarı | "internal stop" uyarısı; EMBOSS `*`'ı kalıntı sayar |
| DNA → pepstats/iep | hesap + uyarı | "looks like DNA/RNA" uyarısı |
| IUPAC kodlu DNA → pepstats | uyarı | uyarı (düzeltmeden önce **sessizdi**) |
| 12 nt DNA → iep | belirsiz (geçerli peptit de olabilir) | uyarısız hesaplanır (≥ 20 kuralı, bilinçli) |
| pepinfo, pencere 9 > 5 aa | red | red (düzeltmeden önce **anlamsız sonuç**) |
| pepinfo, pencere 200 > 148 aa | red | red (düzeltmeden önce EMBOSS dizi sınırı dışına yazıyordu) |
| needle protein × DNA | red | red (düzeltmeden önce skor 10,0 ile **sessizce** hizalıyordu) |
| needle DNA × DNA | EDNAFULL ile hesap | EDNAFULL; "protein bekleniyor" yanlış uyarısı kaldırıldı |
| needle DNA × DNA, matris elle EBLOSUM62 | uyarı | "explicitly chosen matrix" uyarısı |
| B/Z/X/U/O veya iç `*` içeren dizi → pepinfo | red | red: hidropati tabloları yalnızca 20 standart amino asidi içerir (düzeltmeden önce **sessizce eksik sonuç**) |
| EMBOSS `Error:` yazıp 0 koduyla çıkarsa | başarısız iş | başarısız; hata mesajı gösterilir |
| 1 kalıntılı dizi (pepstats, iep, needle) | hesap | hesaplanır |
| Hizalama > 40 M hücre | red | red (bellek koruması) |
| Bilinmeyen parametre, yol içeren veri dosyası | red | red |

## 5. Bu denetimde bulunan ve düzeltilen tutarsızlıklar

| # | Bulgu | Etki | Düzeltme | Test |
|---|---|---|---|---|
| 5.1 | pepinfo, pencerenin sığmadığı uçlara `0.00` yazıyor (`pepinfo.c`). Arayüz ve dışa aktarım bunları gerçek değer gibi gösteriyordu | Hidropati grafiğinde uçlarda yanlış "nötr" değerler; kısa dizilerde neredeyse tüm profil yanlış | Yalnızca tam pencereli pozisyonlar tutuluyor; not dışa aktarıma yazılıyor | `test_pepinfo_window_placeholders_removed` |
| 5.2 | Pencere > dizi uzunluğu engellenmiyordu (ACD'de sınır var ama ifade değerlendirilmiyordu) | Anlamsız sonuç; EMBOSS ayrılan belleğin dışına yazıyor | Motor reddediyor | `test_pepinfo_window_longer_than_sequence_is_rejected` |
| 5.3 | Protein × DNA hizalaması sessizce yapılıyordu | Bilimsel olarak anlamsız skor | Reddediliyor | `test_protein_vs_dna_alignment_rejected` |
| 5.4 | DNA tanıma kuralı sunucu (yalnızca ACGTUN) ile tarayıcı (%90 IUPAC) arasında farklıydı; IUPAC kodlu DNA protein aracına uyarısız giriyordu. DNA × DNA hizalamada yanlış "protein bekleniyor" uyarısı vardı | Yanlış veya eksik uyarı | Tek kural (`looks_nucleotide`); doğru EDNAFULL bilgisi | `test_looks_nucleotide`, `test_dna_vs_dna_alignment_has_correct_note` |
| 5.5 | EMBOSS pepinfo, hidropati tablosunda olmayan bir harf görünce (`B`, `X`, `U`, iç `*` …) `Error: couldn't find key` yazıp **çıkış kodu 0** ile duruyor; LocalBench işi "tamamlandı" sayıyordu, hidropati profili hiç üretilmiyordu | Kullanıcı eksik sonucu hatasız sanıyordu | pepinfo standart dışı harfleri önceden reddediyor | `test_pepinfo_rejects_residues_missing_from_hydropathy_tables` |
| 5.6 | Genel durum: EMBOSS'un `Error:` satırı çıkış koduna bakılmadan yok sayılıyordu | Diğer araçlarda da sessiz hata riski | `Error:` satırı olan iş artık "başarısız" | `test_emboss_error_with_exit_code_zero_is_a_failure` |

Arayüz: motor mesajları arayüzde Türkçe gösteriliyor; uyarılar artık sonuç kartında görünüyor (önceden yalnızca
Uzman modunun ham tanılama JSON'undaydı). Tarayıcıda denendi.

Düzeltmeler EMBOSS'un hesaplarını değiştirmez: 23 altın vaka düzeltmelerden sonra da birebir aynıdır.

## 6. Test sonuçları (2026-11-29)

```
LocalBench:     .venv/Scripts/python.exe -m pytest      → 65 passed
SequenceLab: .venv/Scripts/python.exe -m pytest      → 74 passed
DNA çapraz:  validation/ui_transforms_xcheck.py      → 131/131 cases agree
Örnekler:    tools/make_examples.py                  → 15 senaryo, sonuçlar examples/EXPECTED.json
```

## 7. Bilimsel sınırlılıklar

1. Protein sonuçlarının doğruluğu EMBOSS 6.6.0'a bağlıdır; bağımsız ikinci bir uygulama yoktur.
2. pI ve yük, kullanılan pKa tablosuna bağlıdır; farklı araçlar arasında 0,1–0,5 pH birimi fark normaldir.
   Deneysel pI'yi temsil etmez.
3. MW ortalama izotop kütlesidir; translasyon sonrası modifikasyonları ve sinyal peptidi kesimini bilmez.
4. ε280 hesabı yalnızca W, Y ve sistin katkısını içerir; yapı ortamının etkisini içermez (Pace yöntemi).
5. Hidropati profili bir eğilim ölçüsüdür, yapı tahmini değildir.
6. Hizalama skorları matrise ve boşluk cezalarına bağlıdır; istatistiksel anlamlılık (E-değeri) hesaplanmaz.
7. Kısa (< 20) dizilerde DNA/protein ayrımı yapılmaz; kullanıcı türü bilmelidir.
8. DNA çevirisi yalnızca standart genetik kodla ve tek çerçevede yapılır.
9. SequenceLab'ın hairpin/dimer Python modeli yaklaşıktır; kesin sonuç için `ntthal` gerekir.
10. Linux (web) derlemesinin altın vakaları geçtiği henüz gösterilmedi; `deployment/Dockerfile` içindeki
    `verify` aşaması bu amaçla hazırlandı ve dağıtımdan önce çalıştırılmalıdır.
