"""The offline Sanger trace panel (applications/web/static/sanger.js).

The panel is a reader and a formatter: the ABIF file is parsed, trimmed, oriented, aligned and compared by
``native.sanger`` over ``/api/jobs``. These tests therefore check the wiring, the browser-side guards
(validation that mirrors the engine, privacy, double-submit lock, XSS escaping), the plot builders (which
must draw the engine's own numbers and nothing else) and that the .ab1 bytes survive the browser-side base64
conversion byte for byte - a trace that arrives altered would be read as a different molecule.
"""
from __future__ import annotations

import base64
import json
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

from test_ui import base, get  # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))

PRELUDE = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
  function toast(){} function save(){} function render(){} function nav(){}
  function openFasta(){} function trMsg(s){return s} function doc(){return null}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"sanger",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("sanger.js",), prelude=PRELUDE, data=None, tmp_path=None):
    """Run `expr` against the real panel source in node.

    A trace result carries a per-base quality track, a peak table and raw chromatogram points, so neither the
    script nor its input fits on a Windows command line: both go to files and the data arrives as ``DATA``.
    """
    loads = ";".join(
        f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
        for f in ("seqtools.js",) + tuple(files)
    )
    work = pathlib.Path(tmp_path) if tmp_path else pathlib.Path(__import__("tempfile").mkdtemp())
    data_file = work / "data.json"
    data_file.write_text(json.dumps(data if data is not None else {}), encoding="utf-8")
    js = f"""
const vm=require('vm'),fs=require('fs');
const DATA=JSON.parse(fs.readFileSync({json.dumps(str(data_file))},'utf8'));
const store={json.dumps(seed_local or {})};
const web=s=>({{getItem:k=>k in s?s[k]:null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout,navigator:{{}},
  btoa:s=>Buffer.from(s,'binary').toString('base64'),
  fetch:()=>Promise.resolve({{ok:true,json:()=>({{}})}})}};
ctx.DATA=DATA;ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext("var MSG_TR=[];",ctx);
{loads};
vm.runInContext({json.dumps(prelude)},ctx);
vm.runInContext("(async()=>{{ const out={{}}; " + {json.dumps(expr)} + "; globalThis.out=out; }})()",ctx)
  .then(()=>console.log(JSON.stringify({{out:ctx.out,store}})))
  .catch(e=>{{console.error(e);process.exit(3);}});"""
    script = work / "run.js"
    script.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def post_json(base_url, path, body):
    req = urllib.request.Request(
        base_url + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": base_url},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _engine_result(params=None, with_reference=True):
    from localbench.native import examples_data, sanger
    inputs = {"trace": examples_data.sanger_demo_trace_base64()}
    if with_reference:
        inputs["reference"] = examples_data.sanger_reference_fasta()
    return sanger.TOOL.run(params or {}, inputs)


# --------------------------------------------------------------- module wiring & offline boundary
def test_sanger_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/sanger.js" in server.STATIC
    s, ct, body = get(base + "/static/sanger.js")
    assert s == 200 and "javascript" in ct and "function renderSanger" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/sanger.js")
    assert index.index("/static/sanger.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_panel_reads_no_trace_itself_and_cites_verified_sources():
    from localbench import evidence
    js = (STATIC / "sanger.js").read_text(encoding="utf-8")
    assert 'tool: "native.sanger"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/examples" in js and "/api/inventory" in js
    # No ABIF parsing, no base calling, no trimming and no alignment in the browser: the only byte-level work
    # is turning the file into base64 (and checking the four magic bytes before a pointless upload).
    assert not re.search(r"DataView|getUint32|readTrace|mott|Mott\(|revcomp|complement\(", js)
    assert "sgBase64FromBytes" in js and 'magic !== "ABIF"' in js
    for src in ("10.1101/gr.8.3.186", "10.1101/gr.8.3.175", "10.1016/0022-2836(82)90398-9",
                "10.1093/bioinformatics/btp163", "ABIF File Format Specification"):
        assert src in js
    assert len(evidence.NATIVE_LIMITATIONS["native.sanger"]) == 6
    # The panel repeats the measured one-base gap against Biopython instead of claiming agreement.
    assert "'abi-trim' uygulaması aynı pencerenin son bazını atar" in js
    assert "allel çağrısı değildir" in js


def test_sanger_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "sanger"' in app and 'typeof renderSanger === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "sanger"' in app and 'nav("sanger")' in app and 'where === "sanger"' in app
    assert "sangerCommands" in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".sg-qplot", ".sg-profile", ".sg-chrom", ".sg-verify", ".sg-file"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "sanger"' in inv and '|sanger">Sanger referansı</button>' in inv


def test_js_validator_mirrors_the_engine_parameter_windows():
    """A browser-side bound tighter than the engine's would block a legal run (and vice versa)."""
    from localbench.native import sanger
    js = (STATIC / "sanger.js").read_text(encoding="utf-8")
    assert f"SG_MAX_TRACE_BYTES = {sanger.MAX_TRACE_BYTES}" in js
    assert f"SG_MAX_REFERENCE_NT = {sanger.MAX_REFERENCE_NT}" in js
    assert f"SG_MIN_REFERENCE_NT = {sanger.MIN_REFERENCE_NT}" in js
    spec = {p.name: p for p in sanger.TOOL.spec.params}
    for key in ("trim_cutoff", "trim_min_len", "min_variant_qv", "secondary_peak_ratio",
                "match", "mismatch", "gap_open", "gap_extend"):
        p = spec[key]
        assert re.search(rf'\["{key}", "{key}", {{ min: {_js(p.minimum)}, max: {_js(p.maximum)}', js), key
    assert set(sanger.ORIENTATIONS) == {"auto", "forward", "reverse"}
    assert '["auto", "forward", "reverse"].includes' in js


def _js(v):
    """The number as sanger.js writes it (1 not 1.0), so the regex above compares like for like."""
    f = float(v)
    return str(int(f)) if f == int(f) else re.escape(str(f))


# --------------------------------------------------------------- pure helpers on a real engine result
@needs_node
def test_js_validators_and_summary_on_a_real_engine_result():
    res = _engine_result()
    assert res["variants"] and res["alignment"]
    data = run_js(f"""
      const base = {{orientation: "auto", trim_cutoff: 0.05, trim_min_len: 20, min_variant_qv: 20,
        secondary_peak_ratio: 0.25, match: 5, mismatch: -4, gap_open: -10, gap_extend: -1}};
      out.ok = sgValidateParams(base, "QUJJRg==", ">r\\n" + "ACGT".repeat(10));
      out.noTrace = sgValidateParams(base, "", "");
      out.noRef = sgValidateParams(base, "QUJJRg==", "   ");
      out.shortRef = sgValidateParams(base, "QUJJRg==", ">r\\nACGTACGTAC");
      out.hugeRef = sgValidateParams(base, "QUJJRg==", ">r\\n" + "ACGT".repeat(15001));
      out.badCut = sgValidateParams({{...base, trim_cutoff: 0.9}}, "QUJJRg==", "");
      out.zeroCut = sgValidateParams({{...base, trim_cutoff: 0}}, "QUJJRg==", "");
      out.fracLen = sgValidateParams({{...base, trim_min_len: 20.5}}, "QUJJRg==", "");
      out.badQv = sgValidateParams({{...base, min_variant_qv: 99}}, "QUJJRg==", "");
      out.badRatio = sgValidateParams({{...base, secondary_peak_ratio: 0}}, "QUJJRg==", "");
      out.posMismatch = sgValidateParams({{...base, mismatch: 4}}, "QUJJRg==", "");
      out.cheapGap = sgValidateParams({{...base, gap_open: -2, gap_extend: -1}}, "QUJJRg==", "");
      out.okGap = sgValidateParams({{...base, gap_open: -3, gap_extend: -1}}, "QUJJRg==", "").ok;
      out.badOrient = sgValidateParams({{...base, orientation: "sideways"}}, "QUJJRg==", "");
      out.emptyParam = sgValidateParams({{...base, match: ""}}, "QUJJRg==", "");
      out.summary = sgSummary(DATA.res);
      out.noSummary = sgSummary(null);
      out.bytes = [sgBytes(900), sgBytes(49680), sgBytes(8000000), sgBytes(-1)];
      out.nums = [sgNum(43.611, 2), sgNum(null), sgNum("x", 1)];
      out.qv = [sgQvClass(52), sgQvClass(25), sgQvClass(8), sgQvClass(null)];
    """, data={"res": res})
    o = data["out"]
    assert o["ok"]["ok"] is True and o["ok"]["params"]["gap_open"] == -10
    assert o["noTrace"]["ok"] is False and o["noTrace"]["field"] == "trace"
    assert o["noRef"]["ok"] is True                      # an empty reference is legal: quality report only
    assert o["shortRef"]["ok"] is False and o["shortRef"]["field"] == "reference"
    assert o["hugeRef"]["ok"] is False and o["hugeRef"]["field"] == "reference"
    for key in ("badCut", "zeroCut", "fracLen", "badQv", "badRatio", "posMismatch", "badOrient", "emptyParam"):
        assert o[key]["ok"] is False, key
    assert o["fracLen"]["field"] == "trim_min_len" and o["badOrient"]["field"] == "orientation"
    # the aligner refuses a gap cheaper than a mismatch; the panel says so before a job is posted
    assert o["cheapGap"]["ok"] is False and o["cheapGap"]["field"] == "gap_open"
    assert o["okGap"] is True
    assert "Sanger iz okuması" in o["summary"] and "Kırpma (Mott" in o["summary"]
    assert "c.241A>T" in o["summary"] and "benzerlik %99,76" in o["summary"]
    assert "genotip çıkarılmaz" in o["summary"]
    assert o["noSummary"] == ""
    assert o["bytes"] == ["900 B", "48,5 KB", "7,63 MB", "—"]
    assert o["nums"] == ["43,61", "—", "—"]
    assert o["qv"] == ["sg-q-hi", "sg-q-mid", "sg-q-lo", "sg-q-na"]


@needs_node
def test_the_plots_draw_the_engines_numbers_and_nothing_else():
    res = _engine_result()
    data = run_js(f"""
      const r = DATA.res;
      out.qplot = sgQualityPlot(r.quality_track, r.trim);
      out.qempty = sgQualityPlot([], r.trim);
      out.profile = sgPeakProfile(r.peaks, r.variants, r.mixed_bases);
      out.pempty = sgPeakProfile(null, [], []);
      out.chrom = sgChromatogram(r.trace_windows[0]);
      out.cempty = sgChromatogram(null);
      out.qpoints = (out.qplot.match(/points="([^"]*)"/) || ["", ""])[1].trim().split(" ").length;
      out.ppoints = (out.profile.match(/points="([^"]*)"/) || ["", ""])[1].trim().split(" ").length;
      out.vmarks = (out.profile.match(/sg-vmark/g) || []).length;
      out.mmarks = (out.profile.match(/sg-mmark/g) || []).length;
      out.curves = (out.chrom.match(/<polyline/g) || []).length;
      out.hits = (out.chrom.match(/sg-bhit/g) || []).length;
    """, data={"res": res})
    o = data["out"]
    # one point per base, every value kept: no averaging and no dropping anywhere in the panel
    assert o["qpoints"] == len(res["quality_track"]) == res["quality"]["n_calls"]
    assert o["ppoints"] == len(res["peaks"]) == res["trim"]["length_nt"]
    assert o["vmarks"] == len(res["variants"]) and o["mmarks"] == len(res["mixed_bases"])
    assert o["curves"] == 4                              # four dye channels, one polyline each
    assert o["hits"] == 1                                # exactly the called base the difference sits on
    win = res["trace_windows"][0]
    assert f'aria-label="Kromatogram: referans konumu {win["reference_position"]}' in o["chrom"]
    assert f"{res['trim']['start']}–{res['trim']['end']}" in o["qplot"]
    assert o["qempty"] == "" and o["pempty"] == "" and o["cempty"] == ""
    # the colours are the standard Sanger palette, declared once
    for colour in ("#1b9e4b", "#1f6feb", "#20242c", "#d9342b"):
        assert colour in o["chrom"] and colour in o["profile"]


@needs_node
def test_the_browser_base64_conversion_preserves_the_trace_byte_for_byte():
    """A trace that changed in the browser would be a different molecule: this is the one byte-level step."""
    from localbench.native import examples_data
    raw = examples_data.sanger_demo_trace()
    # A real trace, longer than the 0x8000 step sgBase64FromBytes walks in, so the chunked path is used.
    # The byte count itself is not pinned: it is a property of the fixture, not of the conversion.
    assert raw[:4] == b"ABIF" and len(raw) > 0x8000
    chunks = [raw[:0x8000 + 1], raw]                     # one just past the chunk boundary, one whole file
    data = run_js("""
      out.b64 = DATA.chunks.map(a => sgBase64FromBytes(Uint8Array.from(a)));
    """, data={"chunks": [list(c) for c in chunks]})
    for got, want in zip(data["out"]["b64"], chunks):
        assert base64.b64decode(got) == want


@needs_node
def test_privacy_trace_read_and_reference_never_reach_localstorage():
    stale = {"localbench-sanger-v1": json.dumps({"orientation": "reverse", "min_variant_qv": 30,
                                              "reference": ">gizli\nACGTSECRET", "trace": "QUJJRkdJWkxJ"})}
    data = run_js("""
      out.loadedOrient = SG.orientation;
      out.loadedQv = SG.min_variant_qv;
      out.leakedRef = SG.reference === undefined && SGX.reference === "";
      out.leakedTrace = SG.trace === undefined && SGX.trace === "";
      SGX.trace = "QUJJRgAAAA==";
      SGX.reference = ">gizli_referans\\nACGTACGTACGTACGTACGT";
      SGX.res = {read: {sequence: "ACGTACGTACGTACGT"}};
      sgSave();
    """, seed_local=stale)
    o = data["out"]
    assert o["loadedOrient"] == "reverse" and o["loadedQv"] == 30     # preferences are restored
    assert o["leakedRef"] is True and o["leakedTrace"] is True        # the stale sequence keys are ignored
    saved = json.loads(data["store"]["localbench-sanger-v1"])
    assert set(saved) == {"orientation", "trim_cutoff", "trim_min_len", "min_variant_qv",
                          "secondary_peak_ratio", "match", "mismatch", "gap_open", "gap_extend"}
    blob = json.dumps(data["store"])
    assert "QUJJRg" not in blob and "ACGT" not in blob and "gizli" not in blob


@needs_node
def test_a_second_click_cannot_start_a_second_run_and_a_stale_result_is_marked():
    data = run_js("""
      SGX.trace = "QUJJRgAAAA==";
      SGX.busy = true;
      await sgRun();                       // must return without touching anything
      out.stillBusy = SGX.busy;
      out.noJob = SGX.job;
      SGX.busy = false;
      SGX.traceName = "a.ab1";
      SGX.res = {read: {}};
      SGX.key = sgCurrentKey();
      out.fresh = SGX.key === sgCurrentKey();
      SG.min_variant_qv = 35;              // a parameter change makes the shown result stale
      out.staleAfterParam = SGX.key !== sgCurrentKey();
      SG.min_variant_qv = 20;
      SGX.reference = ">r\\n" + "ACGT".repeat(10);
      out.staleAfterRef = SGX.key !== sgCurrentKey();
      out.readingBlocksRun = (SGX.reading = true, sgReady());
    """)
    o = data["out"]
    assert o["stillBusy"] is True and o["noJob"] is None
    assert o["fresh"] is True and o["staleAfterParam"] is True and o["staleAfterRef"] is True
    assert o["readingBlocksRun"] is False


@needs_node
def test_hostile_text_from_a_trace_file_is_escaped_not_executed():
    """Sample name, comment and instrument come from a file nobody on this machine wrote."""
    evil = "<img src=x onerror=alert(1)>\"'&"
    res = _engine_result()
    res["trace"]["sample"] = evil
    res["trace"]["comment"] = evil
    res["trace"]["instrument"] = evil
    res["reference"]["name"] = evil
    res["advisories"] = [evil]
    res["file_warnings"] = [evil]
    data = run_js(f"""
      const r = DATA.res;
      out.esc = sgEsc(r.trace.sample);
      out.sum = sgSummary(r);
      out.chrom = sgChromatogram(Object.assign({{}}, r.trace_windows[0],
        {{bases: [{{base: "<b>", call_index: r.trace_windows[0].call_index, peak: r.trace_windows[0].from_point}}]}}));
    """, data={"res": res})
    o = data["out"]
    assert "<img" not in o["esc"] and "&lt;img" in o["esc"] and "&#39;" in o["esc"]
    assert "<img" in o["sum"]            # the clipboard report is plain text, not HTML: it is not escaped
    assert "<b>" not in o["chrom"] and "&lt;b&gt;" in o["chrom"]


@needs_node
def test_the_commands_are_offered_and_guarded_by_what_the_bench_holds():
    data = run_js("""
      out.noDoc = sangerCommands().map(c => [c.l, c.off || null]);
      doc = () => ({type: "dna", name: "pUC19", seq: "ACGT".repeat(200)});
      out.withDna = sangerCommands().map(c => [c.l, c.off || null]);
      doc = () => ({type: "protein", name: "p", seq: "MKWV"});
      out.withProtein = sangerCommands().map(c => c.off || null);
    """)
    o = data["out"]
    assert len(o["noDoc"]) == 3
    assert all("Sanger" in label for label, _ in o["noDoc"])
    assert o["noDoc"][2][1] == "tezgâhta uygun DNA yok"
    assert o["withDna"][2][1] is None
    assert o["withProtein"][2] == "tezgâhta uygun DNA yok"


# --------------------------------------------------------------- the same run through the real server
def test_the_panels_job_body_is_accepted_and_returns_what_the_panel_draws(base):
    from localbench.native import examples_data
    body = {"tool": "native.sanger", "mode": "guided",
            "params": {"orientation": "auto", "trim_cutoff": 0.05, "trim_min_len": 20, "min_variant_qv": 20,
                       "secondary_peak_ratio": 0.25, "match": 5, "mismatch": -4, "gap_open": -10,
                       "gap_extend": -1},
            "inputs": {"trace": examples_data.sanger_demo_trace_base64(),
                       "reference": examples_data.sanger_reference_fasta()}}
    status, job = post_json(base, "/api/jobs", body)
    assert status in (200, 201), job
    for _ in range(400):
        s, _, text = get(base + "/api/jobs/" + job["id"])
        job = json.loads(text)
        if job["status"] not in ("queued", "running"):
            break
    assert job["status"] == "done", job
    r = job["results"]
    # exactly the keys renderSanger reads
    for key in ("trace", "quality", "quality_track", "trim", "read", "reference", "alignment", "variants",
                "peaks", "trace_windows", "conditions", "file_warnings", "fields", "mixed_bases",
                "verification", "advisories", "clean"):
        assert key in r, key
    assert len(r["quality_track"]) == r["quality"]["n_calls"]
    assert all(v is True for v in r["verification"].values())
    # and the two files the export row links to
    for name in ("read_trimmed.fasta", "alignment.txt"):
        s, _, text = get(f"{base}/api/jobs/{job['id']}/file/{name}")
        assert s == 200 and text.strip(), name


def test_the_panel_refuses_in_the_browser_exactly_what_the_server_refuses(base):
    """The cheap-gap rule is the one place the browser repeats an engine refusal: it must be the same rule."""
    from localbench.native import examples_data
    body = {"tool": "native.sanger", "mode": "guided",
            "params": {"gap_open": -2, "gap_extend": -1, "mismatch": -4},
            "inputs": {"trace": examples_data.sanger_demo_trace_base64()}}
    status, out = post_json(base, "/api/jobs", body)
    assert status == 400 and out["field"] == "gap_open"
    assert "uyumsuzluk" in out["error"] or "uyumsuzluk" in out.get("message", "")
