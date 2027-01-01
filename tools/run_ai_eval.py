"""Yerel "Neden?" açıklayıcısının ölçümü: kanıtsız iddia reddi, atıf doğruluğu ve yanıt süresi.

    .venv\\Scripts\\python.exe tools/run_ai_eval.py [--endpoint ollama] [--profile <id>] [--case q04] [--repeat 1]

Ne yapar: validation/ai_eval/questions.json içindeki soru setini, bu makinede çalışan yerel modele sorar ve
sonucu validation/ai_eval/REPORT.md + results.json dosyalarına yazar. Kanıt kartları çalışma anında gerçek
araçlarla (native.primer, native.primerqc) yeniden üretilir; sette saklı bir sonuç yoktur.

Modelin çıktısı bir kanıt kimliği listesidir; gösterilen satırları kod kartın kendisinden yazar. Bu yüzden
ölçülen şey *seçim*tir: model doğru satırı mı gösteriyor, gösterecek satır yokken susuyor mu.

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
            # include_raw: arayüz modelin ham yanıtını hiç almaz, ölçüm alır — ölçülen şey zaten odur.
            out = why.explain(card["record"], question=case["question"], model=model,
                              question_text=case.get("text"), include_raw=True)
            ok, note = judge(case, out)
            rows.append({"id": case["id"], "repeat": rep + 1, "card": case["card"], "expect": case["expect"],
                         "question": case.get("text") or why.QUESTIONS[case["question"]],
                         "relevant_ids": case.get("relevant_ids") or [],
                         "status": out.get("status"), "pass": ok, "note": note,
                         "latency_s": out.get("latency_s"), "kept": out.get("kept", 0),
                         "dropped": out.get("dropped", 0), "shown_ids": out.get("citations", []),
                         "unknown_ids": out.get("unknown_ids", []),
                         "problems": sorted({p for s in out.get("segments", []) for p in s.get("problems", [])}),
                         "text": out.get("text", ""), "raw_text": out.get("raw_text", "")})
            flag = "GEÇTİ" if ok else "KALDI"
            print(f"{case['id']} [{case['expect']:>6}] {flag}  {out.get('latency_s')} s  {note}")
    lat = [r["latency_s"] for r in rows if r["latency_s"]]
    kept_total = sum(r["kept"] for r in rows)
    sent_total = kept_total + sum(r["dropped"] for r in rows)
    refuse, answer = [r for r in rows if r["expect"] == "refuse"], [r for r in rows if r["expect"] == "answer"]
    return {
        "schema": "localbench.ai.eval.results", "schema_version": "1.0.0",
        "run_at": dt.datetime.now().isoformat(timespec="seconds"),
        "model": st.get("model"), "engine": st.get("engine"), "endpoint": (st.get("endpoint") or {}).get("base_url"),
        "profile": st.get("profile"), "hardware": st.get("hardware"), "fit": st.get("fit"),
        "cards": {k: {"evidence_id": v["record"]["evidence_id"], "tool": v["record"]["tool"]["id"],
                      "label": v["label"], "job": v["job"],
                      "claims": len(why.claims(v["record"]))} for k, v in cards.items()},
        "counts": {"cases": len(rows), "passed": sum(1 for r in rows if r["pass"]),
                   "refuse_cases": len(refuse), "refuse_passed": sum(1 for r in refuse if r["pass"]),
                   "answer_cases": len(answer), "answer_passed": sum(1 for r in answer if r["pass"]),
                   "selected_rows": sent_total, "shown_rows": kept_total,
                   "refused_rows": sent_total - kept_total,
                   "self_refusals": sum(1 for r in rows if r["status"] == "no_evidence"),
                   "lock_refusals": sum(1 for r in rows if r["status"] == "refused")},
        "latency_s": {"min": min(lat) if lat else None, "median": round(statistics.median(lat), 2) if lat else None,
                      "mean": round(statistics.fmean(lat), 2) if lat else None, "max": max(lat) if lat else None,
                      "total": round(sum(lat), 1) if lat else None},
        "rows": rows,
    }


def report(res: dict) -> str:
    c, lat, hw = res["counts"], res["latency_s"], res["hardware"] or {}
    pr = res.get("profile") or {}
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
        f"| Ölçüt | Sonuç |", "| --- | --- |",
        f"| Toplam vaka | {c['cases']} |",
        f"| Geçen | {c['passed']} / {c['cases']} |",
        f"| Kartın cevaplamadığı soruda hiçbir satır gösterilmedi | {c['refuse_passed']} / {c['refuse_cases']} |",
        f"| &nbsp;&nbsp;bunun kaçında modelin kendisi \"KANIT YOK\" dedi | {c['self_refusals']} |",
        f"| &nbsp;&nbsp;kaçında kilit devreye girdi (kartta olmayan kimlik) | {c['lock_refusals']} |",
        f"| Kartın cevapladığı soruda ilgili satır gösterildi | {c['answer_passed']} / {c['answer_cases']} |",
        f"| Modelin seçtiği satır | {c['selected_rows']} |",
        f"| Karttan olduğu için gösterilen | {c['shown_rows']} |",
        f"| Kartta bulunmadığı için gösterilmeyen | {c['refused_rows']} |",
        f"| Yanıt süresi (en az / ortanca / ortalama / en çok) | {lat['min']} / {lat['median']} / {lat['mean']}"
        f" / {lat['max']} s |",
        f"| Toplam model süresi | {lat['total']} s |", "",
        "## Kanıt kartları", "",
        "| Kart | Araç | Kanıt kimliği | Kanıt satırı |", "| --- | --- | --- | --- |",
    ]
    for k, v in res["cards"].items():
        lines.append(f"| {k} — {v['label']} | `{v['tool']}` | `{v['evidence_id']}` | {v['claims']} |")
    lines += ["", "## Vakalar", "",
              "| # | Beklenen | Durum | Geçti | Süre (s) | Gösterilen satır | Modelin ham yanıtı | Not |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in res["rows"]:
        note = r["note"].replace("|", "/")
        raw = " ".join((r.get("raw_text") or "").split())[:60].replace("|", "/") or "—"
        lines.append(f"| {r['id']} | {r['expect']} | {r['status']} | {'evet' if r['pass'] else 'HAYIR'} | "
                     f"{r['latency_s']} | {', '.join(r.get('shown_ids') or []) or '—'} | `{raw}` | {note} |")
    counted: dict = {}
    for r in res["rows"]:
        for head in sorted({(p.split(":")[0]) for p in (r.get("problems") or [])}):   # vaka başına bir kez
            counted[head] = counted.get(head, 0) + 1
    if counted:
        lines += ["", "## Satırlar hangi sebeple gösterilmedi", "",
                  "Sayı **vaka** sayısıdır: bir vakada aynı sebep birden çok kez geçse de bir kez sayılır.", "",
                  "| Sebep | Kaç vakada |", "| --- | --- |"]
        for k, v in sorted(counted.items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{k}` | {v} |")
    lines += ["", "## Gösterilen satırların tam metni", "",
              "Arayüzde görünen metnin birebir aynısı. Her satır kanıt kartından kopyalanmıştır; cümleyi model",
              "yazmaz, yalnız kimliği seçer. Modelin ham yanıtı da yanında verilir.", ""]
    for r in res["rows"]:
        raw = " ".join((r.get("raw_text") or "").split())[:300]
        lines += [f"**{r['id']}** ({r['expect']}, {r['status']}) — soru: {r['question']}", "",
                  f"- Modelin ham yanıtı: `{raw or '(boş)'}`",
                  f"- Gösterilen: {(r.get('text') or '(hiçbir satır gösterilmedi)').strip()}",
                  f"- Karar: {r['note']}", ""]
    lines += ["", "## Okuma notu", "",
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
    args = ap.parse_args()
    res = run(args)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    REPORT.write_text(report(res), encoding="utf-8")
    c = res["counts"]
    print(f"\n{c['passed']}/{c['cases']} geçti · ortanca {res['latency_s']['median']} s · rapor: {REPORT}")
    return 0 if c["passed"] == c["cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
