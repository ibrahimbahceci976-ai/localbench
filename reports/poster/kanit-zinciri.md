# Kanıt zinciri: bir sonuç nasıl doğrulanır

Üretildi: 01.01.2027 · Aşağıdaki beş adım gerçekten çalıştırıldı; çıktılar ölçümdür.

Örnek iş: `native.orf`, parametreler `{"min_aa": 20, "genetic_code": "1"}`

```
>poster
ATGGCTAGCAAAGGTGAAGAACTGTTTACCGGTGTTGTTCCGATTCTGGTTGAACTGGATGGTGATGTTAACTAA
```

| # | Adım | Nerede | Ne üretir |
| --- | --- | --- | --- |
| 1 | Girdi normalize edilir | `NativeTool.prepare()` | 1 girdi metni, 0 uyarı |
| 2 | Hesap yapılır | `NativeTool.run()` | 1 satırlık sonuç tablosu (orf, frame, start, end...) |
| 3 | Zarf yazılır | `NativeTool.envelope()` | yöntem, referanslar, parametreler, sınırlar |
| 4 | Bağımsız motorla karşılaştırılır | `crosscheck.for_job()` | protein_translation: uyumlu |
| 5 | Kanıt kartı imzalanır | `evidence.from_job()` | localbench.evidence v1.0.0, durum: cross-checked, 0 sınır |

Kartın son durumu: **cross-checked**.

Çalıştırılan karşılaştırmalar:

- `protein_translation` — uyumlu (referans: Biopython 1.85 Seq.translate(table=1))

Kart alanları: `evidence_id`, `input`, `limitations`, `parameters`, `provenance`, `results`, `schema`, `schema_version`, `tool`, `unknowns`, `verification`, `warnings`

Önemli olan şudur: kart yalnızca bir mühür değil, **karşılaştırmanın sonucunu** taşır. Bağımsız motor çalışmadıysa bunu `executed: false` olarak yazar; sonucu uyumlu göstermez.
