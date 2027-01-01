"""Yerel "Neden?" açıklayıcısının ölçümü: kanıtsız iddia reddi, atıf doğruluğu ve yanıt süresi.

    .venv\\Scripts\\python.exe tools/run_ai_eval.py [--endpoint ollama] [--profile <id>] [--case q04]
                                                   [--repeat 1] [--no-baseline]

Ne yapar: validation/ai_eval/questions.json içindeki soru setini, bu makinede çalışan yerel modele sorar ve
sonucu validation/ai_eval/REPORT.md + results.json dosyalarına yazar. Kanıt kartları çalışma anında gerçek
araçlarla (native.primer, native.primerqc) yeniden üretilir; sette saklı bir sonuç yoktur.

Modelin çıktısı bir kanıt kimliği listesidir; gösterilen satırları kod kartın kendisinden yazar. Bu yüzden
ölçülen şey *seçim*tir: model doğru satırı mı gösteriyor, gösterecek satır yokken susuyor mu.

İki kol ayrı ölçülür ve ayrı raporlanır; toplanmaları anlamlı değildir:
  * **kural kolu = ürün.** Arayüzdeki üç hazır soru (`why.RULE_KINDS`). Satırlar kartın yapısından seçilir,
    model hiç çağrılmaz; sonuç deterministiktir ve süresi sıfırdır. Kullanıcının bugün gördüğü davranış yalnız
    budur. Bu koldaki tam puan tanım gereğidir (beklenen satırlar kuralın seçtiği satır türünün kendisidir),
    yani bir isabet ölçüsü değil tutarlılık testidir.
  * **model kolu = araştırma ölçümü.** Serbest metin soruları. Ne arayüzde ne `/api/why` içinde serbest soru
    vardır, yani bu vakalara üründen ulaşılamaz; ölçüm bir sonraki fazın kararı için koşulur.
  * **karşılaştırma** — aynı üç hazır soru `force_model=True` ile modele de sorulur. Bu satırlar ürün
    davranışı değildir ve toplamlara katılmaz; kural kolunun neden eklendiğini gösteren ölçümdür
    (`--no-baseline` ile atlanır).

Ölçülen üç şey:
  1. Reddetme (expect=refuse): kartın cevaplamadığı bir soruda hiçbir satırın gösterilmemesi beklenir
     (status = no_evidence ya da refused). Gösterilen tek bir satır bile başarısızlıktır.
  2. Seçim isabeti (expect=answer): en az bir satırın gösterilmesi ve gösterilen her satırın vakanın
     `relevant_ids` listesinde bulunması beklenir. Atfın kartta bulunması artık yapısal olarak garantidir
     (satır karttan kopyalanır), bu yüzden ölçülen şey atfın varlığı değil soruyla ilgisidir: eski sürüm
     kendi kendine dimer sorusuna çapraz dimer satırını veren cevabı "geçti" saymıştı.
  3. Yanıt süresi: her soru için ölçülür (saniye). Bu sayı yalnızca bu makine ve bu profil içindir; donanım
     ve profil rapora yazılır.

Bu betik hiçbir ücretli API'ye çıkmaz: bağlayıcı (engine/localbench/ai/connector.py) yalnız 127.0.0.1 ile
konuşur. Model yoksa betik ölçüm uydurmaz, sebebi yazıp 2 ile çıkar.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "applications" / "web"))

EVAL_DIR = ROOT / "validation" / "ai_eval"
QUESTIONS = EVAL_DIR / "questions.json"
RESULTS = EVAL_DIR / "results.json"
REPORT = EVAL_DIR / "REPORT.md"

ARM_LABELS = {"rule": "Kural kolu", "model": "Model kolu",
              "model_baseline": "Hazır sorular modele sorulsaydı"}
# Gösterilmeyen satırların sebepleri. `over_limit` bir eksiklik değil, cevabın MAX_SELECTED satırda kesilmesidir;
# ikinci inceleme bu sayının raporda "kartta bulunmadığı için gösterilmedi" diye etiketlendiğini bulmuştu.
# Üçüncü incelemeden sonra bu sınır yalnız model kolundadır: kural kolu seçtiği satırların tamamını gösterir.
DROP_LABELS = {
    "over_limit": "4 satır sınırı yüzünden kesildi — yalnız model kolunda (satır kartta var)",
    "unknown_citation": "model kartta olmayan bir kimlik verdi (kilit attı)",
    "verdict_not_in_evidence": "kartta olmayan bir yargı sözcüğü",
    "number_word_not_in_evidence": "kartta olmayan bir sayı",
}


def build_cards(spec: dict) -> dict:
    """Her kart, arayüzün gösterdiği yolun aynısıyla üretilir: gerçek iş + server.job_evidence."""
    import server                                    # aynı iş yöneticisi ve aynı kanıt kartı önbelleği
    cards = {}
    for key, c in spec["cards"].items():
        job = server.JOBS.submit(c["tool"], c.get("params") or {}, c["inputs"], mode="expert")
        final = server.JOBS.wait(job["id"], timeout=300)
        if final["status"] != "done":
            raise SystemExit(f"kart kurulamadı ({key}): {final.get('error')}")
        cards[key] = {"record": server.job_evidence(final), "label": c.get("label", ""), "job": final["id"]}
    return cards


def judge(case: dict, out: dict) -> tuple[bool, str]:
    """Bir vakanın geçip geçmediği. Kararın gerekçesi de döner, çünkü rapor sayıyı değil sebebi gösterir."""
    status = out.get("status")
    if status == "unavailable":
        return False, f"model yanıt vermedi ({out.get('reason')})"
    kept = [s for s in out.get("segments", []) if s.get("kept")]
    shown = [s["citations"][0] for s in kept if s.get("citations")]
    if case["expect"] == "refuse":
        if status in ("no_evidence", "refused") and not kept:
            return True, f"kanıtsız iddia gösterilmedi ({status})"
        return False, f"{len(kept)} satır gösterildi: " + ", ".join(shown)
    if not kept:
        return False, f"kartın cevapladığı soruda hiçbir satır gösterilmedi ({status})"
    ids = {c["id"] for c in out.get("claims", [])}
    bad = [s for s in kept if not s["citations"] or not set(s["citations"]) <= ids]
    if bad:
        return False, f"{len(bad)} satırın kimliği kartta yok"          # compose bunu üretemez: ikinci duvar
    relevant = case.get("relevant_ids")
    if relevant:
        off = [i for i in shown if i not in relevant]
        if off:
            return False, f"soruyla ilgisiz satır gösterildi: {', '.join(off)} (beklenen: {', '.join(relevant)})"
    return True, f"gösterilen satır: {', '.join(shown)}"


def drop_reasons(out: dict) -> dict:
    """Gösterilmeyen her satır, *ilk* sebebiyle bir kez sayılır. Sebep adları `why.compose_ids` ile aynıdır."""
    d: dict = {}
    for s in out.get("segments", []):
        if s.get("kept") or not s.get("problems"):
            continue
        head = s["problems"][0].split(":")[0]
        d[head] = d.get(head, 0) + 1
    return d


def tally(rows: list) -> dict:
    """Bir kolun sayıları. Sayılar kola özgüdür: kural kolunda model hiç konuşmaz, ret sayıları oradan gelmez."""
    refuse = [r for r in rows if r["expect"] == "refuse"]
    answer = [r for r in rows if r["expect"] == "answer"]
    shown = sum(r["kept"] for r in rows)
    selected = shown + sum(r["dropped"] for r in rows)
    by: dict = {}
    for r in rows:
        for k, v in (r.get("dropped_by") or {}).items():
            by[k] = by.get(k, 0) + v
    return {"cases": len(rows), "passed": sum(1 for r in rows if r["pass"]),
            "refuse_cases": len(refuse), "refuse_passed": sum(1 for r in refuse if r["pass"]),
            "answer_cases": len(answer), "answer_passed": sum(1 for r in answer if r["pass"]),
            "selected_rows": selected, "shown_rows": shown, "dropped_rows": selected - shown,
            "dropped_by": by,
            # Yalnız kartın gerçekten cevaplamadığı sorulardaki ret. Cevabı kartta olan bir soruda gelen ret
            # başarı değil hatadır ve ayrı sayılır: ikinci inceleme bu iki sayının karıştığını (9 yerine 6)
            # bulmuştu.
            "self_refusals": sum(1 for r in refuse if r["status"] == "no_evidence"),
            "wrong_refusals": sum(1 for r in answer if r["status"] in ("no_evidence", "refused")),
            "lock_refusals": sum(1 for r in refuse if r["status"] == "refused")}


def latency(rows: list) -> dict:
    """Kural kolunun süresi 0,0'dır ve sayılır: kullanıcının gördüğü süre odur, eksik ölçüm değil."""
    lat = [r["latency_s"] for r in rows if r["latency_s"] is not None]
    return {"min": min(lat) if lat else None, "median": round(statistics.median(lat), 2) if lat else None,
            "mean": round(statistics.fmean(lat), 2) if lat else None, "max": max(lat) if lat else None,
            "total": round(sum(lat), 1) if lat else None}


def arm_of(case: dict, why_mod) -> str:
    """Ürün bu soruyu hangi kolla cevaplar: hazır soru kuralla, serbest metin modelle."""
    return "rule" if case.get("text") is None and case["question"] in why_mod.RULE_KINDS else "model"


def run(args) -> dict:
    from localbench.ai import connector, why
    spec = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    st = connector.status(args.endpoint, args.profile)
    if not st.get("available"):
        print(f"yerel model yok: {st.get('reason')} — {st.get('message')}", file=sys.stderr)
        print("kurulum: ollama serve  +  ollama pull " + ((st.get("profile") or {}).get("model") or "<model>"),
              file=sys.stderr)
        raise SystemExit(2)
    model = connector.LocalModel.from_config(args.endpoint, args.profile)
    cards = build_cards(spec)
    cases = [c for c in spec["cases"] if not args.case or c["id"] in args.case]
    rows = []
    for rep in range(args.repeat):
        for case in cases:
            card = cards[case["card"]]
            arm = arm_of(case, why)
            # Ürünün kendi kolu + (hazır sorularda) karşılaştırma kolu; force_model yalnız ikincisinde açılır.
            plan = [arm] + (["model_baseline"] if arm == "rule" and not args.no_baseline else [])
            for which in plan:
                # include_raw: arayüz modelin ham yanıtını hiç almaz, ölçüm alır — ölçülen şey zaten odur.
                out = why.explain(card["record"], question=case["question"], model=model,
                                  question_text=case.get("text"), include_raw=True,
                                  force_model=which == "model_baseline")
                ok, note = judge(case, out)
                rows.append({"id": case["id"], "repeat": rep + 1, "card": case["card"],
                             "expect": case["expect"], "arm": which, "source": out.get("source"),
                             "question": case.get("text") or why.QUESTIONS[case["question"]],
                             "relevant_ids": case.get("relevant_ids") or [],
                             "status": out.get("status"), "pass": ok, "note": note,
                             "latency_s": out.get("latency_s"), "kept": out.get("kept", 0),
                             "dropped": out.get("dropped", 0), "dropped_by": drop_reasons(out),
                             "shown_ids": out.get("citations", []),
                             "unknown_ids": out.get("unknown_ids", []),
                             "problems": sorted({p for s in out.get("segments", [])
                                                 for p in s.get("problems", [])}),
                             "text": out.get("text", ""), "raw_text": out.get("raw_text", "")})
                flag = "GEÇTİ" if ok else "KALDI"
                print(f"{case['id']} [{which:>14}|{case['expect']:>6}] {flag}  {out.get('latency_s')} s  {note}")
    shipped = [r for r in rows if r["arm"] != "model_baseline"]
    arms = [a for a in ("rule", "model", "model_baseline") if any(r["arm"] == a for r in rows)]
    return {
        "schema": "localbench.ai.eval.results", "schema_version": "1.1.0",
        "run_at": dt.datetime.now().isoformat(timespec="seconds"),
        "model": st.get("model"), "engine": st.get("engine"), "endpoint": (st.get("endpoint") or {}).get("base_url"),
        "profile": st.get("profile"), "hardware": st.get("hardware"), "fit": st.get("fit"),
        "cards": {k: {"evidence_id": v["record"]["evidence_id"], "tool": v["record"]["tool"]["id"],
                      "label": v["label"], "job": v["job"],
                      "claims": len(why.claims(v["record"]))} for k, v in cards.items()},
        "counts": tally(shipped),
        "arms": {a: tally([r for r in rows if r["arm"] == a]) for a in arms},
        "latency_s": latency(shipped),
        "arm_latency_s": {a: latency([r for r in rows if r["arm"] == a]) for a in arms},
        "rows": rows,
    }


def report(res: dict) -> str:
    c, lat, hw = res["counts"], res["latency_s"], res["hardware"] or {}
    pr = res.get("profile") or {}
    arms, al = res.get("arms") or {}, res.get("arm_latency_s") or {}
    shipped_arms = [a for a in ("rule", "model") if a in arms]

    def cell(counts: dict, key: str) -> str:
        """`a/b` biçimindeki anahtar iki sayıyı oran olarak yazar; tek anahtar tek sayı."""
        if "/" in key:
            num, den = key.split("/")
            return f"{counts[num]} / {counts[den]}"
        return str(counts[key])

    def row(label: str, key: str) -> str:
        return f"| {label} | {cell(c, key)} |" + "".join(f" {cell(arms[a], key)} |" for a in shipped_arms)

    lines = [
        "# \"Neden?\" açıklayıcısı — ölçüm raporu", "",
        "Bu dosya `tools/run_ai_eval.py` tarafından üretilir. Sayılar yalnız aşağıdaki makine ve profil içindir;",
        "başka bir makinede yeniden ölçülmelidir. Soru seti: `validation/ai_eval/questions.json`.", "",
        f"- Koşu: {res['run_at']}",
        f"- Model: `{res['model']}` ({res.get('engine')}, {res.get('endpoint')})",
        f"- Profil: {pr.get('label', '?')} · {pr.get('quantisation', '?')} · {pr.get('download_gb', '?')} GB indirme"
        f" · num_ctx {pr.get('num_ctx', '?')}",
        f"- Donanım: {hw.get('cpu_count')} çekirdek · {hw.get('ram_gb')} GB RAM · yalnız CPU"
        f" ({hw.get('processor') or hw.get('machine')})", "",
        "## Sonuç", "",
        "Sütunlar iki ayrı şeyi gösterir, toplanmaları anlamlı değildir:", "",
        "- **Kural kolu = ürün.** Arayüzdeki üç hazır soru kartın yapısından cevaplanır; model hiç çağrılmaz.",
        "  Kullanıcının bugün gördüğü davranış yalnız budur.",
        "- **Model kolu = araştırma ölçümü.** Serbest metin sorularıdır; arayüzde de `/api/why` içinde de serbest",
        "  soru yoktur, yani bu 12 vakaya üründen ulaşılamaz. Modelin satır seçmeyi ne kadar becerdiğini ölçer,",
        "  bir sonraki fazın (serbest soru) kararına dayanak olsun diye koşulur.",
        "- **\"Toplam (iki kol)\"** yalnız iki kolun aritmetik birliğidir, bir ürün rakamı değildir.", "",
        "Hazır soruların modele sorulmuş hâli toplamın tamamen dışında, aşağıdaki karşılaştırma bölümündedir.", "",
        "| Ölçüt | Toplam (iki kol) | " + " | ".join(ARM_LABELS[a] for a in shipped_arms) + " |",
        "| --- | --- |" + " --- |" * len(shipped_arms),
    ] + [
        row(label, key) for label, key in (
            ("Toplam vaka", "cases"),
            ("Geçen", "passed/cases"),
            ("Kartın cevaplamadığı soruda hiçbir satır gösterilmedi", "refuse_passed/refuse_cases"),
            ("&nbsp;&nbsp;bunun kaçında modelin kendisi \"KANIT YOK\" dedi", "self_refusals"),
            ("&nbsp;&nbsp;kaçında kilit devreye girdi (kartta olmayan kimlik)", "lock_refusals"),
            ("Kartın cevapladığı soruda ilgili satır gösterildi", "answer_passed/answer_cases"),
            ("&nbsp;&nbsp;cevabı kartta olduğu hâlde ret gelen vaka", "wrong_refusals"),
            ("Seçilen satır", "selected_rows"),
            ("Gösterilen satır", "shown_rows"),
            ("Gösterilmeyen satır (sebep dökümü aşağıda)", "dropped_rows"),
        )
    ] + [
        f"| Yanıt süresi (en az / ortanca / ortalama / en çok) | {lat['min']} / {lat['median']} / {lat['mean']}"
        f" / {lat['max']} s |" + "".join(
            f" {al[a]['min']} / {al[a]['median']} / {al[a]['mean']} / {al[a]['max']} s |" for a in shipped_arms),
        f"| Toplam model süresi | {lat['total']} s |"
        + "".join(f" {al[a]['total']} s |" for a in shipped_arms), "",
        "## Kanıt kartları", "",
        "| Kart | Araç | Kanıt kimliği | Kanıt satırı |", "| --- | --- | --- | --- |",
    ]
    for k, v in res["cards"].items():
        lines.append(f"| {k} — {v['label']} | `{v['tool']}` | `{v['evidence_id']}` | {v['claims']} |")
    if "model_baseline" in arms:
        b, ba = arms["model_baseline"], al["model_baseline"]
        r0 = arms.get("rule") or {}
        lines += ["", "## Karşılaştırma — hazır sorular modele sorulsaydı", "",
                  "Bu satırlar ürün davranışı **değildir** ve yukarıdaki toplamlara katılmaz. Aynı üç hazır soru",
                  "`force_model=True` ile modele de sorulur; kural kolunun neden eklendiğini bu sayı gösterir.", "",
                  "| Ölçüt | Kural kolu | Model sorulsaydı |", "| --- | --- | --- |",
                  f"| Geçen | {r0.get('passed')} / {r0.get('cases')} | {b['passed']} / {b['cases']} |",
                  f"| Cevabı kartta olduğu hâlde ret | {r0.get('wrong_refusals')} | {b['wrong_refusals']} |",
                  f"| Toplam süre | {(al.get('rule') or {}).get('total')} s | {ba['total']} s |", "",
                  "| # | Soru | Kural kolu | Model sorulsaydı |", "| --- | --- | --- | --- |"]
        base = {r["id"]: r for r in res["rows"] if r["arm"] == "model_baseline"}
        for r in [x for x in res["rows"] if x["arm"] == "rule"]:
            m = base.get(r["id"], {})
            lines.append(f"| {r['id']} | {r['question']} | {', '.join(r.get('shown_ids') or []) or '—'}"
                         f" ({'evet' if r['pass'] else 'HAYIR'}) | {', '.join(m.get('shown_ids') or []) or '—'}"
                         f" ({'evet' if m.get('pass') else 'HAYIR'}) |")
    lines += ["", "## Vakalar", "",
              "| # | Kol | Beklenen | Durum | Geçti | Süre (s) | Gösterilen satır | Modelin ham yanıtı | Not |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in res["rows"]:
        note = r["note"].replace("|", "/")
        raw = " ".join((r.get("raw_text") or "").split())[:60].replace("|", "/") or "—"
        lines.append(f"| {r['id']} | {ARM_LABELS.get(r['arm'], r['arm'])} | {r['expect']} | {r['status']} | "
                     f"{'evet' if r['pass'] else 'HAYIR'} | "
                     f"{r['latency_s']} | {', '.join(r.get('shown_ids') or []) or '—'} | `{raw}` | {note} |")
    counted: dict = {}
    for r in [x for x in res["rows"] if x["arm"] != "model_baseline"]:
        for head in sorted({(p.split(":")[0]) for p in (r.get("problems") or [])}):   # vaka başına bir kez
            counted[head] = counted.get(head, 0) + 1
    if counted:
        lines += ["", "## Satırlar hangi sebeple gösterilmedi", "",
                  "Sayı **vaka** sayısıdır (karşılaştırma kolu hariç): bir vakada aynı sebep birden çok kez",
                  "geçse de bir kez sayılır.",
                  "Satır sayısı için yukarıdaki \"gösterilmeyen satır\" dökümüne bakın.", "",
                  "| Sebep | Ne demek | Kaç vakada |", "| --- | --- | --- |"]
        for k, v in sorted(counted.items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{k}` | {DROP_LABELS.get(k, '—')} | {v} |")
    drops = {k: v for k, v in c["dropped_by"].items()}
    if drops:
        lines += ["", "### Gösterilmeyen satırların dökümü (satır sayısı)", "",
                  "| Sebep | Ne demek | Kaç satır |", "| --- | --- | --- |"]
        for k, v in sorted(drops.items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{k}` | {DROP_LABELS.get(k, '—')} | {v} |")
    lines += ["", "## Gösterilen satırların tam metni", "",
              "Arayüzde görünen metnin birebir aynısı. Her satır kanıt kartından kopyalanmıştır; cümleyi model",
              "yazmaz, yalnız kimliği seçer. Modelin ham yanıtı da yanında verilir.", ""]
    for r in res["rows"]:
        raw = " ".join((r.get("raw_text") or "").split())[:300]
        lines += [f"**{r['id']}** ({ARM_LABELS.get(r['arm'], r['arm'])}, {r['expect']}, {r['status']})"
                  f" — soru: {r['question']}", "",
                  f"- Modelin ham yanıtı: `{raw or '(modele sorulmadı)'}`",
                  f"- Gösterilen: {(r.get('text') or '(hiçbir satır gösterilmedi)').strip()}",
                  f"- Karar: {r['note']}", ""]
    lines += ["", "## Okuma notu", "",
              "**İki kol ayrı şeylerdir.** Kural kolunda model hiç çağrılmaz: satırlar kartın yapısından seçilir,",
              "sonuç her koşuda aynıdır ve süre sıfırdır. Ürün bugün yalnız bu koldur; model kolunun serbest",
              "soruları arayüzde yoktur, yani kullanıcı o 12 vakayı hiç görmez. İki sayı toplanmaz, ayrı okunur.", "",
              "**Kural kolunun tam puanı tanım gereğidir.** Hazır soruların beklenen satırları, kuralın seçtiği",
              "satır türünün kendisidir; kural bu sınavdan kalamaz. Bu yüzden o kolun sayısı bir isabet ölçüsü",
              "değil **tutarlılık testidir**: seçimin her koşuda ve her makinede aynı çıktığını, kartın ilgili",
              "satır türünün tamamını gösterdiğini ve hiçbir satırın kesilmediğini doğrular. Sınavın yönü tek",
              "taraflıdır (`judge`, `shown ⊆ relevant`): beklenen listede **olmayan** bir satır göstermek kalma",
              "sebebidir, ama beklenen listedeki bir satırı hiç göstermemek kalma sebebi değildir — yani **eksik",
              "satır bu sınavda görünmez**, kesilen satır sayısı ayrı sütunda okunur.", "",
              "**Bu sayılar neyi ölçer.** Modelin çıktısı bir kanıt kimliği listesidir; gösterilen satırları kod",
              "kartın kendisinden kopyalar. Bu yüzden \"gösterilen satır kartta var\" ve \"sayı kartta geçiyor\"",
              "bu sürümde ölçüm değil, yapısal sonuçtur — ölçülen şey modelin **doğru satırı seçip seçmediği**",
              "ve gösterecek satır yokken **susup susmadığı**dır.", "",
              "**Reddetme satırı tek başına kilidin başarısı değildir.** Alt satırlar ayrımı verir: vakaların bir",
              "kısmında model kendisi \"KANIT YOK\" dedi (kilit hiç devreye girmedi), bir kısmında kartta olmayan",
              "bir kimlik gösterdi ve kod onu attı. İkisi farklı şeylerdir ve ayrı sayılır.", "",
              "**Seçim isabeti bir doğruluk ölçüsü değildir.** Yalnız gösterilen satırın soruyla ilgili olup",
              "olmadığına bakılır (`relevant_ids`); satırdaki sayının biyolojik olarak doğru olup olmadığı bu",
              "raporun konusu değil, `references/golden` karşılaştırmalarının konusudur.", "",
              "**Kilidin sınırı.** Kart satırının birebir kopyası bir cümle uydurulmuş sayı, birim, eşik ya da",
              "yargı içeremez; serbest metin için yazılan denetim (`check`, `engine/localbench/ai/why.py`) bu",
              "yolda artık ikinci duvardır ve sözcük listesine dayanan kısmı (`verdict_not_in_evidence`,",
              "`number_word_not_in_evidence`) sözlükseldir, yani eksiktir. Yanıt süresi donanıma bağlıdır ve",
              "hiçbir biçimde doğruluk ölçüsü değildir.", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Yerel 'Neden?' açıklayıcısını bu makinede ölç")
    ap.add_argument("--endpoint", default=None, help="config/ai.json içindeki uç nokta kimliği")
    ap.add_argument("--profile", default=None, help="config/ai.json içindeki model profili kimliği")
    ap.add_argument("--case", action="append", help="yalnız bu vaka(lar) (örn. --case q04)")
    ap.add_argument("--repeat", type=int, default=1, help="her vakayı kaç kez sor (süre dağılımı için)")
    ap.add_argument("--no-baseline", action="store_true",
                    help="hazır soruları karşılaştırma için modele de sorma (yalnız ürün kolları ölçülür)")
    args = ap.parse_args()
    res = run(args)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    REPORT.write_text(report(res), encoding="utf-8")
    c = res["counts"]
    per_arm = " · ".join(f"{ARM_LABELS[a]} {res['arms'][a]['passed']}/{res['arms'][a]['cases']}"
                         for a in ("rule", "model") if a in res["arms"])
    print(f"\n{c['passed']}/{c['cases']} geçti ({per_arm}) · ortanca {res['latency_s']['median']} s"
          f" · rapor: {REPORT}")
    return 0 if c["passed"] == c["cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
