# LocalBench doğruluk tablosu

Üretildi: 28.12.2026 · Bu tablo `tools/make_poster_pack.py` tarafından depodan ölçülerek yazıldı; hiçbir sayı elle girilmedi.

## Kendi araçlarımız (15 araç)

| Araç | Ne yapar | Bağımsız referans (oracle) | Her koşuda | Dondurulmuş beklenti | Test |
| --- | --- | --- | --- | --- | --- |
| **Accession kayıt masası** | Kimlik biçimi + indirilmiş kaydın denetimi | record fields (accession, version, description, organism, length, sequence) equal to Biopython 1.85 Bio.SeqIO on the same bytes ('genbank', 'swiss', 'fasta') | ✓ | `accession_records.json`<br>28 kayıt | `test_native_accession.py`<br>34 test |
| **Gibson / Golden Gate** | Kurgulanan yapının dizisi ve bağlantı noktaları | pydna Assembly (Gibson) and restriction_ligation_assembly (Golden Gate), at runtime when installed | ✓ | `assembly_pydna.json`<br>6 kayıt | `test_native_assembly.py`<br>39 test |
| **Yerel BLAST** | Dizi arama, her hizalama yeniden sayılır | BLAST+ itself is the reference implementation | ✓ | `blast_recount.json`<br>8 kayıt | `test_native_blast.py`<br>65 test |
| **Kodon kullanımı** | CAI, GC, nadir kodon ve kesim bölgesi taraması | Independent NCBI Table 1 translation check + Sharp & Li (1987) CAI + restriction.ENZYMES scan | ✓ | `test_codon.py`<br>beklentiler testin içinde | `test_codon.py`<br>35 test |
| **Korunum** | Hizalama sütunlarının korunum skoru | Jalview 2.11.5.3 jalview.analysis.Conservation executed | — | `conservation_jalview.json`<br>104 kayıt | `test_native_conservation.py`<br>115 test |
| **Ligasyon** | Kesilmiş uçların birleşmesi ve ürün dizisi | pydna 5.5.7 restriction_ligation_assembly (runtime, when installed) and Bio.Restriction (Biopython 1.85) at release time | ✓ | `restriction_biopython.json`<br>468 kayıt | `test_native_ligation.py`<br>42 test |
| **Çoklu dizi hizalaması** | Aşamalı hizalama ve kimlik matrisi | Bio.Align.PairwiseAligner (global, affine) on every leaf pair | ✓ | `msa_biopython.json`<br>10 kayıt | `test_native_msa.py`<br>36 test |
| **Bölgeye yönelik mutagenez** | Mutant dizi ve primer çifti | annealed-arm Tm against Biopython 1.85 MeltingTemp.Tm_NN (<0.05 degC) and the reported amino acids against Bio.Seq.translate | ✓ | `mutagenesis_biopython.json`<br>14 kayıt | `test_native_mutagenesis.py`<br>32 test |
| **Açık okuma çerçeveleri** | ORF bulma ve çeviri | Biopython 1.85 Seq.translate on every reported ORF (tests/test_native_orf.py and the runtime cross-check) | ✓ | `orf_biopython.json`<br>2 kayıt | `test_native_orf.py`<br>17 test |
| **In-silico PCR** | Ürün dizisi, uzunluk ve bağlanma yerleri | pydna Anneal/pcr (runtime when installed) | ✓ | `pcr_pydna.json`<br>8 kayıt | `test_native_pcr.py`<br>37 test |
| **Primer tasarımı** | Tm, GC, 3' kararlılık ve çift uyumu | Biopython 1.85 MeltingTemp.Tm_NN (DNA_NN3, saltcorr=5, Na=50, dnac1=dnac2=25) within 0.05 °C | ✓ | `primer_biopython.json`<br>36 kayıt | `test_native_primer.py`<br>15 test |
| **Primer kalite denetimi** | Saç tokası, dimer, qPCR uygunluğu | helix dH/dS recovered from Biopython 1.85 MeltingTemp.Tm_NN at two strand concentrations, agreement better than 1e-6 | ✓ | `primerqc_primer3.json`<br>36 kayıt | `test_native_primerqc.py`<br>25 test |
| **Restriksiyon haritası** | Kesim yerleri ve sanal jel | Bio.Restriction (Biopython 1.85) executed on random and designed sequences | — | `restriction_biopython.json`<br>468 kayıt | `test_native_restriction.py`<br>23 test |
| **Sanger izi (.ab1)** | Baz okuma, kalite ve referansa hizalama | base calls and per-base qualities equal to Biopython 1.85 Bio.SeqIO 'abi' on two real instrument traces | ✓ | `sanger_biopython.json`<br>9 kayıt | `test_native_sanger.py`<br>32 test |
| **Yapı süperpozisyonu** | RMSD ve döndürme matrisi | PyMOL open-source 3.1.0 _cmd.pyd executed headless | ✓ | `superpose_pymol.json`<br>115 kayıt | `test_native_superpose.py`<br>145 test |

Toplam dondurulmuş beklenti: **844** (13 dosyada; ligasyon ve restriksiyon aynı dosyayı paylaşır, bir kez sayıldı). Bu dosyalara bağlı test: **692**, tam paket: **1378**.

**Her koşuda** sütunu: 13/15 araçta bağımsız motor her iş için yeniden çalışır ve sonucu kanıt kartına yazılır. Kalan ikisinde (restriksiyon, korunum) karşılaştırma yalnız dondurulmuş beklenti dosyasında durur; o işlerin kartı `cross-checked` değil `reference-only` der. Kart bunu gizlemez.

## EMBOSS geçiş araçları (resmî ikililere karşı)

| Araç | Dondurulmuş durum | Künye (manifest.json) |
| --- | --- | --- |
| `iep` | 5 | 5/5 |
| `needle` | 5 | 5/5 |
| `pepinfo` | 3 | 3/3 |
| `pepstats` | 6 | 6/6 |
| `water` | 4 | 4/4 |

Her durum klasöründe girdi dizisi, EMBOSS 6.6.0'ın kendi çıktısı ve çıktının hangi sürüm ve parametrelerle üretildiğini yazan künye vardır.
