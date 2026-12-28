# LocalBench — Bilimsel Kılavuz

Bu belge her aracın biyolojik temelini, hesaplama mantığını, algoritmasını, kaynak koddaki karşılığını,
parametrelerini, örnek girdisini ve sonucun nasıl yorumlanacağını anlatır.

**Önemli ayrım:** Bölüm 2–6'daki hesapları **EMBOSS 6.6.0** yapar (entegre edilmiş, bizim yazmadığımız
kod). Bölüm 1 (girdi denetimi) ve Bölüm 7 (DNA dönüşümleri) **LocalBench'in kendi kodudur**. Bölüm 8,
ayrı bir uygulama olan SequenceLab'dır. Her bölümün başında hangisi olduğu yazılıdır.

Örnek değerlerin tümü `examples/EXPECTED.json` dosyasından alınmıştır (gerçek çalıştırma sonucu).

---

## 1. Girdi denetimi ve dizi türü tanıma — *LocalBench (kendi kodumuz)*

**Kaynak:** `engine/localbench/seqio.py` (sunucu), `applications/web/static/seqtools.js` (tarayıcı), `engine/localbench/jobs.py` (`configure`).

**Biyolojik temel:** Protein dizileri 20 standart amino asit harfiyle yazılır; buna ek olarak belirsizlik
kodları (B = D/N, Z = E/Q, J = I/L, X = bilinmeyen), selenosistein (U), pirolizin (O) ve stop (`*`)
kullanılabilir. Nükleotit dizileri A, C, G, T (RNA'da U) ve IUPAC belirsizlik kodlarıyla yazılır
(R = A/G, Y = C/T, S, W, K, M, B, D, H, V, N). İki alfabe büyük ölçüde örtüşür: A, C, G, T aynı zamanda
alanin, sistein, glisin ve treonin harfleridir. Bu yüzden "GATTACA" hem DNA hem geçerli bir peptittir.

**Kurallar:**

| Kural | Mantık |
|---|---|
| Temizleme | Boşluklar ve rakamlar (GenBank satır numaraları) silinir, harfler büyütülür; FASTA başlığı `>` ile başlar |
| Alfabe | Protein girişinde `ACDEFGHIKLMNPQRSTVWYBZJXUO*` dışındaki her karakter **reddedilir** (ör. `-`, `.`, `?`, Türkçe `İ`) |
| DNA/RNA tanıma | Dizi ≥ 20 harf, tüm harfler IUPAC nükleotit kodu **ve** A/C/G/T/U/N oranı ≥ %90 ise nükleotit kabul edilir. Tarayıcıda aynı %90 kuralı uzunluk sınırı olmadan kullanılır |
| İç stop | Sonda olmayan `*` → uyarı (EMBOSS onu kalıntı olarak sayar) |
| Belirsiz kalıntı | B/Z/J/X sayısı > 0 → uyarı (bu kalıntılara bağlı değerler yaklaşıktır) |
| Pencere | pepinfo'da pencere > dizi uzunluğu → **red** |
| Hidropati alfabesi | pepinfo'da 20 standart amino asit dışındaki harf (B, Z, J, X, U, O, iç `*`) → **red**; EMBOSS tabloları bu harfleri içermez |
| EMBOSS hatası | EMBOSS `Error:` yazarsa (çıkış kodu 0 olsa bile) iş **başarısız** sayılır |
| Hizalama türü | Bir taraf nükleotit, diğeri protein → **red**; iki taraf da nükleotit → EDNAFULL bilgisi |

**Yorum:** Uyarı, hesabın yapıldığını ama sonucun dikkatle okunması gerektiğini; red ise hesabın bilimsel
olarak anlamsız olacağını gösterir.

---

## 2. pepstats — protein fiziksel-kimyasal özellikleri — *EMBOSS*

**Kaynak:** `emboss/pepstats.c`, `nucleus/embprop.c`, `nucleus/embiep.c`; veri: `Eamino.dat`, `Emolwt.dat`, `Epk.dat`.

**Biyolojik temel:** Molekül ağırlığı (MW) jel elektroforezi ve kütle spektrometrisinde beklenen değeri; yük
ve izoelektrik nokta (pI) iyon değiştirme kromatografisini ve çözünürlüğü; 280 nm sönüm katsayısı (ε)
protein konsantrasyonunun UV ile ölçümünü belirler.

**Hesaplama:**

* **MW** = Σ kalıntı kütlesi + N-uç kütlesi + C-uç kütlesi (`embPropCalcMolwtMod`, `return sum + nmass + cmass`).
  Kalıntı kütleleri `Emolwt.dat` tablosundan, ortalama (varsayılan) veya monoizotopik (`-mono`) alınır.
* **ε280 (indirgenmiş)** = Σ kalıntı katkısı (`Eamino.dat` ExtCoeff sütunu; W ve Y katkı verir).
  **ε280 (sistin köprülü)** sisteinlerin disülfit köprüsü oluşturduğu varsayımıyla köprü başına katkı ekler.
  *Doğrulama:* insan lizozim C'de 5 W, 6 Y, 8 C → 5×5500 + 6×1490 = **36440**; 4 köprü × 125 = 500 ekleyince
  **36940**. Bu değerler EMBOSS çıktısıyla birebir aynıdır.
* **Yük ve pI:** iep ile aynı algoritma (Bölüm 3).
* **İnklüzyon cismi olasılığı** (Wilkinson–Harrison modeli; `pepstats.c` 171–182. satırlar):
  CV = λ₁·(N+G+P+S)/n + λ₂·|(R+K−D−E)/n − 0,03|, λ₁ = 15,43, λ₂ = −29,56, CV′ = 1,71;
  olasılık = 0,4934 + 0,276·|CV−CV′| − 0,0392·(CV−CV′)². CV − CV′ ≥ 0 ise "Improbability" yazılır.
* **Bileşim:** her harf için sayı, mol % ve DayhoffStat (mol % / Dayhoff doğal sıklığı).

**Parametreler:** `termini` (uç grupları ekle, varsayılan açık), `mono` (monoizotopik kütle, kapalı),
veri dosyaları `aadata`, `mwdata`, `pkdata`.

**Örnek:** `examples/protein/01_lizozim_insan.fasta` → MW 16537,02 Da, 148 kalıntı, yük +9,5, pI 9,3229.
Ubikuitin (76 aa) → 8564,84 Da; ExPASy ProtParam aynı değeri verir.

**Yorum:** Lizozim bazik bir proteindir (pI ≈ 9,3; bakteri hücre duvarındaki negatif yüklü yapılara
bağlanmasıyla uyumlu). Öncül dizi sinyal peptidi içerir; olgun proteinin MW'si daha düşüktür. Hangi formun
girildiği yoruma yazılmalıdır.

---

## 3. iep — yük eğrisi ve izoelektrik nokta — *EMBOSS*

**Kaynak:** `emboss/iep.c`, `nucleus/embiep.c` (`embIepPhConverge`, `embIepGetCharge`); veri: `Epk.dat`.

**Biyolojik temel:** Her iyonlaşabilir grup, pH'ye bağlı olarak proton alır ya da verir. Proteinin net
yükünün sıfır olduğu pH, izoelektrik noktadır (pI). Bu pH'de çözünürlük en düşüktür; izoelektrik
odaklamada protein bu noktada durur.

**Hesaplama (Henderson–Hasselbalch):** Asidik gruplar (C-uç, D, E, C, Y) için yük −1/(1+10^(pKa−pH)),
bazik gruplar (N-uç, K, R, H) için +1/(1+10^(pH−pKa)); net yük bunların toplamıdır. EMBOSS 6.6.0 `Epk.dat`
pKa değerleri: N-uç 7,5 · C-uç 3,6 · C 8,5 · D 3,9 · E 4,1 · H 6,5 · K 10,8 · R 12,5 · Y 10,1.

**Algoritma (pI):** İkiye bölme (bisection). pH 1 ve pH 14'te yük hesaplanır; işaretler aynıysa pI yoktur
(0 döner). Değilse orta pH'de yük pozitifse alt sınır, negatifse üst sınır ortaya taşınır; aralık 0,0001'den
küçük olana kadar sürer (`embiep.c` 600–640). Yük eğrisi ayrıca `step` adımlarıyla tablo olarak yazılır.

**Parametreler:** `step` (0,5; 0,01–1,0), `amino`/`carboxyl` (uç grup sayısı, 1), `termini`,
`lysinemodified` (modifiye lizin sayısı), `disulphides` (yükten düşülecek köprü sayısı).

**Örnek:** insan lizozim → pI 9,3229.

**Yorum:** pI tahmini, pKa tablosuna bağlıdır. Farklı programlar farklı tablolar kullanır; ör. EMBOSS 5.0
ile 6.6.0 arasında belgelenmiş bir pKa değişikliği vardır (`VALIDATION_REPORT.md` §3). Ondalık basamaklar
deneysel doğruluk anlamına gelmez.

---

## 4. pepinfo — kalıntı sınıfları ve hidropati profili — *EMBOSS (+ LocalBench düzeltmesi)*

**Kaynak:** `emboss/pepinfo.c`; veri: `Eaa_properties.dat`, `Eaa_hydropathy.dat`. Yer tutucu düzeltmesi:
`applications/web/exports.py` (`_drop_window_padding`, kendi kodumuz).

**Biyolojik temel:** Hidrofobik kalıntı kümeleri zar geçişli bölgeleri ve proteinin iç çekirdeğini,
hidrofilik kümeler yüzeyi ve antijenik bölgeleri işaret eder. Tek kalıntı değerleri gürültülü olduğu
için kayan pencere ortalaması kullanılır.

**Hesaplama:**

* **Sınıflar:** Her kalıntı için Tiny, Small, Aliphatic, Aromatic, Non-polar, Polar, Charged, Positive,
  Negative üyeliği (0/1) tablodan okunur.
* **Hidropati:** w uzunluklu pencere için h̄ = (1/w)·Σ h(kalıntı), üç ölçek: Kyte & Doolittle (1982),
  OHM (Sweet & Eisenberg), Consensus (Eisenberg). Değer pencerenin ortasına yazılır.
* **Yer tutucu düzeltmesi (bizim):** `pepinfo.c`, pencerenin sığmadığı ilk ⌊w/2⌋ ve son w−⌊w/2⌋−1
  pozisyona `0.00` yazar. Bu bir ölçüm değil, yer tutucudur. LocalBench yalnızca ⌊w/2⌋+1 … ⌊w/2⌋+L−w+1
  aralığını gösterir ve dışa aktarır; ham EMBOSS metni değiştirilmez.
  *Doğrulama:* lizozim (L = 148, w = 9) → 5–144. pozisyonlar; ilk değer = ilk 9 kalıntının
  (M K A L I V L G L) KD ortalaması = 19,5/9 = **2,1667**.

**Parametreler:** `hwindow` (9; 1 ≤ w ≤ dizi uzunluğu), `generalplot`, `hydropathyplot`.

**Yorum:** KD ortalaması pozitif olan uzun bölgeler (w = 19 ile ≈ 1,6 üzeri) zar geçişli sarmal adayı
olarak klasik biçimde yorumlanır. Ancak bu bir yapı tahmini değil, bir eğilim göstergesidir.

---

## 5. needle — global hizalama (Needleman–Wunsch) — *EMBOSS*

**Kaynak:** `emboss/needle.c`, `nucleus/embaln.c` (`embAlignPathCalcWithEndGapPenalties`,
`embAlignWalkNWMatrixUsingCompass`); matris: `EBLOSUM62` (protein), `EDNAFULL` (nükleotit).

**Biyolojik temel:** Benzer diziler çoğunlukla ortak atadan gelir (homoloji). Global hizalama iki dizinin
**tamamını** uç uca hizalar; benzer uzunluktaki homolog proteinleri karşılaştırmak için uygundur.

**Algoritma:** Dinamik programlama, afin boşluk cezalı (Gotoh) biçimde. Boşluk maliyeti = açma + (uzunluk−1)
× uzatma. Her hücrede üç durum (eşleşme, a'da boşluk, b'de boşluk) tutulur; en iyi yol geri izlenir.
Varsayılan olarak uç boşluklar cezalandırılmaz (`endweight` kapalı). Zaman ve bellek O(n·m); LocalBench
bu yüzden 40 milyon hücre sınırı uygular.

**Çıktı metrikleri:** uzunluk, özdeşlik (aynı harf), benzerlik (matriste pozitif skor), boşluk yüzdesi,
skor.

**Parametreler:** `datafile` (matris), `gapopen` (10; 0–100), `gapextend` (0,5; 0–10), `endweight`,
`endopen`, `endextend`.

**Örnek:** insan vs tavuk lizozim → uzunluk 148, özdeşlik %56,8, benzerlik %75,0, boşluk %0,7, skor 476,0.
DNA örneği: `dna/01` vs `dna/02` → EDNAFULL, %98,6 özdeşlik (281/285), skor 1389,0.

**Yorum:** Protein dizilerinde ~%30'un üzerindeki özdeşlik genellikle homolojiye işaret eder; insan ve
tavuk lizozimi aynı ailedendir. Skor matrise ve boşluk cezalarına bağlıdır; farklı ayarlarla elde edilen
skorlar karşılaştırılamaz.

---

## 6. water — yerel hizalama (Smith–Waterman) — *EMBOSS*

**Kaynak:** `emboss/water.c`, `nucleus/embaln.c` (`embAlignPathCalcSW`, `embAlignWalkSWMatrix`).

**Biyolojik temel:** Yalnızca en benzer **alt bölgeyi** bulur; ortak bir alan (domain) ya da motif
paylaşan, ama genel olarak farklı proteinler için uygundur.

**Algoritma:** Needleman–Wunsch ile aynı yineleme, ancak hücre skorları 0'ın altına inmez. Hizalama en
yüksek skorlu hücreden başlar ve 0'a ulaşınca biter.

**Parametreler:** `datafile`, `gapopen` (10), `gapextend` (0,5).

**Örnek:** insan vs tavuk lizozim → uzunluk 146, özdeşlik %57,5, skor 477,0 (globalden biraz yüksek, çünkü
uçlardaki uyumsuz kısımlar dışarıda kalır).

---

## 7. DNA dönüşümleri — *LocalBench (kendi kodumuz, tarayıcıda)*

**Kaynak:** `applications/web/static/seqtools.js`; doğrulama: `validation/ui_transforms_xcheck.py`.

| İşlev | Biyolojik anlam | Algoritma |
|---|---|---|
| `reverseComplement` | Karşı zincirin 5′→3′ okunuşu | Diziyi ters çevir, her bazı IUPAC tümleyeniyle değiştir (A↔T/U, G↔C, R↔Y, K↔M, B↔V, D↔H; S, W, N kendisi) |
| `translate` | mRNA'dan proteine (standart genetik kod, NCBI tablo 1) | Kodonları 3'erli oku; belirsiz kodonda her olası açılımı çevir, hepsi aynı amino asidi veriyorsa onu, değilse `X` yaz; sondaki eksik kodon N ile tamamlanır |
| `detectType` | DNA mı protein mi? | Bölüm 1'deki %90 kuralı |
| `composition` | Baz/kalıntı sıklığı | Sayım |

**Örnek:** `dna/01_demo_orf_yapay.fasta` (285 nt) → 94 aa + stop: `MASKGEELFTGVVPILVELDGDV…MPEGYV*`.
`dna/02` varyantındaki 4 transisyon da kodonun 3. pozisyonundadır; çeviri değişmez (**eş anlamlı
mutasyon**), oysa needle DNA düzeyinde 4 uyumsuzluk gösterir. Bu çift, genetik kodun dejenereliğini
göstermek için hazırlanmıştır.

**Yorum ve sınır:** Tek bir okuma çerçevesi (çerçeve 1) çevrilir; ORF arama, alternatif genetik kodlar
ve intron/ekzon ayrımı yoktur.

---

## 8. Primer tasarımı — *SequenceLab (ayrı uygulama, Primer3'ün Python portu)*

> **Not (yayın denetimi, 26 Ara 2026):** SequenceLab **ayrı ve yayımlanmamış** bir depodur (`../sequencelab-validation`). Bu bölümdeki sayılar oradaki raporlardan alınmıştır ve **bu depodan doğrulanamaz**. LocalBench'in kendi doğrulaması `references/golden/` ve `tests/` içindedir; primer hesapları LocalBench'te `native.primer` ve `native.primerqc` araçlarıyla, Biopython referansına karşı ölçülür.

**Kaynak:** `../sequencelab-validation/sequencelab/sequencelab.py`; referans: Primer3 2.6.1 (`oligotm`,
`ntdpal`, `ntthal`, `primer3_core`).

**Biyolojik temel:** PCR primerleri hedef bölgeyi çevreleyen, benzer erime sıcaklığına (Tm) sahip, kendi
üzerine ya da birbirine yapışmayan kısa oligonükleotitlerdir.

| Hesap | Yöntem | Kaynak koddaki karşılığı | Primer3 ile uyum |
|---|---|---|---|
| Tm | En yakın komşu (SantaLucia 1998 vb.), tuz/Mg²⁺/dNTP/DMSO düzeltmeleri; 36 nt üstü için uzun dizi formülü | `oligotm`, `long_seq_tm`, `seqtm` | 2262/2262 birebir |
| 3′ uç kararlılığı | Son 5 bazın ΔG'si | `end_oligodg` | 111/111 birebir |
| Öz-/çift tamamlayıcılık | dpal: yerel ve uç-bağlı hizalama skorları (en fazla 1 ardışık boşluk) | `dpal_local`, `dpal_global_end`, `dpal_local_end` | birebir (450/450 fuzz) |
| Hairpin / dimer Tm | Basitleştirilmiş Python modeli | `hairpin_tm`, `dimer_tm` | **Yaklaşık, %68 / %34 vakada hatalı → varsayılan kapalı**; kesin değer için yerel `ntthal` |
| Çift seçimi | Ceza fonksiyonu + sıralama + seçim | `choose_primer_pairs`, `obj_fn` | 8/8 şablon ve 16/16 ayar senaryosunda ilk-5 liste birebir |

Ayrıntı: `../sequencelab-validation/reports/COMPARISON_REPORT.md`, `DEFECTS.md`.
Örnek girdiler: `../sequencelab-validation/examples/`.

---

## Kaynaklar

* Rice P., Longden I., Bleasby A. (2000) EMBOSS: The European Molecular Biology Open Software Suite. *Trends Genet.* 16(6):276–277.
* Needleman S.B., Wunsch C.D. (1970) *J. Mol. Biol.* 48:443–453.
* Smith T.F., Waterman M.S. (1981) *J. Mol. Biol.* 147:195–197.
* Gotoh O. (1982) *J. Mol. Biol.* 162:705–708.
* Kyte J., Doolittle R.F. (1982) *J. Mol. Biol.* 157:105–132.
* Henikoff S., Henikoff J.G. (1992) BLOSUM. *PNAS* 89:10915–10919.
* Pace C.N. ve ark. (1995) Protein extinction coefficients. *Protein Sci.* 4:2411–2423.
* Wilkinson D.L., Harrison R.G. (1991) *Bio/Technology* 9:443–448.
* SantaLucia J. (1998) *PNAS* 95:1460–1465.
* Untergasser A. ve ark. (2012) Primer3 — new capabilities and interfaces. *Nucleic Acids Res.* 40(15):e115.
