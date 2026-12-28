"""The restriction-ligation cloning planner panel (applications/web/static/cloning.js).

What is pinned here:

1. Who computes the science. The panel never cuts a sequence and never decides which ends anneal: every
   fragment, product, junction, regenerated site and risk it shows is read out of a native.ligation job.
   The helpers are therefore fed a *real* engine result (the same synthetic example the UI offers) and
   checked against it, so the screen and the engine cannot drift apart.

2. The client-side guards agree with the engine: the same enzyme catalogue and the same 20-enzyme ceiling
   as the digest panel, through digest.js's dgParseEnzymes.

3. The wiring: the module is served, loaded in the right order, reachable from the navigation, and the
   example the "Sentetik örneği yükle" button reads really exists in the API.

The pure helpers run in node; the HTTP checks use the real server fixture from test_ui.py.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

from test_ui import base, get          # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))

PRELUDE = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function toast(){} function save(){} function render(){}
  function download(){} function addDoc(){return "d1"} function trMsg(s){return s}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"cloning",pane:"wb",mode:"guided"};
"""


def run_js(expr, files=("plasmid.js", "digest.js", "cloning.js"), prelude=PRELUDE):
    """Load static modules in node (page stubbed out) and return whatever `expr` puts in out."""
    loads = ";".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
                     for f in ("seqtools.js",) + tuple(files))
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout,fetch:()=>Promise.resolve({{ok:true,json:()=>({{}})}})}};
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

EXAMPLE_PARAMS = {"enzymes": "EcoRI,HindIII", "vector_circular": True, "insert_circular": False,
                  "dephosphorylated": True, "allow_blunt": False}


def demo_result(params=None, **inputs):
    """The engine result the panel is built to display (the synthetic directional example)."""
    from localbench.native import examples_data, ligation
    data = {"vector": examples_data.cloning_vector_sequence(), "insert": examples_data.insert_sequence()}
    data.update(inputs)
    return ligation.TOOL.run(dict(params or EXAMPLE_PARAMS), data)


# --------------------------------------------------------------- module wiring
def test_cloning_module_is_served_and_loaded_before_the_router(base):
    s, ct, body = get(base + "/static/cloning.js")
    assert s == 200 and "javascript" in ct and "function renderCloning" in body
    _, _, index = get(base + "/")
    assert index.index("/static/primer.js") < index.index("/static/cloning.js")
    assert index.index("/static/cloning.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body            # no remote resource in the module


def test_the_panel_asks_the_engine_and_computes_no_biology_of_its_own():
    js = (STATIC / "cloning.js").read_text(encoding="utf-8")
    assert 'tool: "native.ligation"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/enzymes" in js and "/api/native/examples" in js
    # no sequence surgery in the browser: no complement table, no reverse(), no site search
    assert not re.search(r"revcomp|complement|\.reverse\(|new RegExp", js)
    # the junction window is split on the separator the engine put there, nothing more
    assert 'indexOf("|")' in js


def test_the_view_is_routed_and_reachable_from_the_navigation():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "cloning"' in app and 'typeof renderCloning === "function"' in app
    assert 'data-nav="cloning"' in app and 'where === "cloning"' in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".cl-in", ".cl-switches", ".cl-prod", ".cl-j", ".cl-win", ".cl-risks"):
        assert cls in css, cls


def test_the_structure_view_no_longer_lists_the_dna_tools_in_its_tab_bar():
    """nativetools.js can only draw superpose/conservation; the DNA tools have panels of their own."""
    nt = (STATIC / "nativetools.js").read_text(encoding="utf-8")
    assert "NT_VIEW_TOOLS" in nt and "NT_VIEW_TOOLS.includes(t.id)" in nt


@needs_node
def test_the_tab_bar_filter_keeps_exactly_the_tools_that_view_can_render():
    out = run_js("this.out={view:NT_VIEW_TOOLS, kept:[{id:'native.superpose'},{id:'native.conservation'},"
                 "{id:'native.ligation'},{id:'native.restriction'}].filter(t=>NT_VIEW_TOOLS.includes(t.id))"
                 ".map(t=>t.id)};",
                 files=("nativetools.js",))
    assert sorted(out["view"]) == ["native.conservation", "native.superpose"]
    assert sorted(out["kept"]) == ["native.conservation", "native.superpose"]


# --------------------------------------------------------------- pure helpers
@needs_node
def test_plain_dna_becomes_fasta_and_pasted_fasta_is_kept():
    out = run_js("this.out={a:clFasta('gatc gatc\\n','vektor'), b:clFasta('>pUC x\\nGATC\\n','vektor'),"
                 "c:clFasta('  ','vektor'), d:clFasta(null,'vektor'),"
                 "n1:clName('>pUC19 plasmid\\nGATC','vektor'), n2:clName('GATC','vektor'), n3:clName('','insert')};")
    assert out["a"] == ">vektor\nGATCGATC\n"
    assert out["b"] == ">pUC x\nGATC\n"
    assert out["c"] == "" and out["d"] == ""
    assert out["n1"] == "pUC19" and out["n2"] == "vektor" and out["n3"] == "insert"


@needs_node
def test_the_run_button_needs_both_sequences_and_an_enzyme():
    out = run_js("var ok={vector:'GATC',insert:'ACGT',enzymes:'EcoRI'};"
                 "this.out={ok:clReady(ok), noVec:clReady({vector:'',insert:'ACGT',enzymes:'EcoRI'}),"
                 "noIns:clReady({vector:'GATC',insert:'  ',enzymes:'EcoRI'}),"
                 "noEnz:clReady({vector:'GATC',insert:'ACGT',enzymes:' '})};")
    assert out["ok"] is True
    assert out["noVec"] is False and out["noIns"] is False and out["noEnz"] is False


@needs_node
def test_the_summary_line_repeats_what_the_engine_reported():
    res = demo_result()
    out = run_js("var r=" + json.dumps(res) + "; this.out={s:clSummary(r), empty:clSummary(null)};")
    s = out["s"]
    assert out["empty"] == ""
    assert f"{res['n_products']} dairesel ürün" in s
    assert f"önerilen {res['recommended']}" in s
    best = next(p for p in res["products"] if p["id"] == res["recommended"])
    assert f"{best['length']} bp" in s
    assert f"vektör {res['vector']['length']} bp (dairesel, {res['vector']['n_cuts']} kesim)" in s
    assert f"insert {res['insert']['length']} bp ({res['insert']['n_cuts']} kesim)" in s
    assert "enzimler EcoRI + HindIII" in s
    assert "vektör fosfatazlanmış" in s and "kör uç açık" not in s


@needs_node
def test_orientation_text_follows_the_engine_flags():
    out = run_js("this.out={plus:clOrient({orientation:'+',directional:true}),"
                 "minus:clOrient({orientation:'-',directional:false}), none:clOrient(null)};")
    assert out["plus"] == "düz (+) · yönlü"
    assert out["minus"] == "ters (−) · iki yönde de olur"
    assert out["none"] == ""


@needs_node
def test_the_junction_window_is_only_split_on_the_separator():
    out = run_js("this.out={a:clWindowParts({window:'GTACAGCCTATG|AATTCCTGCACT',regenerates:['EcoRI']}),"
                 "b:clWindowParts({window:'ACGT'}), c:clWindowParts(null)};")
    assert out["a"] == {"left": "GTACAGCCTATG", "right": "AATTCCTGCACT", "regenerates": ["EcoRI"]}
    assert out["b"] == {"left": "ACGT", "right": "", "regenerates": []}
    assert out["c"] == {"left": "", "right": "", "regenerates": []}


@needs_node
def test_product_rows_carry_the_engine_numbers_and_name_the_two_junctions():
    res = demo_result()
    out = run_js("var r=" + json.dumps(res) + "; this.out=clProductRows(r);")
    assert len(out) == res["n_products"] == len(res["products"])
    for row, p in zip(out, res["products"]):
        assert row["id"] == p["id"] and row["length"] == p["length"]
        assert row["backbone"] == f"{p['backbone']} ({p['backbone_bp']} bp)"
        assert row["insert"] == f"{p['insert']} ({p['insert_bp']} bp)"
        assert row["recommended"] == (p["id"] == res["recommended"])
        assert row["blunt"] is False
        assert [j["side"] for j in row["junctions"]] == ["vektör → insert", "insert → vektör"]
        for jr, je in zip(row["junctions"], p["junctions"]):
            assert jr["overhang"] == je["overhang_seq"]
            assert jr["enzymes"] == je["upstream_enzyme"] + " / " + je["downstream_enzyme"]
            assert jr["parts"]["regenerates"] == je["regenerates"]
            assert jr["parts"]["left"] + "|" + jr["parts"]["right"] == je["window"]
    assert run_js("this.out=clProductRows(null);") == []


@needs_node
def test_a_blunt_end_is_shown_as_a_blunt_end_not_as_an_empty_overhang():
    out = run_js("this.out=clProductRows({products:[{id:'P1',length:10,backbone:'V1',backbone_bp:5,"
                 "insert:'I1',insert_bp:5,orientation:'+',directional:false,blunt:true,"
                 "junctions:[{side:'vector -> insert',upstream_enzyme:'SmaI',downstream_enzyme:'SmaI',"
                 "overhang_seq:'',window:'AAAA|TTTT',regenerates:['SmaI']}]}]});")
    assert out[0]["blunt"] is True and out[0]["junctions"][0]["overhang"] == "kör uç"


@needs_node
def test_risk_lines_translate_the_engine_kinds_and_say_whether_they_are_live():
    active = demo_result()["risks"]
    suppressed = demo_result(dict(EXAMPLE_PARAMS, enzymes="EcoRI"))["risks"]
    assert [r["kind"] for r in active] == ["vector reassembly", "vector reassembly"]
    assert [r["kind"] for r in suppressed] == ["vector religation"]
    out = run_js("this.out={a:clRiskText(" + json.dumps(active[0]) + "),"
                 "s:clRiskText({kind:'vector religation',active:false,suppressed_by:'fosfataz'}),"
                 "off:clRiskText({kind:'non-directional',active:false,suppressed_by:null}),"
                 "unknown:clRiskText({kind:'brand new risk',active:true}), none:clRiskText(null)};")
    assert out["a"] == "Kesilip çıkan vektör parçasının geri girmesi — etkin"
    assert out["s"] == "Vektörün kendi üzerine kapanması (boş vektör zemini) — bastırılmış: fosfataz"
    assert out["off"] == "Yönsüz klonlama: insert iki yönde de girer — etkin değil"
    assert out["unknown"] == "brand new risk — etkin"          # an unknown kind is shown, not swallowed
    assert out["none"] == ""


# --------------------------------------------------------------- guards agree with the engine
@needs_node
def test_the_enzyme_box_uses_the_shared_catalogue_parser_and_the_same_ceiling():
    out = run_js("CLX.enzymes={enzymes:[{name:'EcoRI'},{name:'HindIII'},{name:'BamHI'}],max_per_digest:20};"
                 "CL.enzymes='ecori, hindiii, EcoRI, NoSuchI';"
                 "var a=clEnzymeCheck();"
                 "CL.enzymes=Array.from({length:21},(_,i)=>'EcoRI'+i).join(',');CLX.enzymes=null;"
                 "var b=clEnzymeCheck();"
                 "this.out={a:a, b:b, cap:CL_MAX_ENZYMES, shared:typeof dgParseEnzymes==='function'};")
    assert out["shared"] is True
    assert out["a"]["names"] == ["EcoRI", "HindIII"] and out["a"]["unknown"] == ["NoSuchI"]
    assert out["a"]["tooMany"] is False
    assert out["b"]["tooMany"] is True
    assert out["cap"] == 20


def test_the_panel_ceiling_is_the_engine_ceiling():
    from localbench.native import restriction
    js = (STATIC / "cloning.js").read_text(encoding="utf-8")
    assert f"CL_MAX_ENZYMES = {restriction.MAX_ENZYMES};" in js


def test_the_panel_lists_at_least_the_limits_the_engine_declares():
    from localbench import evidence
    engine = evidence.NATIVE_LIMITATIONS["native.ligation"]
    js = (STATIC / "cloning.js").read_text(encoding="utf-8")
    listed = js.split("const CL_LIMITS = [", 1)[1].split("\n];", 1)[0]
    assert listed.count('"') >= 2 * len(engine)                     # one Turkish bullet per engine bullet
    for word in ("Gibson", "Golden Gate", "Metilasyon", "pydna", "Kör uç", "transformasyon"):
        assert word in listed, word


# --------------------------------------------------------------- the example the button loads
def test_the_example_the_button_loads_exists_with_the_fields_the_panel_reads(base):
    s, _, body = get(base + "/api/native/examples")
    assert s == 200
    ex = json.loads(body)["native.ligation"]["directional"]
    assert set(ex["inputs"]) == {"vector", "insert"}
    assert ex["inputs"]["vector"].startswith(">") and ex["inputs"]["insert"].startswith(">")
    for key in ("enzymes", "vector_circular", "insert_circular", "dephosphorylated", "allow_blunt"):
        assert key in ex["params"], key
    assert ex["params"]["enzymes"] == "EcoRI,HindIII"


# --------------------------------------------------------------- PR #6 audit: privacy & export links
@needs_node
def test_cloning_panel_never_persists_pasted_sequences_to_local_storage():
    out = run_js(
        r"CL.vector='>v\nGAATTCAAAAAA'; CL.insert='>i\nGAATTCGGGGGG'; CL.enzymes='EcoRI,BamHI'; clSave();"
        "this.out=JSON.parse(localStorage.getItem(CL_KEY));"
    )
    assert "vector" not in out and "insert" not in out
    assert out["enzymes"] == "EcoRI,BamHI"


def test_cloning_panel_includes_run_report_link_and_guards_omitted_fasta():
    js = (STATIC / "cloning.js").read_text(encoding="utf-8")
    assert "/api/jobs/${esc(CLX.job)}/report" in js
    assert "sequence_omitted" in js
