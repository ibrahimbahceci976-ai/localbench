"""The primer Tm panel (applications/web/static/primer.js): pure helpers and the real HTTP job path.

Pinned here:
1. Plain primer text becomes FASTA input for the engine; pasted FASTA is passed through.
2. Summary and pair verdict texts are built only from the engine result.
3. The HTTP path works end to end: example -> native.primer job -> runtime Biopython cross-check -> exports/errors.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

from test_ui import base, get          # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))

PRELUDE = """
  var T = SeqTools;
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function toast(){} function save(){} function render(){}
  function download(){} function exitFocus(){} function renderPlasmid(){}
  function addDoc(){return "d1"} function trMsg(s){return s}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"map",pane:"wb",mode:"guided"};
"""


def run_js(expr, files=("primer.js",), prelude=PRELUDE):
    loads = ";".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
                     for f in ("seqtools.js",) + tuple(files))
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext("var MSG_TR=[];",ctx);
{loads};
vm.runInContext({json.dumps(prelude)},ctx);
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def demo_result(params=None):
    from localbench.native import examples_data, primer
    return primer.TOOL.run(params or {}, {"primers": examples_data.primer_demo_fasta()})


def post(base_url, path, body):
    req = urllib.request.Request(base_url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


# --------------------------------------------------------------- module wiring
def test_primer_module_is_served_and_loaded_between_map_and_app(base):
    s, ct, body = get(base + "/static/primer.js")
    assert s == 200 and "javascript" in ct and "renderPrimer" in body
    _, _, index = get(base + "/")
    assert index.index("/static/plasmid.js") < index.index("/static/orf.js") < index.index("/static/primer.js")
    assert index.index("/static/primer.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body            # no remote resource in the module
    assert not re.search(r"Math\.log|0\.368|1\.987", body)             # no local Tm arithmetic in the panel


def test_map_view_hosts_the_primer_panel_without_requiring_it():
    pm = (STATIC / "plasmid.js").read_text(encoding="utf-8")
    assert 'id="pm-primer"' in pm and 'typeof renderPrimer === "function"' in pm
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert ".pr-in" in css and ".pr-verdict.ok" in css and ".pr-verdict.warn" in css
    pj = (STATIC / "primer.js").read_text(encoding="utf-8")
    assert 'tool: "native.primer"' in pj and 'fetch("/api/jobs"' in pj
    assert 'name="viewport"' in (STATIC / "index.html").read_text(encoding="utf-8")


# --------------------------------------------------------------- pure helpers
@needs_node
def test_plain_text_becomes_fasta_and_pasted_fasta_is_kept():
    out = run_js("this.out={a:prmBuildInput('gatc gatc\\n', 'tttt'), b:prmBuildInput('', 'ACGT'),"
                 "c:prmBuildInput('>fwd x\\nGATC\\n', ''), d:prmBuildInput('  ', '\\n')};")
    assert out["a"] == ">forward_primer\nGATCGATC\n>reverse_primer\nTTTT\n"
    assert out["b"] == ">reverse_primer\nACGT\n"
    assert out["c"] == ">fwd x\nGATC\n"
    assert out["d"] == ""


@needs_node
def test_summary_and_pair_verdict_come_from_the_engine_result():
    res = demo_result()
    out = run_js("var r=" + json.dumps(res) + "; this.out={s:prmSummary(r), v:prmPairVerdict(r.pair),"
                 " ok:prmPairVerdict({within_tm_diff:true,tm_diff_c:0.07,max_tm_diff_c:5}),"
                 " warn:prmPairVerdict({within_tm_diff:false,tm_diff_c:7.2,max_tm_diff_c:5}),"
                 " none:prmPairVerdict(null)};")
    assert out["s"] == "2 primer · 50 mM Na⁺ · 25/25 nM iplik · ΔTm 0,07 °C (sınır 5,00 °C)"
    assert out["v"] == {"cls": "ok", "text": "Tm uyumu sınır içinde: ΔTm 0,07 °C ≤ 5,00 °C"}
    assert out["warn"]["cls"] == "warn" and "aşıyor" in out["warn"]["text"] and "7,20 °C > 5,00 °C" in out["warn"]["text"]
    assert out["none"] is None
    one = demo_result()
    # a one-primer engine result has no pair; the summary must not invent one
    out2 = run_js("var r=" + json.dumps(one) + "; r.pair=null; r.n_primers=1; this.out=prmSummary(r);")
    assert out2 == "1 primer · 50 mM Na⁺ · 25/25 nM iplik"
    sc = run_js("this.out=prmSummary({n_primers:1,conditions:{na_mm:50,dnac1_nm:25,dnac2_nm:25,selfcomp:true},pair:null});")
    assert sc.endswith("· kendine tümleyen düzeltme açık")


@needs_node
def test_number_formatting_and_role_labels_are_turkish_readable():
    out = run_js("this.out={a:prmNum(54.318,2), b:prmNum(50,0), c:prmNum(0.066,2), d:prmNum(7.2,1),"
                 " r:[prmRole('forward'),prmRole('reverse'),prmRole('x')]};")
    assert out == {"a": "54,32", "b": "50", "c": "0,07", "d": "7,2", "r": ["İleri", "Geri", "x"]}


@needs_node
def test_client_sends_the_engine_tool_and_uses_the_api_check():
    pj = (STATIC / "primer.js").read_text(encoding="utf-8")
    assert 'PRMX.res = j.results' in pj and 'PRMX.key = text' in pj
    assert 'j.status !== "done"' in pj and 'PRMX.err' in pj
    assert 'params: {}' in pj                                             # engine defaults, no client-side conditions
    assert "renderPlasmid()" in pj


# --------------------------------------------------------------- real HTTP job + evidence
def test_http_primer_job_values_evidence_exports_and_errors(base):
    import server
    ex = json.loads(get(base + "/api/native/examples")[2])["native.primer"]["pair"]
    assert "Tm farkı 0,07" in ex["label"] and len(ex["inputs"]["primers"].split(">")) == 3
    code, job = post(base, "/api/jobs", {"tool": "native.primer", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    with urllib.request.urlopen(base + f"/api/jobs/{job['id']}") as r:
        p = json.loads(r.read())
    assert p["status"] == "done", p.get("error")
    r = p["results"]
    assert [x["tm_c"] for x in r["primers"]] == [54.32, 54.38]
    assert [x["name"] for x in r["primers"]] == ["ornek_fwd", "ornek_rev"]
    assert r["pair"]["tm_diff_c"] == 0.07 and r["pair"]["within_tm_diff"] is True
    assert r["conditions"]["na_mm"] == 50.0 and r["conditions"]["dnac2_nm"] == 25.0
    ev = p["evidence"]
    assert ev["verification"]["status"] == "cross-checked"
    checks = ev["verification"]["checks"]
    assert [c["name"] for c in checks] == ["tm_c", "tm_c", "pair_tm_diff_c"]
    assert all(c["executed"] and c["agree"] for c in checks)
    lim = " ".join(ev["limitations"])
    assert "Mg2+" in lim and "hairpins" in lim and "monovalent Na+" in lim
    csv = get(base + f"/api/jobs/{job['id']}/export/csv")[2]
    assert csv.splitlines()[1].startswith("primer,role,name,sequence,length_nt,gc_percent,tm_c,delta_h_kcal,delta_s_cal")
    assert csv.splitlines()[2].startswith("primer1,forward,ornek_fwd,GATCGATCGATGCATGCAGC,20,55.0,54.32,-162.0")
    exported = json.loads(get(base + f"/api/jobs/{job['id']}/export/json")[2])
    assert exported["tool"] == "native.primer" and "Allawi" in exported["engine"]
    assert exported["results"]["primers"][0]["tm_c"] == 54.32 and exported["results"]["pair"]["tm_diff_c"] == 0.07
    # tighter pair limit through the real API
    code, job2 = post(base, "/api/jobs", {"tool": "native.primer", "inputs": ex["inputs"],
                                          "params": {"max_tm_diff_c": 0.01}})
    assert code == 201
    server.JOBS.wait(job2["id"])
    with urllib.request.urlopen(base + f"/api/jobs/{job2['id']}") as r:
        p2 = json.loads(r.read())
    assert p2["status"] == "done" and p2["results"]["pair"]["within_tm_diff"] is False
    assert any("exceeds the 0.01" in w for w in p2["warnings"])
    # typed client errors
    for params, field in (({"na_mm": 0}, "na_mm"), ({"na_mm": 1001}, "na_mm"),
                          ({"dnac1_nm": 25.0, "dnac2_nm": 50.0}, "dnac2_nm"), ({"max_tm_diff_c": -1}, "max_tm_diff_c")):
        code, err = post(base, "/api/jobs", {"tool": "native.primer", "inputs": ex["inputs"], "params": params})
        assert code == 400 and err["code"] == "invalid_parameter" and err["field"] == field, params
    for text in (">a\nACGT\n>b\nACGT\n>c\nACGT\n", ">a\nACGN\n", "A"):
        code, err = post(base, "/api/jobs", {"tool": "native.primer", "inputs": {"primers": text}, "params": {}})
        assert code == 400 and err["code"] == "invalid_input" and err["field"] == "primers", text


# ---------------------------------------------------------------- privacy: a primer never reaches storage
def run_js_store(expr, seed=None):
    """Like run_js, but seeds localStorage and hands back what the panel left in it."""
    loads = ";".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
                     for f in ("seqtools.js", "primer.js"))
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={json.dumps(seed or {})};
const web=s=>({{getItem:k=>k in s?s[k]:null,setItem:(k,v)=>{{s[k]=String(v)}},removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext("var MSG_TR=[];",ctx);
{loads};
vm.runInContext({json.dumps(PRELUDE)},ctx);
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify({{out:ctx.out,store}}));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


SECRET_FWD = "GATTACAGATTACAGGGCCC"
SECRET_REV = "CCCGGGTGTAATCTGTAATC"


@needs_node
def test_a_typed_primer_is_never_written_to_lasting_storage():
    """README's privacy rule, checked against what the panel actually writes rather than against its intent."""
    res = run_js_store(f"""
      var out={{}};
      PRM.fwd={json.dumps(SECRET_FWD)}; PRM.rev={json.dumps(SECRET_REV)};
      prmSave();
      out.key=localStorage.getItem("localbench-primer-v1");
      out.fwd=PRM.fwd;
      globalThis.out=out;
    """)
    assert res["out"]["fwd"] == SECRET_FWD          # the panel still works for this visit
    assert res["out"]["key"] is None                # but nothing was persisted
    assert SECRET_FWD not in json.dumps(res["store"])
    assert SECRET_REV not in json.dumps(res["store"])
    assert res["store"] == {}


@needs_node
def test_a_primer_left_by_an_older_build_is_removed_from_storage_on_load():
    """An older build stored fwd/rev. Loading the panel must delete that record, not just ignore it."""
    res = run_js_store(
        'var out={}; out.key=localStorage.getItem("localbench-primer-v1"); out.fwd=PRM.fwd; globalThis.out=out;',
        seed={"localbench-primer-v1": json.dumps({"fwd": SECRET_FWD, "rev": SECRET_REV})},
    )
    assert res["out"]["key"] is None                # purged at load, with no user action
    assert res["out"]["fwd"] == ""                  # and not read back into memory either
    assert SECRET_FWD not in json.dumps(res["store"])
    assert res["store"] == {}
