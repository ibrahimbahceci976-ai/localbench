# ADR-002: Birleşik Araç & Model Kayıt Defteri ve İzole `JobManager`

- **Durum:** Öneri (Uygulama öncesi onay / Faz 1.2)
- **Tarih:** 2026-12-22
- **Etkilenen modüller:** `engine/localbench/registry/catalog.py`, `engine/localbench/registry/schema.py`, `engine/localbench/native/registry.py`, `engine/localbench/jobs.py`, `engine/localbench/scheduler.py`

## Bağlam
Şu an EMBOSS araçları (`Catalog`), native araçlar (`localbench.native.registry`) ve isteğe bağlı kurulu motorlar (`pydna`, `OpenCloning 3.0/.venv-oc`, `primer3-py`, `DNA Chisel`, `pLannotate/toolchains`) farklı yollardan çağrılıyor. Ayrıca yerel LLM ve hafif biyo-modeller eklenecek. Hedef donanım: **Intel i7-4702HQ (4C/8T), 15,9 GB RAM, GPU yok sayılır**. Hukuki kararlar (H1–H8) İbrahim'de beklediğinden lisans ve ağ politikası her araçta açıkça beyan edilmelidir.

## Karar (Öneri)
1. **Tek Manifest Sözleşmesi (`ToolSpec` genişletmesi):**
   Her araç/model kayıt girdisi şu zorunlu meta alanlarını taşır:
   - `id`, `category` (`dna`, `cloning`, `primer`, `protein`, `structure`, `alignment`, `annotation`, `bio_model`, `llm`)
   - `runner`: `in_process` | `venv_subprocess` | `binary_subprocess` | `http_local`
   - `isolation_env`: ör. `.venv`, `.venv-oc`, `toolchains/plannotate/venv`, `references/emboss-6.6.0/bin`
   - `license_tag`: ör. `MIT`, `BSD-3-Clause`, `Biopython`, `GPL-2.0-external`, `GPL-3.0-external`, `US-Gov-Public-Domain` (H1–H8 kararları için zorunlu filtre etiketi)
   - `network_policy`: varsayılan `offline_only` (dış ağa çıkan uç noktalar kayıt aşamasında `explicit_opt_in` ile kilitlenir)
   - `hardware_tier`: `cpu_light` (<256 MB) | `cpu_medium` (256 MB–2 GB) | `cpu_heavy` (2–6 GB, ör. pLannotate veya 3B–7B Q4 LLM)
   - `cross_check_with`: bağımsız açık kaynak doğrulayıcı kimliği (varsa)
2. **İzole Adaptör Kuralı:**
   - GPL/ayrı-venv araçları çekirdek Python sürecine doğrudan `import` edilmez; `subprocess` veya `127.0.0.1` alt süreç adaptörü üzerinden çağrılır ve yokluğunda uygulama çökmez (`status: "unavailable"`).
   - **Sınırı net yazalım (22 Ara 2026 denetimi):** bu kural LocalBench'in *kendi* sürecini (motor + web uygulaması) kapsar; `engine/` ve `applications/` içinde pLannotate'e ait tek bir `import` yoktur. Ancak sarmalayıcı betiğin kendisi ayrı bir mesele: `tools/plannotate_win.py` pLannotate'in kendi yorumlayıcısında çalışır, `plannotate.annotate`/`plannotate.resources` modüllerini **aynı süreçte** `import` eder ve iç ayrıntılarını (`NamedTemporaryFile`, `shlex`, `subprocess`) yamalar. Dolayısıyla "LocalBench koduna gömülmedi" ifadesi *motor* için doğru, *o dosya* için değildir: `tools/plannotate_win.py` GPL-3 kodla birleşik bir yapıt sayılmalı ve dağıtım kararında (H maddesi) öyle değerlendirilmelidir. Yeni GPL-3 araç zincirlerinin (pLannotate 1.2.5, DIAMOND 2.2.9) eklendiği `THIRD_PARTY_NOTICES.md` "Ürün kararı bekleyen" listesine yazıldı.
   - Kayıt defteri uygulandığında `license_tag` bu ayrımı taşıyacak: motor tarafı `GPL-3.0-external`, sarmalayıcı dosya `GPL-3.0-combined` (alan henüz koda girmedi; Dilim 2A).
3. **`JobManager` + `ResourceGate` Genişletmesi:**
   - 16 GB RAM üst sınırı için eşzamanlı en fazla **1 `cpu_heavy` iş** + en fazla **2 `cpu_light`/`cpu_medium` iş** politikası uygulanır.
   - `state.py` `REA_STATE_DB` ortam değişkenini destekler; testler `var/state.db` dosyasını kirletmez. (23 Ara 2026: veri tabanı `research/state.db` yolundan `var/state.db` yoluna taşındı; eski yol başka dallarda izlendiği için dal değiştirince sessizce eziliyordu.)

## Küçük Uygulama Dilimleri
- **Dilim 2A:** `ToolSpec` içine geriye uyumlu `license_tag`, `network_policy`, `hardware_tier`, `runner` alanları + `GET /api/tools/all` uç noktası.
- **Dilim 2B:** İzole DNA adaptörleri (Biopython Restriction/MeltingTemp, pydna, OpenCloning `.venv-oc`, opsiyonel primer3/pLannotate) ve her biri için `localbench.evidence` üretimi.
- **Dilim 2C:** `ResourceGate` `cpu_heavy` tekil kilit testi + yerel OpenAI-uyumlu LLM adaptörü (Faz 3.2).