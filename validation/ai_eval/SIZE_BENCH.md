# Yönlendirici — model boyutu ölçümü

Bu dosyayı `tools/ai_size_bench.py` üretir. Sayılar **yalnız aşağıdaki makine** içindir ve bir
doğruluk iddiası değildir: ölçülen şey, geliştirme kümesindeki el yazısı cümlelerde modelin doğru
araç kimliğini seçip seçmediğidir.

- Koşu: 2027-01-02T04:44:04 · uç nokta `127.0.0.1:11434` (yalnız loopback)
- Soru seti: `validation/router/tohum-cumleler.json`, **42 geliştirme cümlesi** (en=21, tr=21), 21 geçerli cevap
- çeşitleme uygulanmadı: ölçüm yalnız el yazısı cümleler üzerinedir
- Makine: Intel(R) Core(TM) i7-4702HQ CPU @ 2.20GHz · 4 çekirdek / 8 iş parçacığı · 15,9 GB RAM · yalnız CPU
- Kabul sınırı: **30 sn/yanıt**; istek tavanı 120 sn (tavana çarpan istek başarısızdır, süresi ortancaya katılmaz)

## Kollar ne ölçer

| Kol | `format` | Araç listesi | Bu kolda ölçülen |
| --- | --- | --- | --- |
| şemasız (çıplak liste) | yok | yalnız kimlikler | hem doğru kimlik hem **biçim**: model kendiliğinden temiz bir JSON nesnesi veriyor mu. |
| şema + çıplak liste | JSON Şeması, cevap `enum` ile 20 araç + `ARAÇ YOK` ile sınırlı | yalnız kimlikler | yalnız **doğru** kimliği seçmek. Geçerli JSON ve "kimlik listede var" burada yapısal sonuçtur, ölçüm değildir. |
| şema + açıklamalı liste | JSON Şeması (aynı) | kimlik + aracın kayıt defterindeki tek satırlık amacı | aynı şey, ama model artık `iep`'in ne yaptığını **biliyor**: kalan hata akıl yürütme hatasıdır. |

Kolların farkı koşum takımının (harness) payıdır: başarının ne kadarı modelden, ne kadarı etrafındaki
kodun dayattığı biçimden ve verdiği bağlamdan geliyor. **Eğitimin payı bu tabloda yoktur**: hiçbir model
ince ayardan geçmedi, üç kol da ham modeldir.

## Sonuç

| Model | Parametre | Nicemleme | Kol | Doğru araç | Doğru (en) | Doğru (tr) | Geçerli JSON | Ortanca | %90 | En kötü | 30 sn üstü | Zaman aşımı | Bellek (tepe) | Kabul |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `qwen2.5:1.5b-instruct-q4_K_M` | 1.5B | Q4_K_M | şemasız (çıplak liste) | **0/42** | 0/21 | 0/21 | 1/42 | 1.31 s | 1.64 s | 7.78 s | 0 | 0 | 1215.0 MB | evet |
| `qwen2.5:1.5b-instruct-q4_K_M` | 1.5B | Q4_K_M | şema + çıplak liste | **7/42** | 4/21 | 3/21 | 42/42 | 1.29 s | 1.45 s | 8.06 s | 0 | 0 | 1231.2 MB | evet |
| `qwen2.5:1.5b-instruct-q4_K_M` | 1.5B | Q4_K_M | şema + açıklamalı liste | **16/42** | 13/21 | 3/21 | 42/42 | 1.31 s | 1.62 s | 12.88 s | 0 | 0 | 1243.2 MB | evet |
| `qwen2.5:3b-instruct-q4_K_M` | 3.1B | Q4_K_M | şemasız (çıplak liste) | **10/42** | 6/21 | 4/21 | 40/42 | 2.07 s | 2.3 s | 18.73 s | 0 | 0 | 2157.5 MB | evet |
| `qwen2.5:3b-instruct-q4_K_M` | 3.1B | Q4_K_M | şema + çıplak liste | **11/42** | 6/21 | 5/21 | 42/42 | 2.08 s | 2.33 s | 13.61 s | 0 | 0 | 2158.6 MB | evet |
| `qwen2.5:3b-instruct-q4_K_M` | 3.1B | Q4_K_M | şema + açıklamalı liste | **19/42** | 13/21 | 6/21 | 42/42 | 2.25 s | 2.58 s | 27.03 s | 0 | 0 | 2191.7 MB | evet |
| `qwen3:1.7b` | 2.0B | Q4_K_M | şemasız (çıplak liste) | **9/42** | 5/21 | 4/21 | 42/42 | 1.5 s | 1.66 s | 11.59 s | 0 | 0 | 1900.2 MB | evet |
| `qwen3:1.7b` | 2.0B | Q4_K_M | şema + çıplak liste | **9/42** | 5/21 | 4/21 | 42/42 | 1.56 s | 1.75 s | 8.51 s | 0 | 0 | 1898.8 MB | evet |
| `qwen3:1.7b` | 2.0B | Q4_K_M | şema + açıklamalı liste | **21/42** | 12/21 | 9/21 | 42/42 | 1.76 s | 1.98 s | 15.97 s | 0 | 0 | 1918.7 MB | evet |
| `qwen3.5:2b` | 1.9B | Q8_0 | şemasız (çıplak liste) | **10/42** | 5/21 | 5/21 | 42/42 | 10.81 s | 11.17 s | 20.17 s | 0 | 0 | 2842.9 MB | evet |
| `qwen3.5:2b` | 1.9B | Q8_0 | şema + çıplak liste | **10/42** | 5/21 | 5/21 | 42/42 | 11.38 s | 11.7 s | 14.8 s | 0 | 0 | 2843.5 MB | evet |
| `qwen3.5:2b` | 1.9B | Q8_0 | şema + açıklamalı liste | **26/42** | 14/21 | 12/21 | 42/42 | 17.8 s | 18.3 s | 27.58 s | 0 | 0 | 2897.1 MB | evet |
| `qwen3.5:2b-q4_K_M` | 1.9B | Q4_K_M | şemasız (çıplak liste) | **11/42** | 7/21 | 4/21 | 42/42 | 6.16 s | 6.53 s | 12.44 s | 0 | 0 | 2141.6 MB | evet |
| `qwen3.5:2b-q4_K_M` | 1.9B | Q4_K_M | şema + çıplak liste | **11/42** | 7/21 | 4/21 | 42/42 | 6.28 s | 6.47 s | 9.55 s | 0 | 0 | 2142.0 MB | evet |
| `qwen3.5:2b-q4_K_M` | 1.9B | Q4_K_M | şema + açıklamalı liste | **25/42** | 14/21 | 11/21 | 42/42 | 9.75 s | 9.91 s | 16.22 s | 0 | 0 | 2198.3 MB | evet |
| `gemma4:e2b` | 4.6B | Q4_K_M | şemasız (çıplak liste) | **19/42** | 12/21 | 7/21 | 42/42 | 3.16 s | 3.34 s | 21.66 s | 0 | 0 | 4758.5 MB | evet |
| `gemma4:e2b` | 4.6B | Q4_K_M | şema + çıplak liste | **19/42** | 12/21 | 7/21 | 42/42 | 3.28 s | 3.39 s | 11.0 s | 0 | 0 | 4758.0 MB | evet |
| `gemma4:e2b` | 4.6B | Q4_K_M | şema + açıklamalı liste | **34/42** | 19/21 | 15/21 | 42/42 | 1.25 s | 1.45 s | 13.78 s | 0 | 0 | 4791.3 MB | evet |

"Doğru araç" = cevabın kendisi geçerli JSON **ve** kimlik beklenen araç. Biçimi bozuk ama
kimliği doğru cevaplar aşağıda ayrı sayılır ("onarımla kurtulan"): şemasız kolun asıl bedeli odur.

## Ölçüm anındaki yük ve bellek

CPU yükü her kolun **başında** (model bellekten düşürülmüş hâlde) ve sonunda ölçülür. %35 üstü yük
ölçümü şüpheli yapar; o satır aşağıda işaretlidir.

İki bellek sütunu aynı şeyi ölçmez ve çelişebilir: **tepe RSS** işletim sisteminin gördüğü gerçek
ayak izidir (sunucu + `llama-server.exe`), "16 GB'a sığar mı" sorusunun cevabı budur; **Ollama'nın
beyanı** yalnız modelin kendi tahsisidir ve yardımcı parçaları (görüntü yansıtıcısı, taslak model,
bellek eşlemeli ağırlıklar) saymayabilir. Fark büyükse rapor RSS'i esas alır.

| Model | Kol | CPU (kol öncesi) | CPU (kol sonrası) | Ollama tepe RSS | Ollama'nın beyanı (yüklü model) | Şüpheli |
| --- | --- | --- | --- | --- | --- | --- |
| `qwen2.5:1.5b-instruct-q4_K_M` | şemasız (çıplak liste) | 9.7 % | 9.0 % | 1215.0 MB | 1118.8 MB | hayır |
| `qwen2.5:1.5b-instruct-q4_K_M` | şema + çıplak liste | 10.3 % | 6.5 % | 1231.2 MB | 1118.8 MB | hayır |
| `qwen2.5:1.5b-instruct-q4_K_M` | şema + açıklamalı liste | 5.7 % | 4.0 % | 1243.2 MB | 1118.8 MB | hayır |
| `qwen2.5:3b-instruct-q4_K_M` | şemasız (çıplak liste) | 6.3 % | 6.5 % | 2157.5 MB | 2067.9 MB | hayır |
| `qwen2.5:3b-instruct-q4_K_M` | şema + çıplak liste | 11.0 % | 17.5 % | 2158.6 MB | 2067.9 MB | hayır |
| `qwen2.5:3b-instruct-q4_K_M` | şema + açıklamalı liste | 10.3 % | 7.0 % | 2191.7 MB | 2067.9 MB | hayır |
| `qwen3:1.7b` | şemasız (çıplak liste) | 5.7 % | 16.5 % | 1900.2 MB | 1799.2 MB | hayır |
| `qwen3:1.7b` | şema + çıplak liste | 11.0 % | 9.0 % | 1898.8 MB | 1799.2 MB | hayır |
| `qwen3:1.7b` | şema + açıklamalı liste | 9.7 % | 11.0 % | 1918.7 MB | 1799.2 MB | hayır |
| `qwen3.5:2b` | şemasız (çıplak liste) | 5.3 % | 8.5 % | 2842.9 MB | 2259.9 MB | hayır |
| `qwen3.5:2b` | şema + çıplak liste | 7.7 % | 9.0 % | 2843.5 MB | 2259.9 MB | hayır |
| `qwen3.5:2b` | şema + açıklamalı liste | 6.7 % | 7.5 % | 2897.1 MB | 2259.9 MB | hayır |
| `qwen3.5:2b-q4_K_M` | şemasız (çıplak liste) | 10.3 % | 9.5 % | 2141.6 MB | 1556.4 MB | hayır |
| `qwen3.5:2b-q4_K_M` | şema + çıplak liste | 7.7 % | 8.0 % | 2142.0 MB | 1556.4 MB | hayır |
| `qwen3.5:2b-q4_K_M` | şema + açıklamalı liste | 9.3 % | 9.5 % | 2198.3 MB | 1556.4 MB | hayır |
| `gemma4:e2b` | şemasız (çıplak liste) | 12.3 % | 17.0 % | 4758.5 MB | 1027.4 MB | hayır |
| `gemma4:e2b` | şema + çıplak liste | 9.7 % | 7.0 % | 4758.0 MB | 1027.4 MB | hayır |
| `gemma4:e2b` | şema + açıklamalı liste | 7.3 % | 9.5 % | 4791.3 MB | 1027.4 MB | hayır |

## Lisans

Aşağıdaki metin **modelin kendi Ollama paketinden** (`/api/show`) okunmuştur, elle yazılmamıştır.
Paketin içindeki lisans dosyası her zaman yukarı akış model kartının tamamı değildir: dağıtımdan
önce resmî model kartı ayrıca okunmalıdır.

| Model | Yetenekler | Paketteki lisans metninin başı |
| --- | --- | --- |
| `qwen2.5:1.5b-instruct-q4_K_M` | completion, tools | Apache License Version 2.0, January 2004 http://www.apache.org/licenses/ TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND |
| `qwen2.5:3b-instruct-q4_K_M` | completion, tools | Qwen RESEARCH LICENSE AGREEMENT Qwen RESEARCH LICENSE AGREEMENT Release Date: September 19, 2024 By clicking to agree or |
| `qwen3:1.7b` | completion, tools, thinking | Apache License Version 2.0, January 2004 http://www.apache.org/licenses/ TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND |
| `qwen3.5:2b` | completion, vision, tools, thinking | Apache License Version 2.0, January 2004 http://www.apache.org/licenses/ TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND |
| `qwen3.5:2b-q4_K_M` | completion, vision, tools, thinking | Apache License Version 2.0, January 2004 http://www.apache.org/licenses/ TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND |
| `gemma4:e2b` | completion, vision, audio, tools, thinking | Apache License Version 2.0, January 2004 http://www.apache.org/licenses/ TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND |

## Hata dökümü

Her modelin kaldığı vakalar. `onarımla kurtulan` = kimlik doğru ama cevap geçerli JSON değildi.

| Model | Kol | Yanlış araç | Listede olmayan kimlik | Onarımla kurtulan | Zaman aşımı |
| --- | --- | --- | --- | --- | --- |
| `qwen2.5:1.5b-instruct-q4_K_M` | şemasız (çıplak liste) | 1 | 11 | 6 | 0 |
| `qwen2.5:1.5b-instruct-q4_K_M` | şema + çıplak liste | 35 | 0 | 0 | 0 |
| `qwen2.5:1.5b-instruct-q4_K_M` | şema + açıklamalı liste | 26 | 0 | 0 | 0 |
| `qwen2.5:3b-instruct-q4_K_M` | şemasız (çıplak liste) | 27 | 3 | 0 | 0 |
| `qwen2.5:3b-instruct-q4_K_M` | şema + çıplak liste | 31 | 0 | 0 | 0 |
| `qwen2.5:3b-instruct-q4_K_M` | şema + açıklamalı liste | 23 | 0 | 0 | 0 |
| `qwen3:1.7b` | şemasız (çıplak liste) | 29 | 4 | 0 | 0 |
| `qwen3:1.7b` | şema + çıplak liste | 33 | 0 | 0 | 0 |
| `qwen3:1.7b` | şema + açıklamalı liste | 21 | 0 | 0 | 0 |
| `qwen3.5:2b` | şemasız (çıplak liste) | 32 | 0 | 0 | 0 |
| `qwen3.5:2b` | şema + çıplak liste | 32 | 0 | 0 | 0 |
| `qwen3.5:2b` | şema + açıklamalı liste | 16 | 0 | 0 | 0 |
| `qwen3.5:2b-q4_K_M` | şemasız (çıplak liste) | 31 | 0 | 0 | 0 |
| `qwen3.5:2b-q4_K_M` | şema + çıplak liste | 31 | 0 | 0 | 0 |
| `qwen3.5:2b-q4_K_M` | şema + açıklamalı liste | 17 | 0 | 0 | 0 |
| `gemma4:e2b` | şemasız (çıplak liste) | 23 | 0 | 0 | 0 |
| `gemma4:e2b` | şema + çıplak liste | 23 | 0 | 0 | 0 |
| `gemma4:e2b` | şema + açıklamalı liste | 8 | 0 | 0 | 0 |

### Kalınan vakalar (model başına ilk 10)

**`qwen2.5:1.5b-instruct-q4_K_M` — şemasız (çıplak liste)** (42 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | ````json {"arac": "native.izoelektrik"} ```` | kimlik listede yok: 'native.izoelektrik' |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | ````json {"arac": "native.precipitation"} ```` | kimlik listede yok: 'native.precipitation' |
| tr | Dosyamın başlığındaki numara ile istediğim kayıt aynı mı? | `native.accession` | `ARAÇ SEÇİCİSİ: pepstats {"arac": "pepstats"}` | JSON kod çiti/ek metin içinde geldi |
| en | Does the header of my file match the accession I requested? | `native.accession` | ````json {"arac": "native.accession"} ```` | doğru araç ama biçim bozuk (JSON kod çiti/ek metin içinde geldi) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `"ARAÇ YOK"` | JSON değil, çıplak kimlik |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | ````json {"arac": "native.superpose"} ```` | JSON kod çiti/ek metin içinde geldi |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | ````json {"arac": "native.blast"} ```` | doğru araç ama biçim bozuk (JSON kod çiti/ek metin içinde geldi) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | ````json {"arac": "needle"} ```` | JSON kod çiti/ek metin içinde geldi |
| tr | İfade düşüklüğünün sebebi nadir kodonlar mı? Kullanımı değerlendir. | `native.codon` | `ARAÇ SEÇİCİSİ: pepinfo` | JSON nesnesi çıkarılamadı |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | ````json {"arac": "native.codon"} ```` | doğru araç ama biçim bozuk (JSON kod çiti/ek metin içinde geldi) |

**`qwen2.5:1.5b-instruct-q4_K_M` — şema + çıplak liste** (35 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.assembly"}` | yanlış araç: native.assembly (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{ "arac": "native.pcr" }` | yanlış araç: native.pcr (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{ "arac": "native.ligation" }` | yanlış araç: native.ligation (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{ "arac": "needle" }` | yanlış araç: needle (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{ "arac": "native.mutagenesis" }` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{ "arac": "native.msa" }` | yanlış araç: native.msa (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{ "arac": "native.pcr" }` | yanlış araç: native.pcr (beklenen native.ligation) |
| en | Write out the cloning steps and the expected product. | `native.ligation` | `{ "arac": "native.pcr" }` | yanlış araç: native.pcr (beklenen native.ligation) |

**`qwen2.5:1.5b-instruct-q4_K_M` — şema + açıklamalı liste** (26 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.assembly"}` | yanlış araç: native.assembly (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.restriction"}` | yanlış araç: native.restriction (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{ "arac": "native.assembly" }` | yanlış araç: native.assembly (beklenen native.blast) |
| tr | İfade düşüklüğünün sebebi nadir kodonlar mı? Kullanımı değerlendir. | `native.codon` | `{ "arac": "native.pcr" }` | yanlış araç: native.pcr (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{ "arac": "native.mutagenesis" }` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{ "arac": "native.mutagenesis" }` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Çoklu hizalama yap ve boşluk sütunlarını göster. | `native.msa` | `{ "arac": "needle" }` | yanlış araç: needle (beklenen native.msa) |
| en | Do a multiple alignment and show me the gap columns. | `native.msa` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.msa) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{ "arac": "native.pcr" }` | yanlış araç: native.pcr (beklenen native.mutagenesis) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.restriction"}` | yanlış araç: native.restriction (beklenen native.orf) |

**`qwen2.5:3b-instruct-q4_K_M` — şemasız (çıplak liste)** (32 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| tr | Dosyamın başlığındaki numara ile istediğim kayıt aynı mı? | `native.accession` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen native.accession) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.ligation"}` | yanlış araç: native.ligation (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.orf"}` | yanlış araç: native.orf (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `ARAÇ YOK` | JSON değil, çıplak kimlik |

**`qwen2.5:3b-instruct-q4_K_M` — şema + çıplak liste** (31 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| tr | Dosyamın başlığındaki numara ile istediğim kayıt aynı mı? | `native.accession` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen native.accession) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.ligation"}` | yanlış araç: native.ligation (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.orf"}` | yanlış araç: native.orf (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.conservation) |
| en | Write out the cloning steps and the expected product. | `native.ligation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.ligation) |

**`qwen2.5:3b-instruct-q4_K_M` — şema + açıklamalı liste** (23 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Dosyamın başlığındaki numara ile istediğim kayıt aynı mı? | `native.accession` | `{"arac": "native.sanger"}` | yanlış araç: native.sanger (beklenen native.accession) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.conservation"}` | yanlış araç: native.conservation (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.ligation"}` | yanlış araç: native.ligation (beklenen native.assembly) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.mutagenesis) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.codon"}` | yanlış araç: native.codon (beklenen native.orf) |
| en | Which frame runs into a premature stop codon? | `native.orf` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.orf) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.pcr) |
| en | What would this primer pair produce on each of my two templates? | `native.pcr` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.pcr) |

**`qwen3:1.7b` — şemasız (çıplak liste)** (33 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.assembly"}` | yanlış araç: native.assembly (beklenen native.ligation) |
| en | Write out the cloning steps and the expected product. | `native.ligation` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen native.ligation) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.mutagenesis) |

**`qwen3:1.7b` — şema + çıplak liste** (33 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.assembly"}` | yanlış araç: native.assembly (beklenen native.ligation) |
| en | Write out the cloning steps and the expected product. | `native.ligation` | `{"arac": "native.pcr"}` | yanlış araç: native.pcr (beklenen native.ligation) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.mutagenesis) |

**`qwen3:1.7b` — şema + açıklamalı liste** (21 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.sanger"}` | yanlış araç: native.sanger (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.restriction"}` | yanlış araç: native.restriction (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.restriction"}` | yanlış araç: native.restriction (beklenen native.ligation) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.pcr) |
| en | What would this primer pair produce on each of my two templates? | `native.pcr` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.pcr) |
| tr | Tm 60 dereceye çıksın diye primere kaç baz eklemeliyim? | `native.primer` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.primer) |
| en | How many bases do I need to add to reach a Tm of sixty degrees? | `native.primer` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.primer) |

**`qwen3.5:2b` — şemasız (çıplak liste)** (32 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.orf"}` | yanlış araç: native.orf (beklenen native.ligation) |

**`qwen3.5:2b` — şema + çıplak liste** (32 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.orf"}` | yanlış araç: native.orf (beklenen native.ligation) |

**`qwen3.5:2b` — şema + açıklamalı liste** (16 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.assembly) |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.codon"}` | yanlış araç: native.codon (beklenen native.orf) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.pcr) |
| tr | Üç uçtaki GC kenedi uygun mu? Riskleri listele. | `native.primerqc` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.primerqc) |
| tr | Kesimden sonra parça uzunluklarını büyükten küçüğe listele. | `native.restriction` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.restriction) |
| tr | İki varyantın tüm uzunluğunu karşılaştırıp farkları listele. | `needle` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen needle) |

**`qwen3.5:2b-q4_K_M` — şemasız (çıplak liste)** (31 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "native.sanger"}` | yanlış araç: native.sanger (beklenen native.blast) |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.ligation) |

**`qwen3.5:2b-q4_K_M` — şema + çıplak liste** (31 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Asitle çöktürme adımı için izoelektrik noktayı bilmem gerek. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| en | I need the isoelectric point for an acid precipitation step. | `iep` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen iep) |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "native.sanger"}` | yanlış araç: native.sanger (beklenen native.blast) |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.conservation) |
| tr | Bu klonlamanın adımlarını ve beklenen ürünü yazar mısın? | `native.ligation` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.ligation) |

**`qwen3.5:2b-q4_K_M` — şema + açıklamalı liste** (17 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.assembly) |
| en | Is the poor expression coming from rare codons? Evaluate the usage. | `native.codon` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen native.codon) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Çoklu hizalama yap ve boşluk sütunlarını göster. | `native.msa` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.msa) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.codon"}` | yanlış araç: native.codon (beklenen native.orf) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.pcr) |
| tr | Üç uçtaki GC kenedi uygun mu? Riskleri listele. | `native.primerqc` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.primerqc) |
| tr | Kesimden sonra parça uzunluklarını büyükten küçüğe listele. | `native.restriction` | `{"arac": "native.accession"}` | yanlış araç: native.accession (beklenen native.restriction) |

**`gemma4:e2b` — şemasız (çıplak liste)** (23 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Çoklu hizalama yap ve boşluk sütunlarını göster. | `native.msa` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.msa) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.mutagenesis) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.codon"}` | yanlış araç: native.codon (beklenen native.orf) |
| en | Which frame runs into a premature stop codon? | `native.orf` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.orf) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.pcr) |

**`gemma4:e2b` — şema + çıplak liste** (23 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "native.msa"}` | yanlış araç: native.msa (beklenen native.assembly) |
| en | Check whether the assembled product closes into a circle. | `native.assembly` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.assembly) |
| tr | Yerel aramayı e-değeri eşiği bire on üzeri eksi beş ile koş. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| en | Run the local search with an e-value cutoff of 1e-5. | `native.blast` | `{"arac": "needle"}` | yanlış araç: needle (beklenen native.blast) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Çoklu hizalama yap ve boşluk sütunlarını göster. | `native.msa` | `{"arac": "native.superpose"}` | yanlış araç: native.superpose (beklenen native.msa) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.mutagenesis) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.codon"}` | yanlış araç: native.codon (beklenen native.orf) |
| en | Which frame runs into a premature stop codon? | `native.orf` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.orf) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.pcr) |

**`gemma4:e2b` — şema + açıklamalı liste** (8 vaka)

| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |
| --- | --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen native.assembly) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `{"arac": "native.mutagenesis"}` | yanlış araç: native.mutagenesis (beklenen native.conservation) |
| tr | Bu bölgeye hedefli bir değişim yapacak primerler istiyorum. | `native.mutagenesis` | `{"arac": "native.primerqc"}` | yanlış araç: native.primerqc (beklenen native.mutagenesis) |
| tr | Hangi çerçevede erken durdurma kodonu çıkıyor? | `native.orf` | `{"arac": "native.codon"}` | yanlış araç: native.codon (beklenen native.orf) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `{"arac": "native.primer"}` | yanlış araç: native.primer (beklenen native.pcr) |
| tr | Hidropati penceresini dokuz alıp profili yeniden çiz. | `pepinfo` | `{"arac": "pepstats"}` | yanlış araç: pepstats (beklenen pepinfo) |
| en | Redraw the hydropathy plot with a window of nine. | `pepinfo` | `{"arac": "ARAÇ YOK"}` | yanlış araç: ARAÇ YOK (beklenen pepinfo) |

## Hiçbir modelin bilemediği vakalar (açıklamalı kol)

Bu tablo modeli değil **veri setini** sınar. Ölçülen modellerin hepsi aynı yanlış aracı
seçiyorsa sorun modelin küçüklüğü değil, etiketin cümleden okunamamasıdır: o cümle
`sinir_isaretleri` adayıdır (`validation/router/ORNEK-VERI.md`). Etiket **değiştirilmedi**;
karar İbrahim'indir.

| Dil | Cümle | Doğru araç | Modellerin seçtiği (kaç model) |
| --- | --- | --- | --- |
| tr | Kurgu sonunda kapalı halka oluşuyor mu, kontrol et. | `native.assembly` | `native.accession` (2), `native.restriction` (1), `native.conservation` (1), `native.sanger` (1), `ARAÇ YOK` (1) |
| en | Which alignment positions are safe to mutate? | `native.conservation` | `native.mutagenesis` (6) |
| tr | Hizalamada mutasyon denemek için güvenli pozisyonlar hangileri? | `native.conservation` | `native.mutagenesis` (6) |
| tr | Aynı primer çifti iki farklı kalıpta ne üretir? | `native.pcr` | `native.primer` (4), `native.primerqc` (2) |

## Okuma notu

**Bu bir doğruluk ölçüsü değil, seçim ölçüsüdür.** Ölçülen tek şey, kullanıcının cümlesine karşılık
doğru araç kimliğinin seçilip seçilmediğidir; aracın kendi hesabının doğruluğu `references/golden`
karşılaştırmalarının konusudur.

**Küme küçüktür.** Geliştirme kümesi araç başına dil başına bir cümledir; oranlar `x/42` biçiminde, yuvarlanmadan okunmalıdır. Bir cümlelik fark yüzde birkaç puan eder,
yani bu tablo modelleri *sıralamaz*, yalnız "bu işi yapabilir/yapamaz" ayrımını gösterir.

**Süreler bu makineye özeldir** (4 çekirdek, CPU-only) ve donanım değişirse hepsi değişir. Kabul
sütunu en kötü yanıtı 30 sn sınırıyla karşılaştırır, ortancayı değil:
kullanıcı ortancayı değil kendi sorusunu bekler.

**Hiçbir eğitim yapılmadı.** Bu ölçüm ham modellerin istemle (prompt) ne yapabildiğini gösterir;
ince ayarın katkısı ayrı ölçülecektir (bkz. Ajax dersleri, 20-REA-Lab/durum.md).

**`config/ai.json` değişmedi.** Varsayılan profil hâlâ 3B'dir; bu dosya bir ölçümdür, bir karar
değil.
