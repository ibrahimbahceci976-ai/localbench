"""Yönlendirici için model boyutu ölçümü: hangi küçük model "hangi araç çalışacak" sorusunu cevaplayabiliyor.

    .venv\\Scripts\\python.exe tools/ai_size_bench.py [--model qwen3:1.7b ...] [--arm sema] [--limit 10]
                                                     [--repeat-model gemma4:e2b] [--out-suffix deneme]

Ne yapar: `validation/router/tohum-cumleler.json` setinin **geliştirme kümesini** (eğitimde hiç görünmeyen
cümleler) aynı istek setiyle birkaç yerel modele sorar ve her model için doğru araç oranını, geçerli JSON
oranını, süre dağılımını ve bellek ayak izini yazar. Sonuç `validation/ai_eval/size_bench.json` +
`SIZE_BENCH.md` dosyalarına gider.

Neden bu ölçüm: bugünkü varsayılan profil 3B'dir (`config/ai.json`). Yönlendirici işi kanıt kartı okumaktan
dar bir iştir — 1-2B bir model yetiyorsa hem RAM hem süre bütçesi rahatlar. Bu betik o soruyu *ölçer*;
`config/ai.json` varsayılanını değiştirmez, eğitim yapmaz, hiçbir modeli kendiliğinden indirmez.

Üç kol ayrı ölçülür, çünkü üçü farklı şeyi söyler:
  * **serbest kol (`serbest`)** — tohum setinin istemi (çıplak araç kimliği listesi), `format` yok. Burada JSON
    geçerliliği gerçekten ölçülür: model kendiliğinden temiz bir nesne mi veriyor, yoksa kod çiti/açıklama mı
    ekliyor.
  * **şema kolu (`sema`)** — aynı istem + Ollama'nın `format` alanına JSON Şeması; şema `enum` ile cevabı 20
    araç kimliği + `ARAÇ YOK` ile sınırlar. Bu koldaki "geçerli JSON" ve "kimlik listede var" bir ölçüm değil
    **yapısal sonuçtur**; ölçülen tek şey, sınırlanmış seçeneklerden *doğrusunu* seçip seçmediğidir.
  * **açıklamalı kol (`aciklamali`)** — şema + araç listesinin yanında her aracın tek satırlık amacı
    (kayıt defterindeki `purpose`, elle yazılmaz). Ham bir modelin `iep` kimliğinin ne yaptığını bilmesi
    beklenemez; bu kol, başarısızlığın *bilgi eksiği* mi yoksa *akıl yürütme* mi olduğunu ayırır.
Kolların farkı, Ajax kartındaki "harness payı" ile aynı şeydir (bkz. 20-REA-Lab/durum.md): başarının ne
kadarı modelden, ne kadarı etrafındaki koşum takımından geliyor. Eğitimin payı bu ölçümde **yoktur**: burada
hiçbir model ince ayardan geçmemiştir, üç kol da "ham model" koludur.

Dürüstlük kuralları (bu betik uydurmaz):
  * Model yoksa o model **atlanır** ve sebebi rapora yazılır; sayı üretilmez.
  * Zaman aşımına uğrayan istek başarısızlıktır ve ayrı sayılır; süresi tavan değeriyle yazılır.
  * Lisans metni modelin kendi paketinden (`/api/show`) okunur, elle yazılmaz.
  * Ölçüm anındaki CPU yükü her kol için kaydedilir; yük yüksekse rapor o modeli "şüpheli" işaretler.
  * Katman yalnız 127.0.0.1 ile konuşur (`--host` da loopback olmak zorundadır).
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import pathlib
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

OUT_DIR = ROOT / "validation" / "ai_eval"
DEFAULT_HOST = "127.0.0.1:11434"
LOOPBACK = ("127.0.0.1", "localhost", "::1", "[::1]")

# Kabul sınırı (Şef, 2 Oca 2027): bir yanıt 30 saniyeyi geçerse kullanıcı beklemez.
ACCEPT_S = 30.0
# İstek tavanı: 30 sn'yi dört katıyla aşan bir yanıtın ölçümde tutulmasının bilgi değeri yok, geceyi yiyor.
TIMEOUT_S = 120.0

# Ölçülen modeller. Liste buradadır çünkü ölçüm *bu* beş/altı paketi karşılaştırmak için koşuldu; başka bir
# model `--model` ile eklenir. Etiketler 2 Oca 2027'de registry.ollama.ai manifestlerinden doğrulandı.
MODELS = [
    "qwen2.5:1.5b-instruct-q4_K_M",
    "qwen2.5:3b-instruct-q4_K_M",
    "qwen3:1.7b",
    "qwen3.5:2b",
    "qwen3.5:2b-q4_K_M",
    "gemma4:e2b",
]
ARMS = ("serbest", "sema", "aciklamali")
ARM_LABELS = {"serbest": "şemasız (çıplak liste)", "sema": "şema + çıplak liste",
              "aciklamali": "şema + açıklamalı liste"}
SCHEMA_ARMS = ("sema", "aciklamali")        # `format` gönderilen kollar
# Qwen3 ailesinde düşünme kapalı tutulur: yönlendirme kararı tek kelimeliktir, düşünme yalnız süreyi şişirir.
NO_THINK = "/no_think"

ANSWER_KEY = "arac"


# ---------------------------------------------------------------- veri seti
def load_generator():
    """Tohum seti üreticisi dosya yolundan yüklenir (tools/ paket değildir)."""
    path = ROOT / "tools" / "make_router_dataset.py"
    spec = importlib.util.spec_from_file_location("make_router_dataset", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def dev_cases(gen) -> tuple:
    """Geliştirme kümesi + geçerli cevap listesi. Çeşitleme *uygulanmaz*: ölçüm el yazısı cümleler üzerinedir."""
    ids = gen.tool_ids()
    seeds = gen.load_seeds()
    records = gen.route_records(seeds, ids)
    dev = [r for r in records if r["split"] == "dev"]
    return dev, list(ids) + [gen.NO_TOOL]


def tool_purposes(gen) -> dict:
    """Her aracın tek satırlık amacı. Metin **kayıt defterinden** gelir (EMBOSS için ACD dosyasından,
    yerel araçlar için araç tanımından); elle yazılmaz, yani araç değişirse açıklama da değişir."""
    from localbench.native import registry
    from localbench.registry.catalog import Catalog
    out, cat = {}, Catalog()
    for tid in gen.tool_ids():
        text = ""
        if tid.startswith("native."):
            text = (registry.describe(tid) or {}).get("purpose") or ""
        else:
            spec = cat.get(tid)
            text = (getattr(spec, "purpose", "") or "") if spec is not None else ""
        out[tid] = " ".join(text.split()).rstrip(".")
    return out


def ask_prompt(base_system: str, arm: str, purposes: dict) -> str:
    """Tohum setinin istemi + tek satırlık JSON sözleşmesi. Sözleşme **üç kolda da** aynıdır; kollar yalnız
    `format` alanında ve araç listesinin açıklamalı olup olmamasında ayrılır, yoksa karşılaştırılamazlardı."""
    body = _with_purposes(base_system, purposes) if arm == "aciklamali" else base_system
    return (body + "\n\n"
            f"4. Cevabını tek bir JSON nesnesi olarak yaz: {{\"{ANSWER_KEY}\": \"<araç kimliği>\"}}\n"
            "5. JSON dışında hiçbir şey yazma: açıklama, kod çiti ya da başlık yok.")


def _with_purposes(base_system: str, purposes: dict) -> str:
    """İstemdeki `- <kimlik>` satırlarına aracın amacını ekler. İstemin geri kalanına dokunulmaz: açıklamalı
    kolun tek farkı bu olmalı."""
    lines = []
    for line in base_system.split("\n"):
        key = line[2:].strip() if line.startswith("- ") else ""
        lines.append(f"- {key} — {purposes[key]}" if key and purposes.get(key) else line)
    return "\n".join(lines)


# ---------------------------------------------------------------- cevabın okunması
def parse_answer(raw: str, answers: list) -> dict:
    """Modelin ham metnini karara çevirir. Üç ayrı şey döner, çünkü rapor üçünü ayrı okur:

    ``json_valid``  — metnin **tamamı** tek bir JSON nesnesi mi (kod çiti, ön söz, ikinci cümle yok).
    ``tool``        — listedeki kimliğe birebir oturan cevap; oturmuyorsa ``None``.
    ``repaired``    — hoşgörülü bir ayrıştırıcının (çit sıyır, ilk ``{...}`` bloğunu al) kurtarabileceği cevap.
                      Şemasız kolun gerçek bedelini bu sütun gösterir: kaç vaka yalnız biçim yüzünden kayboldu.
    """
    text = (raw or "").strip()
    out = {"json_valid": False, "tool": None, "repaired": None, "note": ""}
    if not text:
        out["note"] = "boş yanıt"
        return out
    obj = _as_object(text)
    if obj is not None:
        out["json_valid"] = True
    else:
        obj = _as_object(_strip_fences(text))
        if obj is None:
            obj = _as_object(_first_block(text))
        if obj is not None:
            out["note"] = "JSON kod çiti/ek metin içinde geldi"
    if obj is None:
        # Son çare: model kimliği çıplak yazmış olabilir (tohum setinin asıl sözleşmesi buydu).
        bare = text.strip().strip('"').strip()
        if bare in answers:
            out["repaired"] = bare
            out["note"] = "JSON değil, çıplak kimlik"
        else:
            out["note"] = out["note"] or "JSON nesnesi çıkarılamadı"
        return out
    value = obj.get(ANSWER_KEY)
    if not isinstance(value, str):
        out["json_valid"] = False
        out["note"] = f"nesnede `{ANSWER_KEY}` alanı yok"
        return out
    value = value.strip()
    out["repaired"] = value if value in answers else None
    if out["repaired"] is None:
        out["note"] = f"kimlik listede yok: {value[:40]!r}"
    if out["json_valid"]:
        out["tool"] = out["repaired"]
    return out


def _as_object(text: str):
    try:
        obj = json.loads(text)
    except (ValueError, TypeError):
        return None
    return obj if isinstance(obj, dict) else None


def _strip_fences(text: str) -> str:
    t = text.strip()
    if not t.startswith("```"):
        return t
    t = t.split("\n", 1)[-1] if "\n" in t else ""
    return t.rsplit("```", 1)[0].strip()


def _first_block(text: str) -> str:
    i, j = text.find("{"), text.rfind("}")
    return text[i:j + 1] if 0 <= i < j else ""


def judge(case: dict, parsed: dict) -> tuple:
    """Vaka geçti mi? Ürün kolunun kuralı: **şemasız kolda bile** cevabın kendisi geçerli JSON olmalı, çünkü
    sunucu onu ayrıştıracak. Hoşgörülü kurtarma ayrı sütunda raporlanır, geçme sayısına katılmaz."""
    want = case["target"]
    if parsed["tool"] == want:
        return True, f"doğru araç: {want}"
    if parsed["tool"] is not None:
        return False, f"yanlış araç: {parsed['tool']} (beklenen {want})"
    if parsed["repaired"] == want:
        return False, f"doğru araç ama biçim bozuk ({parsed['note']})"
    return False, parsed["note"] or "cevap okunamadı"


# ---------------------------------------------------------------- ölçüm sayıları
def stats(rows: list) -> dict:
    """Bir kolun sayıları. Süreler yalnız **yanıt gelen** isteklerden; zaman aşımı ayrı sayılır ki ortanca
    süre sessizce güzelleşmesin."""
    done = [r for r in rows if not r["timeout"]]
    lat = sorted(r["latency_s"] for r in done)
    over = [r for r in done if r["latency_s"] > ACCEPT_S]
    return {
        "cases": len(rows),
        "correct": sum(1 for r in rows if r["pass"]),
        "json_valid": sum(1 for r in rows if r["json_valid"]),
        "recoverable": sum(1 for r in rows if not r["pass"] and r["repaired"] == r["target"]),
        "unknown_id": sum(1 for r in rows if r["repaired"] is None and not r["timeout"]),
        "timeouts": sum(1 for r in rows if r["timeout"]),
        "median_s": round(statistics.median(lat), 2) if lat else None,
        "p90_s": round(lat[min(len(lat) - 1, int(0.9 * len(lat)))], 2) if lat else None,
        "worst_s": round(max(lat), 2) if lat else None,
        "over_limit": len(over),
        "accepted": bool(lat) and max(lat) <= ACCEPT_S and not any(r["timeout"] for r in rows),
    }


def by_lang(rows: list) -> dict:
    return {lang: stats([r for r in rows if r["lang"] == lang])
            for lang in sorted({r["lang"] for r in rows})}


def hardest_cases(res: dict, arm: str = "aciklamali") -> list:
    """**Hiçbir** modelin bilemediği vakalar. Bu liste modeli değil **veri setini** sınar: bütün modellerin aynı
    yanlış aracı seçtiği bir cümlede sorun modelin küçüklüğü değil, etiketin cümleden okunamamasıdır; o cümle
    `sinir_isaretleri` adayıdır (bkz. `validation/router/ORNEK-VERI.md`)."""
    seen: dict = {}
    for model, data in res.get("models", {}).items():
        a = (data.get("arms") or {}).get(arm)
        if not a:
            continue
        for r in a["rows"]:
            key = (r["lang"], r["target"], r["sentence"])
            slot = seen.setdefault(key, {"models": 0, "failed": 0, "answers": {}})
            slot["models"] += 1
            if not r["pass"]:
                slot["failed"] += 1
                got = r["tool"] or r["repaired"] or "(okunamadı)"
                slot["answers"][got] = slot["answers"].get(got, 0) + 1
    out = []
    for (lang, target, sentence), slot in seen.items():
        if slot["models"] and slot["failed"] == slot["models"]:
            top = sorted(slot["answers"].items(), key=lambda kv: -kv[1])
            out.append({"lang": lang, "target": target, "sentence": sentence,
                        "models": slot["models"], "answers": top})
    return sorted(out, key=lambda c: (c["target"], c["lang"]))


# ---------------------------------------------------------------- makine durumu
def _ps(command: str) -> str:
    """Küçük bir PowerShell sorgusu. (Depo yalnız standart kütüphane kullanır; CPU/RAM sayaçları için
    işletim sisteminin kendi aracına çıkmak, üçüncü parti bir paket eklemekten ucuzdur.)"""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                           capture_output=True, text=True, timeout=60)
        return (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def cpu_load(samples: int = 3, gap: float = 2.0) -> float:
    """Ölçüm anındaki CPU yükü (%). Birkaç örneğin ortalaması: tek örnek rastgele bir ani yükü yakalayabilir."""
    vals = []
    for i in range(samples):
        if i:
            time.sleep(gap)
        out = _ps("(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average")
        try:
            vals.append(float(out.replace(",", ".")))
        except ValueError:
            continue
    return round(statistics.fmean(vals), 1) if vals else None


# Model **ayrı bir süreçte** koşar: `ollama.exe` yalnız sunucudur (~60 MB), ağırlıkları `llama-server.exe`
# tutar. İlk koşuda (2 Oca 2027, 03:35) bu liste eksikti ve bellek sütunu her model için 62 MB yazdı.
RUNNER_PROCESSES = ("ollama", "llama-server", "ollama_llama_server")


def ollama_rss_mb() -> float:
    """Ollama süreçlerinin (sunucu + model koşucusu) toplam çalışma kümesi, MB."""
    names = ",".join(f"'{n}'" for n in RUNNER_PROCESSES)
    out = _ps(f"[math]::Round(((Get-Process -Name {names} -ErrorAction SilentlyContinue "
              "| Measure-Object -Property WorkingSet64 -Sum).Sum)/1MB,1)")
    try:
        return float(out.replace(",", "."))
    except ValueError:
        return None


def machine() -> dict:
    cpu = _ps("(Get-CimInstance Win32_Processor | Select-Object -First 1 Name,NumberOfCores,"
              "NumberOfLogicalProcessors | ConvertTo-Json -Compress)")
    ram = _ps("[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1)")
    batt = _ps("(Get-CimInstance Win32_Battery | Select-Object -First 1 EstimatedChargeRemaining,BatteryStatus "
               "| ConvertTo-Json -Compress)")
    try:
        cpu_j = json.loads(cpu) if cpu else {}
    except ValueError:
        cpu_j = {}
    try:
        batt_j = json.loads(batt) if batt else {}
    except ValueError:
        batt_j = {}
    return {"cpu": cpu_j.get("Name"), "cores": cpu_j.get("NumberOfCores"),
            "threads": cpu_j.get("NumberOfLogicalProcessors"), "ram_gb": ram, "battery": batt_j,
            "python": sys.version.split()[0], "os": sys.platform}


class RssWatcher(threading.Thread):
    """Bir kol boyunca Ollama'nın bellek tepe noktasını örnekler. Tek sayı yanıltıcıdır: model yüklenirken
    ayak izi büyür, sonra oturur; rapor tepe değerini de taşır."""

    def __init__(self, gap: float = 3.0):
        super().__init__(daemon=True)
        # `_halt`, `_stop` değil: `threading.Thread._stop` bir metottur, üzerine yazılırsa `join` çöker.
        self.gap, self.peak, self._halt = gap, 0.0, threading.Event()

    def run(self) -> None:
        while not self._halt.is_set():
            v = ollama_rss_mb()
            if v:
                self.peak = max(self.peak, v)
            self._halt.wait(self.gap)

    def stop(self) -> float:
        self._halt.set()
        self.join(timeout=10)
        return round(self.peak, 1)


# ---------------------------------------------------------------- Ollama
def _post(host: str, path: str, payload: dict, timeout: float) -> dict:
    url = f"http://{host}{path}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:      # yalnız loopback (main() doğrular)
        return json.loads(r.read().decode("utf-8"))


def _get(host: str, path: str, timeout: float = 15.0) -> dict:
    with urllib.request.urlopen(f"http://{host}{path}", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def installed(host: str) -> set:
    try:
        return {m["name"] for m in _get(host, "/api/tags").get("models", [])}
    except (urllib.error.URLError, OSError, ValueError):
        return set()


def describe(host: str, model: str) -> dict:
    """Modelin paketinden gelen gerçekler: parametre sayısı, nicemleme, yetenekler ve lisans metni.
    Lisans elle yazılmaz; paketin içindeki metnin ilk satırları rapora birebir girer."""
    try:
        d = _post(host, "/api/show", {"model": model}, 60)
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"error": str(e)}
    det = d.get("details") or {}
    lic = " ".join((d.get("license") or "").split())
    return {"parameter_size": det.get("parameter_size"), "quantisation": det.get("quantization_level"),
            "family": det.get("family"), "context_length": det.get("context_length"),
            "capabilities": d.get("capabilities") or [], "licence_head": lic[:180],
            "size_gb": None}


def unload(host: str, model: str) -> None:
    """Modeli bellekten düşür: bir sonraki kolun RAM ve süre ölçümü öncekinin artığıyla kirlenmesin."""
    try:
        _post(host, "/api/generate", {"model": model, "keep_alive": 0}, 60)
    except (urllib.error.URLError, OSError, ValueError):
        pass


def loaded_size_mb(host: str, model: str) -> float:
    """Ollama'nın kendi beyanı: yüklü modelin bellekteki boyutu (MB)."""
    try:
        for m in _get(host, "/api/ps").get("models", []):
            if m.get("name") == model or m.get("model") == model:
                return round(float(m.get("size", 0)) / (1024 * 1024), 1)
    except (urllib.error.URLError, OSError, ValueError, TypeError):
        pass
    return None


def ask(host: str, model: str, system: str, user: str, arm: str, answers: list, think_off: bool) -> dict:
    """Tek istek. Sıcaklık 0 ve sabit tohum: ölçüm yeniden koşulduğunda aynı çıksın."""
    payload = {
        "model": model, "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_predict": 64},
    }
    if think_off:
        payload["think"] = False
    if arm in SCHEMA_ARMS:
        payload["format"] = {"type": "object", "properties": {ANSWER_KEY: {"type": "string", "enum": answers}},
                             "required": [ANSWER_KEY], "additionalProperties": False}
    t0 = time.monotonic()
    try:
        d = _post(host, "/api/chat", payload, TIMEOUT_S)
    except Exception as e:                                        # noqa: BLE001 - sebebi rapora yazılır
        took = round(time.monotonic() - t0, 2)
        timed_out = took >= TIMEOUT_S - 1 or "timed out" in str(e).lower()
        return {"raw": "", "latency_s": took, "timeout": timed_out, "error": str(e)[:200]}
    return {"raw": ((d.get("message") or {}).get("content") or ""),
            "latency_s": round(time.monotonic() - t0, 2), "timeout": False, "error": ""}


# ---------------------------------------------------------------- koşu
def run_arm(host: str, model: str, arm: str, cases: list, answers: list, purposes: dict, think_off: bool,
            verbose: bool = True) -> dict:
    """Bir model × bir kol. Kolun CPU yükü ve bellek tepesi kolun kendisiyle birlikte ölçülür."""
    unload(host, model)
    time.sleep(1.0)
    base_cpu = cpu_load()
    watcher = RssWatcher()
    watcher.start()
    rows, size_mb = [], None
    for i, case in enumerate(cases, 1):
        user = case["messages"][1]["content"]
        text = f"{user} {NO_THINK}" if think_off and model.startswith("qwen3") else user
        system = ask_prompt(case["messages"][0]["content"], arm, purposes)
        res = ask(host, model, system, text, arm, answers, think_off)
        parsed = parse_answer(res["raw"], answers)
        ok, note = judge(case, parsed)
        if size_mb is None:
            size_mb = loaded_size_mb(host, model)
        rows.append({"id": case.get("id") or f"dev{i:03d}", "lang": case["lang"], "target": case["target"],
                     "sentence": user, "pass": ok and not res["timeout"], "note": note,
                     "tool": parsed["tool"], "repaired": parsed["repaired"], "json_valid": parsed["json_valid"],
                     "latency_s": res["latency_s"], "timeout": res["timeout"], "error": res["error"],
                     "raw": " ".join((res["raw"] or "").split())[:200]})
        if verbose:
            flag = "+" if rows[-1]["pass"] else "-"
            print(f"  [{arm:>7}] {i:>2}/{len(cases)} {flag} {case['lang']} {res['latency_s']:>6.1f}s  {note}",
                  flush=True)
    peak = watcher.stop()
    after_cpu = cpu_load(samples=2)
    unload(host, model)
    return {"arm": arm, "rows": rows, "counts": stats(rows), "by_lang": by_lang(rows),
            "cpu_load_before_pct": base_cpu, "cpu_load_after_pct": after_cpu,
            "ollama_peak_rss_mb": peak, "model_size_in_memory_mb": size_mb,
            "busy": bool(base_cpu and base_cpu > 35)}


def run(args) -> dict:
    gen = load_generator()
    cases, answers = dev_cases(gen)
    purposes = tool_purposes(gen)
    missing = sorted(t for t in gen.tool_ids() if not purposes.get(t))
    if missing:
        raise SystemExit(f"açıklaması olmayan araç var, açıklamalı kol eksik ölçerdi: {', '.join(missing)}")
    if args.limit:
        cases = cases[:args.limit]
    have = installed(args.host)
    if not have:
        raise SystemExit("Ollama cevap vermiyor: `ollama serve` çalışıyor mu? (ölçüm uydurulmaz)")
    results, skipped = {}, {}
    for model in args.model:
        if model not in have:
            skipped[model] = "paket bu makinede yok (`ollama pull` ile indirilmedi)"
            print(f"ATLANDI {model}: {skipped[model]}", flush=True)
            continue
        info = describe(args.host, model)
        think_off = "thinking" in (info.get("capabilities") or [])
        print(f"\n=== {model} ({info.get('parameter_size')}, {info.get('quantisation')}"
              f"{', düşünme kapalı' if think_off else ''}) ===", flush=True)
        arms = {}
        for arm in args.arm:
            arms[arm] = run_arm(args.host, model, arm, cases, answers, purposes, think_off)
            c = arms[arm]["counts"]
            print(f"  -> {arm}: doğru {c['correct']}/{c['cases']} · JSON {c['json_valid']}/{c['cases']}"
                  f" · ortanca {c['median_s']} s · en kötü {c['worst_s']} s", flush=True)
        results[model] = {"info": info, "arms": arms}
    return {
        "schema": "localbench.ai.size_bench", "schema_version": "1.0.0",
        "run_at": dt.datetime.now().isoformat(timespec="seconds"),
        "host": args.host, "accept_limit_s": ACCEPT_S, "request_timeout_s": TIMEOUT_S,
        "dataset": {"source": "validation/router/tohum-cumleler.json", "split": "dev",
                    "cases": len(cases), "answers": len(answers),
                    "by_lang": {l: sum(1 for c in cases if c["lang"] == l)
                                for l in sorted({c["lang"] for c in cases})},
                    "note": "çeşitleme uygulanmadı: ölçüm yalnız el yazısı cümleler üzerinedir"},
        "machine": machine(), "models": results, "skipped": skipped,
        "tool_purposes": purposes,
    }


# ---------------------------------------------------------------- rapor
def report(res: dict) -> str:
    m = res["machine"]
    ds = res["dataset"]
    langs = sorted(ds["by_lang"])
    lines = [
        "# Yönlendirici — model boyutu ölçümü", "",
        "Bu dosyayı `tools/ai_size_bench.py` üretir. Sayılar **yalnız aşağıdaki makine** içindir ve bir",
        "doğruluk iddiası değildir: ölçülen şey, geliştirme kümesindeki el yazısı cümlelerde modelin doğru",
        "araç kimliğini seçip seçmediğidir.", "",
        f"- Koşu: {res['run_at']} · uç nokta `{res['host']}` (yalnız loopback)",
        f"- Soru seti: `{ds['source']}`, **{ds['cases']} geliştirme cümlesi** ("
        + ", ".join(f"{l}={ds['by_lang'][l]}" for l in langs) + f"), {ds['answers']} geçerli cevap",
        f"- {ds['note']}",
        f"- Makine: {m.get('cpu')} · {m.get('cores')} çekirdek / {m.get('threads')} iş parçacığı ·"
        f" {m.get('ram_gb')} GB RAM · yalnız CPU",
        f"- Kabul sınırı: **{res['accept_limit_s']:.0f} sn/yanıt**; istek tavanı {res['request_timeout_s']:.0f} sn"
        " (tavana çarpan istek başarısızdır, süresi ortancaya katılmaz)", "",
        "## Kollar ne ölçer", "",
        "| Kol | `format` | Araç listesi | Bu kolda ölçülen |", "| --- | --- | --- | --- |",
        "| şemasız (çıplak liste) | yok | yalnız kimlikler | hem doğru kimlik hem **biçim**: model kendiliğinden"
        " temiz bir JSON nesnesi veriyor mu. |",
        "| şema + çıplak liste | JSON Şeması, cevap `enum` ile 20 araç + `ARAÇ YOK` ile sınırlı | yalnız"
        " kimlikler | yalnız **doğru** kimliği seçmek. Geçerli JSON ve \"kimlik listede var\" burada yapısal"
        " sonuçtur, ölçüm değildir. |",
        "| şema + açıklamalı liste | JSON Şeması (aynı) | kimlik + aracın kayıt defterindeki tek satırlık amacı"
        " | aynı şey, ama model artık `iep`'in ne yaptığını **biliyor**: kalan hata akıl yürütme hatasıdır. |", "",
        "Kolların farkı koşum takımının (harness) payıdır: başarının ne kadarı modelden, ne kadarı etrafındaki",
        "kodun dayattığı biçimden ve verdiği bağlamdan geliyor. **Eğitimin payı bu tabloda yoktur**: hiçbir model",
        "ince ayardan geçmedi, üç kol da ham modeldir.", "",
        "## Sonuç", "",
        "| Model | Parametre | Nicemleme | Kol | Doğru araç | " + " | ".join(f"Doğru ({l})" for l in langs)
        + " | Geçerli JSON | Ortanca | %90 | En kötü | 30 sn üstü | Zaman aşımı | Bellek (tepe) | Kabul |",
        # 4 sabit sütun (model, parametre, nicemleme, kol) + "doğru araç" + dil başına bir + 8 sayı sütunu
        "|" + " --- |" * (4 + 1 + len(langs) + 8),
    ]
    for model, data in res["models"].items():
        info = data["info"]
        for arm, a in data["arms"].items():
            c, bl = a["counts"], a["by_lang"]
            per_lang = " | ".join(f"{bl[l]['correct']}/{bl[l]['cases']}" if l in bl else "—" for l in langs)
            lines.append(
                f"| `{model}` | {info.get('parameter_size') or '?'} | {info.get('quantisation') or '?'} |"
                f" {ARM_LABELS.get(arm, arm)} | **{c['correct']}/{c['cases']}** | {per_lang} |"
                f" {c['json_valid']}/{c['cases']} | {c['median_s']} s | {c['p90_s']} s | {c['worst_s']} s |"
                f" {c['over_limit']} | {c['timeouts']} | {a['ollama_peak_rss_mb']} MB |"
                f" {'evet' if c['accepted'] else 'HAYIR'} |")
    lines += ["", "\"Doğru araç\" = cevabın kendisi geçerli JSON **ve** kimlik beklenen araç. Biçimi bozuk ama",
              "kimliği doğru cevaplar aşağıda ayrı sayılır (\"onarımla kurtulan\"): şemasız kolun asıl bedeli odur.",
              "", "## Ölçüm anındaki yük ve bellek", "",
              "CPU yükü her kolun **başında** (model bellekten düşürülmüş hâlde) ve sonunda ölçülür. %35 üstü yük",
              "ölçümü şüpheli yapar; o satır aşağıda işaretlidir.", "",
              "İki bellek sütunu aynı şeyi ölçmez ve çelişebilir: **tepe RSS** işletim sisteminin gördüğü gerçek",
              "ayak izidir (sunucu + `llama-server.exe`), \"16 GB'a sığar mı\" sorusunun cevabı budur; **Ollama'nın",
              "beyanı** yalnız modelin kendi tahsisidir ve yardımcı parçaları (görüntü yansıtıcısı, taslak model,",
              "bellek eşlemeli ağırlıklar) saymayabilir. Fark büyükse rapor RSS'i esas alır.", "",
              "| Model | Kol | CPU (kol öncesi) | CPU (kol sonrası) | Ollama tepe RSS | Ollama'nın beyanı (yüklü model) |"
              " Şüpheli |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for model, data in res["models"].items():
        for arm, a in data["arms"].items():
            lines.append(f"| `{model}` | {ARM_LABELS.get(arm, arm)} | {a['cpu_load_before_pct']} % |"
                         f" {a['cpu_load_after_pct']} % | {a['ollama_peak_rss_mb']} MB |"
                         f" {a['model_size_in_memory_mb']} MB | {'EVET' if a['busy'] else 'hayır'} |")
    lines += ["", "## Lisans", "",
              "Aşağıdaki metin **modelin kendi Ollama paketinden** (`/api/show`) okunmuştur, elle yazılmamıştır.",
              "Paketin içindeki lisans dosyası her zaman yukarı akış model kartının tamamı değildir: dağıtımdan",
              "önce resmî model kartı ayrıca okunmalıdır.", "",
              "| Model | Yetenekler | Paketteki lisans metninin başı |", "| --- | --- | --- |"]
    for model, data in res["models"].items():
        info = data["info"]
        caps = ", ".join(info.get("capabilities") or []) or "—"
        lines.append(f"| `{model}` | {caps} | {(info.get('licence_head') or '—')[:120]} |")
    if res["skipped"]:
        lines += ["", "## Ölçülmeyen modeller", "", "| Model | Sebep |", "| --- | --- |"]
        for k, v in res["skipped"].items():
            lines.append(f"| `{k}` | {v} |")
    lines += ["", "## Hata dökümü", "",
              "Her modelin kaldığı vakalar. `onarımla kurtulan` = kimlik doğru ama cevap geçerli JSON değildi.", "",
              "| Model | Kol | Yanlış araç | Listede olmayan kimlik | Onarımla kurtulan | Zaman aşımı |",
              "| --- | --- | --- | --- | --- | --- |"]
    for model, data in res["models"].items():
        for arm, a in data["arms"].items():
            c = a["counts"]
            wrong = sum(1 for r in a["rows"] if r["tool"] and r["tool"] != r["target"])
            lines.append(f"| `{model}` | {ARM_LABELS.get(arm, arm)} | {wrong} | {c['unknown_id']} |"
                         f" {c['recoverable']} | {c['timeouts']} |")
    lines += ["", "### Kalınan vakalar (model başına ilk 10)", ""]
    for model, data in res["models"].items():
        for arm, a in data["arms"].items():
            bad = [r for r in a["rows"] if not r["pass"]]
            if not bad:
                lines += [f"**`{model}` — {ARM_LABELS.get(arm, arm)}:** kalınan vaka yok.", ""]
                continue
            lines += [f"**`{model}` — {ARM_LABELS.get(arm, arm)}** ({len(bad)} vaka)", "",
                      "| Dil | Cümle | Beklenen | Modelin ham yanıtı | Not |", "| --- | --- | --- | --- | --- |"]
            for r in bad[:10]:
                lines.append(f"| {r['lang']} | {r['sentence'][:70].replace('|', '/')} | `{r['target']}` |"
                             f" `{(r['raw'] or r['error'] or '—')[:70].replace('|', '/')}` |"
                             f" {r['note'].replace('|', '/')} |")
            lines.append("")
    hard = hardest_cases(res)
    if hard:
        lines += ["## Hiçbir modelin bilemediği vakalar (açıklamalı kol)", "",
                  "Bu tablo modeli değil **veri setini** sınar. Ölçülen modellerin hepsi aynı yanlış aracı",
                  "seçiyorsa sorun modelin küçüklüğü değil, etiketin cümleden okunamamasıdır: o cümle",
                  "`sinir_isaretleri` adayıdır (`validation/router/ORNEK-VERI.md`). Etiket **değiştirilmedi**;",
                  "karar İbrahim'indir.", "",
                  "| Dil | Cümle | Doğru araç | Modellerin seçtiği (kaç model) |", "| --- | --- | --- | --- |"]
        for c in hard:
            got = ", ".join(f"`{k}` ({v})" for k, v in c["answers"])
            lines.append(f"| {c['lang']} | {c['sentence'].replace('|', '/')} | `{c['target']}` | {got} |")
        lines.append("")
    lines += ["## Okuma notu", "",
              "**Bu bir doğruluk ölçüsü değil, seçim ölçüsüdür.** Ölçülen tek şey, kullanıcının cümlesine karşılık",
              "doğru araç kimliğinin seçilip seçilmediğidir; aracın kendi hesabının doğruluğu `references/golden`",
              "karşılaştırmalarının konusudur.", "",
              "**Küme küçüktür.** Geliştirme kümesi araç başına dil başına bir cümledir; oranlar `x/"
              f"{ds['cases']}` biçiminde, yuvarlanmadan okunmalıdır. Bir cümlelik fark yüzde birkaç puan eder,",
              "yani bu tablo modelleri *sıralamaz*, yalnız \"bu işi yapabilir/yapamaz\" ayrımını gösterir.", "",
              "**Süreler bu makineye özeldir** (4 çekirdek, CPU-only) ve donanım değişirse hepsi değişir. Kabul",
              f"sütunu en kötü yanıtı {res['accept_limit_s']:.0f} sn sınırıyla karşılaştırır, ortancayı değil:",
              "kullanıcı ortancayı değil kendi sorusunu bekler.", "",
              "**Hiçbir eğitim yapılmadı.** Bu ölçüm ham modellerin istemle (prompt) ne yapabildiğini gösterir;",
              "ince ayarın katkısı ayrı ölçülecektir (bkz. Ajax dersleri, 20-REA-Lab/durum.md).", "",
              "**`config/ai.json` değişmedi.** Varsayılan profil hâlâ 3B'dir; bu dosya bir ölçümdür, bir karar",
              "değil.", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Yönlendirici işi için yerel model boyutu ölçümü")
    ap.add_argument("--host", default=DEFAULT_HOST, help="Ollama uç noktası (loopback olmak zorunda)")
    ap.add_argument("--model", action="append", help="ölçülecek model (birden çok kez verilebilir)")
    ap.add_argument("--arm", action="append", choices=list(ARMS), help="yalnız bu kol(lar)")
    ap.add_argument("--limit", type=int, default=0, help="yalnız ilk N vaka (deneme koşusu için)")
    ap.add_argument("--out-suffix", default="", help="çıktı dosya adına ek (deneme koşusunu ayırmak için)")
    ap.add_argument("--from-json", default="", metavar="YOL",
                    help="ölçme, yalnız bu sonuç dosyasından raporu yeniden üret (rapor metni düzeltildiğinde)")
    args = ap.parse_args(argv)
    args.model = args.model or list(MODELS)
    args.arm = args.arm or list(ARMS)
    if not args.host.split(":")[0] in LOOPBACK:
        raise SystemExit(f"uç nokta loopback değil: {args.host} — bu katman makine dışına çıkmaz")
    if args.from_json:
        src = pathlib.Path(args.from_json)
        res = json.loads(src.read_text(encoding="utf-8"))
        out = OUT_DIR / f"SIZE_BENCH{f'_{args.out_suffix}' if args.out_suffix else ''}.md"
        out.write_text(report(res), encoding="utf-8")
        print(f"rapor yeniden üretildi (ölçüm koşulmadı): {out}")
        return 0
    res = run(args)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    suffix = f"_{args.out_suffix}" if args.out_suffix else ""
    (OUT_DIR / f"size_bench{suffix}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False),
                                                      encoding="utf-8")
    (OUT_DIR / f"SIZE_BENCH{suffix}.md").write_text(report(res), encoding="utf-8")
    print(f"\nrapor: {OUT_DIR / f'SIZE_BENCH{suffix}.md'}")
    for model, data in res["models"].items():
        for arm, a in data["arms"].items():
            c = a["counts"]
            print(f"{model:>30} {arm:>8}: {c['correct']}/{c['cases']} doğru · ortanca {c['median_s']} s"
                  f" · en kötü {c['worst_s']} s · kabul {'evet' if c['accepted'] else 'HAYIR'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
