# LocalBench — Özel akademik demo için dağıtım

**Durum (2026-11-29):** Dağıtım dosyaları hazır. Hiçbir şey yayınlanmadı, ücretli servis kullanılmadı.
Linux kapsayıcısı bu makinede Docker olmadığı için **derlenmedi ve test edilmedi**.

## 1. Base44 değerlendirmesi

LocalBench'in hesaplama çekirdeği iki parçadan oluşur: Python sunucusu ve derlenmiş EMBOSS 6.6.0 C programları
(her iş için ayrı süreç olarak çalışır).

* Base44'ün arka uç fonksiyonları Deno üzerinde çalışan TypeScript/JavaScript sunucusuz betikleridir
  ([dokümantasyon](https://docs.base44.com/developers/backend/resources/backend-functions/overview)).
  Python sunucusunu ya da yerel C programlarını orada çalıştırmanın bir yolu belgelenmemiştir.
* EMBOSS'u Base44'e taşımak, algoritmaları TypeScript'e yeniden yazmak anlamına gelir. Bu, doğrulanmış
  hesaplama motorunu değiştirir ve 23 altın vakalık doğrulamayı geçersiz kılar. Proje kurallarına aykırıdır.
* Base44 yalnızca bir "vitrin" olarak kullanılabilir (hesaplamayı başka yerde çalışan LocalBench API'sine
  yaptıran bir ön yüz). Ama bu, mevcut arayüzün ikinci bir kopyasını yazmayı ve yine ayrı bir sunucuyu
  gerektirir.

**Öneri:** Base44 kullanılmasın; mevcut uygulama olduğu gibi (arayüz + motor + EMBOSS) tek kapsayıcıda
barındırılsın. Base44 üyeliği bu proje için gerekli değildir.

## 2. Seçenekler (önerilen sırayla)

| # | Yöntem | Gizlilik | Maliyet | Hazırlık durumu |
|---|---|---|---|---|
| A | **Taşınabilir zip** (`exports/LocalBench_portable.zip`): hoca kendi Windows bilgisayarında çalıştırır | En yüksek: hiçbir veri internete çıkmaz | Yok | Hazır, test edildi |
| B | **Kendi bilgisayarınız + tünel** (Cloudflare Tunnel veya Tailscale Funnel), `REA_DEMO_PASSWORD` ile | Parola korumalı; bilgisayarınız açık olmalı | Ücretsiz katmanları var (güncel koşulları kontrol edin) | Sunucu hazır; tünel kurulumu sizin onayınızla yapılır |
| C | **Hugging Face Space (Docker, private)** — kuruluş (organization) içinde, hoca kuruluşa üye eklenir | Yalnızca sahip ve ortak çalışanlar görür ([HF dokümantasyonu](https://huggingface.co/docs/hub/en/spaces-overview)) | Temel CPU donanımı için ücretsiz katman bulunur (güncel koşulları kontrol edin) | `Dockerfile` hazır, **derlenmedi** |
| D | Herhangi bir kapsayıcı sunucusu (Render, Fly.io, Google Cloud Run…) | Parola korumalı | Değişken, çoğu ödeme bilgisi ister | `Dockerfile` hazır, **derlenmedi** |

Hiçbiri sizin onayınız olmadan yapılmayacak. A seçeneği hemen kullanılabilir.

## 3. Güvenlik önlemleri (kodda uygulandı ve test edildi)

* Sunucu varsayılan olarak yalnızca `127.0.0.1` adresini dinler.
* `--host 0.0.0.0` (dışa açık) seçeneği, `REA_DEMO_PASSWORD` ortam değişkeni yoksa **başlamayı reddeder**.
* Parola tanımlıysa her istek HTTP Basic kimlik doğrulaması ister (kullanıcı adı serbest); karşılaştırma
  `hmac.compare_digest` ile yapılır. Parola hiçbir dosyaya yazılmaz.
* HTTPS, barındırma tarafından sağlanmalıdır (tünel ve HF Spaces otomatik sağlar). Basic auth düz HTTP
  üzerinden kullanılmamalıdır.
* Sunucu yalnızca kendini **loopback adıyla** (`localhost`, `127.0.0.1`) çağıran isteklere yanıt verir; başka bir
  ad `Host` başlığında gelirse **403** döner (DNS rebinding önlemi). Tünel alan adı, makine adı veya farklı bir
  yayın portu kullanacaksanız o adları `REA_ALLOWED_HOSTS` değişkenine virgülle yazın — yoksa demo ilk açılışta
  403 verir. Sunucu, loopback dışına bağlanıp bu değişken boşsa başlangıçta uyarı yazar.
* Ücretli API (Abliteration) kapalıdır (`config/abliteration.json`: `paid_calls_enabled: false`).
* Bilinen sınır: Demo tek kullanıcılıdır. Parolayı bilen herkes aynı iş listesini görür. Hoca için
  yeterlidir, çok kullanıcılı bir servis değildir.

## 4. Adımlar

### A — Taşınabilir zip (önerilen, hemen)

1. `exports/LocalBench_portable.zip` dosyasını hocaya gönderin.
2. Hoca hiçbir şey kurmadan zip'i açar (Python 3.11.9 içinde gömülü gelir), `LocalBench.bat` dosyasına çift tıklar. Ayrıntı zip içindeki `BENI_OKU.txt` dosyasında.
3. Örnek veriler zip içinde `examples/` klasöründedir (`examples/README.md`).

### B — Bilgisayarınızdan parola korumalı erişim

```powershell
$env:REA_DEMO_PASSWORD = "<güçlü bir parola>"
$env:REA_ALLOWED_HOSTS = "<tünel alan adınız>"   # örn. abc-def.trycloudflare.com
```

```powershell
.venv\Scripts\python.exe applications\web\server.py --host 127.0.0.1 --no-browser
```

Sonra bir tünel aracıyla `http://127.0.0.1:8770` adresini HTTPS üzerinden açın. Tünel aracını kurmak bir
sistem değişikliğidir; onayınızla yapılır.

**Önemli:** Tünel, isteği kendi alan adıyla iletir. `REA_ALLOWED_HOSTS` o alan adını içermiyorsa sunucu 403
döner ve sayfa hiç açılmaz. Alan adı her tünel oturumunda değişiyorsa (ücretsiz Cloudflare "quick tunnel") her
başlatmada değişkeni güncelleyin. Tünel alan adını başkasıyla paylaşmayın: o ad izin listesinde olduğu sürece
rebinding önlemi o ad için devre dışıdır, geriye yalnızca parola kalır.

### C/D — Kapsayıcı (Docker olan bir makinede)

```bash
docker build -f deployment/Dockerfile --target verify -t localbench-verify .
```

Bu adım EMBOSS 6.6.0'ı aynı resmî arşivden Linux'ta derler ve 23 altın vakayı ve denetim testlerini
çalıştırır. **Geçmezse dağıtım yapılmamalıdır.** Geçerse:

```bash
docker build -f deployment/Dockerfile -t localbench .
```

```bash
docker run -p 8770:8770 -e REA_DEMO_PASSWORD="<parola>" -e REA_ALLOWED_HOSTS="localhost:8770" localbench
```

Dışarıya **farklı bir port** yayınlıyorsanız (`-p 9000:8770`) tarayıcı `Host: localhost:9000` gönderir; bu ad
izin listesinde olmadığı için 403 alırsınız. O durumda `REA_ALLOWED_HOSTS="localhost:9000,127.0.0.1:9000"` verin.
Alan adı üzerinden erişimde o alan adını da ekleyin.

Hugging Face Space için: kuruluş altında **private** bir Docker Space oluşturun, `README.md` ön bilgisine
`sdk: docker` ve `app_port: 8770` yazın, `REA_DEMO_PASSWORD` ve `REA_ALLOWED_HOSTS` (Space'in alan adı,
`<kullanıcı>-<space>.hf.space`) değerlerini Space **Secrets/Variables** bölümüne girin.
EMBOSS arşivi (118 MB) için Git LFS gerekir.

## 5. Bağımlılıklar

| Bileşen | Windows (yerel / zip) | Linux (kapsayıcı) |
|---|---|---|
| Python | zip: gömülü CPython 3.11.9 (python.org embeddable); yerel: 3.11+, yalnızca standart kütüphane | `python:3.11-slim` |
| EMBOSS 6.6.0 | `references/emboss-6.6.0` (MSYS2 derlemesi, `msys-2.0.dll` ile) | Kaynaktan derleme, `/opt/emboss` (`REA_EMBOSS_PREFIX`) |
| EMBOSS veri | `share/EMBOSS/data` (taksonomi ve ontoloji hariç) | aynı |
| Tarayıcı | Güncel Chrome/Edge/Firefox | aynı |
| Kaynak | ~30 MB RAM (sunucu); hizalama işi en fazla ~600 MB | en az 1 GB RAM önerilir |
