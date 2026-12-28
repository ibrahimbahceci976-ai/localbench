"""The offline primer secondary-structure QC panel (applications/web/static/primerqc.js).

The panel is a formatter: every Tm, ΔG, helix, loop and diagram comes from ``native.primerqc`` over
``/api/jobs``. These tests therefore check wiring, the browser-side guards (validation, privacy, double-submit
locks, XSS escaping) and that the JS validator refuses exactly what the engine refuses - never more, never
less - so a user cannot be blocked in the browser from a run the engine would accept.
"""
from __future__ import annotations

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
  var S={docs:{},order:[],active:null,view:"primerqc",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("primerqc.js",), prelude=PRELUDE):
    loads = ";".join(
        f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
        for f in ("seqtools.js", "labkit.js") + tuple(files)
    )
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={json.dumps(seed_local or {})};
const web=s=>({{getItem:k=>k in s?s[k]:null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout,navigator:{{}},fetch:()=>Promise.resolve({{ok:true,json:()=>({{}})}})}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext("var MSG_TR=[];",ctx);
{loads};
vm.runInContext({json.dumps(prelude)},ctx);
vm.runInContext("(async()=>{{ const out={{}}; " + {json.dumps(expr)} + "; globalThis.out=out; }})()",ctx)
  .then(()=>console.log(JSON.stringify({{out:ctx.out,store}})))
  .catch(e=>{{console.error(e);process.exit(3);}});"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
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
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _engine_result(params=None):
    from localbench.native import examples_data, primerqc
    inp, _ = primerqc.TOOL.prepare(params or {}, {"primers": examples_data.primerqc_demo_fasta()})
    return primerqc.TOOL.run(params or {}, inp)


# --------------------------------------------------------------- module wiring & offline boundary
def test_primerqc_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/primerqc.js" in server.STATIC
    s, ct, body = get(base + "/static/primerqc.js")
    assert s == 200 and "javascript" in ct and "function renderPrimerqc" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/primerqc.js")
    assert index.index("/static/primerqc.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_panel_computes_no_biology_and_cites_verified_dois():
    from localbench import evidence
    js = (STATIC / "primerqc.js").read_text(encoding="utf-8")
    assert 'tool: "native.primerqc"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/examples" in js and "/api/inventory" in js
    # No thermodynamics, no base pairing, no structure search in the browser.
    assert not re.search(r"revcomp|complement|Math\.log|Math\.exp|NN_TABLE|R_GAS", js)
    for doi in ("10.1021/bi962590c", "10.1073/pnas.95.4.1460",
                "10.1146/annurev.biophys.32.110601.141800", "10.1021/bi034621r", "10.1093/nar/gks596"):
        assert doi in js
    assert len(evidence.NATIVE_LIMITATIONS["native.primerqc"]) == 5
    # The panel repeats the measured primer3 gap, not a claim of agreement.
    assert "0,4–2,4" in js and "0,3–3,7" in js and "olmayan bir yapı uydurmaz" in js


def test_primerqc_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "primerqc"' in app and 'typeof renderPrimerqc === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "pqc"' in app and 'nav("primerqc")' in app and 'where === "primerqc"' in app
    assert "primerqcCommands" in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".pq-struct", ".pq-dia", ".pq-pcard", ".pq-badges .badge"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "primerqc"' in inv and '|primerqc">Primer QC</button>' in inv


def test_js_validator_mirrors_the_engine_parameter_windows():
    """A browser-side bound that is tighter than the engine's would block a legal run (and vice versa)."""
    from localbench.native import primerqc
    js = (STATIC / "primerqc.js").read_text(encoding="utf-8")
    assert f"PQ_MAX_LEN = {primerqc.MAX_LEN}" in js
    assert f"PQ_MIN_LEN = {primerqc.MIN_SCAN_LEN}" in js
    for key, lo, hi in (("na_mm", 1, 1000), ("dnac1_nm", 0.01, 1000000), ("dnac2_nm", 0, 1000000),
                        ("min_stem_bp", 2, 30), ("min_loop_nt", 3, 30), ("hairpin_dg_limit", -100, 0),
                        ("dimer_dg_limit", -100, 0), ("dimer_3p_dg_limit", -100, 0), ("amplicon_bp", 0, 1000000)):
        assert re.search(rf'num\("{key}", {lo}, {hi},', js), key
    # the same k = dnac1 - dnac2/2 > 0 rule the engine enforces
    assert "d1 - d2 / 2 <= 0" in js
    assert set(primerqc.ASSAY_BANDS) == {"standard", "qpcr"}


# --------------------------------------------------------------- pure JS helpers, privacy, XSS, busy lock
@needs_node
def test_js_validators_and_summary_on_real_engine_result():
    res = _engine_result()
    assert res["n_flags"] >= 2 and res["pair"] is not None
    data = run_js(f"""
      out.faPlain = pqFasta("ggcgc tttt gcgcc\\nacgttagcataagctgcag");
      out.faKeep = pqFasta(">x\\nACGTACGTACGTACGT");
      out.cnt = pqCountPrimers(out.faPlain);
      const base = {{primers: ">a\\nACGTACGTACGTACGTACGT\\n", assay: "standard", temp_c: 37, na_mm: 50,
        dnac1_nm: 25, dnac2_nm: 25, min_stem_bp: 3, min_loop_nt: 3, hairpin_dg_limit: -2,
        dimer_dg_limit: -9, dimer_3p_dg_limit: -5, amplicon_bp: 0}};
      out.ok = pqValidateParams(base);
      out.empty = pqValidateParams({{...base, primers: "   "}});
      out.three = pqValidateParams({{...base, primers: ">a\\nACGTACGTACGT\\n>b\\nACGTACGTACGT\\n>c\\nACGTACGTACGT\\n"}});
      out.badBase = pqValidateParams({{...base, primers: ">a\\nACGTNNGTACGT\\n"}});
      out.tooLong = pqValidateParams({{...base, primers: ">a\\n" + "AC".repeat(51) + "\\n"}});
      out.tooShort = pqValidateParams({{...base, primers: ">a\\nACG\\n"}});
      out.badStem = pqValidateParams({{...base, min_stem_bp: 1}});
      out.fracStem = pqValidateParams({{...base, min_stem_bp: 2.5}});
      out.posDg = pqValidateParams({{...base, hairpin_dg_limit: 1}});
      out.badConc = pqValidateParams({{...base, dnac1_nm: 10, dnac2_nm: 40}});
      out.okConc = pqValidateParams({{...base, dnac1_nm: 25, dnac2_nm: 40}}).ok;
      out.qpcr = pqValidateParams({{...base, assay: "qpcr"}}).params.assay;
      out.junkAssay = pqValidateParams({{...base, assay: "bogus"}}).params.assay;
      out.summary = pqSummary({json.dumps(res)});
      out.noSummary = pqSummary(null);
      out.dia = pqDiagram({{diagram: ["ust", "||||", "alt"]}});
      out.diaNone = pqDiagram(null);
    """)
    o = data["out"]
    assert o["faPlain"] == ">ileri_primer\nGGCGCTTTTGCGCC\n>geri_primer\nACGTTAGCATAAGCTGCAG\n"
    assert o["faKeep"] == ">x\nACGTACGTACGTACGT\n"
    assert o["cnt"]["n"] == 2 and o["cnt"]["bad"] == [] and o["cnt"]["tooLong"] == [] and o["cnt"]["tooShort"] == []
    assert o["ok"]["ok"] is True and o["ok"]["n"] == 1 and o["ok"]["params"]["temp_c"] == 37
    assert o["empty"]["ok"] is False and o["empty"]["field"] == "primers"
    assert o["three"]["ok"] is False and o["three"]["field"] == "primers"
    assert o["badBase"]["ok"] is False and "A, C, G, T" in o["badBase"]["message"]
    assert o["tooLong"]["ok"] is False and "100 nt" in o["tooLong"]["message"]
    assert o["tooShort"]["ok"] is False and "4 nt" in o["tooShort"]["message"]
    assert o["badStem"]["ok"] is False and o["badStem"]["field"] == "min_stem_bp"
    assert o["fracStem"]["ok"] is False and o["fracStem"]["field"] == "min_stem_bp"
    assert o["posDg"]["ok"] is False and o["posDg"]["field"] == "hairpin_dg_limit"
    assert o["badConc"]["ok"] is False and o["badConc"]["field"] == "dnac2_nm"
    assert o["okConc"] is True          # engine accepts dnac2 up to 2*dnac1; the panel must not be stricter
    assert o["qpcr"] == "qpcr" and o["junkAssay"] == "standard"
    assert "2 primer" in o["summary"] and "Tm farkı" in o["summary"] and "işaret" in o["summary"]
    assert "," in o["summary"] and "." not in o["summary"]     # Turkish decimal comma everywhere
    assert o["noSummary"] == ""
    assert o["dia"] == "ust\n||||\nalt" and o["diaNone"] == ""


@needs_node
def test_privacy_primer_sequence_never_written_to_localstorage():
    stale = {"localbench-primerqc-v1": json.dumps({"assay": "qpcr", "na_mm": 80,
                                                "primers": ">gizli\nACGTACGTSECRET"})}
    data = run_js("""
      out.loadedPrimers = PQ.primers;
      out.loadedAssay = PQ.assay;
      out.loadedNa = PQ.na_mm;
      PQ.primers = ">yeni\\nACGTACGTACGTACGT";
      pqSave();
      pqLoadSequence(">x\\nGGGGCCCCAAAATTTT");
      pqSave();
      out.afterLoad = PQ.primers;
    """, seed_local=stale)
    o = data["out"]
    assert o["loadedPrimers"] == ""            # a sequence smuggled into storage is not honoured
    assert o["loadedAssay"] == "qpcr" and o["loadedNa"] == 80
    persisted = json.dumps(data["store"])
    assert "SECRET" not in persisted and "ACGTACGTACGTACGT" not in persisted and "GGGGCCCCAAAATTTT" not in persisted
    assert "qpcr" in persisted
    assert o["afterLoad"] == ">x\nGGGGCCCCAAAATTTT\n"


@needs_node
def test_busy_and_saving_locks_prevent_double_submit_and_release_on_error():
    data = run_js("""
      let jobCalls = 0, invPosts = 0;
      fetch = async () => {
        jobCalls++;
        await new Promise(r => setTimeout(r, 10));
        return { ok: false, statusText: "Bad Request",
                 json: async () => ({ error: "'a' 2 nt; en az 4 nt gerekir", field: "primers" }) };
      };
      api = async (url, opts) => {
        if (url === "/api/inventory" && opts && opts.method === "POST") {
          invPosts++;
          await new Promise(r => setTimeout(r, 10));
          throw new Error("disk full");
        }
        return {};
      };
      PQ.primers = ">a\\nACGTACGTACGTACGT\\n";
      await Promise.all([pqRun(), pqRun()]);
      out.jobCalls = jobCalls;
      out.busyAfter = PQX.busy;
      out.errMsg = PQX.err && PQX.err.message;
      out.errField = PQX.err && PQX.err.field;
      out.resAfterErr = PQX.res;

      PQX.res = { assay: "standard", assay_label: "standart PCR", clean: true, n_flags: 0,
        primers: [{ name: "a", sequence: "ACGTACGTACGTACGT", tm_c: 44.1, gc_percent: 50,
                    hairpin: null, self_dimer: null }] };
      await Promise.all([pqSaveToInventory(), pqSaveToInventory()]);
      out.invPosts = invPosts;
      out.savingAfter = PQX.saving;
    """)
    o = data["out"]
    assert o["jobCalls"] == 1 and o["busyAfter"] is False
    assert "4 nt" in o["errMsg"] and o["errField"] == "primers" and o["resAfterErr"] is None
    assert o["invPosts"] == 1 and o["savingAfter"] is False


@needs_node
def test_xss_escaping_and_diagram_alignment_in_rendered_panel():
    data = run_js("""
      const box = { innerHTML: "" };
      $ = sel => sel === "#primerqc" ? box : null;
      PQX.invList = [{ id: "i1", name: '<img src=x onerror=alert(1)>', kind: "primer", length: 20 }];
      PQX.job = "job-<script>";
      const st = { bp: 6, dg_kcal: -9.12, helix_dh_kcal: -45.2, helix_ds_cal: -120.4,
                   three_prime_anchored: true, diagram: ["5'-ACGTAC-3'", "   ||||||", "3'-TGCATG-5'"] };
      PQX.res = {
        n_primers: 2, assay: "standard", assay_label: "standart PCR <i>", clean: false, n_flags: 1,
        conditions: { temp_c: 37, na_mm: 50, dnac1_nm: 25, dnac2_nm: 25, min_stem_bp: 3, min_loop_nt: 3,
                      hairpin_dg_limit: -2, dimer_dg_limit: -9, dimer_3p_dg_limit: -5 },
        flags: [{ primer: '<svg onload=alert(1)>', kind: "hairpin", dg_kcal: -3.1, limit_kcal: -2,
                  message: "<b>kotu</b> saç tokası" }],
        primers: [{ id: "p1", name: '<svg onload=alert(1)>', role: "forward", sequence: "ACGTACGTACGTACGTACGT",
                    length_nt: 20, gc_percent: 50, tm_c: 55.12, gc_clamp_3p: 2, max_run_nt: 2,
                    max_run_base: "G", hairpin: st, self_dimer: st, self_dimer_3p: null,
                    advisories: ["<i>uyari</i>"] }],
        pair: { tm_diff_c: 13.74, max_tm_diff_c: 5, gc_diff_percent: 8.4, length_diff_nt: 7,
                within_tm_diff: false, cross_dimer: st, cross_dimer_3p: st },
        amplicon: { length_bp: 50, band_bp: [100, 3000], within_band: false },
      };
      renderPrimerqc();
      out.html = box.innerHTML;
    """)
    html = data["out"]["html"]
    assert "<svg onload=" not in html and "<img src=x" not in html and "<script>" not in html
    assert "&lt;svg onload=alert(1)&gt;" in html and "&lt;b&gt;kotu&lt;/b&gt;" in html
    assert "job-%3Cscript%3E" in html
    # Engine diagrams are newline-joined, never comma-joined (alignment must survive).
    assert "5&#39;-ACGTAC-3&#39;\n   ||||||\n3&#39;-TGCATG-5&#39;" in html
    assert ",   ||||||" not in html
    # Advisory bands and Turkish decimal comma.
    assert "13,74" in html and "Amplikon 50 bp" in html


@needs_node
def test_busy_guards_pulls_example_clears_result_and_stale_banner():
    data = run_js(r"""
      let invGets = 0;
      doc = () => ({ name: "wb_primer", type: "dna", seq: "ACGTACGTACGTACGTACGT" });
      api = async (url, opts) => {
        if (url === "/api/native/examples") {
          return { "native.primerqc": {
            problem: { inputs: { primers: ">p\nGGCGCTTTTGCGCCATTATCTGCAGC\n" }, params: { assay: "qpcr", na_mm: 70 } },
            clean: { inputs: { primers: ">c\nACGTACGTACGTACGTACGT\n" }, params: {} } } };
        }
        if (url === "/api/inventory" && opts && opts.method === "POST") return { id: "new1" };
        if (url === "/api/inventory") { invGets++; return { items: [
          { id: "new1", name: "qc_primer", kind: "primer", length: 20 },
          { id: "big", name: "plasmid", kind: "dna", length: 4000 }] }; }
        return {};
      };
      // busy blocks every external pull
      PQ.primers = ">orig\nACGTACGTACGTACGTACGT\n";
      PQX.busy = true;
      pqPullWorkbench();
      await pqPullInventory("new1");
      await pqLoadExample("problem");
      out.seqWhileBusy = PQ.primers;
      PQX.busy = false;

      // loading an example clears the previous result and adopts its params
      PQX.res = { n_primers: 1 };
      PQX.job = "old-job";
      PQX.key = "old-key";
      await pqLoadExample("problem");
      out.resAfterEx = PQX.res;
      out.jobAfterEx = PQX.job;
      out.keyAfterEx = PQX.key;
      out.assayAfterEx = PQ.assay;
      out.naAfterEx = PQ.na_mm;
      out.primersAfterEx = PQ.primers;

      // inventory list keeps only QC-sized records
      PQX.invList = null;
      await pqLoadInventory();
      out.invGets = invGets;
      out.invNames = (PQX.invList || []).map(x => x.name);

      // workbench pull refuses sequences past the scan window
      doc = () => ({ name: "too_long", type: "dna", seq: "A".repeat(120) });
      PQ.primers = ">keep\nACGTACGTACGTACGTACGT\n";
      pqPullWorkbench();
      out.afterTooLong = PQ.primers;

      // stale banner: result present but inputs changed since the run
      const box = { innerHTML: "" };
      $ = sel => sel === "#primerqc" ? box : null;
      doc = () => null;
      PQ.primers = ">a\nACGTACGTACGTACGTACGT\n";
      PQX.res = { n_primers: 1, assay: "standard", assay_label: "standart PCR", clean: true, n_flags: 0,
        conditions: { temp_c: 37, na_mm: 50, dnac1_nm: 25, dnac2_nm: 25, min_stem_bp: 3, min_loop_nt: 3,
                      hairpin_dg_limit: -2, dimer_dg_limit: -9, dimer_3p_dg_limit: -5 },
        flags: [], primers: [{ id: "p1", name: "a", role: "forward", sequence: "ACGTACGTACGTACGTACGT",
          length_nt: 20, gc_percent: 50, tm_c: 55.1, gc_clamp_3p: 2, max_run_nt: 1, max_run_base: "T",
          hairpin: null, self_dimer: null, self_dimer_3p: null, advisories: [] }],
        pair: null, amplicon: null };
      PQX.job = "j1";
      PQX.key = pqCurrentKey();
      renderPrimerqc();
      out.freshBanner = box.innerHTML.includes("son koşudan sonra değişti");
      PQ.na_mm = 80;
      renderPrimerqc();
      out.staleBanner = box.innerHTML.includes("son koşudan sonra değişti");
      out.singleNote = box.innerHTML.includes("yalnız iki primer verildiğinde");
    """)
    o = data["out"]
    assert o["seqWhileBusy"] == ">orig\nACGTACGTACGTACGTACGT\n"
    assert o["resAfterEx"] is None and o["jobAfterEx"] is None and o["keyAfterEx"] == ""
    assert o["assayAfterEx"] == "qpcr" and o["naAfterEx"] == 70
    assert o["primersAfterEx"] == ">p\nGGCGCTTTTGCGCCATTATCTGCAGC\n"
    assert o["invGets"] == 1 and o["invNames"] == ["qc_primer"]
    assert o["afterTooLong"] == ">keep\nACGTACGTACGTACGTACGT\n"
    assert o["freshBanner"] is False and o["staleBanner"] is True
    assert o["singleNote"] is True


@needs_node
def test_primer_panel_handoff_and_command_palette_entries():
    data = run_js(r"""
      out.noPanel = primerqcCommands().map(c => c.off || null);
      globalThis.PRMX = { res: { primers: [
        { name: "fwd", role: "forward", sequence: "ACGTACGTACGTACGTACGT" },
        { name: "rev", role: "reverse", sequence: "TTTTGGGGCCCCAAAATTTT" },
        { name: "third", role: "forward", sequence: "AAAACCCCGGGGTTTTACGT" }] } };
      doc = () => ({ name: "wb", type: "dna", seq: "ACGTACGTACGTACGTACGT" });
      pqPullPrimerPanel();
      out.pulled = PQ.primers;
      out.cmds = primerqcCommands().map(c => [c.l, c.off || null]);
    """)
    o = data["out"]
    assert o["noPanel"][1] == "primer panelinde sonuç yok"
    # only the first two primers are taken (the QC scan is a pair scan)
    assert o["pulled"] == ">fwd\nACGTACGTACGTACGTACGT\n>rev\nTTTTGGGGCCCCAAAATTTT\n"
    assert len(o["cmds"]) == 4 and all(off is None for _, off in o["cmds"])


@needs_node
def test_js_strict_numeric_validation_rejects_silent_coercions():
    """null / whitespace / boolean must not coerce to 0 and be posted as a real setting."""
    data = run_js("""
      const base = {primers: ">a\\nACGTACGTACGTACGTACGT\\n", assay: "standard", temp_c: 37, na_mm: 50,
        dnac1_nm: 25, dnac2_nm: 25, min_stem_bp: 3, min_loop_nt: 3, hairpin_dg_limit: -2,
        dimer_dg_limit: -9, dimer_3p_dg_limit: -5, amplicon_bp: 0};
      out.nullTemp = pqValidateParams({ ...base, temp_c: null });
      out.wsNa = pqValidateParams({ ...base, na_mm: "   " });
      out.boolAmp = pqValidateParams({ ...base, amplicon_bp: false });
      out.emptyStem = pqValidateParams({ ...base, min_stem_bp: "" });
      out.infDg = pqValidateParams({ ...base, dimer_dg_limit: Infinity });
      out.nanLoop = pqValidateParams({ ...base, min_loop_nt: "abc" });
      out.zeroAmp = pqValidateParams({ ...base, amplicon_bp: 0 }).ok;
      out.zeroDg = pqValidateParams({ ...base, hairpin_dg_limit: 0 }).ok;
      out.zeroD2 = pqValidateParams({ ...base, dnac2_nm: 0 }).ok;
      out.strNum = pqValidateParams({ ...base, na_mm: "50" }).ok;
      out.numFmt = [pqNum(null), pqNum(""), pqNum("x"), pqNum(-3.456, 2), pqNum(37, 0)];
    """)
    o = data["out"]
    assert o["nullTemp"]["ok"] is False and o["nullTemp"]["field"] == "temp_c"
    assert o["wsNa"]["ok"] is False and o["wsNa"]["field"] == "na_mm"
    assert o["boolAmp"]["ok"] is False and o["boolAmp"]["field"] == "amplicon_bp"
    assert o["emptyStem"]["ok"] is False and o["emptyStem"]["field"] == "min_stem_bp"
    assert o["infDg"]["ok"] is False and o["infDg"]["field"] == "dimer_dg_limit"
    assert o["nanLoop"]["ok"] is False and o["nanLoop"]["field"] == "min_loop_nt"
    assert o["zeroAmp"] is True and o["zeroDg"] is True and o["zeroD2"] is True and o["strNum"] is True
    assert o["numFmt"] == ["—", "—", "—", "-3,46", "37"]


# --------------------------------------------------------------- HTTP end-to-end
def test_http_primerqc_example_job_files_evidence_and_error_handling(base):
    import server

    s, _, raw_ex = get(base + "/api/native/examples")
    assert s == 200
    payload = json.loads(raw_ex)["native.primerqc"]
    assert set(payload) == {"problem", "clean"}
    ex = payload["problem"]

    code, job = post_json(base, "/api/jobs",
                          {"tool": "native.primerqc", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])

    s, _, raw_job = get(base + f"/api/jobs/{job['id']}")
    assert s == 200
    done = json.loads(raw_job)
    assert done["status"] == "done"
    r = done["results"]
    assert r["n_primers"] == 2 and r["clean"] is False and r["n_flags"] >= 2
    assert r["primers"][0]["hairpin"]["stem_bp"] >= 3
    assert r["pair"]["cross_dimer_3p"]["three_prime_anchored"] is True
    assert r["pair"]["within_tm_diff"] is False
    assert done["evidence"]["verification"]["status"] == "cross-checked"

    s, _, txt = get(base + f"/api/jobs/{job['id']}/file/structures.txt")
    assert s == 200 and "native.primerqc" in txt and "İşaretler" in txt

    s, _, csv_out = get(base + f"/api/jobs/{job['id']}/export/csv")
    assert s == 200 and "dg_kcal" in csv_out

    s, _, rep_html = get(base + f"/api/jobs/{job['id']}/report")
    assert s == 200 and "native.primerqc" in rep_html

    # The clean example really is clean under the same thresholds.
    cl = payload["clean"]
    code, job2 = post_json(base, "/api/jobs",
                           {"tool": "native.primerqc", "inputs": cl["inputs"], "params": cl["params"]})
    assert code == 201
    server.JOBS.wait(job2["id"])
    _, _, raw2 = get(base + f"/api/jobs/{job2['id']}")
    r2 = json.loads(raw2)["results"]
    assert r2["clean"] is True and r2["n_flags"] == 0 and r2["pair"]["within_tm_diff"] is True

    # Invalid inputs return HTTP 400 (never HTTP 500), with the offending field named.
    for bad_inputs, bad_params, field in (
        ({"primers": ">a\nAC\n"}, {}, "primers"),
        ({"primers": ">a\n" + "AC" * 51 + "\n"}, {}, "primers"),
        ({"primers": ">a\nACGTNNGT\n"}, {}, "primers"),
        ({"primers": ""}, {}, "primers"),
        (ex["inputs"], {"assay": "bogus"}, "assay"),
        (ex["inputs"], {"min_stem_bp": 1}, "min_stem_bp"),
        (ex["inputs"], {"hairpin_dg_limit": 5}, "hairpin_dg_limit"),
        (ex["inputs"], {"dnac1_nm": 10, "dnac2_nm": 40}, "dnac2_nm"),
    ):
        c, err = post_json(base, "/api/jobs",
                           {"tool": "native.primerqc", "inputs": bad_inputs, "params": bad_params})
        assert c == 400, (bad_inputs, bad_params, err)
        assert err.get("field") == field, (bad_params, err)


def test_http_three_primers_are_refused_by_engine_and_panel_alike(base):
    """The panel caps at two records; the engine must agree so the cap is not a browser-only rule."""
    from localbench.native import primerqc
    from localbench.native.base import ToolError
    three = ">a\nACGTACGTACGTACGTACGT\n>b\nACGTACGTACGTACGTACGT\n>c\nACGTACGTACGTACGTACGT\n"
    with pytest.raises(ToolError) as exc:
        primerqc.TOOL.prepare({}, {"primers": three})
    assert exc.value.code == "invalid_input" and exc.value.field == "primers"
    c, err = post_json(base, "/api/jobs", {"tool": "native.primerqc", "inputs": {"primers": three}, "params": {}})
    assert c == 400 and err["field"] == "primers"
