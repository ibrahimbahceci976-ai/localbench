"""Self-contained HTML run report built from one stored job record and its evidence record.

Standard library only. The report never recomputes a scientific value: engine values come from the evidence
record's ``results``, and the two-engine tolerance table comes from ``verification.checks`` exactly as the job
recorded them. It is a pure function of (job, payload, evidence, inputs_text), contains no scripts, styles or
resources from the network, and escapes every dynamic string.
"""
from __future__ import annotations

import html
import json

E = html.escape
MAX_INPUT_CHARS = 20_000
MAX_JSON_CHARS = 200_000
MAX_RAW_CHARS = 50_000

STATUS = {
    "cross-checked": ("ok", "Bağımsız ikinci motorla doğrulandı (cross-checked)"),
    "disagreement": ("bad", "İkinci motorla uyuşmazlık (disagreement)"),
    "reference-only": ("warn", "Yalnız referans motor (reference-only)"),
    "not-run": ("muted", "Doğrulama çalışmadı (not-run)"),
}
STATUS_NOTE = {
    "cross-checked": "Bağımsız ikinci motor aynı girdi üzerinde bu süreçte çalıştı ve tüm yürütülen denetimler "
                     "belirtilen tolerans içinde uyuştu.",
    "disagreement": "Bağımsız ikinci motor çalıştı ancak en az bir denetim belirtilen toleransın dışında kaldı; "
                    "sonuç doğrulanmış sayılmaz.",
    "reference-only": "Referans motor çalıştı; bu sonuç için bağımsız ikinci bir motor aynı süreçte çalışmadı.",
    "not-run": "Bu iş için hiçbir doğrulama çalışmadı; sonuç yalnız kayıt olarak durur.",
}


def _value(v) -> str:
    """Display a stored value; nothing is rounded or reformatted beyond JSON for containers."""
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return str(v)


def _json(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False)


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… ({len(text)} karakterden ilk {limit} gösteriliyor)"


def _table(head: list[str], rows: list[list[str]], cls: str = "") -> str:
    th = "".join(f"<th>{h}</th>" for h in head)          # headers are static Turkish labels, escaped below
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


def _check_rows(checks: list[dict]) -> str:
    out = []
    for c in checks:
        name = E(str(c.get("name", "")))
        subj = E(str(c.get("subject", "") or "—"))
        executed = bool(c.get("executed"))
        if executed:
            ref = E(str(c.get("reference", "") or "—"))
            ag = bool(c.get("agree"))
            badge = '<span class="badge ok">uyuştu</span>' if ag else '<span class="badge bad">ayrıldı</span>'
            out.append(
                f'<tr data-executed="true" data-agree="{"true" if ag else "false"}"><td><code>{name}</code></td><td>{subj}</td>'
                f'<td class="num">{E(_value(c.get("engine_value")))}</td>'
                f'<td class="num">{E(_value(c.get("reference_value")))}<div class="small muted">{ref}</div></td>'
                f'<td>{E(_value(c.get("tolerance")))}</td><td class="num">{E(_value(c.get("difference")))}</td>'
                f'<td>{badge}</td></tr>')
        else:
            why = E(str(c.get("reason", "çalışmadı") or "çalışmadı"))
            out.append(
                f'<tr data-executed="false"><td><code>{name}</code></td><td>{subj}</td><td class="num">—</td>'
                f'<td class="num">—<div class="small muted">{E(_value(c.get("reference")))}</div></td>'
                f'<td>—</td><td class="num">—</td><td><span class="badge warn">çalışmadı</span>'
                f'<div class="small muted">{why}</div></td></tr>')
    return "".join(out)


CSS = """
:root{color-scheme:light}
*{box-sizing:border-box}
body{font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;margin:0;color:#1b2230;background:#f6f8f9}
main{max-width:1080px;margin:0 auto;padding:28px 22px 48px}
header.top{border-bottom:3px solid #233A40;margin-bottom:18px;padding-bottom:12px}
header.top .eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#4d6468;font-weight:700}
h1{font-size:26px;margin:4px 0 6px;line-height:1.2}
h2{font-size:17px;margin:26px 0 8px;padding-bottom:4px;border-bottom:1px solid #d8dfe1}
h3{font-size:14px;margin:14px 0 4px}
p{margin:6px 0}
.sub{color:#4b5b60}
.small{font-size:11.5px;line-height:1.35}
.muted{color:#66777c}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(158px,1fr));gap:10px;margin:14px 0}
.card{border:1px solid #d8dfe1;border-radius:8px;padding:10px 12px;background:#fff}
.card .k{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#5d7176;font-weight:700}
.card .v{font-size:14px;font-weight:600;overflow-wrap:anywhere;margin-top:2px}
.card .v.mono,code,pre{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:700;border:1px solid transparent;white-space:nowrap}
.badge.ok{background:#e7f4e7;color:#1f4f22;border-color:#9fcca3}
.badge.bad{background:#fbe9e7;color:#7a1e14;border-color:#e3a59d}
.badge.warn{background:#fff3dc;color:#634300;border-color:#e3c27e}
.badge.muted{background:#eceff0;color:#3e4d52;border-color:#cfd7d9}
.card .v .badge{white-space:normal;line-height:1.35}
.statusbox{border-radius:8px;padding:10px 12px;margin:10px 0;border:1px solid transparent}
.statusbox.ok{background:#eef7ee;border-color:#b7d9b7}
.statusbox.bad{background:#fdeeec;border-color:#eab8b0}
.statusbox.warn{background:#fff6e5;border-color:#e8c98a}
.statusbox.muted{background:#f0f3f4;border-color:#d4dcde}
table{border-collapse:collapse;width:100%;margin:8px 0;background:#fff;font-size:13px}
th,td{border:1px solid #d8dfe1;padding:6px 8px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{background:#eef2f3;font-size:12px}
td.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
table.checks{table-layout:fixed}
table.checks th{white-space:normal;overflow-wrap:break-word}
table.checks td:nth-child(2){overflow-wrap:anywhere}
code{font-size:12px;background:#f1f4f5;padding:1px 4px;border-radius:4px}
pre{background:#f1f4f5;border:1px solid #dce3e5;border-radius:6px;padding:10px;font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0}
details{margin:8px 0}
summary{cursor:pointer;font-weight:600;color:#234a54}
ul{margin:4px 0 8px;padding-left:22px}
li{margin:3px 0}
footer{margin-top:30px;border-top:1px solid #cfd7d9;padding-top:10px;font-size:12px;color:#56676c}
@media print{body{background:#fff}main{max-width:none;padding:0}details{break-inside:avoid}table{font-size:11px}a{color:inherit;text-decoration:none}}
"""


def build(job: dict, payload: dict | None, evidence: dict, inputs_text: dict | None = None) -> str:
    """Build the complete standalone HTML report for one job."""
    payload = payload or {}
    evidence = evidence or {}
    cfg = payload.get("config") or job.get("config") or {}
    ev_tool = evidence.get("tool") or {}
    ver = evidence.get("verification") or {}
    checks = list(ver.get("checks") or [])
    executed = [c for c in checks if c.get("executed")]
    agreed = [c for c in executed if c.get("agree")]
    disagreed = [c for c in executed if not c.get("agree")]
    status = ver.get("status") or "not-run"
    cls, label = STATUS.get(status, ("muted", str(status)))
    note = STATUS_NOTE.get(status, "Doğrulama durumu kayıtta tanınmayan bir değer taşıyor.")
    tool_id = str(ev_tool.get("id") or job.get("tool") or "")
    tool_name = tool_id.split(".", 1)[1] if "." in tool_id else tool_id
    engine = str(payload.get("engine") or ev_tool.get("engine") or job.get("backend") or "")
    ev_id = str(evidence.get("evidence_id") or "")
    cfg_hash = str(cfg.get("config_hash") or (evidence.get("provenance") or {}).get("config_hash") or "")
    created = str(job.get("created") or "")
    finished = str(job.get("finished") or "")
    runtime = job.get("runtime_s")
    runtime_s = f"{float(runtime):.3f} s" if isinstance(runtime, (int, float)) else (str(runtime) if runtime else "—")
    mode = str(job.get("mode") or "")
    inputs = evidence.get("input") or {}
    params = evidence.get("parameters") or {}
    results = list(evidence.get("results") or [])
    warnings = list(evidence.get("warnings") or [])
    limitations = list(evidence.get("limitations") or [])
    unknowns = list(evidence.get("unknowns") or [])
    sources = list((evidence.get("provenance") or {}).get("sources") or [])
    release = ver.get("release_validation") or {}

    parts: list[str] = []
    parts.append(
        "<header class=\"top\"><div class=\"eyebrow\">LocalBench · Koşu Raporu</div>"
        f"<h1>{E(tool_name or tool_id)} — {E(tool_id)}</h1>"
        f"<p class=\"sub\">{E(engine)}</p>"
        f"<p class=\"sub\">İş <code>{E(str(job.get('id') or ''))}</code> · mod {E(mode or '—')} · "
        f"başlangıç {E(created or '—')} · bitiş {E(finished or '—')} · süre {E(runtime_s)}</p></header>")

    # ---- summary
    parts.append("<h2>Özet</h2><div class=\"cards\">")
    parts.append(f"<div class=\"card\"><div class=\"k\">Araç</div><div class=\"v\">{E(tool_id)}</div>"
                 f"<div class=\"small muted\">sürüm {E(str(ev_tool.get('version') or cfg.get('version') or '—'))}</div></div>")
    parts.append(f"<div class=\"card\"><div class=\"k\">Doğrulama durumu</div><div class=\"v\">"
                 f"<span class=\"badge {cls}\">{E(label)}</span></div></div>")
    parts.append(f"<div class=\"card\"><div class=\"k\">İki motor denetimi</div><div class=\"v\">"
                 f"{len(agreed)}/{len(executed)} uyuştu</div><div class=\"small muted\">"
                 f"{len(checks)} kayıtlı denetim · {len(checks) - len(executed)} çalışmadı</div></div>")
    parts.append(f"<div class=\"card\"><div class=\"k\">Yapılandırma özeti</div><div class=\"v mono\">"
                 f"{E(cfg_hash or '—')}</div><div class=\"small muted\">config_hash</div></div>")
    parts.append(f"<div class=\"card\"><div class=\"k\">Kanıt kimliği</div><div class=\"v mono\">"
                 f"{E(ev_id or '—')}</div><div class=\"small muted\">localbench.evidence</div></div>")
    parts.append(f"<div class=\"card\"><div class=\"k\">Uyarı / sınır</div><div class=\"v\">{len(warnings)} uyarı</div>"
                 f"<div class=\"small muted\">{len(limitations)} bilinen sınır · {len(unknowns)} bilinmeyen</div></div>")
    parts.append("</div>")
    parts.append(f"<div class=\"statusbox {cls}\"><strong>{E(label)}</strong> — {E(note)}</div>")
    if job.get("status") in ("failed", "cancelled"):
        err = job.get("error") or (job.get("error_detail") or {}).get("message") or job.get("status")
        parts.append(f"<h3>İş durumu</h3><p><span class=\"badge bad\">{E(str(job.get('status')))}</span> "
                     f"{E(str(err))}</p>")

    # ---- inputs & parameters
    parts.append("<h2>Girdi ve parametreler</h2>")
    if inputs:
        rows = []
        for name, meta in sorted(inputs.items()):
            meta = meta if isinstance(meta, dict) else {}
            rows.append([f"<code>{E(str(name))}</code>", E(_value(meta.get("bytes"))),
                         f"<code>{E(_value(meta.get('sha256')))}</code>"])
        parts.append(_table(["Girdi", "Bayt", "SHA-256"], rows, "inputs"))
    else:
        parts.append("<p class=\"muted\">Kanıt kaydında girdi özeti yok.</p>")
    parts.append("<h3>Parametreler</h3>")
    parts.append(f"<pre>{E(_short(_json(params), MAX_INPUT_CHARS))}</pre>")
    if cfg.get("params") and cfg.get("params") != params:
        parts.append("<details><summary>İş yapılandırması (tam)</summary>"
                     f"<pre>{E(_short(_json(cfg), MAX_JSON_CHARS))}</pre></details>")
    if inputs_text:
        parts.append("<h3>Girdi metinleri</h3>")
        for name, text in sorted(inputs_text.items()):
            text = str(text)
            parts.append(f"<details><summary>{E(name)} <span class=\"small muted\">({len(text)} karakter)</span>"
                         f"</summary><pre>{E(_short(text, MAX_INPUT_CHARS))}</pre></details>")

    # ---- results
    parts.append("<h2>Sonuçlar</h2>")
    if results:
        rows = [[f"<code>{E(str(r.get('name', '')))}</code>", E(str(r.get("subject", "") or "—")),
                 f"<strong>{E(_value(r.get('value')))}</strong>", E(str(r.get("unit") or ""))]
                for r in results]
        parts.append(_table(["Değer", "Konu", "Sonuç", "Birim"], rows, "results"))
    else:
        parts.append("<p class=\"muted\">Kanıt kaydında bilimsel sonuç değeri yok (iş tamamlanmamış olabilir).</p>")
    if warnings:
        parts.append("<h3>Uyarılar</h3><ul class=\"warnings\">" + "".join(f"<li>{E(str(w))}</li>" for w in warnings) + "</ul>")
    if payload.get("results") is not None and results:
        parts.append("<details><summary>Tam sonuç (JSON)</summary>"
                     f"<pre>{E(_short(_json(payload.get('results')), MAX_JSON_CHARS))}</pre></details>")

    # ---- two engines
    parts.append("<h2>İki motor karşılaştırması — tolerans tablosu</h2>")
    parts.append("<p class=\"sub\">Motor değerleri LocalBench sonucudur; referans değerleri bağımsız ikinci motorun "
                 "<strong>aynı girdi ve koşullarla</strong> hesapladığı değerlerdir. Tolerans, fark ve karar iş "
                 "tamamlanırken kanıt kaydına yazılmıştır; bu raporda yeniden hesaplanmaz.</p>")
    parts.append(f"<p><span class=\"badge {cls}\">{E(label)}</span> "
                 f"<span class=\"small muted\">{len(executed)} denetim çalıştı · {len(agreed)} uyuştu · "
                 f"{len(disagreed)} ayrıldı · {len(checks) - len(executed)} çalışmadı</span></p>")
    if checks:
        parts.append("<table class=\"checks\"><colgroup><col style=\"width:11%\"><col style=\"width:18%\">"
                     "<col style=\"width:9%\"><col style=\"width:31%\"><col style=\"width:12%\">"
                     "<col style=\"width:8%\"><col style=\"width:11%\"></colgroup>"
                     "<thead><tr><th>Denetim</th><th>Konu</th><th>Motor değeri</th>"
                     "<th>Referans değeri (ikinci motor)</th><th>Tolerans</th><th>Fark</th><th>Sonuç</th></tr></thead><tbody>"
                     + _check_rows(checks) + "</tbody></table>")
    else:
        parts.append("<p class=\"muted\">Bu iş için bağımsız ikinci motor çalışmadı; karşılaştırılacak denetim kaydı yok.</p>")
    if release:
        parts.append(f"<p class=\"small muted\">Sürüm doğrulaması (bu koşuya dahil değil, yalnız bağlam): "
                     f"{E(str(release.get('suite') or '—'))} — {E(str(release.get('description') or ''))} "
                     f"({E(str(release.get('applies_to') or ''))}).</p>")

    # ---- limits, unknowns, sources
    parts.append("<h2>Sınırlar</h2>")
    parts.append("<ul class=\"limitations\">" + "".join(f"<li>{E(str(x))}</li>" for x in limitations) + "</ul>"
                 if limitations else "<p class=\"muted\">Kanıt kaydında sınır notu yok.</p>")
    if unknowns:
        parts.append("<h2>Bilinmeyenler</h2><ul class=\"unknowns\">" + "".join(f"<li>{E(str(x))}</li>" for x in unknowns) + "</ul>")
    parts.append("<h2>Kaynaklar</h2>")
    parts.append("<ul class=\"sources\">" + "".join(f"<li>{E(str(x))}</li>" for x in sources) + "</ul>"
                 if sources else "<p class=\"muted\">Kanıt kaydında kaynak listesi yok.</p>")
    raw = payload.get("raw_outputs") or {}
    if raw:
        parts.append("<h2>Ham çıktılar</h2>")
        for name, text in sorted(raw.items()):
            text = str(text)
            parts.append(f"<details><summary>{E(name)} <span class=\"small muted\">({len(text)} karakter)</span>"
                         f"</summary><pre>{E(_short(text, MAX_RAW_CHARS))}</pre></details>")

    parts.append("<footer>Bu rapor LocalBench sunucusunda saklanan iş kaydı ve <code>localbench.evidence</code> kanıt "
                 "kaydından üretildi. Hesaplamalar raporda yinelenmez; motor değerleri ile bağımsız referans "
                 "değerleri kanıt kaydından okunur. Rapor tek dosyadır; harici betik, stil veya ağ isteği "
                 "içermez.</footer>")
    return ("<!doctype html><html lang=\"tr\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>LocalBench Koşu Raporu — {E(tool_id)}</title><style>{CSS}</style></head>"
            f"<body><main>{''.join(parts)}</main></body></html>\n")
