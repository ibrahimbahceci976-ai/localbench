# LocalBench | Bağımsız ürün ve kullanılabilirlik incelemesi

6 Aralık 2026 · Yerel uygulama · Windows / Edge, Playwright · 1366 × 768 ve 390 × 740

**İlk öncelik, her sonucun hangi girdiye ait olduğunu görünür tutmak.** Ekranın solunda yeni bir dimer, sağında önceki heliksin sonucu aynı anda durabiliyor. Sunumda bir öğrenci yanlış örneği açıklayabilir. Araştırmacı eski çıktıyı yeni çalışmasının adıyla kaydedebilir. Bu risk, görsel yenilemeden önce ele alınmalı.

![Dimer seçildi, sağda önceki heliksin 30 çiftlik sonucu ve dışa aktarma seçenekleri kaldı](ux/swap.png)

## Testin kapsamı

Yerel sunucuyu çalıştırdım. Temiz tarayıcı oturumlarında örneklere tıkladım, dosya seçiciyi kullandım, fareyle seçim yaptım, hesap çalıştırdım, görünüm değiştirdim ve sayfayı yeniledim. Aşağıdaki bağlantılar gerçek ekran kayıtlarına gider. Puanlar görev tamamlama, anlaşılabilirlik, hata önleme ve bağlamın korunmasına ilişkin uzman yargısıdır. 5 ciddi sürtünme, 7 yardımsız tamamlanabilir görev, 9 güçlü hata önleme anlamına gelir.

Üç bakış açısı aynı incelemeye dayanıyor. Katılımcı çalışması, hesapların bağımsız sayısal doğrulaması, gerçek telefon testi, eşzamanlı yük ve uzun süreli bellek ölçümü yapılmadı. İndirme içeriği, tüm biçimler, proje geri yükleme, kanvas bağlantı düzenleme ve çift yapı görünümünün doğruluğu açık test alanları.

## Üç kişinin aynı masada aradığı şey

|Bakış|Puan|Görev ve karar|
|---|---:|---|
|İlk kez kullanan biyoloji öğrencisi|7/10|Ubikuitini açıp Profil ile sayılara ulaşmak kolay. Sonraki engel 7.01 ile net yükün nasıl okunacağı ve hangi rengin hesap sonucu olduğu. Lejantın sabit renk uyarısını koruyun.|
|Deneyimli araştırmacı|6/10|Komut paleti, klavye ipuçları ve dışa aktarma seçenekleri verimli. Girdi değiştiğinde bir önceki işin durumunu yorumlamak için geçmişe başvurmak gerekiyor.|
|Bitirme projesi jürisi|8/10|Canlı çalışan örnekler, sürüm, sınırlamalar ve yapay veri etiketleri güçlü. En açıklayıcı savunma testi, tamamlanan çalışmadan sonra girdiyi değiştirip kanıtın hangi çalışmaya ait olduğunu göstermektir.|

## Alan puanları

|Alan|/10|Gözlem|
|---|---:|---|
|İlk izlenim ve kimlik|7|[Başlangıç](ux/home.png) doğrudan veriyle başlıyor. Küçük marka işareti ve ince çerçeveler çalışma alanına az karakter veriyor.|
|Araç keşfi|7|[Ctrl+K](ux/commands.png) dosya ve proje eylemlerini topluyor. Yapı araçları ayrı bir giriş istiyor.|
|Dosya yükleme|8|[Önizleme](ux/pdb.png) kaynak, tür, zincir ve belirsizliği açıkça veriyor. Görüntüleme ve kayıt seçimi farklı hedefler.|
|Analiz akışı|6|[Profil](ux/profile.png) tek tık. RMSD formunda çalıştırma eylemi ilk ekranın altında.|
|Molecular Workbench|8|[Tezgâh](ux/bench.png) belgeyi, hedefi ve denetçiyi bir arada tutuyor. İlk sonuç çok dar.|
|Research Canvas|6|[Sabitleme](ux/pinned.png) belgeyi sürümüyle getiriyor. Kanvasın açılması satırları yeniden kırıyor ve denetçiyi gizliyor.|
|Rehberli|7|Seçim öğretimi başarılı. [Yapı formu](ux/structure.png) ilk adımda teknik ayrıntı yüklüyor.|
|Uzman|7|[Kısayollar](ux/expert.png) ve [ileri ayarlar](ux/advanced.png) erişilebilir. Etkin ayarların sonuçla ilişkisini okumak zor.|
|Dizi etkileşimi|8|[1–16 seçimi](ux/select.png) hedefi ve uzunluğu güncelledi. Dar ekranda eylem adları kayboluyor.|
|3B protein|7|[Mol*](ux/model.png) yüklendi, [fareyle döndü](ux/rotate.png). Tek heliks geniş beyaz alanda küçük kaldı.|
|Yerel RMSD|6|[İlk ve son değer](ux/fit.png), birim ve çift sayısı birlikte. Yeni girdiyle eski sonuç karışabiliyor.|
|Süperpozisyon sunumu|6|Dönüşüm, atom çiftleri ve eleme geçmişi erişilebilir. Üst üste gösterme, indirme düğmeleri arasına karışmış.|
|AMAS|8|[Hizalama ve skor](ux/conservation.png) aynı sütunlarda okunuyor. Küçük tıklama hedefleri ve boş sütun işareti dikkat gerektiriyor.|
|Sonuçlar ve kanıt|6|İş kimliği ve kontrol durumu var. Özet satırında girdinin okunabilir adı eksik.|
|Bilimsel açıklamalar|7|Sınırlar ve varsayımlar görünür. Türkçe açıklamalarla İngilizce yöntem ve iç dosya yolları aynı ağırlıkta.|
|Gezinme|6|Kanvas hem üst sekme hem panel anahtarı gibi davranıyor.|
|Hiyerarşi ve yoğunluk|6|Profil grafiğinin etiketleri çok küçükken kartın sağında geniş boş alan kalıyor.|
|Performans|8|100 bin karakterlik tek kayıtta açılış ve komut paleti çalıştı. Tek koşu.|
|Dar ekran|4|[390 px](ux/narrow.png) genişliğinde Denetçi yazısının sağ tarafı kesiliyor ve araç şeridi simgelere düşüyor.|
|Genel kullanılabilirlik|7|İlk sonuca ulaşmak kolay. İkinci girdiye geçiş ve sonuç sahipliği daha zayıf.|

## Zorlama günlüğü

|Deneme|Tarayıcıda gördüğüm|
|---|---|
|[0 bayt](ux/empty.png) ve [bozuk FASTA](ux/invalid.png)|Boş dosya bildirildi. Başlığı bad, içeriği 123!? olan kayıtta !? işaretlendi, uzunluk 2 göründü. İkisinde de 0 kayıt seçildi. Sayıların nasıl işlendiği belirsiz.|
|[100.000 nt önizleme](ux/long.png) → [tezgâh](ux/large.png) → Ctrl+K|ACGT tekrarından oluşan tek kayıt doğru uzunlukla açıldı. Aç komutundan ekran görüntüsünün yazılmasına 832 ms geçti. Buna 400 ms sabit bekleme dahil. Bu süre uygulamanın saf çizim süresi değildir.|
|Ubikuitin → sürükle → Esc → sabitle|1–16 ve 16 aa göründü. Esc sonrası hedef tüm dizi oldu. Sabitlenen kart 76 aa ve v1 gösterdi. Kanvas açılınca 51 ikinci satıra geçti.|
|Profil → belgeyi sabitle → üst Kanvas düğmesi → yenile|[Panel kapandı](ux/board.png), ekleme bildirimi kısa süre kaldı. Yenilemeden sonra belge ve [profil sonucu](ux/narrow.png) görüldü.|
|Sentetik PDB → önizleme → Mol* → sürükle|0 kayıt seçiliyken görüntüleme çalıştı. 896 × 594 çizim alanında heliks döndü. Kaynak ve güven açıklaması yerinde kaldı.|
|Heliks → Çalıştır → dimer → Uzman|30/30 çift ve 1.647294 Å görüldü. Yeniden çalıştırmadan dimer yükleyince aynı değer kaldı. Uzman modunda dimer girdileri korundu. Bu gözlem hesap hatası kanıtlamıyor.|
|RMSD bekleme durumu|[Erken karede](ux/rmsd.png) sağ taraf boştu. Tekrarda 1,5 saniye bekleme sonunda sayfa üstteydi ve sonuç görünüyordu. Kalıcı kaydırma hatası tekrarlanmadı.|
|AMAS → sentetik 5 × 16 → Çalıştır|15/16 sütun puanlandı, ortalama 8.5333, üç özdeş sütun gösterildi. Kartta “yalnızca referans motor” yazdı. RMSD kartında “bağımsız kontrol: uyumlu” görüldü.|

## En önemli 10 sorun ve kabul ölçütleri

|Sıra|Sorun ve etkisi|Öneri ve yeniden test|
|---|---|---|
|1 · Kritik|[Girdi değişince eski başarı durumu kalıyor](ux/swap.png). Yanlış atıf riski var.|Sonuç başlığına çalıştırılan örnek adını sabitleyin. Girdi veya ayar değişince “Önceki sonuç · Heliks” gösterin. Dimer seçildiği anda ayrım okunmalı.|
|2 · Yüksek|[Dar üst çubuk](ux/narrow.png) Denetçi erişimini belirsizleştiriyor.|İkincil eylemleri Daha fazla menüsüne alın. 360 ve 390 px genişliklerde her eyleme dokunarak ulaşılmalı.|
|3 · Yüksek|[Uzun formda](ux/rmsd.png) başlatma ve sonuç farklı ekranlarda.|Çalıştır ve iş durumunu form altında sabitleyin. 768 px yükseklikte başlatma ve tamamlanma kaydırmadan izlenebilmeli.|
|4 · Yüksek|[Kanvas](ux/pinned.png) ve Tezgâh aynı anda etkin görünüyor. Tekrar tıklamak paneli kapatıyor.|“Kanvası göster/gizle” ve basılı durum kullanın. Kapatınca başarı mesajı açık panel vaat etmemeli.|
|5 · Yüksek|[Kanıt durumları](ux/conservation.png) farklı güven kapsamlarını kısaltıyor.|“Bu çalışmada ne kontrol edildi?” açılımına yöntem, kapsam ve çalıştırılan girdi adını ekleyin. Öğrenci iki etiketi açıklayabilmeli.|
|6 · Orta|[Grafik](ux/profile.png) dar karta sıkışıyor.|Tek sonuç iki sütunu kapsasın. Her kategori klavye odağında adı ve değeriyle okunabilsin.|
|7 · Orta|[Üst üste göster](ux/fit.png) dışa aktar grubunda kayboluyor.|RMSD değerinin yanına “3B karşılaştır” koyun. İndirme satırında dosya biçimlerini tutun.|
|8 · Orta|[Rehberli form](ux/structure.png) teknik alan adlarıyla başlıyor.|Önce “İki yapıyı karşılaştır” ve gerekli girdileri gösterin. Motor sürümü ve parametre anahtarlarını yöntem ayrıntısına taşıyın.|
|9 · Orta|[Önizlemede](ux/pdb.png) sıfır seçim yanında iki ayrı açma yolu var.|“3B aç” ile “Seçili zincirleri tezgâha al” eylemlerini ayırın. İkinci eylem seçim gereğini kendi üzerinde açıklasın.|
|10 · Orta|[Kanvas açıldığında](ux/pinned.png) dizi yeniden akıyor. Görsel konum kaybolabilir.|Seçimin ilk kalıntısını görünür tutun. Uzun belgede panel açılıp kapandığında aynı konum ekranda kalmalı.|

## Tasarım yönü — tek belge, bağlı görünümler

![Tezgâh ile kanvasın birlikte kullanımı](ux/pinned.png)

LocalBench’in ayırt edici hareketi, kullanıcının bir harften o harfle ilgili kanıta kadar ilerleyebilmesi olsun. Merkezde kalıcı bir dizi cetveli, altında hizalanmış analiz izleri, sağda seçime göre değişen denetçi öneriyorum. Üst satır belge, sürüm, seçim ve son çalışma durumunu taşısın. Kanvas ve 3B görünüm aynı alana kenetlenebilsin. Başlangıçtaki örnekleri ve açık zemini koruyun. Koyu petrol rengini etkin araçlara, ayrı bir vurgu rengini seçime ayırın. Bilimsel renklerin anlamını lejant belirlesin.

Örneğin öğrenci AMAS grafiğinde bir sütuna geldiğinde ince dikey imleç tüm satırlardan geçsin. Tıklama konumu kilitlesin. Denetçi o sütunun açıklamasını açsın. Araştırmacı aynı görünümde sayı ve kaynak kimliğini kopyalayabilsin. 3B eşleme yalnızca doğrulanmış konum karşılığı varsa vurgulansın. Eşleşmeyen konumlar açıkça işaretlensin.

**Hareket tasarımı.** Sürükleme sırasında seçim gecikmesiz izlesin. Sabitlemede kartın küçük bir kopyası 180 ms içinde kanvastaki yerine geçsin. Panel açılırken 160 ms boyunca seçili konum sabit kalsın. Sonuç değiştiğinde eski değeri ara sayılardan geçirerek canlandırmak bilimsel okumayı zorlaştırır. Yeni değer tek karede yerleşsin, kaynağı 200 ms vurgulansın. Azaltılmış hareket tercihinde doğrudan durum değişimi kullanın.

## Bu gece için sıra

Tek geliştirici için yaklaşık süreler. İlk üç iş ve tekrar testi yaklaşık 3–4 saatlik kapsam oluşturuyor.

1. **60–90 dk** — Sonuca örnek adı ve önceki çalışma etiketi ekleyin. Heliks → dimer ve ayar değişikliği senaryolarını tekrarlayın.
2. **35–50 dk** — Üst çubuğu daraltın, Kanvas düğmesinin açık/kapalı durumunu netleştirin. 390 ve 1366 px kontrolü yapın.
3. **45–60 dk** — 3B karşılaştırmayı öne alın, tek profil kartını genişletin, kanıt etiketlerinin kapsamını kısa cümlelerle açıklayın.
4. **30–40 dk** — Temiz oturumda bozuk dosya, büyük kayıt, seçim, mod geçişi ve iki sentetik analizi yeniden sınayın. Sonuç başlığını ve dışa aktarılan iş kimliğini karşılaştırın.

**Sonraki iterasyon, 1–3 gün.** Sabit çalışma denetimleri, taşınabilir klavye odağı, sütun inceleyici ve seçim konumunu koruyan panel davranışı. Öğrenciye hangi girdinin hesaplandığını, araştırmacıya önceki işi nasıl bulacağını, jüriye hangi kontrolün çalıştığını sorun. İlk yanıtı ve yanlış tıklamaları kaydedin.

**Büyük yeniden tasarım, birkaç haftalık prototip ve doğrulama.** Kenetlenebilir alanlar, sürümlü sonuç geçmişi, dizi–hizalama–3B konum eşlemesi ve kaynak bağlantılı kanvas. Önce tek bir örnekte seçimden kanıta geçişi sınayın. Başarı ölçütü, katılımcının aynı konumu ve kaynak çalışmayı yardım almadan yeniden bulabilmesi.
