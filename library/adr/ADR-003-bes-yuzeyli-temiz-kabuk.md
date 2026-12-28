# ADR-003: Beş Yüzeyli Temiz Arayüz Kabuğu ve Komut Paleti

- **Durum:** Öneri (Uygulama öncesi onay / Faz 1.3)
- **Tarih:** 2026-12-22
- **Etkilenen modüller:** `applications/web/static/index.html`, `app.css`, `app.js`, `labkit.js`, `nativetools.js`, `protocol.js`

## Bağlam
Mevcut arayüz protein tezgâhı + Protokol sekmesi üzerine kurulu. SeqViz/OVE plazmit haritası, restriksiyon/jel, primer tasarımı, klonlama sihirbazları, karşılaştırma sekmesi ve yerel AI eklendiğinde tek sayfalık buton yığını kullanılabilirliği bozar. `applications/web/server.py` statik dosya beyaz listesi (`STATIC`) ve katı CSP korunmalıdır. (22 Ara 2026 denetimi: bu ADR CSP'yi `default-src 'self'` diye anıyordu; gerçek değer daha katı — `default-src 'none'` ve her kaynak türü tek tek açılıyor; 23 Aralık'ta `frame-ancestors 'none'` de eklendi.)

## Karar (Öneri)
1. **5 Sıralı Çalışma Yüzeyi (Üst Gezinme):**
   - `Proje & Aç` (dosya ağacı, güvenli çoklu önizleme, örnekler)
   - `DNA & Plazmit` (SeqViz/OVE harita, restriksiyon & sanal jel, ORF → Protein köprüsü, primer, klonlama)
   - `Protein & Yapı` (EMBOSS analizleri, Mol\* 3B, süperpozisyon/korunum)
   - `Denetle & Karşılaştır` (Protokol 15/15, kanıt kartları, iki motor çapraz karşılaştırma tablosu)
   - `Belgele` (tek tık HTML koşu raporu, OpenCloning JSON, GenBank/FASTA, kayıp raporu)
2. **Kalabalıksız Keşif (`Ctrl+K` Komut Paleti + Bağlamsal Sağ Çekmece):**
   - Tüm kayıtlı araçlar (`GET /api/tools/all`) `Ctrl+K` ile aranır; aktif varlık türüne (DNA/Protein/Yapı) uymayan araçlar alt sıraya düşer.
   - Sağ çekmece varsayılan dardır ve 3 sekme içerir: `Araçlar` (en ilgili 5–6 işlem), `Kanıt` (seçili işin `localbench.evidence` kartı), `Yerel AI` (Faz 3'te bağlanır).
3. **Kademeli Gösterim ve Sıfır Dış Trafik:**
   - Formlarda yalnız `level == "basic"` alanlar varsayılan görünür; diğerleri "Gelişmiş Ayarlar" altında kapalıdır.
   - Tüm görsel bileşenler (Mol\*, SeqViz, OVE) yalnızca yerel `/static/vendor/...` üzerinden, `disableExternalFonts: true` ve mevcut CSP kilidiyle yüklenir.
   - Mevcut `/classic` sayfası ve mevcut API uç noktaları geriye dönük uyumlu kalır.

## Küçük Uygulama Dilimleri
- **Dilim 3A:** Üst 5-yüzey sekme kabuğu + `Ctrl+K` komut paleti (mevcut protein ve protokol akışları bozulmadan taşınır).
- **Dilim 3B:** `DNA & Plazmit` yüzeyine SeqViz/OVE harita + restriksiyon/jel + ORF→Protein + primer/Tm panellerinin bağlanması (Faz 2.1–2.4).
- **Dilim 3C:** `Denetle & Karşılaştır` + `Belgele` HTML koşu raporu ekranı (Faz 2.8).