"""Living Laboratory UI: asset routes, classic UI kept, client-side transforms cross-checked with EMBOSS."""
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import urllib.request

import pytest

from localbench.backends import emboss as E

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"


@pytest.fixture(scope="module")
def base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.headers.get("Content-Type"), r.read().decode("utf-8")


def test_ui_assets_and_classic_ui(base):
    s, ct, body = get(base + "/")
    assert s == 200 and "/static/app.js" in body and "/static/seqtools.js" in body
    for path, kind in (("/static/app.css", "text/css"), ("/static/app.js", "javascript"), ("/static/seqtools.js", "javascript")):
        s, ct, body = get(base + path)
        assert s == 200 and kind in ct and len(body) > 1000
    s, _, body = get(base + "/classic")
    assert s == 200 and "Rehberli" in body
    # assets are a fixed whitelist: nothing else under /static is served
    for bad in ("/static/../server.py", "/static/classic.html", "/static/index.html", "/static/x.js"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + bad)
        assert e.value.code == 404


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_seqtools_alignment_parser_and_detection():
    js = f"""
const T=require({json.dumps(str(STATIC / 'seqtools.js'))});
const txt=`LYSC_HUMAN        51 KWESGYNTRATNYNAGDRST     70
                     |:||.:||:|||.|. |.||
LYSC_CHICK        51 KFESNFNTQATNRNT-DGST     69`;
const a=T.parseAlignment(txt);
console.log(JSON.stringify({{n:a.cols.length,c15:a.cols[15],c16:a.cols[16],end:[a.a.end,a.b.end],
  dna:T.detectType('ACGTACGTNN'),prot:T.detectType('MKALIVLG'),fa:T.parseFasta('>x desc\\nAC GT\\n12 aa\\n>y\\nMM')}}));"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out["n"] == 20
    assert out["c15"] == {"a": "G", "b": "-", "m": " ", "ia": 66, "ib": None}
    assert out["c16"] == {"a": "D", "b": "D", "m": "|", "ia": 67, "ib": 66}
    assert out["end"] == [70, 69]
    assert out["dna"] == "dna" and out["prot"] == "protein"
    assert out["fa"] == [{"name": "x", "description": "desc", "seq": "ACGTAA"}, {"name": "y", "description": "", "seq": "MM"}]


@pytest.mark.skipif(not (ROOT / "references/emboss-xcheck/bin/transeq.exe").exists() or shutil.which("node") is None,
                    reason="cross-check binaries (tools/build_xcheck.sh) or node not available")
@pytest.mark.skipif(not E.available("pepstats"), reason="EMBOSS reference binaries not built")
def test_client_transforms_match_emboss_revseq_transeq():
    r = subprocess.run([sys.executable, "-I", str(ROOT / "validation" / "ui_transforms_xcheck.py")],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "131/131 cases agree" in r.stdout


def test_native_tools_module_is_served_and_loaded_before_app(base):
    s, ct, body = get(base + "/static/nativetools.js")
    assert s == 200 and "javascript" in ct and "renderNative" in body
    _, _, index = get(base + "/")
    assert index.index("/static/nativetools.js") < index.index("/static/app.js")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_native_tools_client_helpers():
    """Pure helpers of nativetools.js: input previews, aligned-FASTA reading (keeps gaps) and message translation."""
    calls = {
        "aln": r'ntParseAln(">a x\nMK-V\n 12 L.\n>b\nMKAV")', "as": r'ntAlnSummary(">a\nMK-\n>b\nMKVL")', "bad": 'ntAlnSummary("MKV")',
        "pdb": r'ntStructSummary("ATOM      1  CA  ALA A   1       0.000   0.000   0.000\nATOM      2  CA  ALA B   1       1.000   0.000'
               r'   0.000\nENDMDL\nATOM      3  CA  ALA C   1       0.000   0.000   0.000")',
        "none": 'ntStructSummary("hello")', "m1": 'ntMsg("mobile: 3 alternate-location atom(s) ignored; x")',
        "m2": 'ntMsg("cutoff: must be <= 100.0")', "m3": 'ntMsg("no CA atoms selected in mobile chain Z")',
        "m4": 'ntMsg("something new")'}
    expr = "this.out={" + ",".join(f"{k}:{v}" for k, v in calls.items()) + "};"
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};const ctx={{localStorage:{{getItem:k=>store[k]||null,setItem:(k,v)=>store[k]=v}},console}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / 'nativetools.js'))},'utf8')+';'+{json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert out["aln"] == [{"name": "a x", "seq": "MK-VL."}, {"name": "b", "seq": "MKAV"}]
    assert out["as"]["text"].startswith("2 dizi · uzunluklar 3–4") and not out["as"]["bad"]
    assert out["bad"]["bad"] is True
    assert out["pdb"]["chains"] == ["A", "B"] and "2 ATOM" in out["pdb"]["text"]       # model 1 only
    assert out["none"]["bad"] is True
    assert out["m1"].startswith("Hareketli yapı: 3 alternatif konum")
    assert out["m2"] == "Aykırı çift eşiği (RMSD katı) en fazla 100.0 olabilir."
    assert "zincir Z" in out["m3"] and out["m4"] == "something new"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_native_result_is_tied_to_its_input():
    """A result keeps the name + fingerprint of the input it was run on; changing input or settings marks it stale."""
    expr = r"""
const spec={id:'t',params:[{name:'mobile',type:'structure'},{name:'target',type:'structure'},{name:'cutoff',type:'float',default:2}]};
ntIns('t').mobile='AAA'; ntIns('t').target='BBB'; NT.names.t={mobile:'Heliks',target:'Heliks'};
const ref={fp:ntFp(spec)}; const r={label:ntInputLabel(spec), fresh:ntIsStale(spec,ref)};
ntIns('t').mobile='CCC'; r.input=ntIsStale(spec,ref); ntIns('t').mobile='AAA'; r.back=ntIsStale(spec,ref);
ntPar('t').cutoff=1.5; r.param=ntIsStale(spec,ref); ntPar('t').cutoff=2; r.same=ntIsStale(spec,ref);
NT.names.t={mobile:'Dimer'}; r.two=ntInputLabel(spec); r.legacy=ntIsStale(spec,{}); this.out=r;"""
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};const ctx={{localStorage:{{getItem:k=>store[k]||null,setItem:(k,v)=>store[k]=v}},console}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / 'nativetools.js'))},'utf8')+';'+{json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert out["label"] == "Heliks" and out["two"] == "Dimer → yapıştırılmış metin"
    assert out["fresh"] is False and out["input"] is True and out["back"] is False
    assert out["param"] is True and out["same"] is False      # default value set explicitly = same run
    assert out["legacy"] is False                              # refs saved before fingerprints never look stale

def test_protocol_module_is_served_and_loaded_before_app(base):
    s, ct, body = get(base + "/static/protocol.js")
    assert s == 200 and "javascript" in ct and "renderProtocol" in body
    _, _, index = get(base + "/")
    assert index.index("/static/protocol.js") < index.index("/static/app.js")
    assert "https://" not in body and "http://" not in body        # no remote URL in the page code


def run_node(path, expr):
    """Run pure helpers of one static module in node; returns whatever the snippet puts in this.out."""
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}},sess={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),sessionStorage:web(sess),console}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync({json.dumps(str(path))},'utf8')+';'+{json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_interface_can_translate_everything_the_protocol_engine_reports():
    """The engine returns codes and English field names; the interface must have Turkish text for all of them.

    Checked against what localbench.protocols actually produces, not against a list repeated in the test, so a new
    skip reason or a new scientific field cannot reach the screen untranslated.
    """
    sys.path.insert(0, str(ROOT / "engine"))
    from localbench import protocols as pr
    pack = pr.load("referans")
    codes = {p["reason"] for k in ("protein", "dna", "mixed") for p in pr.plan(pack, k) if p["reason"]}
    fields = set()
    for st in pack["steps"]:
        expect = st["expect"]
        actual = {"status": expect["status"], "warnings": expect.get("warnings") or [],
                  "results": expect.get("result"), "error": expect.get("error")}
        fields |= {r["field"] for r in pr.compare(expect, actual)["rows"]}
    out = run_node(STATIC / "protocol.js", "this.out={skip:Object.keys(PR_SKIP),field:Object.keys(PR_FIELD),"
                                           "status:Object.keys(PR_STATUS),src:Object.keys(PR_SRC)};")
    assert not codes - set(out["skip"]), f"untranslated skip reason(s): {sorted(codes - set(out['skip']))}"
    assert not fields - set(out["field"]), f"untranslated field(s): {sorted(fields - set(out['field']))}"
    assert {"done", "rejected", "failed"} <= set(out["status"])
    assert set(out["src"]) == {"pack", "doc", "example", "text"}


# --------------------------------------------------------------- the protocol view's run loop, in node
# These run the view's real functions (prRun, prRunStep, prSetText, prLocked) with the network and the
# page stubbed out, so the two things a demo depends on are checked: single steps keep moving through
# the plan, and one report answers for exactly one input.
VIEW_STUBS = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function fmt(v){return String(v)}
  function toast(m){out.toasts.push(m)} function save(){} function render(){}
  function download(){} function trMsg(s){return s} function doc(){return null}
  function fastaOf(){return ""} function openFasta(){}
  var S={}, TOOL_UI={};
  var T={parseFasta:t=>[{seq:String(t).replace(/^>.*$/m,"").trim()}],detectType:()=>"protein"};
  function prPaintSteps(){} function prPaintRow(){} function prPaintBar(){} function prPaintFoot(){}
  function renderProtocol(){}
  async function api(u,o){
    out.calls.push({url:u, body:(o&&o.body)?JSON.parse(o.body):null});
    return {protocol:"t", step:u.split("/").pop(), tool:"emboss.pepstats", params:{}, scenario:false,
            input:{mode:"text",example:null,label:"",kind:"",substituted:["sequence"]}, compared:false,
            status:"done", error:null, warnings:[], results:[{sequence:"x",residues:3}],
            job_id:"j", config_hash:"h", runtime_s:0.1};
  }
"""
FAKE_PACK = """
  PRX.pack={id:"t",title:"T",engine:"e",source:"s",source_sha256:"a",tolerance:1e-6,
    own_plan:{protein:[{step:"s1",run:true,reason:null},{step:"s2",run:true,reason:null},
                       {step:"s3",run:true,reason:null}]},
    steps:["s1","s2","s3"].map(i=>({id:i,tool:"emboss.pepstats",params:{},example:"ex",
      substitute:"sequence",scenario:false,expect:{status:"done"}}))};
  PRX.list=[{id:"t",title:"T"}];
  EXAMPLES={ex:{label:"Örnek",kind:"protein",inputs:{sequence:">e\\nPEP"},scenario:false,starter:false}};
"""


def run_view(body, seed_local=None):
    """Load protocol.js in node with the page stubbed out and run `body` (an async snippet)."""
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={json.dumps(seed_local or {})},sess={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const out={{calls:[],toasts:[]}};
const ctx={{localStorage:web(store),sessionStorage:web(sess),console,out,store,sess}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext("var EXAMPLES={{}};","utf8" && ctx);
vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / 'protocol.js'))},'utf8'),ctx);
vm.runInContext({json.dumps(VIEW_STUBS)},ctx);
vm.runInContext({json.dumps(FAKE_PACK)},ctx);
vm.runInContext("(async()=>{{" + {json.dumps(body)} + "}})()",ctx)
  .then(()=>{{out.store=store;out.sess=sess;console.log(JSON.stringify(out));}})
  .catch(e=>{{console.error(e);process.exit(3);}});"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_single_step_button_walks_through_the_whole_plan():
    """Press "Tek adım" three times: three different steps run, in order.

    The first version queued the entire plan on the first press and then treated "queued" as already
    done, so steps two and three never ran while the interface reported that they had.
    """
    out = run_view("""
      prUseSource("pack");
      await prRun(true); await prRun(true); await prRun(true);
      out.state = PRX.pack.steps.map(s=>PRX.runs[s.id] ? PRX.runs[s.id].state : null);
    """)
    assert [c["url"].split("/")[-1] for c in out["calls"]] == ["s1", "s2", "s3"]
    assert out["state"] == ["done", "done", "done"]
    assert not [t for t in out["toasts"] if "Tüm adımlar koştu" in t]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_stopping_a_run_leaves_the_rest_ready_to_continue():
    """"Durdur" must not leave steps waiting for ever: pressing run again carries on where it stopped."""
    out = run_view("""
      prUseSource("pack");
      const real = api;
      api = async (u,o) => { const r = await real(u,o); if (out.calls.length === 1) PRX.stop = true; return r; };
      await prRun(false);
      out.after_stop = PRX.pack.steps.map(s=>PRX.runs[s.id] ? PRX.runs[s.id].state : null);
      api = real;
      await prRun(false);
      out.after_resume = PRX.pack.steps.map(s=>PRX.runs[s.id] ? PRX.runs[s.id].state : null);
    """)
    assert out["after_stop"] == ["done", None, None], "a stopped step must not look queued for ever"
    assert out["after_resume"] == ["done", "done", "done"]
    assert [c["url"].split("/")[-1] for c in out["calls"]] == ["s1", "s2", "s3"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_one_report_answers_for_one_input():
    """Editing the sequence between steps must not put two inputs in one report."""
    out = run_view("""
      prUseSource("text"); prSetText(">a\\nAAA");
      await prRun(true);
      out.locked = prLocked();
      prSetText(">b\\nBBB");                 // the box is disabled in the page; force it anyway
      await prRun(false);
      out.ranAs = PRX.ranAs; out.sent = PRX.frozen.body.text;
    """)
    assert len(out["calls"]) == 3
    assert {c["body"]["text"] for c in out["calls"]} == {">a\nAAA"}, "a later step ran on the edited text"
    assert out["locked"] is True and out["sent"] == ">a\nAAA"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_every_skip_reason_the_view_itself_makes_up_has_turkish_text():
    """The engine's codes are covered elsewhere; these are the ones the view invents on its own."""
    out = run_view("""
      prUseSource("text"); prSetText("");
      out.empty = prPlan().map(p=>p.reason);
      PR.src.mode="example"; PR.src.example="ex"; EXAMPLES.ex.kind="chimera";
      out.unknown = prPlan().map(p=>p.reason).filter(Boolean);
      out.said = out.empty.concat(out.unknown, ["kind:?", "something-new"]).map(prSkipText);
    """)
    assert set(out["empty"]) == {"no-input"}
    assert set(out["unknown"]) == {"kind:chimera"}      # a kind the pack has no plan for
    for said in out["said"]:
        assert said and ":" not in said and said[-1] in ".)", f"raw code on the screen: {said!r}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_pasted_sequence_is_not_kept_in_lasting_storage():
    """Somebody else's sequence must not wait in the browser profile of a shared demo machine."""
    stale = {"localbench-protocol-v1": json.dumps({"pack": "referans",
                                                "src": {"mode": "text", "example": "", "text": ">eski\nSECRETSEQ"}})}
    out = run_view("""
      prUseSource("text"); prSetText(">a\\nAAA");
      out.mode = PR.src.mode; out.text = prText();
    """, seed_local=stale)
    kept = json.dumps(out["store"])
    assert "SECRETSEQ" not in kept, "an older build's sequence stayed in lasting storage"
    assert "AAA" not in kept, "the pasted sequence was written to lasting storage"
    assert out["mode"] == "text"                                  # the choice itself is remembered
    assert out["text"] == ">a\nAAA" and "AAA" in json.dumps(out["sess"])   # session storage only
