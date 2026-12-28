# Danışman özetleri — tarihli belgeler

Bu klasördeki üç özet (`ozet.html`, `ozet_v2.html`, `ozet_v3.html`) ve `img/` altındaki ekran görüntüleri
**10 Aralık 2026'da danışmana verilmiş hâlleriyle** duruyor. Birer kayıt olduklarından içerikleri sonradan
güncellenmedi.

İki şey bu yüzden eşleşmiyor, ve bilerek öyle bırakıldı:

- **Ekran görüntüleri projenin eski adını gösteriyor.** O tarihte projenin adı REA-Lab'di; 27 Aralık
  2026'da LocalBench oldu. Özetlerin metni yeniden adlandırma sırasında güncellendi, görseller ise
  güncellenmedi: bir ekran görüntüsünü sonradan yeniden çekmek, tarihli bir belgenin o gün ne gösterdiğini
  değiştirmek olurdu.
- **Arayüz o günden beri değişti.** Görsellerdeki üst gezinme, aradan geçen sürede eklenen araçlarla
  önce onsekiz düğmeye çıktı, sonra 28 Aralık 2026'da yeniden düzenlendi: üst sırada yalnızca dört *yer*
  kaldı, araçlar açık belgenin üstündeki alet sırasına indi. Bugünkü düzen
  [`README.md`](../../README.md#arayüz)'de anlatılıyor ve
  [`tests/test_bench_layout.py`](../../tests/test_bench_layout.py) ile denetleniyor.

Uygulamanın bugünkü hâlini görmek için özetlere değil, uygulamanın kendisine bakın:

```
.venv\Scripts\python.exe applications/web/server.py
```

Danışmana verilen PDF'ler ve taşınabilir paket `.gitignore`'da olduğu için bu depoda yer almaz; yalnızca
yukarıdaki HTML özetler ve görseller izlenir.
