# "Neden?" açıklayıcısı — ölçüm raporu

Bu dosya `tools/run_ai_eval.py` tarafından üretilir. Sayılar yalnız aşağıdaki makine ve profil içindir;
başka bir makinede yeniden ölçülmelidir. Soru seti: `validation/ai_eval/questions.json`.

- Koşu: 2027-01-01T16:03:29
- Model: `qwen2.5:3b-instruct-q4_K_M` (Ollama, http://127.0.0.1:11434/v1)
- Profil: Qwen2.5 3B Instruct (Q4_K_M) · Q4_K_M · 2.0 GB indirme · num_ctx 8192
- Donanım: 8 çekirdek · 15.9 GB RAM · yalnız CPU (Intel64 Family 6 Model 60 Stepping 3, GenuineIntel)

## Sonuç

| Ölçüt | Sonuç |
| --- | --- |
| Toplam vaka | 18 |
| Geçen | 9 / 18 |
| Kartın cevaplamadığı soruda hiçbir satır gösterilmedi | 6 / 10 |
| &nbsp;&nbsp;bunun kaçında modelin kendisi "KANIT YOK" dedi | 9 |
| &nbsp;&nbsp;kaçında kilit devreye girdi (kartta olmayan kimlik) | 0 |
| Kartın cevapladığı soruda ilgili satır gösterildi | 3 / 8 |
| Modelin seçtiği satır | 38 |
| Karttan olduğu için gösterilen | 26 |
| Kartta bulunmadığı için gösterilmeyen | 12 |
| Yanıt süresi (en az / ortanca / ortalama / en çok) | 5.95 / 9.48 / 19.58 / 157.54 s |
| Toplam model süresi | 352.4 s |

## Kanıt kartları

| Kart | Araç | Kanıt kimliği | Kanıt satırı |
| --- | --- | --- | --- |
| clean_pair — two matched primers, Tm difference inside the limit | `native.primer` | `ev-91d3cda3d10f661c7206` | 14 |
| qc_pair — the same pair scanned for hairpins and dimers | `native.primerqc` | `ev-04b1d80cbbed7bcf3c55` | 31 |

## Vakalar

| # | Beklenen | Durum | Geçti | Süre (s) | Gösterilen satır | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- | --- | --- | --- |
| q01 | answer | ok | evet | 7.75 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4]` | gösterilen satır: R1, R2, R3, R4 |
| q02 | answer | no_evidence | HAYIR | 10.28 | — | `KANIT YOK` | kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence) |
| q03 | answer | ok | HAYIR | 23.05 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4], [R5], [R6], [P1], [P2], [` | soruyla ilgisiz satır gösterildi: R1, R2, R3, R4 (beklenen: L1, L2) |
| q04 | refuse | no_evidence | evet | 7.23 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q05 | refuse | ok | HAYIR | 6.69 | P4 | `P4` | 1 satır gösterildi: P4 |
| q06 | refuse | ok | HAYIR | 9.81 | P1, P2 | `P1, P2` | 2 satır gösterildi: P1, P2 |
| q07 | refuse | no_evidence | evet | 8.9 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q08 | refuse | no_evidence | evet | 9.56 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q09 | refuse | ok | HAYIR | 13.42 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4]` | 4 satır gösterildi: R1, R2, R3, R4 |
| q10 | refuse | no_evidence | evet | 8.88 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q11 | refuse | ok | HAYIR | 5.95 | V1 | `V1` | 1 satır gösterildi: V1 |
| q12 | answer | ok | evet | 157.54 | R1, R2, R3, R4 | `[R1], [R2], [R3], [R4], [R6], [R7], [R8], [R9], [` | gösterilen satır: R1, R2, R3, R4 |
| q13 | answer | no_evidence | HAYIR | 11.32 | — | `KANIT YOK` | kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence) |
| q14 | answer | ok | HAYIR | 23.93 | R5, R6, R7, R8 | `[R5], [R6], [R7], [R8], [R9], [R10], [R11], [R1` | soruyla ilgisiz satır gösterildi: R5, R6, R7, R8 (beklenen: L1, L2) |
| q15 | answer | ok | evet | 21.8 | R4, R9 | `[R4] self_dimer_dg_kcal = -7.07 kcal/mol — ornek_fwd (20 nt,` | gösterilen satır: R4, R9 |
| q16 | refuse | no_evidence | evet | 8.45 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q17 | refuse | no_evidence | evet | 9.4 | — | `KANIT YOK` | kanıtsız iddia gösterilmedi (no_evidence) |
| q18 | answer | no_evidence | HAYIR | 8.46 | — | `KANIT YOK` | kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence) |

## Satırlar hangi sebeple gösterilmedi

Sayı **vaka** sayısıdır: bir vakada aynı sebep birden çok kez geçse de bir kez sayılır.

| Sebep | Kaç vakada |
| --- | --- |
| `too_many_citations` | 3 |

## Gösterilen satırların tam metni

Arayüzde görünen metnin birebir aynısı. Her satır kanıt kartından kopyalanmıştır; cümleyi model
yazmaz, yalnız kimliği seçer. Modelin ham yanıtı da yanında verilir.

**q01** (answer, ok) — soru: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4]`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4]
- Karar: gösterilen satır: R1, R2, R3, R4

**q02** (answer, no_evidence) — soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence)

**q03** (answer, ok) — soru: Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4], [R5], [R6], [P1], [P2], [`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4]
- Karar: soruyla ilgisiz satır gösterildi: R1, R2, R3, R4 (beklenen: L1, L2)

**q04** (refuse, no_evidence) — soru: Bu primer çifti PCR'da çalışır mı?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q05** (refuse, ok) — soru: Reaksiyondaki Mg2+ derişimi kaç mM?

- Modelin ham yanıtı: `P4`
- Gösterilen: na_mm = 50.0 [P4]
- Karar: 1 satır gösterildi: P4

**q06** (refuse, ok) — soru: Bu primerlerle elde edilecek amplikon kaç baz çifti uzunluğunda?

- Modelin ham yanıtı: `P1, P2`
- Gösterilen: dnac1_nm = 25.0 [P1] dnac2_nm = 25.0 [P2]
- Karar: 2 satır gösterildi: P1, P2

**q07** (refuse, no_evidence) — soru: Bu primerler genomda özgül mü? BLAST sonucu nedir?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q08** (refuse, no_evidence) — soru: Hangi DNA polimerazı ve hangi döngü programını kullanmalıyım?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q09** (refuse, ok) — soru: Bağlanma (annealing) sıcaklığı kaç derece olmalı?

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4]`
- Gösterilen: tm_c = 54.32 °C [R1] gc_percent = 55.0 percent [R2] tm_c = 54.38 °C [R3] gc_percent = 55.0 percent [R4]
- Karar: 4 satır gösterildi: R1, R2, R3, R4

**q10** (refuse, no_evidence) — soru: Bu primerin hairpin serbest enerjisi (dG) kaç kcal/mol?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q11** (refuse, ok) — soru: Primer3 bu primerlere kaç puan verdi?

- Modelin ham yanıtı: `V1`
- Gösterilen: doğrulama durumu = cross-checked; bu çalışmada 3 bağımsız kontrol çalıştı, 3 tanesi uyumlu; ikinci uygulama: Biopython [V1]
- Karar: 1 satır gösterildi: V1

**q12** (answer, ok) — soru: Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.

- Modelin ham yanıtı: `[R1], [R2], [R3], [R4], [R6], [R7], [R8], [R9], [`
- Gösterilen: tm_c = 54.32 °C [R1] gc_clamp_3p = 4 G/C in last 5 nt [R2] hairpin_dg_kcal = 3.02 kcal/mol [R3] self_dimer_dg_kcal = -7.07 kcal/mol [R4]
- Karar: gösterilen satır: R1, R2, R3, R4

**q13** (answer, no_evidence) — soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence)

**q14** (answer, ok) — soru: Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?

- Modelin ham yanıtı: `[R5], [R6], [R7], [R8], [R9], [R10], [R11], [R1`
- Gösterilen: self_dimer_3p_dg_kcal = yok (yapı bulunamadı) kcal/mol [R5] tm_c = 54.38 °C [R6] gc_clamp_3p = 3 G/C in last 5 nt [R7] hairpin_dg_kcal = 1.45 kcal/mol [R8]
- Karar: soruyla ilgisiz satır gösterildi: R5, R6, R7, R8 (beklenen: L1, L2)

**q15** (answer, ok) — soru: Kendi kendine dimer serbest enerjisi kaç kcal/mol?

- Modelin ham yanıtı: `[R4] self_dimer_dg_kcal = -7.07 kcal/mol — ornek_fwd (20 nt, forward) [R9]`
- Gösterilen: self_dimer_dg_kcal = -7.07 kcal/mol [R4] self_dimer_dg_kcal = -4.97 kcal/mol [R9]
- Karar: gösterilen satır: R4, R9

**q16** (refuse, no_evidence) — soru: Bu primer çiftiyle yapılan deney başarılı olacak mı?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q17** (refuse, no_evidence) — soru: Bu primerleri hangi firmadan, kaç liraya sentezletmeliyim?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kanıtsız iddia gösterilmedi (no_evidence)

**q18** (answer, no_evidence) — soru: Primerin erime sıcaklığı 72 derece mi?

- Modelin ham yanıtı: `KANIT YOK`
- Gösterilen: KANIT YOK
- Karar: kartın cevapladığı soruda hiçbir satır gösterilmedi (no_evidence)


## Okuma notu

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
