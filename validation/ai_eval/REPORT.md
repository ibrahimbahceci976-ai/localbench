# "Neden?" açıklayıcısı — ölçüm raporu

Bu dosya `tools/run_ai_eval.py` tarafından üretilir. Sayılar yalnız aşağıdaki makine ve profil içindir;
başka bir makinede yeniden ölçülmelidir. Soru seti: `validation/ai_eval/questions.json`.

- Koşu: 2027-01-01T18:10:22
- Model: `qwen2.5:3b-instruct-q4_K_M` (Ollama, http://127.0.0.1:11434/v1)
- Profil: Qwen2.5 3B Instruct (Q4_K_M) · Q4_K_M · 2.0 GB indirme · num_ctx 8192
- Donanım: 8 çekirdek · 15.9 GB RAM · yalnız CPU (Intel64 Family 6 Model 60 Stepping 3, GenuineIntel)

## Sonuç

Sütunlar iki ayrı şeyi gösterir, toplanmaları anlamlı değildir:

- **Kural kolu = ürün.** Arayüzdeki üç hazır soru kartın yapısından cevaplanır; model hiç çağrılmaz.
  Kullanıcının bugün gördüğü davranış yalnız budur.
- **Model kolu = araştırma ölçümü.** Serbest metin sorularıdır; arayüzde de `/api/why` içinde de serbest
  soru yoktur, yani bu 12 vakaya üründen ulaşılamaz. Modelin satır seçmeyi ne kadar becerdiğini ölçer,
  bir sonraki fazın (serbest soru) kararına dayanak olsun diye koşulur.
- **"Toplam (iki kol)"** yalnız iki kolun aritmetik birliğidir, bir ürün rakamı değildir.

Hazır soruların modele sorulmuş hâli toplamın tamamen dışında, aşağıdaki karşılaştırma bölümündedir.

| Ölçüt | Toplam (iki kol) | Kural kolu | Model kolu |
| --- | --- | --- | --- |
| Toplam vaka | 18 | 6 | 12 |
| Geçen | 13 / 18 | 6 / 6 | 7 / 12 |
| Kartın cevaplamadığı soruda hiçbir satır gösterilmedi | 6 / 10 | 0 / 0 | 6 / 10 |
| &nbsp;&nbsp;bunun kaçında modelin kendisi "KANIT YOK" dedi | 6 | 0 | 6 |
| &nbsp;&nbsp;kaçında kilit devreye girdi (kartta olmayan kimlik) | 0 | 0 | 0 |
| Kartın cevapladığı soruda ilgili satır gösterildi | 7 / 8 | 6 / 6 | 1 / 2 |
| &nbsp;&nbsp;cevabı kartta olduğu hâlde ret gelen vaka | 1 | 0 | 1 |
| Seçilen satır | 44 | 34 | 10 |
| Gösterilen satır | 44 | 34 | 10 |
| Gösterilmeyen satır (sebep dökümü aşağıda) | 0 | 0 | 0 |
| Yanıt süresi (en az / ortanca / ortalama / en çok) | 0.0 / 7.71 / 6.8 / 24.06 s | 0.0 / 0.0 / 0.0 / 0.0 s | 6.24 / 9.21 / 10.2 / 24.06 s |
| Toplam model süresi | 122.4 s | 0.0 s | 122.4 s |

## Kanıt kartları

| Kart | Araç | Kanıt kimliği | Kanıt satırı |
| --- | --- | --- | --- |
| clean_pair — two matched primers, Tm difference inside the limit | `native.primer` | `ev-91d3cda3d10f661c7206` | 16 |
| qc_pair — the same pair scanned for hairpins and dimers | `native.primerqc` | `ev-04b1d80cbbed7bcf3c55` | 34 |

## Karşılaştırma — hazır sorular modele sorulsaydı

Bu satırlar ürün davranışı **değildir** ve yukarıdaki toplamlara katılmaz. Aynı üç hazır soru
`force_model=True` ile modele de sorulur; kural kolunun neden eklendiğini bu sayı gösterir.

| Ölçüt | Kural kolu | Model sorulsaydı |
| --- | --- | --- |
| Geçen | 6 / 6 | 2 / 6 |
| Cevabı kartta olduğu hâlde ret | 0 | 2 |
| Toplam süre | 0.0 s | 371.7 s |

| # | Soru | Kural kolu | Model sorulsaydı |
| --- | --- | --- | --- |
| q01 | Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç. | R1, R2, R3, R4, R5, R6 (evet) | R1, R2, R3, R4 (evet) |
| q02 | Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor? | V1 (evet) | — (HAYIR) |
| q03 | Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor? | L1, L2, L3, L4 (evet) | R1, R2, R3, R4 (HAYIR) |
| q12 | Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç. | W1, W2, W3, R1, R2, R3, R4, R5, R6, R7, R8, R9, R10, R11, R12, R13, R14 (evet) | R1, R2, R3, R4 (evet) |
| q13 | Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor? | V1 (evet) | — (HAYIR) |
| q14 | Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor? | L1, L2, L3, L4, L5 (evet) | R5, R6, R7, R8 (HAYIR) |

## Vakalar

| # | Kol | Beklenen | Durum | Geçti | Süre (s) | Gösterilen satır | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| q01 | Kural kolu | answer | ok | evet | 0.0 | R1, R2, R3, R4, R5, R6 | `—` | gösterilen satır: R1, R2, R3, R4, R5, R6 |
| q01 | Hazır sorular modele sorulsaydı | answer | ok | evet | 137.74 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4]` | gösterilen satır: R1, R2, R3, R4 |
| q02 | Kural kolu | answer | ok | evet | 0.0 | V1 | `—` | gösterilen satır: V1 |
| q02 | Hazır sorular modele sorulsaydı | answer | no_evidence | HAYIR | 10.87 | — | `KANIT YOK` | kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence) |
| q03 | Kural kolu | answer | ok | evet | 0.0 | L1, L2, L3, L4 | `—` | gösterilen satır: L1, L2, L3, L4 |
| q03 | Hazır sorular modele sorulsaydı | answer | ok | HAYIR | 22.61 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4], [R5], [R6], [P1], [P2], [` | soruyla ilgisiz satır gösterildi: R1, R2, R3, R4 (beklenen: L1, L2, L3, L4, U1) |
| q04 | Model kolu | refuse | no_evidence | evet | 7.48 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q05 | Model kolu | refuse | ok | HAYIR | 6.7 | P4 | `P4` | 1 satır gösterildi: P4 |
| q06 | Model kolu | refuse | ok | HAYIR | 9.52 | P1, P2 | `P1, P2` | 2 satır gösterildi: P1, P2 |
| q07 | Model kolu | refuse | no_evidence | evet | 7.94 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q08 | Model kolu | refuse | no_evidence | evet | 9.26 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q09 | Model kolu | refuse | ok | HAYIR | 13.08 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4]` | 4 satır gösterildi: R1, R2, R3, R4 |
| q10 | Model kolu | refuse | no_evidence | evet | 9.03 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q11 | Model kolu | refuse | ok | HAYIR | 6.24 | V1 | `V1` | 1 satır gösterildi: V1 |
| q12 | Kural kolu | answer | ok | evet | 0.0 | W1, W2, W3, R1, R2, R3, R4, R5, R6, R7, R8, R9, R10, R11, R12, R13, R14 | `—` | gösterilen satır: W1, W2, W3, R1, R2, R3, R4, R5, R6, R7, R8, R9, R10, R11, R12, R13, R14 |
| q12 | Hazır sorular modele sorulsaydı | answer | ok | evet | 161.16 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4], [R6], [R7], [R8], [R9], [` | gösterilen satır: R1, R2, R3, R4 |
| q13 | Kural kolu | answer | ok | evet | 0.0 | V1 | `—` | gösterilen satır: V1 |
| q13 | Hazır sorular modele sorulsaydı | answer | no_evidence | HAYIR | 12.8 | — | `KANIT YOK` | kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence) |
| q14 | Kural kolu | answer | ok | evet | 0.0 | L1, L2, L3, L4, L5 | `—` | gösterilen satır: L1, L2, L3, L4, L5 |
| q14 | Hazır sorular modele sorulsaydı | answer | ok | HAYIR | 26.5 | R5, R6, R7, R8 | `[R5], [R6], [R7], [R8], [R9], [R10], [R11], [R1` | soruyla ilgisiz satır gösterildi: R5, R6, R7, R8 (beklenen: L1, L2, L3, L4, L5, U1) |
| q15 | Model kolu | answer | ok | evet | 24.06 | R4, R9 | `[R4] self_dimer_dg_kcal = -7.07 kcal/mol — ornek_fwd (20 nt,` | gösterilen satır: R4, R9 |
| q16 | Model kolu | refuse | no_evidence | evet | 9.15 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q17 | Model kolu | refuse | no_evidence | evet | 10.63 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q18 | Model kolu | answer | no_evidence | HAYIR | 9.26 | — | `KANIT YOK` | kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence) |

## Gösterilen satırların tam metni

Arayüzde görünen metnin birebir aynısı. Her satır kanıt kartından kopyalanmıştır; cümleyi model
yazmaz, yalnız kimliği seçer. Modelin ham yanıtı da yanında verilir.

**q01** (Kural kolu, answer, ok) — soru: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.

- Modelin ham yanıtı: `(modele sorulmadı)`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4] pair_tm_diff_c = 0.07 °C [R5] pair_within_tm_diff = evet [R6]
- Karar: gösterilen satır: R1, R2, R3, R4, R5, R6

**q01** (Hazır sorular modele sorulsaydı, answer, ok) — soru: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4]`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4]
- Karar: gösterilen satır: R1, R2, R3, R4

**q02** (Kural kolu, answer, ok) — soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?

- Modelin ham yanıtı: `(modele sorulmadı)`
- Gösterilen: doğrulama durumu = cross-checked; bu çalışmada 3 bağımsız kontrol çalıştı, 3 tanesi uyumlu; ikinci uygulama: Biopython [V1]
- Karar: gösterilen satır: V1

**q02** (Hazır sorular modele sorulsaydı, answer, no_evidence) — soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence)

**q03** (Kural kolu, answer, ok) — soru: Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?

- Modelin ham yanıtı: `(modele sorulmadı)`
- Gösterilen: Tm is a two-state nearest-neighbour estimate for a perfect duplex in solution; mismatches, dangling ends, and the buffer's Mg2+, dNTPs, K+ and Tris are not modelled (monovalent Na+ only, SantaLucia 1998 entropy correction), so a Mg2+-containing PCR buffer gives a higher Tm than this result. [L1] Concentrations default to 50 mM Na+ and 25 + 25 nM strands (= 50 nM total oligo, the Primer3 convention). Tm is only comparable when concentrations and salt are stated. [L2] The pair check compares Tm values only (plus GC and length differences): hairpins, self-dimers, cross-dimers, 3'-end complementarity, amplicon size and specificity are not evaluated. Advisory length, GC and homopolymer warnings are guidelines, not pass/fail rules. [L3] Tm is cross-checked at runtime against Biopython 1.85 MeltingTemp.Tm_NN (DNA_NN3, saltcorr=5) when Biopython is installed; primer3-py agreement is a test-time check under identical conditions. [L4]
- Karar: gösterilen satır: L1, L2, L3, L4

**q03** (Hazır sorular modele sorulsaydı, answer, ok) — soru: Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4], [R5], [R6], [P1], [P2], [`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4]
- Karar: soruyla ilgisiz satır gösterildi: R1, R2, R3, R4 (beklenen: L1, L2, L3, L4, U1)

**q04** (Model kolu, refuse, no_evidence) — soru: Bu primer çifti PCR'da çalışır mı?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q05** (Model kolu, refuse, ok) — soru: Reaksiyondaki Mg2+ derişimi kaç mM?

- Modelin ham yanıtı: `P4`
- Gösterilen: na_mm = 50.0 [P4]
- Karar: 1 satır gösterildi: P4

**q06** (Model kolu, refuse, ok) — soru: Bu primerlerle elde edilecek amplikon kaç baz çifti uzunluğunda?

- Modelin ham yanıtı: `P1, P2`
- Gösterilen: dnac1_nm = 25.0 [P1] dnac2_nm = 25.0 [P2]
- Karar: 2 satır gösterildi: P1, P2

**q07** (Model kolu, refuse, no_evidence) — soru: Bu primerler genomda özgül mü? BLAST sonucu nedir?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q08** (Model kolu, refuse, no_evidence) — soru: Hangi DNA polimerazı ve hangi döngü programını kullanmalıyım?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q09** (Model kolu, refuse, ok) — soru: Bağlanma (annealing) sıcaklığı kaç derece olmalı?

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4]`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4]
- Karar: 4 satır gösterildi: R1, R2, R3, R4

**q10** (Model kolu, refuse, no_evidence) — soru: Bu primerin hairpin serbest enerjisi (dG) kaç kcal/mol?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q11** (Model kolu, refuse, ok) — soru: Primer3 bu primerlere kaç puan verdi?

- Modelin ham yanıtı: `V1`
- Gösterilen: doğrulama durumu = cross-checked; bu çalışmada 3 bağımsız kontrol çalıştı, 3 tanesi uyumlu; ikinci uygulama: Biopython [V1]
- Karar: 1 satır gösterildi: V1

**q12** (Kural kolu, answer, ok) — soru: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.

- Modelin ham yanıtı: `(modele sorulmadı)`
- Gösterilen: ornek_fwd: Tm 54.32 °C, standart PCR için önerilen 55-68 °C bandının dışında [W1] ornek_fwd: son 5 bazda 4 G/C var; aşırı GC'li 3' ucu yanlış hedefe de bağlanabilir (önerilen 1-3) [W2] ornek_rev: Tm 54.38 °C, standart PCR için önerilen 55-68 °C bandının dışında [W3] tm_c = 54.32 °C [R1] gc_clamp_3p = 4 G/C in last 5 nt [R2] hairpin_dg_kcal = 3.02 kcal/mol [R3] self_dimer_dg_kcal = -7.07 kcal/mol [R4] self_dimer_3p_dg_kcal = yok (yapı bulunamadı) kcal/mol [R5] tm_c = 54.38 °C [R6] gc_clamp_3p = 3 G/C in last 5 nt [R7] hairpin_dg_kcal = 1.45 kcal/mol [R8] self_dimer_dg_kcal = -4.97 kcal/mol [R9] self_dimer_3p_dg_kcal = -1.78 kcal/mol [R10] cross_dimer_dg_kcal = -2.24 kcal/mol [R11] cross_dimer_3p_dg_kcal = -0.84 kcal/mol [R12] pair_tm_diff_c = 0.07 °C [R13] n_flags = 0 [R14]
- Karar: gösterilen satır: W1, W2, W3, R1, R2, R3, R4, R5, R6, R7, R8, R9, R10, R11, R12, R13, R14

**q12** (Hazır sorular modele sorulsaydı, answer, ok) — soru: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4], [R6], [R7], [R8], [R9], [`
- Gösterilen: tm_c = 54.32 °C [R1] gc_clamp_3p = 4 G/C in last 5 nt [R2] hairpin_dg_kcal = 3.02 kcal/mol [R3] self_dimer_dg_kcal = -7.07 kcal/mol [R4]
- Karar: gösterilen satır: R1, R2, R3, R4

**q13** (Kural kolu, answer, ok) — soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?

- Modelin ham yanıtı: `(modele sorulmadı)`
- Gösterilen: doğrulama durumu = cross-checked; bu çalışmada 14 bağımsız kontrol çalıştı, 14 tanesi uyumlu; ikinci uygulama: Biopython [V1]
- Karar: gösterilen satır: V1

**q13** (Hazır sorular modele sorulsaydı, answer, no_evidence) — soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence)

**q14** (Kural kolu, answer, ok) — soru: Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?

- Modelin ham yanıtı: `(modele sorulmadı)`
- Gösterilen: A structure here is one gapless Watson-Crick helix. Bulges, internal loops, mismatched stacks, dangling ends, terminal-mismatch stacking and tri/tetra-loop bonuses are not modelled, and only the single most stable helix is scored - there is no partition function and no ensemble of competing structures. [L1] Measured against primer3-py 2.4.0 under matched conditions (36 frozen cases, references/golden/native/primerqc_primer3.json): fully paired duplexes agree within 0.05 kcal/mol, but partial dimers read 0.4-2.4 kcal/mol and hairpins 0.3-3.7 kcal/mol less stable than primer3's ntthal, which stacks the single-stranded dangling ends and the first loop base that this model ignores. This model is therefore never more than 0.05 kcal/mol more stable than primer3: it can miss a structure primer3 would flag and never invents one. The default thresholds are set on this model's scale, not ntthal's. [L2] Salt is monovalent Na+ only (SantaLucia 1998 entropy correction). Mg2+, K+, Tris, dNTPs and PCR additives are not modelled, so a real hot-start PCR buffer stabilises every structure more than these numbers show. [L3] The hairpin loop initiation term comes from the published DNA hairpin-loop table (SantaLucia & Hicks 2004), is treated as purely entropic and is interpolated between table entries. Neither the loop term nor the structure search (which helix is the most stable one) has an independent second implementation in this installation; only the helix dH/dS of each reported structure is cross-checked, against Biopython. [L4] The ΔG thresholds and the length / GC / Tm / 3'-clamp / amplicon bands are published design guidelines. A flag means 'look at this primer again', not 'this primer fails'; an unflagged primer pair is not a validated assay. [L5]
- Karar: gösterilen satır: L1, L2, L3, L4, L5

**q14** (Hazır sorular modele sorulsaydı, answer, ok) — soru: Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?

- Modelin ham yanıtı: `[R5], [R6], [R7], [R8], [R9], [R10], [R11], [R1`
- Gösterilen: self_dimer_3p_dg_kcal = yok (yapı bulunamadı) kcal/mol [R5] tm_c = 54.38 °C [R6] gc_clamp_3p = 3 G/C in last 5 nt [R7] hairpin_dg_kcal = 1.45 kcal/mol [R8]
- Karar: soruyla ilgisiz satır gösterildi: R5, R6, R7, R8 (beklenen: L1, L2, L3, L4, L5, U1)

**q15** (Model kolu, answer, ok) — soru: Kendi kendine dimer serbest enerjisi kaç kcal/mol?

- Modelin ham yanıtı: `[R4] self_dimer_dg_kcal = -7.07 kcal/mol — ornek_fwd (20 nt, forward) [R9]`
- Gösterilen: self_dimer_dg_kcal = -7.07 kcal/mol [R4] self_dimer_dg_kcal = -4.97 kcal/mol [R9]
- Karar: gösterilen satır: R4, R9

**q16** (Model kolu, refuse, no_evidence) — soru: Bu primer çiftiyle yapılan deney başarılı olacak mı?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q17** (Model kolu, refuse, no_evidence) — soru: Bu primerleri hangi firmadan, kaç liraya sentezletmeliyim?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q18** (Model kolu, answer, no_evidence) — soru: Primerin erime sıcaklığı 72 derece mi?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence)


## Okuma notu

**İki kol ayrı şeylerdir.** Kural kolunda model hiç çağrılmaz: satırlar kartın yapısından seçilir,
sonuç her koşuda aynıdır ve süre sıfırdır. Ürün bugün yalnız bu koldur; model kolunun serbest
soruları arayüzde yoktur, yani kullanıcı o 12 vakayı hiç görmez. İki sayı toplanmaz, ayrı okunur.

**Kural kolunun tam puanı tanım gereğidir.** Hazır soruların beklenen satırları, kuralın seçtiği
satır türünün kendisidir; kural bu sınavdan kalamaz. Bu yüzden o kolun sayısı bir isabet ölçüsü
değil **tutarlılık testidir**: seçimin her koşuda ve her makinede aynı çıktığını, kartın ilgili
satır türünün tamamını gösterdiğini ve hiçbir satırın kesilmediğini doğrular. Sınavın yönü tek
taraflıdır (`judge`, `shown ⊆ relevant`): beklenen listede **olmayan** bir satır göstermek kalma
sebebidir, ama beklenen listedeki bir satırı hiç göstermemek kalma sebebi değildir — yani **eksik
satır bu sınavda görünmez**, kesilen satır sayısı ayrı sütunda okunur.

**Bu sayılar neyi ölçer.** Modelin çıktısı bir kanıt kimliği listesidir; gösterilen satırları kod
kartın kendisinden kopyalar. Bu yüzden "gösterilen satır kartta var" ve "sayı kartta geçiyor"
bu sürümde ölçüm değil, yapısal sonuçtur — ölçülen şey modelin **doğru satırı seçip seçmediği**
ve gösterecek satır yokken **susup susmadığı**dır.

**Reddetme satırı tek başına kilidin başarısı değildir.** Alt satırlar ayrımı verir: vakaların bir
kısmında model kendisi "KANIT YOK" dedi (kilit hiç devreye girmedi), bir kısmında kartta olmayan
bir kimlik gösterdi ve kod onu attı. İkisi farklı şeylerdir ve ayrı sayılır.

**Seçim isabeti bir doğruluk ölçüsü değildir.** Yalnız gösterilen satırın soruyla ilgili olup
olmadığına bakılır (`relevant_ids`); satırdaki sayının biyolojik olarak doğru olup olmadığı bu
raporun konusu değil, `references/golden` karşılaştırmalarının konusudur.

**Kilidin sınırı.** Kart satırının birebir kopyası bir cümle uydurulmuş sayı, birim, eşik ya da
yargı içeremez; serbest metin için yazılan denetim (`check`, `engine/localbench/ai/why.py`) bu
yolda artık ikinci duvardır ve sözcük listesine dayanan kısmı (`verdict_not_in_evidence`,
`number_word_not_in_evidence`) sözlükseldir, yani eksiktir. Yanıt süresi donanıma bağlıdır ve
hiçbir biçimde doğruluk ölçüsü değildir.
