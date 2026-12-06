# Üçüncü taraf bileşenler ve lisans kayıtları

Son güncelleme: 2026-12-06 (dal `gece/2026-12-06-rea-next`). Etiketler bir rapordan kopyalanmadı: her satır,
kullanılan sabit sürümün kendi LICENSE dosyasından veya paket meta verisinden okundu. "Kontrol edilmedi" yazan yerler
açık iştir. Bu dosya hukuki görüş değildir.

| Bileşen | Sürüm (sabit) | Nasıl kullanılıyor | Lisans (okunan kaynak) | Dağıtım durumu / not |
|---|---|---|---|---|
| EMBOSS | 6.6.0, sha256 `7184a763…` (`sources/LOCK.json`) | Referans motor; ayrı süreç olarak çağrılır | GPL-2.0 (`sources/emboss/EMBOSS-6.6.0/COPYING`, `LICENSE`); EMBOSS kütüphaneleri ayrıca LGPL olabilir — kütüphane başına kontrol **yapılmadı** | İkililer repoda yok, kaynaktan yerelde derlenir. Ayrı süreç olarak çalıştırmak tek başına uyumluluk garantisi değildir; ikilileri REA-Lab ile birlikte dağıtmak (taşınabilir zip, Docker) GPL yükümlülüklerini (kaynak sunma, lisans metni) doğurur → **ürün kararı bekliyor** (aşağı bakın) |
| Biopython | 1.85 | İsteğe bağlı: SnapGene `.dna` salt-okunur okuma; ikinci referans (MW, hizalama skoru, GenBank okuma) | "Biopython License Agreement", bazı dosyalar BSD-3-Clause ile çift lisanslı (`.venv/…/biopython-1.85.dist-info/LICENSE.rst`) | Ürün çekirdeği gerektirmez; `requirements-dev.txt`. Telif bildirimi korunmalı |
| NumPy (Biopython bağımlılığı) | 2.4.6 | Biopython üzerinden dolaylı | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` (paket METADATA) | Yalnızca geliştirme/doğrulama ortamı |
| Mol* (molstar) | 5.13.1, npm sha512 `iExD98bJ…` (`tools/fetch_molstar.py`) | PDB/mmCIF görüntüleyici; yalnızca kullanıcı yapı açınca tembel yüklenir | MIT, "Copyright (c) 2017 - now, Mol* contributors" (tarball içindeki `package/LICENSE`) | Repoya girmez (git-ignore). `build/viewer/molstar.js` paketi içine gömülü üçüncü taraf kodu içerir (dosyada 5 `@license` başlığı); bu alt bileşenlerin tek tek denetimi **yapılmadı** → backlog. Dağıtılan pakete `LICENSE.molstar.txt` eklenir |
| OpenCloning_LinkML | 2.0.1 | Yalnız doğrulama: dışa aktarılan JSON'un resmi pydantic modele uyduğu ayrı bir sanal ortamda test edilir (`REA_OC_PYTHON`) | MIT, "Copyright (c) 2023 Manuel Lera-Ramirez" (repo LICENSE, alt ajan raporu ile okundu) | Kod kopyalanmadı; yalnızca açık şema izlendi. OpenCloning arka uç/ön ucu kullanılmadı |
| REA — Reverse Engineer Anything (morluto/rea) | `rea-agents` 7.0.0, zip commit `dc9d6d3f` | Kanıt kaydı tasarımı için fikir kaynağı (authority / limitations / unknowns / yürütülmüş kontrol). Kod kopyalanmadı, ürüne eklenmedi | MIT, "Copyright (c) 2026 morluto" (zip içindeki `LICENSE`); kendi `THIRD_PARTY_NOTICES.md`'si GPL-3 MinGW çalışma zamanı ve LGPL Frida gibi isteğe bağlı bileşenler listeler | Ürünle dağıtılmıyor. Ayrıntı: `tools/rea/README.md` |
| Python embeddable | 3.11.9 | Taşınabilir paket | PSF (`vendor/README.md`) | değişmedi |
| PyMOL open-source | 3.1.0 (conda-forge `pymol-open-source-3.1.0-py311hcdc2de3_9`, `_cmd.pyd` sha256 golden içinde) | **Yalnız doğrulama oracle'ı**: `native.superpose` golden çıktıları ürün dışında PyMOL çalıştırılarak üretildi (`validation/native/make_golden_superpose.py`). Kod kopyalanmadı; aykırı nokta eleme döngüsünün davranışı yeniden uygulandı | "Open-Source PyMOL Copyright Notice" (BSD tarzı, izin verici; paket içindeki `pymol_path/LICENSE` okundu) | Ürünle dağıtılmıyor, bağımlılık değil |
| Jalview | 2.11.5.3 (`jalview-all-2.11.5.3-j1.8.jar`, sha256 golden içinde) | **Yalnız doğrulama oracle'ı**: `native.conservation` golden çıktıları jar çalıştırılarak üretildi (`validation/native/BatchCons.java` kendi yazdığımız sürücü). Kod kopyalanmadı. Özellik tablosu (`engine/rea/native/data/amas_properties.json`) olgusal bilimsel veridir (Taylor 1986; Livingstone & Barton 1993) | GPL-3.0 (Jalview dağıtımı) | Ürünle dağıtılmıyor, bağımlılık değil. GPL kodu REA-Lab'a girmedi |
| Biopython `SVDSuperimposer` | 1.85 (yukarıdaki satır) | İsteğe bağlı ikinci referans: `native.superpose` son fit RMSD'si için bağımsız çapraz kontrol | (yukarıdaki satır) | Yoksa kontrol "çalışmadı" olarak raporlanır |

## Kullanılmayanlar (bu tur)
- **pydna** ve **OpenCloning backend**: ikinci referans adayı; lisans ve bağımlılık ağacı bu turda kontrol edilmedi, kurulmadı.
- **SeqViz**: değerlendirme ertelendi (mevcut DNA görünümü korunuyor); lisansı bu turda kontrol edilmedi.
- Ticari rakiplerin kapalı kodu veya kısıtlı kıyaslama verisi kullanılmadı. SnapGene `.dna` desteği yalnızca Biopython'un
  açık kaynak okuyucusu ve sentetik test dosyalarıyla yapıldı; paket türü etiketleri topluluk belgelerinden alındı ve
  "bilinmeyen/desteklenmeyen" raporlamasında yalnızca açıklama amaçlıdır.

## Ürün kararı bekleyen (kesinleşmemiş)
- EMBOSS ikililerini REA-Lab paketiyle dağıtmak mı, yoksa kullanıcının ayrı kurmasını mı istemek (GPL-2 yükümlülükleri).
- Mol* paketinin içindeki alt bağımlılıkların lisans envanteri çıkarılmadan dağıtılan pakete girmesi.
