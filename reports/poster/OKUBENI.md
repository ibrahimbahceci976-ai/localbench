# Poster paketi

Üretildi: 25.12.2026 · `tools/make_poster_pack.py`

Bu klasördeki her sayı depodan ölçülerek yazıldı. Poster değişecekse önce depo değişir, sonra bu betik yeniden çalıştırılır; dosyalar elle düzenlenmez.

## Dosyalar

| Dosya | Ne işe yarar |
| --- | --- |
| `poster.html` | Tarayıcıda açılıp A0 basılabilen tek sayfa. Statik: script yok, ağdan hiçbir şey yüklemez. Yazdır > Hedef: PDF, kenar boşluğu yok, arka plan grafikleri açık. |
| `dogruluk-tablosu.md` | Araç araç doğruluk tablosu; savunmada en çok sorulan tablo. |
| `kanit-zinciri.md` | Gerçekten çalıştırılmış bir işin beş aşaması ve ürettiği kanıt kartı. |
| `poster.json` | Aynı verinin makine okunur hâli; sunum slaytı veya tez tablosu buradan üretilebilir. |

## Posterin omurgası olan beş sayı

- **15** kendi aracımız, her biri bağımsız bir açık kaynak referansa karşı ölçülüyor
- **843** dondurulmuş beklenti (14 dosyada)
- **1340** otomatik test (araç dosyalarına bağlı olan: 690)
- **23** EMBOSS karşılaştırma durumu (5 araçta, resmî 6.6.0 ikililerinin kendi çıktısına karşı)
- **0** dış ağ çağrısı: platform çevrimdışı çalışır, dizi hiçbir yere gönderilmez

Bağımsız motor 13/15 araçta **her iş için** yeniden çalışır. Kalan ikisinde (restriksiyon haritası, korunum) karşılaştırma yalnız dondurulmuş dosyada durur ve o işlerin kartı `reference-only` der. Poster bunu saklamaz; soruyu bekleyip cevaplamak yerine tabloya yazar.

## Kullanılabilecek ekran görüntüleri

Posteri şişirmemek için buraya kopyalanmadı; bulundukları yerden alınır.

| Dosya | Açıklama | Boyut |
| --- | --- | --- |
| `reports/ui/01_launcher.jpg` | Başlangıç ekranı (Rehberli görünüm) | 31 KB |
| `reports/ui/06_alignment_result.jpg` | Hizalama sonucu ve kanıt kartı | 48 KB |
| `reports/ui/08_workbench_canvas_split.jpg` | Çalışma tezgâhı: dizi tuvali ve sonuç bölmesi | 51 KB |
| `reports/ui/09_expert_mode.jpg` | Uzman görünümü | 47 KB |
| `reports/ui/10_mobile.jpg` | Dar ekran yerleşimi | 45 KB |
| `reports/danisman/img/2_pepstats.jpg` | EMBOSS pepstats çıktısı resmî ikiliye karşı | 35 KB |
| `reports/danisman/img/3_superpoz.jpg` | Yapı süperpozisyonu (PyMOL'a karşı RMSD) | 38 KB |
| `reports/danisman/img/4_korunum.jpg` | Korunum skoru (Jalview'a karşı) | 40 KB |
| `reports/danisman/img/5_seqviz.jpg` | Plazmit haritası görüntüleyicisi | 59 KB |
| `reports/danisman/img/kanit_karti_iki_durum.jpg` | Kanıt kartının iki durumu: cross-checked ve reference-only | 86 KB |
| `reports/danisman/img/kanit_karti_uyumlu.png` | Uyumlu karşılaştırma kartı | 180 KB |

## Yeniden üretmek için

```
.venv\Scripts\python.exe -X utf8 tools\make_poster_pack.py
```

Test sayımı paketin tamamını topladığı için bir dakika kadar sürer; `--no-tests` ile atlanabilir, o zaman test sütunları boş kalır. Doğrulama kayıtlarından biri var olmayan bir dosyayı gösterirse betik hiçbir şey yazmadan durur: depodan üretilemeyen bir poster, posterin olmamasından kötüdür.
