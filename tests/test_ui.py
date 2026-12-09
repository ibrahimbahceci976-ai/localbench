"""Living Laboratory UI: asset routes, classic UI kept, client-side transforms cross-checked with EMBOSS."""
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import urllib.request

import pytest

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
const store={{}};const ctx={{localStorage:{{getItem:k=>store[k]||null,setItem:(k,v)=>store[k]=v}},console}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync({json.dumps(str(path))},'utf8')+';'+{json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_interface_can_translate_everything_the_protocol_engine_reports():
    """The engine returns codes and English field names; the interface must have Turkish text for all of them.

    Checked against what rea.protocols actually produces, not against a list repeated in the test, so a new
    skip reason or a new scientific field cannot reach the screen untranslated.
    """
    sys.path.insert(0, str(ROOT / "engine"))
    from rea import protocols as pr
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
