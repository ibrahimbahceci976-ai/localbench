"""Faz 2.8: tek tık HTML koşu raporu (engine/localbench/report.py + /api/jobs/<id>/report) ve Karşılaştır sekmesi.

The report is built only from the stored job record and its evidence record; the compare view shows the same
evidence (two engines on the same input, tolerance table). Nothing here recomputes scientific values.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

from test_ui import base, get          # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT))

from localbench import evidence, report  # noqa: E402


# --------------------------------------------------------------- pure builder: escaping, table, honesty
def fake_records():
    job = {"id": "job-x1", "tool": "native.demo", "mode": "expert", "status": "done", "created": "2026-12-23T01:00:00",
           "finished": "2026-12-23T01:00:01", "runtime_s": 0.12, "backend": "python:localbench.native.demo",
           "config": {"config_hash": "cfg-123", "version": "1.0.0", "params": {"x": 1}}}
    payload = {"tool": "native.demo", "engine": "LocalBench native demo 1.0.0 (test)",
               "config": job["config"], "results": {"score": 1.5, "n": 2},
               "raw_outputs": {"out.txt": "<script>alert(1)</script>"}}
    ev = evidence.make(
        tool={"id": "native.demo", "version": "1.0.0", "engine": "LocalBench native demo 1.0.0 (test)"},
        inputs={"sequence": {"sha256": "a" * 64, "bytes": 12}},
        parameters={"x": 1},
        results=[{"name": "score", "value": 1.5, "unit": "score", "subject": "<b>subject</b>"}],
        warnings=["<img src=x onerror=alert(1)>"],
        limitations=["limit <one> & more"],
        unknowns=["unknown <one>"],
        verification={"status": "disagreement", "checks": [
            {"name": "score", "subject": "pair", "executed": True, "agree": False,
             "reference": "Biopython <1.85>", "reference_value": 1.25, "engine_value": 1.5,
             "tolerance": "absolute 0.05", "difference": 0.25},
            {"name": "score2", "subject": "second", "executed": True, "agree": True,
             "reference": "Biopython <1.85>", "reference_value": 2.0, "engine_value": 2.0,
             "tolerance": "exact", "difference": 0.0},
        ], "release_validation": {"suite": "references/golden/x", "description": "golden <d>", "applies_to": "build"}},
        provenance={"config_hash": "cfg-123", "sources": ["Source <A>", "Source B"]})
    return job, payload, ev


def test_report_builds_complete_escaped_self_contained_html():
    job, payload, ev = fake_records()
    page = report.build(job, payload, ev, {"input.fasta": ">x\n<script>alert(2)</script>\n"})
    assert page.startswith("<!doctype html>") and page.rstrip().endswith("</html>")
    assert "<script" not in page and "<img" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page and "&lt;script&gt;alert(2)&lt;/script&gt;" in page
    assert "&lt;img src=x onerror=alert(1)&gt;" in page and "&lt;b&gt;subject&lt;/b&gt;" in page
    assert "http://" not in page and "https://" not in page                         # no remote resource
    for text in ("LocalBench Koşu Raporu", "native.demo", "job-x1", "cfg-123", ev["evidence_id"],
                 "İkinci motorla uyuşmazlık (disagreement)", "1/2 uyuştu", "2 kayıtlı denetim · 0 çalışmadı",
                 "Motor değeri", "Referans değeri", "Biopython &lt;1.85&gt;", "absolute 0.05", "0.25",
                 "ayrıldı", "uyuştu", "score2",
                 "Sürüm doğrulaması (bu koşuya dahil değil", "references/golden/x",
                 "limit &lt;one&gt; &amp; more", "unknown &lt;one&gt;", "Source &lt;A&gt;", "Source B"):
        assert text in page, text
    assert page.count('data-executed="true"') == 2 and page.count('data-agree="false"') == 1
    assert page.count('data-agree="true"') == 1 and 'data-executed="false"' not in page
    assert 'class="checks"' in page and "score" in page and "1.5" in page and "1.25" in page
    assert report.build(job, payload, ev, {"input.fasta": ">x\n<script>alert(2)</script>\n"}) == page


def test_report_without_checks_and_failed_job_are_honest():
    job, payload, ev = fake_records()
    ev["verification"] = {"status": "reference-only", "checks": []}
    page = report.build(job, payload, ev, {})
    assert "Yalnız referans motor (reference-only)" in page
    assert "Bu iş için bağımsız ikinci motor çalışmadı" in page
    assert 'class="checks"' not in page and "uyuştu</span></td>" not in page
    # a not-executed check (e.g. oracle missing) is shown as "çalışmadı" with its reason and never as agreement
    ev2 = dict(ev, verification={"status": "not-run", "checks": [
        {"name": "tm_c", "subject": "primer1", "executed": False, "agree": None, "reason": "Biopython not installed"}]})
    page_not = report.build(job, {}, ev2, {})
    assert "Doğrulama çalışmadı (not-run)" in page_not and 'data-executed="false"' in page_not
    assert "çalışmadı" in page_not and "Biopython not installed" in page_not and "uyuştu</span></td>" not in page_not
    failed = dict(job, status="failed", error="<boom> & fail", runtime_s=None)
    page2 = report.build(failed, {}, {"tool": {"id": "native.demo", "version": "1.0.0", "engine": "x"},
                                      "verification": {"status": "not-run", "checks": []},
                                      "results": [], "limitations": [], "warnings": [], "input": {},
                                      "parameters": {}, "provenance": {}, "evidence_id": "ev-failed"})
    assert "Doğrulama çalışmadı (not-run)" in page2 and "&lt;boom&gt; &amp; fail" in page2
    assert "Kanıt kaydında bilimsel sonuç değeri yok" in page2
    assert "<script" not in page2


def test_report_truncates_long_inputs_and_raw_outputs():
    job, payload, ev = fake_records()
    payload["raw_outputs"] = {"big.txt": "X" * (report.MAX_RAW_CHARS + 50)}
    ev["verification"] = {"status": "reference-only", "checks": []}
    page = report.build(job, payload, ev, {"big.fasta": "A" * (report.MAX_INPUT_CHARS + 50)})
    assert "karakterden ilk" in page and "gösteriliyor" in page
    assert ("X" * (report.MAX_RAW_CHARS + 1)) not in page
    assert ("A" * (report.MAX_INPUT_CHARS + 1)) not in page


# --------------------------------------------------------------- HTTP: report endpoint
def post(base_url, path, body):
    req = urllib.request.Request(base_url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def run_primer_job(base_url):
    import server
    ex = json.loads(get(base_url + "/api/native/examples")[2])["native.primer"]["pair"]
    code, job = post(base_url, "/api/jobs", {"tool": "native.primer", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    with urllib.request.urlopen(base_url + f"/api/jobs/{job['id']}") as r:
        return json.loads(r.read())


def test_http_run_report_for_primer_job_headers_and_content(base):
    p = run_primer_job(base)
    url = base + f"/api/jobs/{p['id']}/report"
    with urllib.request.urlopen(url) as r:
        assert r.status == 200 and r.headers.get("Content-Type").startswith("text/html")
        assert r.headers.get("Content-Disposition").startswith("inline; filename=") and "_report.html" in r.headers["Content-Disposition"]
        body = r.read().decode("utf-8")
    ev = p["evidence"]
    assert ev["verification"]["status"] == "cross-checked"
    for text in ("LocalBench Koşu Raporu", "native.primer", p["id"], ev["evidence_id"],
                 "Bağımsız ikinci motorla doğrulandı (cross-checked)", "3/3 uyuştu", "0 ayrıldı",
                 "54.32", "54.318", "0.0019", "tm_c", "pair_tm_diff_c", "uyuştu",
                 "Biopython 1.85 MeltingTemp.Tm_NN", "absolute 0.05 °C", "ornek_fwd", "ornek_rev",
                 "GATCGATCGATGCATGCAGC", "Allawi HT", "monovalent Na+ only", "hairpins"):
        assert text in body, text
    assert "<script" not in body and "http://" not in body and "https://" not in body
    assert body.count('data-agree="true"') == 3 and body.count('data-executed="true"') == 3
    with urllib.request.urlopen(url + "?download=1") as r:
        assert r.headers.get("Content-Disposition").startswith("attachment; filename=")
    # deterministic for the same stored job/evidence
    assert get(url)[2] == body
    # the old deterministic export is unchanged in shape and does not become the run report
    old = get(base + f"/api/jobs/{p['id']}/export/html")[2]
    assert "Parsed results" in old and "İki motor karşılaştırması" not in old
    # unknown job -> 404
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + "/api/jobs/yok-boyle-is/report")
    assert e.value.code == 404


def test_http_run_report_for_job_with_no_second_engine(base):
    import server
    ex = json.loads(get(base + "/api/native/examples")[2])["native.restriction"]["plasmid"]
    code, job = post(base, "/api/jobs", {"tool": "native.restriction", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    with urllib.request.urlopen(base + f"/api/jobs/{job['id']}") as r:
        p = json.loads(r.read())
    assert p["evidence"]["verification"]["status"] == "reference-only"
    page = get(base + f"/api/jobs/{job['id']}/report")[2]
    assert "Yalnız referans motor (reference-only)" in page
    assert "Bu iş için bağımsız ikinci motor çalışmadı" in page
    assert 'class="checks"' not in page
    assert "Recognition sites and cut offsets are catalogue facts" in page
    assert "<script" not in page


# --------------------------------------------------------------- compare view: module wiring + pure helpers + real evidence
CMP_PRELUDE = """
const el={innerHTML:""};
function $(s){return s==="#compare"?el:null}
function $$(){return []}
function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;")}
function trMsg(s){return s}
var S={view:"compare",mode:"guided"};
"""


def run_js(expr):
    js = f"""
const vm=require('vm'),fs=require('fs');
const ctx={{console,setTimeout,clearTimeout}};
ctx.globalThis=ctx; vm.createContext(ctx);
vm.runInContext({json.dumps(CMP_PRELUDE)},ctx);
vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / "compare.js"))},'utf8'),ctx);
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def test_compare_module_served_loaded_and_wired_without_remote_or_science(base):
    s, ct, body = get(base + "/static/compare.js")
    assert s == 200 and "javascript" in ct and "renderCompare" in body
    _, _, index = get(base + "/")
    assert index.index("/static/primer.js") < index.index("/static/compare.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body
    for needle in ('tool: "native.primer"', 'tool: "native.orf"', 'tool: "native.superpose"', "/report?download=1"):
        assert needle in body, needle
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "compare"' in app and 'data-nav="compare"' in app and "renderCompare" in app
    assert "Koşu raporu" in app and "/report" in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert ".cmp-page" in css and ".cmp-tbl" in css and ".cmp-page .badge.ok" in css


@needs_node
def test_compare_pure_helpers_format_status_rows_and_summary():
    expr = """
    this.out = {
      fmt: [cmpFmt(54.32), cmpFmt(0.0019), cmpFmt(0), cmpFmt(null), cmpFmt(true), cmpFmt("x")],
      ok: cmpStatus("cross-checked"), bad: cmpStatus("disagreement"), ref: cmpStatus("reference-only"),
      none: cmpStatus("not-run"), unknown: cmpStatus("weird"),
      label: cmpJobLabel({id:"j1", tool:"native.primer", status:"done"}),
      agree: cmpCheckRow({name:"tm_c", subject:"p1", executed:true, agree:true, engine_value:54.32,
        reference_value:54.318, reference:"Biopython", tolerance:"absolute 0.05 °C", difference:0.0019}),
      dis: cmpCheckRow({name:"tm_c", subject:"p1", executed:true, agree:false, engine_value:55.0,
        reference_value:54.318, reference:"Biopython", tolerance:"absolute 0.05 °C", difference:0.682}),
      skip: cmpCheckRow({name:"tm_c", executed:false, agree:null, reason:"Biopython not installed"})
    };"""
    out = run_js(expr)
    assert out["fmt"] == ["54,32", "0,0019", "0", "—", "true", "x"]
    assert out["ok"]["cls"] == "ok" and "cross-checked" in out["ok"]["label"]
    assert out["bad"]["cls"] == "bad" and "disagreement" in out["bad"]["label"]
    assert out["ref"]["cls"] == "warn" and out["none"]["cls"] == "muted"
    assert out["unknown"]["cls"] == "muted" and out["unknown"]["label"] == "weird"
    assert out["label"] == "native.primer · tamamlandı · j1"
    a = out["agree"]
    assert (a["engine"], a["reference_value"], a["difference"], a["tolerance"], a["verdict"], a["cls"]) == \
        ("54,32", "54,318", "0,0019", "absolute 0.05 °C", "uyuştu", "ok")
    assert a["executed"] is True and a["agree"] is True
    d = out["dis"]
    assert (d["verdict"], d["cls"], d["agree"]) == ("ayrıldı", "bad", False)
    k = out["skip"]
    assert (k["executed"], k["agree"], k["verdict"], k["cls"], k["reason"]) == (False, None, "çalışmadı", "warn", "Biopython not installed")
    assert k["subject"] == "—" and k["engine"] == "—"
    summ = run_js("this.out = cmpSummary({evidence_id:'ev-1', verification:{status:'disagreement', checks:["
                  "{name:'a',executed:true,agree:true,engine_value:1,reference_value:1},"
                  "{name:'b',executed:true,agree:false,engine_value:2,reference_value:3},"
                  "{name:'c',executed:false,reason:'no oracle'}]}});")
    assert (summ["status"], summ["total"], summ["executed"], summ["agreed"], summ["disagreed"], summ["not_run"]) == \
        ("disagreement", 3, 2, 1, 1, 1)
    assert [r["verdict"] for r in summ["rows"]] == ["uyuştu", "ayrıldı", "çalışmadı"]
    assert summ["evidence_id"] == "ev-1"
    empty = run_js("this.out = cmpSummary({verification:{status:'reference-only', checks:[]}});")
    assert (empty["total"], empty["executed"], empty["agreed"], empty["rows"]) == (0, 0, 0, [])
    assert empty["label"].startswith("Yalnız referans motor")


@needs_node
def test_compare_render_shows_tolerance_table_report_link_and_escapes():
    expr = """
    CMP.jobs = [{id:"job-<1>", tool:"native.primer", status:"done"}];
    CMP.selected = "job-<1>";
    CMP.job = {id:"job-<1>", tool:"native.primer", mode:"expert", status:"done", runtime_s:0.2, created:"2026-12-23",
      evidence:{evidence_id:"ev-abc", verification:{status:"disagreement", checks:[
        {name:"tm_c", subject:"<img src=x onerror=alert(1)>", executed:true, agree:false, engine_value:55.0,
         reference_value:54.318, reference:"Biopython <1.85>", tolerance:"absolute 0.05 °C", difference:0.682},
        {name:"other", executed:false, reason:"no oracle"}]},
        input:{primers:{bytes:42, sha256:"b".repeat(64)}}, parameters:{na_mm:50}, limitations:["limit <x>"],
        unknowns:[], provenance:{}}};
    CMP.loading = false; CMP.err = null; CMP.busy = null;
    renderCompare();
    this.out = el.innerHTML;"""
    html = run_js(expr)
    assert "Karşılaştır" in html and "Hızlı karşılaştırmalı örnek" in html
    assert "Koşu raporu (HTML)" in html and "/api/jobs/job-%3C1%3E/report" in html
    assert 'data-nav' not in html
    for text in ("İkinci motorla uyuşmazlık (disagreement)", "55", "54,318", "0,682", "absolute 0.05 °C",
                 "ayrıldı", "çalışmadı", "no oracle", "ev-abc", "Aynı girdi ve koşullar", "limit &lt;x&gt;"):
        assert text in html, text
    assert "<img" not in html and "&lt;img src=x" in html and "Biopython &lt;1.85&gt;" in html
    assert html.count('data-executed="true"') == 1 and html.count('data-executed="false"') == 1
    assert 'href="/api/jobs/job-%3C1%3E/report"' in html or "job-%3C1%3E" in html


@needs_node
def test_compare_view_uses_real_evidence_from_primer_job(base):
    p = run_primer_job(base)
    summ = run_js("this.out = cmpSummary(" + json.dumps(p["evidence"]) + ");")
    assert (summ["status"], summ["cls"], summ["total"], summ["executed"], summ["agreed"], summ["disagreed"]) == \
        ("cross-checked", "ok", 3, 3, 3, 0)
    rows = summ["rows"]
    assert [r["name"] for r in rows] == ["tm_c", "tm_c", "pair_tm_diff_c"]
    assert rows[0]["engine"] == "54,32" and rows[0]["reference_value"] == "54,318" and rows[0]["verdict"] == "uyuştu"
    assert rows[2]["engine"] == "0,07" and rows[2]["reference_value"] == "0,066" and rows[2]["tolerance"] == "absolute 0.02 °C"
    assert all("Biopython 1.85" in r["reference"] for r in rows)
    assert summ["evidence_id"] == p["evidence"]["evidence_id"]
    assert "monovalent Na+" in " ".join(p["evidence"]["limitations"])


def test_compare_quick_examples_point_to_real_native_examples(base):
    ex = json.loads(get(base + "/api/native/examples")[2])
    js = (STATIC / "compare.js").read_text(encoding="utf-8")
    pairs = re.findall(r'\{ tool: "([^"]+)", key: "([^"]+)"', js)
    assert pairs == [("native.primer", "pair"), ("native.orf", "demo"), ("native.superpose", "dimer")]
    for tool, key in pairs:
        assert key in ex[tool] and ex[tool][key]["inputs"] and ex[tool][key]["label"]
