# Protein araçları — kapsam ve eksikler (2026-12-06)

## Mevcut (çalışan, testli)
| İşlev | Uygulama | Motor | Bağımsız ikinci referans |
|---|---|---|---|
| Fizikokimyasal profil (MW, bileşim, yük, pI, A280, inclusion body) | `emboss.pepstats` | EMBOSS 6.6.0 | MW + kalıntı sayısı: Biopython 1.85 (tolerans %0,1 / tam) |
| İzoelektrik nokta ve yük eğrisi | `emboss.iep` | EMBOSS | **Bilerek yok**: pK setleri farklı (EMBOSS Epk.dat ↔ Biopython/ExPASy); fark hata değildir |
| Hidropati profili, kalıntı sınıfları | `emboss.pepinfo` | EMBOSS | yok |
| İkili global / yerel hizalama | `emboss.needle`, `emboss.water` | EMBOSS | Skor: Biopython PairwiseAligner (EBLOSUM62↔BLOSUM62, EDNAFULL↔NUC.4.4), mutlak tolerans 0,05 |
| Ters tamamlayıcı, çeviri (istemci) | `seqtools.js` | JS | EMBOSS revseq/transeq (131/131, mevcut) |
| **Yeni:** PDB/mmCIF görüntüleme | Mol* 5.13.1 (tembel) | — | — (yalnızca görüntüleme, tahmin yok) |
| **Yeni:** Yapıdan zincir dizisi çıkarma | `structure.py` | stdlib | — |
| **Yeni:** Beyan edilmiş güven ölçütü (ModelCIF pLDDT) | `structure.py` | stdlib | — ; PDB B-faktörü asla güven diye gösterilmez |

## Eksikler — işlev bazında öncelik sırası
1. **Çoklu hizalama + görselleştirme** (MSA). En sık ihtiyaç. Aday: MAFFT (BSD) / Clustal Omega (GPL-2 — dağıtım kararı gerekir); görünüm için mevcut hizalama görünümünün genişletilmesi.
2. **Yapı ↔ dizi eşleme**: tezgâhtaki seçim ↔ Mol* vurgusu, `label_seq_id`/`auth_seq_id` eşlemesi. Altyapı (zincir dizileri, kaynak etiketi) hazır.
3. **Alan/motif anotasyonu**: EMBOSS `fuzzpro` (desen, veri lisansı sorunu yok) önce; `patmatmotifs` PROSITE verisi ister — PROSITE kullanım koşulları ticari kullanımı kısıtlayabilir, **kontrol edilmeden eklenmemeli**. InterPro/Pfam: veri indirme + lisans incelemesi.
4. **Sekanstan basit tahminler** (EMBOSS'ta derlenmeye hazır): `garnier` (GOR ikincil yapı — düşük doğruluk, öyle etiketlenmeli), `hmoment`, `charge`, `octanol`, `pepcoil`, `epestfind`, `antigenic`, `digest` (proteaz kesim). Her biri ayrı golden + mümkünse ikinci referans ile, tek tek eklenmeli.
5. **Yerel benzerlik araması** (BLAST+ — public domain/US Gov; veri tabanı boyutu büyük, isteğe bağlı).

Kural: aynı anda birden fazla yeni motor eklenmez; her araç kayıt defterine (registry) golden çıktı ve kanıt kartı
sınırlılıklarıyla birlikte girer.
