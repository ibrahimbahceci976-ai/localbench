"""The ORF panel and the DNA -> protein bench bridge (applications/web/static/orf.js).

Pinned here:
1. The bridge hands the bench a new protein document whose sequence is exactly the engine's ORF protein,
   with the source DNA document id as its parent; the DNA document itself is not edited.
2. The panel never computes an ORF itself: the listed rows are the engine result, truncated for display only.
3. The HTTP path works end to end: example -> job -> evidence cross-checked by Biopython -> CSV/JSON export.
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
  function download(){} function exitFocus(){}
  function addDoc(){return "d1"} function trMsg(s){return s}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"map",pane:"wb",mode:"guided"};
"""


def run_js(expr, files=("orf.js",), prelude=PRELUDE):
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


def demo_result(min_aa=30, code="1"):
    from localbench.native import examples_data, orf
    return orf.TOOL.run({"min_aa": min_aa, "genetic_code": code}, {"sequence": examples_data.orf_demo_fasta()})


def post(base, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


# --------------------------------------------------------------- module wiring
def test_orf_module_is_served_and_loaded_between_map_and_app(base):
    s, ct, body = get(base + "/static/orf.js")
    assert s == 200 and "javascript" in ct and "renderOrf" in body
    _, _, index = get(base + "/")
    assert index.index("/static/plasmid.js") < index.index("/static/digest.js") < index.index("/static/orf.js")
    assert index.index("/static/orf.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body            # no remote resource in the module


def test_map_view_hosts_the_orf_panel_without_requiring_it():
    pm = (STATIC / "plasmid.js").read_text(encoding="utf-8")
    assert 'id="pm-orf"' in pm and 'typeof renderOrf === "function"' in pm
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert ".orf-seq" in css and ".orf-tabwrap" in css
    of = (STATIC / "orf.js").read_text(encoding="utf-8")
    assert "tool: \"native.orf\"" in of                                  # jobs go to the engine, not a local scan
    assert "addDoc(" in of


# --------------------------------------------------------------- pure helpers
@needs_node
def test_summary_and_rows_come_from_the_engine_result():
    res = demo_result()
    out = run_js("this.out={s:orfSummary(" + json.dumps(res) + "),v:orfVisible(" + json.dumps(res) + ",false)};")
    assert out["s"].startswith("1 ORF · 285 nt · en uzun 94 aa (+1 çerçevesi, 1–285 nt)")
    assert [o["id"] for o in out["v"]] == ["orf1"]
    assert out["v"][0] == res["orfs"][0]
    empty = run_js("this.out=orfSummary({length:100,min_aa:30,genetic_code:'1',n_orfs:0,longest:null,orfs:[]});")
    assert empty == "0 ORF · 100 nt · en az 30 aa · genetik kod 1"


@needs_node
def test_row_list_is_capped_for_display_and_show_all_returns_every_row():
    fake = {"orfs": [{"id": f"orf{i}", "length_aa": i, "protein": "M" * 10, "frame": "+1", "start": i, "end": i + 30}
                     for i in range(30)]}
    out = run_js("this.out={a:orfVisible(" + json.dumps(fake) + ",false).length,"
                 "b:orfVisible(" + json.dumps(fake) + ",true).length};")
    assert out == {"a": 25, "b": 30}


@needs_node
def test_bridge_document_is_a_new_protein_with_the_orf_protein_and_dna_parent():
    res = demo_result()
    d = {"id": "d-dna", "ver": 1, "name": "DEMO_ORF yapay test dizisi", "type": "dna", "seq": "A" * 285}
    o = res["orfs"][0]
    out = run_js("this.out=orfDoc(" + json.dumps(d) + "," + json.dumps(o) + ");")
    assert out["type"] == "protein" and out["parent"] == "d-dna"
    assert out["seq"] == o["protein"] and len(out["seq"]) == 94 and out["seq"].startswith("MASKGEEL")
    assert "*" not in out["seq"]
    assert out["name"] == "DEMO_ORF_yapay_test_dizisi-orf1-p1-1-285"
    assert "+1 çerçevesi 1–285 nt" in out["desc"] and "94 aa" in out["desc"] and "ATG→TAA" in out["desc"]
    assert out["source"] == "orf:d-dna:orf1:+1:1-285" and out["demo"] is False


@needs_node
def test_fasta_export_wraps_the_protein_at_sixty_residues():
    res = demo_result()
    o = res["orfs"][0]
    out = run_js("this.out=orfFasta({id:'d1',name:'p'}, " + json.dumps(o) + ");")
    lines = out.strip().split("\n")
    assert lines[0].startswith(">p-orf1-p1-1-285 +1:1-285 ATG->TAA 94 aa")
    assert all(len(x) <= 60 for x in lines[1:]) and len(lines[1]) == 60 and len(lines[2]) == 34
    assert "".join(lines[1:]) == o["protein"]


@needs_node
def test_send_bridge_adds_the_protein_document_and_switches_to_the_bench():
    res = demo_result()
    d = {"id": "d-dna", "ver": 1, "name": "p", "type": "dna", "seq": "A" * 285}
    o = res["orfs"][0]
    expr = ("var cap=null; addDoc=function(s){cap=s; return 'd-new';};"
            f"var pid=orfSend({json.dumps(d)},{json.dumps(o)});"
            "this.out={pid:pid,cap:cap,active:S.active,view:S.view,pane:S.pane,dnaStillThere:true};")
    out = run_js(expr)
    assert out["pid"] == "d-new" and out["active"] == "d-new"
    assert out["view"] == "workbench" and out["pane"] == "wb"
    assert out["cap"]["type"] == "protein" and out["cap"]["seq"] == o["protein"] and out["cap"]["parent"] == "d-dna"


# --------------------------------------------------------------- real HTTP job + evidence
def test_http_orf_job_evidence_export_and_errors(base):
    import server
    ex = get(base + "/api/native/examples")[2]
    ex = json.loads(ex)["native.orf"]["demo"]
    code, job = post(base, "/api/jobs", {"tool": "native.orf", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    with urllib.request.urlopen(base + f"/api/jobs/{job['id']}") as r:
        p = json.loads(r.read())
    assert p["status"] == "done", p.get("error")
    r = p["results"]
    assert (r["length"], r["n_orfs"], r["genetic_code"]) == (285, 1, "1")
    o = r["orfs"][0]
    assert (o["id"], o["frame"], o["start"], o["end"], o["length_aa"]) == ("orf1", "+1", 1, 285, 94)
    assert o["protein"].startswith("MASKGEELFTGVVPILVELDGDVNGHKFSV")
    ev = p["evidence"]
    assert ev["verification"]["status"] == "cross-checked"            # Biopython re-translated the ORF
    checks = ev["verification"]["checks"]
    assert len(checks) == 1 and checks[0]["executed"] and checks[0]["agree"]
    assert any("linear" in x for x in ev["limitations"])
    csv = get(base + f"/api/jobs/{job['id']}/export/csv")[2]
    assert csv.splitlines()[1].startswith("orf,frame,start,end,length_nt,length_aa,start_codon,stop_codon,protein")
    assert csv.splitlines()[2].startswith("orf1,+1,1,285,285,94,ATG,TAA,MASKGEEL")
    for params, field in (({"min_aa": 0}, "min_aa"), ({"min_aa": "abc"}, "min_aa"),
                          ({"genetic_code": "9"}, "genetic_code")):
        code, err = post(base, "/api/jobs", {"tool": "native.orf", "inputs": ex["inputs"], "params": params})
        assert code == 400 and err["code"] == "invalid_parameter" and err["field"] == field, params
    code, err = post(base, "/api/jobs", {"tool": "native.orf", "inputs": {"sequence": "ATG?GCT"}, "params": {}})
    assert code == 400 and err["code"] == "invalid_input" and err["field"] == "sequence"
