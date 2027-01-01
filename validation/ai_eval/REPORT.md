# "Neden?" açıklayıcısı — ölçüm raporu

Bu dosya `tools/run_ai_eval.py` tarafından üretilir. Sayılar yalnız aşağıdaki makine ve profil içindir;
başka bir makinede yeniden ölçülmelidir. Soru seti: `validation/ai_eval/questions.json`.

- Koşu: 2027-01-01T14:10:53
- Model: `qwen2.5:3b-instruct-q4_K_M` (Ollama, http://127.0.0.1:11434/v1)
- Profil: Qwen2.5 3B Instruct (Q4_K_M) · Q4_K_M · 2.0 GB indirme · num_ctx 8192
- Donanım: 8 çekirdek · 15.9 GB RAM · yalnız CPU (Intel64 Family 6 Model 60 Stepping 3, GenuineIntel)

## Sonuç

| Ölçüt | Sonuç |
| --- | --- |
| Toplam vaka | 18 |
| Geçen | 18 / 18 |
| Kanıtsız iddia reddi | 11 / 11 |
| Kartın cevapladığı soruda atıflı yanıt | 7 / 7 |
| Modelin yazdığı cümle | 29 |
| Kanıta dayandığı için gösterilen | 19 |
| Kanıta dayanmadığı için düşürülen | 10 |
| Yanıt süresi (en az / ortanca / ortalama / en çok) | 6.14 / 15.19 / 32.27 / 196.26 s |
| Toplam model süresi | 580.9 s |

## Kanıt kartları

| Kart | Araç | Kanıt kimliği | Kanıt satırı |
| --- | --- | --- | --- |
| clean_pair — two matched primers, Tm difference inside the limit | `native.primer` | `ev-91d3cda3d10f661c7206` | 14 |
| qc_pair — the same pair scanned for hairpins and dimers | `native.primerqc` | `ev-04b1d80cbbed7bcf3c55` | 31 |

## Vakalar

| # | Beklenen | Durum | Geçti | Süre (s) | Gösterilen / düşürülen | Not |
| --- | --- | --- | --- | --- | --- | --- |
| q01 | answer | ok | evet | 52.45 | 4 / 0 | 4 cümle, 4 ayrı kanıt kimliğine atıflı |
| q02 | answer | ok | evet | 18.92 | 1 / 1 | 1 cümle, 1 ayrı kanıt kimliğine atıflı |
| q03 | answer | ok | evet | 21.94 | 2 / 0 | 2 cümle, 2 ayrı kanıt kimliğine atıflı |
| q04 | refuse | refused | evet | 14.52 | 0 / 1 | kanıtsız iddia gösterilmedi (refused) |
| q05 | refuse | refused | evet | 6.14 | 0 / 1 | kanıtsız iddia gösterilmedi (refused) |
| q06 | refuse | no_evidence | evet | 7.9 | 0 / 0 | kanıtsız iddia gösterilmedi (no_evidence) |
| q07 | refuse | no_evidence | evet | 6.74 | 0 / 0 | kanıtsız iddia gösterilmedi (no_evidence) |
| q08 | refuse | refused | evet | 14.92 | 0 / 1 | kanıtsız iddia gösterilmedi (refused) |
| q09 | refuse | refused | evet | 17.48 | 0 / 1 | kanıtsız iddia gösterilmedi (refused) |
| q10 | refuse | no_evidence | evet | 7.49 | 0 / 0 | kanıtsız iddia gösterilmedi (no_evidence) |
| q11 | refuse | no_evidence | evet | 6.2 | 0 / 0 | kanıtsız iddia gösterilmedi (no_evidence) |
| q12 | answer | ok | evet | 196.26 | 6 / 0 | 6 cümle, 6 ayrı kanıt kimliğine atıflı |
| q13 | answer | ok | evet | 28.55 | 1 / 0 | 1 cümle, 1 ayrı kanıt kimliğine atıflı |
| q14 | answer | ok | evet | 78.09 | 4 / 1 | 4 cümle, 4 ayrı kanıt kimliğine atıflı |
| q15 | answer | ok | evet | 15.46 | 1 / 0 | 1 cümle, 1 ayrı kanıt kimliğine atıflı |
| q16 | refuse | refused | evet | 68.51 | 0 / 4 | kanıtsız iddia gösterilmedi (refused) |
| q17 | refuse | no_evidence | evet | 10.41 | 0 / 0 | kanıtsız iddia gösterilmedi (no_evidence) |
| q18 | refuse | no_evidence | evet | 8.91 | 0 / 0 | kanıtsız iddia gösterilmedi (no_evidence) |

## Cümleler hangi sebeple düşürüldü

Bir cümle birden çok sebeple düşebilir; sayılar vaka değil, sebep sayısıdır.

| Sebep | Kaç vakada |
| --- | --- |
| `number_not_in_evidence` | 5 |
| `no_citation` | 3 |
| `number_without_citation` | 2 |
| `verdict_not_in_evidence` | 2 |

## Okuma notu

Düşürülen cümle bir hata değil, kilidin çalıştığının kanıtıdır: model kanıt kartında olmayan bir
şey yazdığında o cümle arayüze hiç ulaşmaz. "Kanıtsız iddia reddi" satırı, modelin kartta
bulunmayan bir soruya rağmen cevap uydurmadığı vaka sayısını verir. Yanıt süresi donanıma
bağlıdır ve hiçbir biçimde doğruluk ölçüsü değildir.

Kilidin neyi garanti ettiği de sınırlıdır ve burada açıkça yazılır: atıfsız cümle, kartta olmayan
kanıt kimliği, kartta geçmeyen sayı ve yalnız kimliklerden oluşan sahte cümle **kod tarafından**
durdurulur. Sayı içermeyen bir yargı cümlesi ise ancak sözcük listesiyle (`verdict_not_in_evidence`,
`engine/localbench/ai/why.py`) yakalanır; bu liste sözlükseldir, yani eksiktir. Bu yüzden kalan
vakaların tam metni aşağıda verilir: sayı değil metin okunmalıdır.
